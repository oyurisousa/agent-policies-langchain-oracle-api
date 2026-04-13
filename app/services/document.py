import logging
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import oracledb
import oci
from docx import Document
from fastapi import HTTPException
from langchain_core.documents import Document as LCDocument
from langchain_community.vectorstores.oraclevs import OracleVS
from langchain_community.vectorstores.utils import DistanceStrategy
from pypdf import PdfReader

from app.config import settings
from app.db.oracle import get_connection
from app.models.schemas import DocumentResponse, DocumentStatus
from app.oci_ai import get_embeddings

logger = logging.getLogger(__name__)

BATCH_UPLOAD_LIMIT = 10
_EMBED_BATCH_SIZE = 5

_CONTENT_TYPE_PDF = "application/pdf"
_CONTENT_TYPE_TXT = "text/plain"
_CONTENT_TYPE_DOCX = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


def _get_vector_store(conn: oracledb.Connection) -> OracleVS:
    return OracleVS(
        client=conn,
        embedding_function=get_embeddings(),
        table_name="POLICIES_CHUNKS",
        distance_strategy=DistanceStrategy.COSINE,
    )


def extract_text(file_content: bytes, content_type: str) -> str:
    if content_type == _CONTENT_TYPE_TXT:
        return file_content.decode("utf-8")
    if content_type == _CONTENT_TYPE_PDF:
        reader = PdfReader(BytesIO(file_content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if content_type == _CONTENT_TYPE_DOCX:
        doc = Document(BytesIO(file_content))
        return "\n".join(p.text for p in doc.paragraphs)
    raise HTTPException(
        status_code=422,
        detail="Tipo de arquivo não suportado. Use PDF, TXT ou DOCX.",
    )


def _extract_pdf_chunks_with_pages(
    file_content: bytes, chunk_size: int, chunk_overlap: int
) -> list[tuple[int, str]]:
    """Extract PDF text page by page, returning (page_number, chunk_text) pairs."""
    reader = PdfReader(BytesIO(file_content))
    result: list[tuple[int, str]] = []
    for page_num, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        if page_text.strip():
            for chunk in chunk_text(page_text, chunk_size, chunk_overlap):
                result.append((page_num, chunk))
    return result


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    if not text:
        return []

    separators = ["\n\n", "\n", ". ", " "]

    def _split(txt: str) -> list[str]:
        if len(txt) <= chunk_size:
            return [txt] if txt.strip() else []
        for sep in separators:
            idx = txt.rfind(sep, 0, chunk_size + 1)
            if idx > 0:
                cut = idx + len(sep)
                return [txt[:cut]] + _split(txt[cut:])
        return [txt[:chunk_size]] + _split(txt[chunk_size:])

    raw_chunks = _split(text)

    if chunk_overlap <= 0:
        return raw_chunks

    chunks = []
    for i, chunk in enumerate(raw_chunks):
        if i == 0:
            chunks.append(chunk)
        else:
            overlap = raw_chunks[i - 1][-chunk_overlap:]
            chunks.append(overlap + chunk)
    return chunks


def _set_progress(conn: oracledb.Connection, doc_id: str, progress: int) -> None:
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE documents SET progress = :1 WHERE doc_id = :2",
        [progress, doc_id],
    )
    conn.commit()
    cursor.close()


def _register_document(
    cnpj: str,
    user_id: str,
    file_content: bytes,
    filename: str,
    content_type: str,
    conn: oracledb.Connection,
    os_client: oci.object_storage.ObjectStorageClient,
) -> DocumentResponse:
    doc_id = str(uuid4())
    created_at = datetime.now(timezone.utc)
    object_name = f"tenants/{cnpj}/documents/{doc_id}/{filename}"

    os_client.put_object(
        namespace_name=settings.OCI_BUCKET_NAMESPACE,
        bucket_name=settings.OCI_BUCKET_NAME,
        object_name=object_name,
        put_object_body=file_content,
        content_type=content_type,
    )

    cursor = conn.cursor()
    cursor.execute(
        """INSERT INTO documents (doc_id, cnpj, filename, uploaded_by, status, object_name, chunk_count, progress, created_at)
           VALUES (:1, :2, :3, :4, 'processing', :5, 0, 0, :6)""",
        [doc_id, cnpj, filename, user_id, object_name, created_at],
    )
    conn.commit()
    cursor.close()

    return DocumentResponse(
        doc_id=doc_id,
        filename=filename,
        uploaded_by=user_id,
        status=DocumentStatus.processing,
        chunk_count=0,
        progress=0,
        created_at=created_at,
    )


def _index_document_background(
    doc_id: str,
    cnpj: str,
    filename: str,
    file_content: bytes,
    content_type: str,
) -> None:
    conn = get_connection()
    try:
        logger.info("[indexer] starting doc_id=%s filename=%s", doc_id, filename)

        try:
            text = extract_text(file_content, content_type)
        except Exception:
            logger.exception("[indexer] text extraction failed doc_id=%s", doc_id)
            _mark_failed(conn, doc_id)
            return

        _set_progress(conn, doc_id, 10)

        if content_type == _CONTENT_TYPE_PDF:
            page_chunks = _extract_pdf_chunks_with_pages(
                file_content, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP
            )
            chunks_with_meta: list[tuple[str, int | None]] = [
                (chunk, page_num) for page_num, chunk in page_chunks
            ]
            page_dist: dict[int, int] = {}
            for _, pn in chunks_with_meta:
                if pn is not None:
                    page_dist[pn] = page_dist.get(pn, 0) + 1
            logger.info("[indexer] doc_id=%s pdf_pages_with_chunks=%s", doc_id, page_dist)
        else:
            plain_chunks = chunk_text(text, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP)
            chunks_with_meta = [(chunk, None) for chunk in plain_chunks]

        if not chunks_with_meta:
            logger.warning("[indexer] no chunks extracted doc_id=%s", doc_id)
            _mark_failed(conn, doc_id)
            return

        logger.info("[indexer] doc_id=%s total_chunks=%d cnpj=%s", doc_id, len(chunks_with_meta), cnpj)
        _set_progress(conn, doc_id, 30)

        lc_docs = [
            LCDocument(
                page_content=chunk,
                metadata={
                    "cnpj": cnpj,
                    "doc_id": doc_id,
                    "chunk_index": i,
                    "filename": filename,
                    **({"page_number": page_num} if page_num is not None else {}),
                },
            )
            for i, (chunk, page_num) in enumerate(chunks_with_meta)
        ]
        chunks = [c for c, _ in chunks_with_meta]  # plain list for chunk_count
        ids = [f"{doc_id}_{i}" for i in range(len(lc_docs))]

        vector_store = _get_vector_store(conn)
        total = len(lc_docs)

        for batch_start in range(0, total, _EMBED_BATCH_SIZE):
            batch = lc_docs[batch_start : batch_start + _EMBED_BATCH_SIZE]
            batch_ids = ids[batch_start : batch_start + _EMBED_BATCH_SIZE]
            vector_store.add_documents(batch, ids=batch_ids)
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE policies_chunks SET cnpj = JSON_VALUE(metadata, '$.cnpj') "
                "WHERE JSON_VALUE(metadata, '$.doc_id') = :1 AND cnpj IS NULL",
                [doc_id],
            )
            rows_updated = cursor.rowcount
            conn.commit()
            logger.info("[indexer] doc_id=%s batch=%d-%d cnpj_updated=%d rows",
                        doc_id, batch_start, batch_start + len(batch) - 1, rows_updated)
            cursor.close()
            pct = 30 + int(60 * (batch_start + len(batch)) / total)
            _set_progress(conn, doc_id, min(pct, 89))
            logger.info("[indexer] doc_id=%s progress=%d%%", doc_id, min(pct, 89))

        indexed_at = datetime.now(timezone.utc)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE documents SET status = 'indexed', chunk_count = :1, indexed_at = :2, progress = 100 WHERE doc_id = :3",
            [len(chunks), indexed_at, doc_id],
        )
        conn.commit()
        cursor.close()

        logger.info("[indexer] completed doc_id=%s chunks=%d", doc_id, len(chunks))

    except Exception:
        logger.exception("[indexer] unexpected error doc_id=%s", doc_id)
        try:
            _mark_failed(conn, doc_id)
        except Exception:
            pass
    finally:
        conn.close()


