import re
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, field_validator


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str


class ChatSource(BaseModel):
    doc_id: str
    title: str
    source_text: str
    page_numbers: list[int] = []


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    sources: list[ChatSource]


class MessageItem(BaseModel):
    message_id: str
    role: str
    content: str
    created_at: datetime


class SessionHistoryResponse(BaseModel):
    session_id: str
    messages: list[MessageItem]


class DocumentStatus(str, Enum):
    processing = "processing"
    indexed = "indexed"
    failed = "failed"


class DocumentResponse(BaseModel):
    doc_id: str
    filename: str
    uploaded_by: str
    status: DocumentStatus
    chunk_count: int = 0
    progress: int = 0
    created_at: datetime
    indexed_at: datetime | None = None


class TenantContext(BaseModel):
    cnpj: str
    user_id: str


class CreateTenantRequest(BaseModel):
    cnpj: str
    company_name: str

    @field_validator("cnpj")
    @classmethod
    def cnpj_must_be_14_digits(cls, v: str) -> str:
        if not re.fullmatch(r"\d{14}", v):
            raise ValueError("CNPJ deve conter exatamente 14 dígitos numéricos.")
        return v


class CreateTenantResponse(BaseModel):
    cnpj: str
    company_name: str
    api_key: str


class RegisterUserResponse(BaseModel):
    cnpj: str
    user_id: str
