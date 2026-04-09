import os

import oracledb

from app.config import settings

_pool: oracledb.ConnectionPool | None = None


def _wallet_dir() -> str:
    path = settings.ORACLE_WALLET_DIR
    if not os.path.isabs(path):
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        path = os.path.normpath(os.path.join(base, path))
    return path


def get_pool() -> oracledb.ConnectionPool:
    global _pool
    if _pool is None:
        wallet = _wallet_dir()
        _pool = oracledb.create_pool(
            user=settings.ORACLE_USER,
            password=settings.ORACLE_PASSWORD,
            dsn=settings.ORACLE_DSN,
            config_dir=wallet,
            wallet_location=wallet,
            wallet_password=settings.ORACLE_WALLET_PASSWORD,
            min=1,
            max=5,
            increment=1,
        )
    return _pool


def get_connection() -> oracledb.Connection:
    return get_pool().acquire()


_MIGRATIONS = [
    "ALTER TABLE documents ADD (progress NUMBER(3) DEFAULT 0)",
    # Backfill cnpj column from JSON metadata for chunks indexed before the column was populated
    "UPDATE policies_chunks SET cnpj = JSON_VALUE(metadata, '$.cnpj') WHERE cnpj IS NULL",
    # Functional index so JSON_VALUE filter uses an index instead of full table scan
    "CREATE INDEX idx_chunks_cnpj_json ON policies_chunks (JSON_VALUE(metadata, '$.cnpj' RETURNING VARCHAR2(20)))",
]

_DDL = [
    """
    CREATE TABLE api_keys (
        key_hash    VARCHAR2(200) PRIMARY KEY,
        cnpj        VARCHAR2(20)  NOT NULL,
        is_active   NUMBER(1)     DEFAULT 1 NOT NULL
    )
    """,
    """
    CREATE TABLE tenants (
        cnpj         VARCHAR2(20)  PRIMARY KEY,
        company_name VARCHAR2(500) NOT NULL,
        created_at   TIMESTAMP     DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE tenant_users (
        cnpj    VARCHAR2(20)  NOT NULL,
        user_id VARCHAR2(200) NOT NULL,
        PRIMARY KEY (cnpj, user_id)
    )
    """,
    """
    CREATE TABLE documents (
        doc_id      VARCHAR2(100) PRIMARY KEY,
        cnpj        VARCHAR2(20)  NOT NULL,
        filename    VARCHAR2(500) NOT NULL,
        uploaded_by VARCHAR2(200) NOT NULL,
        status      VARCHAR2(20)  DEFAULT 'processing' NOT NULL,
        object_name VARCHAR2(1000),
        chunk_count NUMBER        DEFAULT 0,
        created_at  TIMESTAMP     DEFAULT CURRENT_TIMESTAMP,
        indexed_at  TIMESTAMP
    )
    """,
    """
    CREATE TABLE sessions (
        session_id    VARCHAR2(100) PRIMARY KEY,
        cnpj          VARCHAR2(20)  NOT NULL,
        user_id       VARCHAR2(200) NOT NULL,
        created_at    TIMESTAMP     DEFAULT CURRENT_TIMESTAMP,
        expires_at    TIMESTAMP     NOT NULL,
        message_count NUMBER        DEFAULT 0
    )
    """,
    """
    CREATE TABLE messages (
        message_id VARCHAR2(100) PRIMARY KEY,
        session_id VARCHAR2(100) NOT NULL,
        role       VARCHAR2(20)  NOT NULL,
        content    CLOB          NOT NULL,
        created_at TIMESTAMP     DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE policies_chunks (
        id        VARCHAR2(200) PRIMARY KEY,
        cnpj      VARCHAR2(20),
        text      CLOB,
        metadata  CLOB,
        embedding VECTOR
    )
    """,
    "CREATE INDEX idx_chunks_cnpj ON policies_chunks (cnpj)",
]


def setup_schema() -> None:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        for ddl in _DDL:
            table_name = _extract_table_name(ddl)
            if table_name and _table_exists(cursor, table_name):
                continue
            try:
                cursor.execute(ddl)
                conn.commit()
            except oracledb.DatabaseError as exc:
                (err,) = exc.args
                if err.code not in (955, 1430):
                    raise
        for migration in _MIGRATIONS:
            try:
                cursor.execute(migration)
                conn.commit()
            except oracledb.DatabaseError as exc:
                (err,) = exc.args
                if err.code not in (955, 1430):  # 955=name already used, 1430=column already exists
                    raise
        cursor.close()
    finally:
        conn.close()


def _extract_table_name(ddl: str) -> str | None:
    upper = ddl.upper().strip()
    if "CREATE TABLE" in upper:
        parts = upper.split()
        idx = parts.index("TABLE")
        return parts[idx + 1].strip("(").split("(")[0]
    return None


def _table_exists(cursor: oracledb.Cursor, table_name: str) -> bool:
    cursor.execute(
        "SELECT COUNT(*) FROM user_tables WHERE table_name = :1",
        [table_name.upper()],
    )
    return cursor.fetchone()[0] > 0