def _mark_failed(conn: oracledb.Connection, doc_id: str) -> None:
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE documents SET status = 'failed' WHERE doc_id = :1",
        [doc_id],
    )
    conn.commit()
    cursor.close()


def upload_documents(
    cnpj: str,
    user_id: str,
    files: list[tuple[bytes, str, str]],  # (content, filename, content_type)
    conn: oracledb.Connection,
    os_client: oci.object_storage.ObjectStorageClient,
) -> list[tuple[DocumentResponse, bytes, str, str]]:
    """Register all documents synchronously, return list of (response, content, filename, content_type)
    so the caller can enqueue background tasks."""
    existing = list_documents(cnpj=cnpj, conn=conn)
    existing_names = {d.filename for d in existing}

    duplicates = [f for _, f, _ in files if f in existing_names]
    if duplicates:
        raise HTTPException(
            status_code=409,
            detail=f"Arquivo(s) já enviado(s): {', '.join(duplicates)}",
        )

    results = []
    for content, filename, content_type in files:
        doc = _register_document(
            cnpj=cnpj,
            user_id=user_id,
            file_content=content,
            filename=filename,
            content_type=content_type,
            conn=conn,
            os_client=os_client,
        )
        results.append((doc, content, filename, content_type))

    return results


def get_document(cnpj: str, doc_id: str, conn: oracledb.Connection) -> DocumentResponse:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT doc_id, filename, uploaded_by, status, chunk_count, progress, created_at, indexed_at "
        "FROM documents WHERE cnpj = :1 AND doc_id = :2",
        [cnpj, doc_id],
    )
    row = cursor.fetchone()
    cursor.close()

    if row is None:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")

    return _row_to_response(row)


