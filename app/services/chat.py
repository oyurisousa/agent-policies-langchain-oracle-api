import array
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Generator
from uuid import uuid4

logger = logging.getLogger(__name__)

import oracledb
from fastapi import HTTPException
from langchain_community.document_compressors.flashrank_rerank import FlashrankRerank
from langchain_core.documents import Document as LCDocument
from langchain_core.messages import HumanMessage

from app.config import settings
from app.models.schemas import ChatResponse, ChatSource, MessageItem, SessionHistoryResponse
from app.oci_ai import get_embeddings, get_llm


def _read_clob(val: Any) -> str:
    if val is None:
        return ""
    if hasattr(val, "read"):
        return val.read()
    return str(val)


def _generate_query_variants(message: str, n: int) -> list[str]:
    """Ask the LLM to produce n alternative phrasings of the user question."""
    llm = get_llm()
    prompt = (
        f"Gere {n} variações da pergunta abaixo, reformuladas de formas diferentes "
        f"para melhorar a recuperação semântica em documentos corporativos formais. "
        f"Retorne apenas as variações, uma por linha, sem numeração.\n\nPergunta: {message}"
    )
    response = llm.invoke([HumanMessage(content=prompt)])
    lines = [l.strip() for l in response.content.strip().splitlines() if l.strip()]
    return lines[:n]


def _fetch_docs_for_vector(cnpj: str, vector: list[float], k: int) -> list[LCDocument]:
    """Run vector similarity search using its own connection acquired from the pool."""
    from app.db.oracle import get_pool

    vec = array.array("f", vector)
    conn = get_pool().acquire()
    try:
        cursor = conn.cursor()

        # Count total chunks for this tenant to verify indexing
        cursor.execute("SELECT COUNT(*) FROM POLICIES_CHUNKS WHERE cnpj = :1", [cnpj])
        total_chunks = cursor.fetchone()[0]
        logger.info("[retriever] cnpj=%s | total_chunks_in_db=%d", cnpj, total_chunks)

        # Show what cnpj values actually exist in the table
        cursor.execute("SELECT DISTINCT cnpj, COUNT(*) FROM POLICIES_CHUNKS GROUP BY cnpj")
        existing = cursor.fetchall()
        logger.info("[retriever] all_cnpjs_in_db=%s", existing)

        cursor.execute(
            """
            SELECT text, metadata
            FROM POLICIES_CHUNKS
            WHERE cnpj = :1
            ORDER BY VECTOR_DISTANCE(embedding, :2, COSINE)
            FETCH FIRST :3 ROWS ONLY
            """,
            [cnpj, vec, k],
        )
        rows = cursor.fetchall()
        cursor.close()
        logger.info("[retriever] cnpj=%s | sql_returned=%d rows", cnpj, len(rows))

        docs = []
        for row in rows:
            text = _read_clob(row[0])
            meta_str = _read_clob(row[1])
            metadata = json.loads(meta_str) if meta_str else {}
            docs.append(LCDocument(page_content=text, metadata=metadata))
        return docs
    finally:
        conn.close()


def _retrieve_chunks(cnpj: str, message: str) -> list[LCDocument]:
    embeddings = get_embeddings()
    queries = [message] + _generate_query_variants(message, settings.MULTIQUERY_VARIANTS)

    logger.info("[chat] original_query=%r | cnpj=%s | total_queries=%d", message[:60], cnpj, len(queries))

    # Parallel embed_query calls — SEARCH_QUERY input_type, required for Cohere retrieval.
    # embed_documents uses SEARCH_DOCUMENT, which breaks cosine similarity against indexed chunks.
    all_docs: dict[str, LCDocument] = {}
    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        vectors = list(pool.map(embeddings.embed_query, queries))
        doc_lists = list(pool.map(
            lambda v: _fetch_docs_for_vector(cnpj, v, settings.RETRIEVAL_FETCH_K),
            vectors,
        ))
    for docs_for_query in doc_lists:
        for doc in docs_for_query:
            key = doc.metadata.get("doc_id", "") + str(doc.metadata.get("chunk_index", ""))
            all_docs[key] = doc

    candidate_docs = list(all_docs.values())
    logger.info("[chat] candidates after multi-query dedup: %d", len(candidate_docs))

    if not candidate_docs:
        return []

    compressor = FlashrankRerank(top_n=settings.RETRIEVAL_TOP_K)
    reranked = compressor.compress_documents(candidate_docs, message)

    docs = [
        d for d in reranked
        if d.metadata.get("relevance_score", 1.0) >= settings.RETRIEVAL_SCORE_THRESHOLD
    ]

    logger.info("[chat] final docs after rerank+filter: %d/%d (threshold=%.2f)",
                len(docs), len(reranked), settings.RETRIEVAL_SCORE_THRESHOLD)
    for i, d in enumerate(docs):
        logger.info("[chat]   final[%d] chunk_index=%s score=%.3f | %r",
                    i, d.metadata.get("chunk_index", "?"),
                    d.metadata.get("relevance_score", -1), d.page_content[:80])
    return docs


