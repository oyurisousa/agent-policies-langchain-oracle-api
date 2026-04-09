from typing import Generator

import oci
import oracledb

from app.config import settings
from app.db.oracle import get_connection

_oci_config: dict | None = None


def _get_oci_config() -> dict:
    global _oci_config
    if _oci_config is None:
        _oci_config = {
            "user": settings.OCI_USER_OCID,
            "tenancy": settings.OCI_TENANCY_OCID,
            "region": settings.OCI_REGION,
            "fingerprint": settings.OCI_FINGERPRINT,
            "key_file": settings.OCI_PRIVATE_KEY_PATH,
        }
    return _oci_config


def get_db() -> Generator[oracledb.Connection, None, None]:
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def get_object_storage_client() -> oci.object_storage.ObjectStorageClient:
    return oci.object_storage.ObjectStorageClient(_get_oci_config())


def get_genai_client() -> oci.generative_ai_inference.GenerativeAiInferenceClient:
    return oci.generative_ai_inference.GenerativeAiInferenceClient(
        config=_get_oci_config(),
        service_endpoint=settings.OCI_GENAI_ENDPOINT,
    )


def get_admin_service_key() -> str:
    return settings.ADMIN_SERVICE_KEY
