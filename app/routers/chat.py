import oracledb
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.dependencies import get_db
from app.middleware.auth import get_tenant_context
from app.models.schemas import ChatRequest, ChatResponse, SessionHistoryResponse, TenantContext
from app.services import chat as chat_service

router = APIRouter(tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
) -> ChatResponse:
    return chat_service.chat_with_session(
        cnpj=tenant.cnpj,
        user_id=tenant.user_id,
        session_id=body.session_id,
        message=body.message,
        conn=conn,
    )


@router.post("/chat/stream")
def chat_stream(
    body: ChatRequest,
    tenant: TenantContext = Depends(get_tenant_context),
) -> StreamingResponse:
    return StreamingResponse(
        chat_service.chat_stream(
            cnpj=tenant.cnpj,
            user_id=tenant.user_id,
            session_id=body.session_id,
            message=body.message,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/{session_id}/messages", response_model=SessionHistoryResponse)
def get_messages(
    session_id: str,
    tenant: TenantContext = Depends(get_tenant_context),
    conn: oracledb.Connection = Depends(get_db),
) -> SessionHistoryResponse:
    return chat_service.get_session_messages(
        cnpj=tenant.cnpj,
        user_id=tenant.user_id,
        session_id=session_id,
        conn=conn,
    )
