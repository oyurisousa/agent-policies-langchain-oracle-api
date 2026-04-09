import secrets

import oracledb
from fastapi import HTTPException

from app.models.schemas import CreateTenantResponse, RegisterUserResponse
from app.utils.crypto import hash_api_key


def create_tenant(cnpj: str, company_name: str, conn: oracledb.Connection) -> CreateTenantResponse:
    cursor = conn.cursor()

    cursor.execute("SELECT 1 FROM tenants WHERE cnpj = :1", [cnpj])
    if cursor.fetchone():
        cursor.close()
        raise HTTPException(status_code=409, detail="Já existe uma empresa cadastrada com este CNPJ.")

    api_key = secrets.token_urlsafe(32)
    key_hash = hash_api_key(api_key)

    cursor.execute(
        "INSERT INTO api_keys (key_hash, cnpj, is_active) VALUES (:1, :2, 1)",
        [key_hash, cnpj],
    )
    cursor.execute(
        "INSERT INTO tenants (cnpj, company_name) VALUES (:1, :2)",
        [cnpj, company_name],
    )
    conn.commit()
    cursor.close()

    return CreateTenantResponse(cnpj=cnpj, company_name=company_name, api_key=api_key)


def register_user(cnpj: str, user_id: str, conn: oracledb.Connection) -> RegisterUserResponse:
    cursor = conn.cursor()

    cursor.execute("SELECT 1 FROM tenants WHERE cnpj = :1", [cnpj])
    if not cursor.fetchone():
        cursor.close()
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")

    cursor.execute(
        "INSERT INTO tenant_users (cnpj, user_id) VALUES (:1, :2)",
        [cnpj, user_id],
    )
    conn.commit()
    cursor.close()

    return RegisterUserResponse(cnpj=cnpj, user_id=user_id)


def remove_user(cnpj: str, user_id: str, conn: oracledb.Connection) -> None:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM tenant_users WHERE cnpj = :1 AND user_id = :2",
        [cnpj, user_id],
    )
    if not cursor.fetchone():
        cursor.close()
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")

    cursor.execute(
        "DELETE FROM tenant_users WHERE cnpj = :1 AND user_id = :2",
        [cnpj, user_id],
    )
    conn.commit()
    cursor.close()


def deactivate_tenant(cnpj: str, conn: oracledb.Connection) -> None:
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE api_keys SET is_active = 0 WHERE cnpj = :1 AND is_active = 1",
        [cnpj],
    )
    conn.commit()
    cursor.close()