def list_documents(cnpj: str, conn: oracledb.Connection) -> list[DocumentResponse]:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT doc_id, filename, uploaded_by, status, chunk_count, progress, created_at, indexed_at "
        "FROM documents WHERE cnpj = :1 ORDER BY created_at DESC",
        [cnpj],
    )
    rows = cursor.fetchall()
    cursor.close()
    return [_row_to_response(row) for row in rows]


def delete_document(
    cnpj: str,
    doc_id: str,
    conn: oracledb.Connection,
    os_client: oci.object_storage.ObjectStorageClient,
) -> None:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT object_name, chunk_count FROM documents WHERE cnpj = :1 AND doc_id = :2",
        [cnpj, doc_id],
    )
    row = cursor.fetchone()

    if row is None:
        cursor.close()
        raise HTTPException(status_code=404, detail="Documento não encontrado.")

    object_name, chunk_count = row[0], row[1]

    try:
        os_client.delete_object(
            namespace_name=settings.OCI_BUCKET_NAMESPACE,
            bucket_name=settings.OCI_BUCKET_NAME,
            object_name=object_name,
        )
    except oci.exceptions.ServiceError as exc:
        if exc.status != 404:
            raise

    cursor.execute(
        "DELETE FROM policies_chunks WHERE JSON_VALUE(metadata, '$.doc_id') = :1",
        [doc_id],
    )
    logger.info("[delete] doc_id=%s chunks_deleted=%d", doc_id, cursor.rowcount)

    cursor.execute(
        "DELETE FROM documents WHERE cnpj = :1 AND doc_id = :2",
        [cnpj, doc_id],
    )
    conn.commit()
    cursor.close()


def download_document(
    cnpj: str,
    doc_id: str,
    conn: oracledb.Connection,
    os_client: oci.object_storage.ObjectStorageClient,
) -> tuple[bytes, str, str]:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT object_name, filename FROM documents WHERE cnpj = :1 AND doc_id = :2",
        [cnpj, doc_id],
    )
    row = cursor.fetchone()
    cursor.close()

    if row is None:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")

    object_name, filename = row[0], row[1]
    response = os_client.get_object(
        namespace_name=settings.OCI_BUCKET_NAMESPACE,
        bucket_name=settings.OCI_BUCKET_NAME,
        object_name=object_name,
    )
    file_bytes = response.data.content

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    content_types = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "txt": "text/plain",
    }
    return file_bytes, content_types.get(ext, "application/octet-stream"), filename


def _row_to_response(row: tuple) -> DocumentResponse:
    return DocumentResponse(
        doc_id=row[0],
        filename=row[1],
        uploaded_by=row[2],
        status=DocumentStatus(row[3]),
        chunk_count=row[4] or 0,
        progress=row[5] or 0,
        created_at=row[6],
        indexed_at=row[7],
    )