def _build_prompt(
    message: str,
    context_docs: list[LCDocument],
    history: list[dict],
) -> str:
    system = (
        "Você é um assistente especializado em políticas internas da empresa.\n"
        "Responda com base nos trechos fornecidos, mesmo que eles tratem do tema de forma indireta ou parcial.\n"
        "Se os trechos contiverem informações relacionadas à pergunta, use-as para compor uma resposta útil — "
        "não exija que o termo exato da pergunta apareça nos trechos.\n"
        "Apenas diga que não encontrou nas políticas se os trechos forem completamente irrelevantes para o tema perguntado.\n"
        "Nunca invente informações além do que está nos trechos. Responda em português.\n"
        "Use **negrito** para destacar termos-chave da resposta: nomes de sistemas, ferramentas, "
        "conceitos centrais da política e obrigações importantes. Seja seletivo — destaque apenas "
        "o que for realmente relevante para a pergunta, sem exagerar."
    )

    if context_docs:
        context_parts = "\n---\n".join(doc.page_content for doc in context_docs)
        context_section = f"Contexto (trechos relevantes das políticas):\n---\n{context_parts}\n---"
    else:
        context_section = "Contexto: Nenhum trecho relevante encontrado nas políticas."

    history_lines = []
    for msg in history:
        role_label = "Usuário" if msg["role"] == "user" else "Assistente"
        history_lines.append(f"{role_label}: {msg['content']}")
    history_section = "\n".join(history_lines) if history_lines else "(sem histórico)"

    return (
        f"{system}\n\n"
        f"{context_section}\n\n"
        f"Histórico da conversa:\n{history_section}\n\n"
        f"Pergunta atual:\n{message}"
    )


def _load_or_create_session(
    cnpj: str,
    user_id: str,
    session_id: str | None,
    conn: oracledb.Connection,
) -> tuple[str, list[dict]]:
    now = datetime.now(timezone.utc)
    cursor = conn.cursor()

    if session_id is not None:
        cursor.execute(
            "SELECT expires_at FROM sessions WHERE session_id = :1 AND cnpj = :2 AND user_id = :3",
            [session_id, cnpj, user_id],
        )
        row = cursor.fetchone()
        if row is not None:
            expires_at = row[0]
            if expires_at.replace(tzinfo=timezone.utc) > now:
                cursor.execute(
                    "SELECT role, content FROM messages WHERE session_id = :1 ORDER BY created_at",
                    [session_id],
                )
                history = [
                    {"role": r[0], "content": _read_clob(r[1])}
                    for r in cursor.fetchall()
                ]
                cursor.close()
                return session_id, history

    new_session_id = str(uuid4())
    expires_at = now + timedelta(hours=settings.SESSION_TTL_HOURS)
    cursor.execute(
        "INSERT INTO sessions (session_id, cnpj, user_id, created_at, expires_at, message_count) "
        "VALUES (:1, :2, :3, :4, :5, 0)",
        [new_session_id, cnpj, user_id, now, expires_at],
    )
    conn.commit()
    cursor.close()
    return new_session_id, []


def _save_messages(
    session_id: str,
    user_message: str,
    assistant_answer: str,
    conn: oracledb.Connection,
) -> None:
    now = datetime.now(timezone.utc)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO messages (message_id, session_id, role, content, created_at) VALUES (:1, :2, 'user', :3, :4)",
        [str(uuid4()), session_id, user_message, now],
    )
    cursor.execute(
        "INSERT INTO messages (message_id, session_id, role, content, created_at) VALUES (:1, :2, 'assistant', :3, :4)",
        [str(uuid4()), session_id, assistant_answer, now],
    )
    cursor.execute(
        "UPDATE sessions SET message_count = message_count + 2 WHERE session_id = :1",
        [session_id],
    )
    conn.commit()
    cursor.close()


