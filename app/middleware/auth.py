import oracledb
from fastapi import Depends, Header, HTTPException

from app.dependencies import get_db
from app.models.schemas import TenantContext
from app.utils.crypto import hash_api_key


def _resolve_cnpj_from_key(api_key: str, conn: oracledb.Connection) -> str:
    key_hash = hash_api_key(api_key)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT cnpj, is_active FROM api_keys WHERE key_hash = :1",
        [key_hash],
    )
    row = cursor.fetchone()
    cursor.close()

    if row is None or not row[1]:
        raise HTTPException(status_code=401, detail="Chave de API inválida ou desativada.")

    return row[0]


def _validate_user_in_tenant(cnpj: str, user_id: str, conn: oracledb.Connection) -> None:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM tenant_users WHERE cnpj = :1 AND user_id = :2",
        [cnpj, user_id],
    )
    row = cursor.fetchone()
    cursor.close()

    if row is None:
        raise HTTPException(status_code=403, detail="Usuário não autorizado para esta empresa.")


async def get_tenant_context(
    x_api_key: str = Header(...),
    x_user_id: str = Header(...),
    conn: oracledb.Connection = Depends(get_db),
) -> TenantContext:
    cnpj = _resolve_cnpj_from_key(api_key=x_api_key, conn=conn)
    _validate_user_in_tenant(cnpj=cnpj, user_id=x_user_id, conn=conn)
    return TenantContext(cnpj=cnpj, user_id=x_user_id)
