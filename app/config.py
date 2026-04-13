from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    ORACLE_USER: str = "ADMIN"
    ORACLE_PASSWORD: str
    ORACLE_DSN: str = "agentepolicies_tp"
    ORACLE_WALLET_DIR: str
    ORACLE_WALLET_PASSWORD: str

    OCI_USER_OCID: str
    OCI_TENANCY_OCID: str
    OCI_REGION: str = "sa-saopaulo-1"
    OCI_FINGERPRINT: str
    OCI_PRIVATE_KEY_PATH: str = "app/secrets/oci_key.pem"

    OCI_COMPARTMENT_ID: str
    OCI_BUCKET_NAME: str = "agent-policies-docs"
    OCI_BUCKET_NAMESPACE: str

    OCI_GENAI_ENDPOINT: str = "https://inference.generativeai.sa-saopaulo-1.oci.oraclecloud.com"
    OCI_EMBEDDING_MODEL: str = "cohere.embed-multilingual-v3.0"
    OCI_LLM_MODEL: str = "cohere.command-r-plus"
    OCI_LLM_MAX_TOKENS: int = 1024

    CHUNK_SIZE: int = 1800
    CHUNK_OVERLAP: int = 150
    RETRIEVAL_FETCH_K: int = 20
    RETRIEVAL_TOP_K: int = 8
    RETRIEVAL_SCORE_THRESHOLD: float = 0.1
    MULTIQUERY_VARIANTS: int = 3

    ADMIN_SERVICE_KEY: str
    SESSION_TTL_HOURS: int = 24
    SESSION_MAX_MESSAGES: int = 50

    ALLOWED_ORIGINS: str = ""

    class Config:
        env_file = ".env"


settings = Settings()