def chat_with_session(
    cnpj: str,
    user_id: str,
    session_id: str | None,
    message: str,
    conn: oracledb.Connection,
) -> ChatResponse:
    resolved_session_id, history = _load_or_create_session(cnpj, user_id, session_id, conn)

    cursor = conn.cursor()
    cursor.execute(
        "SELECT message_count FROM sessions WHERE session_id = :1",
        [resolved_session_id],
    )
    row = cursor.fetchone()
    cursor.close()

    if row and row[0] + 2 > settings.SESSION_MAX_MESSAGES:
        raise HTTPException(
            status_code=400,
            detail="Limite de mensagens da sessão atingido. Inicie uma nova sessão.",
        )

    docs = _retrieve_chunks(cnpj, message)
    prompt = _build_prompt(message, docs, history)

    llm = get_llm()
    response = llm.invoke(prompt)
    answer = response.content

    _save_messages(resolved_session_id, message, answer, conn)

    sources = [
        ChatSource(
            doc_id=doc.metadata.get("doc_id", ""),
            title=doc.metadata.get("filename", ""),
            source_text=doc.page_content,
            page_numbers=(
                [doc.metadata["page_number"]]
                if doc.metadata.get("page_number") is not None
                else []
            ),
        )
        for doc in docs
    ]

    return ChatResponse(
        session_id=resolved_session_id,
        answer=answer,
        sources=sources,
    )


def chat_stream(
    cnpj: str,
    user_id: str,
    session_id: str | None,
    message: str,
) -> Generator[str, None, None]:
    from app.db.oracle import get_pool

    conn = get_pool().acquire()
    try:
        yield from _chat_stream_inner(cnpj, user_id, session_id, message, conn)
    finally:
        conn.close()


def _chat_stream_inner(
    cnpj: str,
    user_id: str,
    session_id: str | None,
    message: str,
    conn: oracledb.Connection,
) -> Generator[str, None, None]:
    resolved_session_id, history = _load_or_create_session(cnpj, user_id, session_id, conn)

    cursor = conn.cursor()
    cursor.execute(
        "SELECT message_count FROM sessions WHERE session_id = :1",
        [resolved_session_id],
    )
    row = cursor.fetchone()
    cursor.close()

    if row and row[0] + 2 > settings.SESSION_MAX_MESSAGES:
        yield f"data: {json.dumps({'type': 'error', 'message': 'Limite de mensagens da sessão atingido. Inicie uma nova sessão.'})}\n\n"
        return

    docs = _retrieve_chunks(cnpj, message)
    prompt = _build_prompt(message, docs, history)

    llm = get_llm()
    full_answer = ""

    for chunk in llm.stream(prompt):
        token = chunk.content
        if token:
            full_answer += token
            yield f"data: {json.dumps({'type': 'token', 'content': token})}\n\n"

    _save_messages(resolved_session_id, message, full_answer, conn)

    sources_data = [
        {
            "doc_id": doc.metadata.get("doc_id", ""),
            "title": doc.metadata.get("filename", ""),
            "source_text": doc.page_content,
            "page_numbers": (
                [doc.metadata["page_number"]]
                if doc.metadata.get("page_number") is not None
                else []
            ),
        }
        for doc in docs
    ]
    yield f"data: {json.dumps({'type': 'done', 'session_id': resolved_session_id, 'sources': sources_data})}\n\n"


def get_session_messages(
    cnpj: str,
    user_id: str,
    session_id: str,
    conn: oracledb.Connection,
) -> SessionHistoryResponse:
    now = datetime.now(timezone.utc)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT expires_at FROM sessions WHERE session_id = :1 AND cnpj = :2 AND user_id = :3",
        [session_id, cnpj, user_id],
    )
    row = cursor.fetchone()
    if row is None:
        cursor.close()
        raise HTTPException(status_code=404, detail="Sessão não encontrada.")

    expires_at = row[0]
    if expires_at.replace(tzinfo=timezone.utc) <= now:
        cursor.close()
        raise HTTPException(status_code=410, detail="Sessão expirada.")

    cursor.execute(
        "SELECT message_id, role, content, created_at FROM messages WHERE session_id = :1 ORDER BY created_at",
        [session_id],
    )
    messages = [
        MessageItem(
            message_id=str(r[0]),
            role=r[1],
            content=_read_clob(r[2]),
            created_at=r[3],
        )
        for r in cursor.fetchall()
    ]
    cursor.close()

    return SessionHistoryResponse(session_id=session_id, messages=messages)
