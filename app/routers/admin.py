import hmac
import oracledb
from fastapi import APIRouter, Depends, Header, HTTPException

from app.dependencies import get_admin_service_key, get_db
from app.models.schemas import CreateTenantRequest, CreateTenantResponse, RegisterUserResponse
from app.services import tenant as tenant_service


def require_service_key(
    x_service_key: str = Header(...),
    admin_key: str = Depends(get_admin_service_key),
) -> None:
    if not hmac.compare_digest(x_service_key.encode(), admin_key.encode()):
        raise HTTPException(status_code=401, detail="Chave de serviço inválida.")


router = APIRouter(tags=["Admin"], dependencies=[Depends(require_service_key)])


@router.post("/tenants", response_model=CreateTenantResponse, status_code=201)
def create_tenant(
    body: CreateTenantRequest,
    conn: oracledb.Connection = Depends(get_db),
) -> CreateTenantResponse:
    return tenant_service.create_tenant(body.cnpj, body.company_name, conn)


@router.post("/tenants/{cnpj}/users/{user_id}", response_model=RegisterUserResponse, status_code=201)
def register_user(
    cnpj: str,
    user_id: str,
    conn: oracledb.Connection = Depends(get_db),
) -> RegisterUserResponse:
    return tenant_service.register_user(cnpj, user_id, conn)


@router.delete("/tenants/{cnpj}/users/{user_id}", status_code=204)
def remove_user(
    cnpj: str,
    user_id: str,
    conn: oracledb.Connection = Depends(get_db),
) -> None:
    tenant_service.remove_user(cnpj, user_id, conn)


@router.delete("/tenants/{cnpj}", status_code=204)
def deactivate_tenant(
    cnpj: str,
    conn: oracledb.Connection = Depends(get_db),
) -> None:
    tenant_service.deactivate_tenant(cnpj, conn)
