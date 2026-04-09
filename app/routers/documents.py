import oracledb
import oci
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from fastapi.responses import Response

from app.dependencies import get_db, get_object_storage_client
from app.middleware.auth import get_tenant_context
from app.models.schemas import DocumentResponse, TenantContext
from app.services import document as document_service
from app.services.document import BATCH_UPLOAD_LIMIT, _index_document_background
from app.utils.files import content_disposition, sanitize_filename

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

router = APIRouter(tags=["Documents"])


@router.post("/documents", response_model=list[DocumentResponse], status_code=202)
async def upload_documents(
    files: list[UploadFile],
    background_tasks: BackgroundTasks,
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
    os_client: oci.object_storage.ObjectStorageClient = Depends(get_object_storage_client),
) -> list[DocumentResponse]:
    if not files:
        raise HTTPException(status_code=422, detail="Nenhum arquivo enviado.")
    if len(files) > BATCH_UPLOAD_LIMIT:
        raise HTTPException(
            status_code=400,
            detail=f"Máximo de {BATCH_UPLOAD_LIMIT} arquivos por envio.",
        )

    file_tuples = []
    for f in files:
        content = await f.read()
        if len(content) > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Arquivo '{f.filename}' excede o limite de 5 MB.",
            )
        file_tuples.append((content, sanitize_filename(f.filename or ""), f.content_type))

    registered = document_service.upload_documents(
        cnpj=tenant.cnpj,
        user_id=tenant.user_id,
        files=file_tuples,
        conn=conn,
        os_client=os_client,
    )

    for doc, content, filename, content_type in registered:
        background_tasks.add_task(
            _index_document_background,
            doc.doc_id,
            tenant.cnpj,
            filename,
            content,
            content_type,
        )

    return [doc for doc, *_ in registered]


@router.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
) -> list[DocumentResponse]:
    return document_service.list_documents(cnpj=tenant.cnpj, conn=conn)


@router.get("/documents/{doc_id}", response_model=DocumentResponse)
def get_document(
    doc_id: str,
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
) -> DocumentResponse:
    return document_service.get_document(cnpj=tenant.cnpj, doc_id=doc_id, conn=conn)


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(
    doc_id: str,
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
    os_client: oci.object_storage.ObjectStorageClient = Depends(get_object_storage_client),
) -> None:
    document_service.delete_document(
        cnpj=tenant.cnpj,
        doc_id=doc_id,
        conn=conn,
        os_client=os_client,
    )


@router.get("/documents/{doc_id:path}/download")
def download_document(
    doc_id: str,
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
    os_client: oci.object_storage.ObjectStorageClient = Depends(get_object_storage_client),
) -> Response:
    file_bytes, content_type, filename = document_service.download_document(
        cnpj=tenant.cnpj,
        doc_id=doc_id,
        conn=conn,
        os_client=os_client,
    )
    return Response(
        content=file_bytes,
        media_type=content_type,
        headers={"Content-Disposition": content_disposition(filename)},
    )
