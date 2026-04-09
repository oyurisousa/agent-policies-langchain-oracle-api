# Guia de Persistência

## Tecnologias

- **Oracle Autonomous Database** — tenants, usuários, API Keys, metadados de documentos, sessões, histórico de mensagens e chunks vetorizados
- **OCI Object Storage** — arquivos de documentos originais

---

## Oracle — Schema

```sql
CREATE TABLE tenants (
    cnpj         VARCHAR2(20)  PRIMARY KEY,
    company_name VARCHAR2(500) NOT NULL,
    created_at   TIMESTAMP     DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE api_keys (
    key_hash  VARCHAR2(200) PRIMARY KEY,
    cnpj      VARCHAR2(20)  NOT NULL,
    is_active NUMBER(1)     DEFAULT 1 NOT NULL
);

CREATE TABLE tenant_users (
    cnpj    VARCHAR2(20)  NOT NULL,
    user_id VARCHAR2(200) NOT NULL,
    PRIMARY KEY (cnpj, user_id)
);

CREATE TABLE documents (
    doc_id      VARCHAR2(100) PRIMARY KEY,
    cnpj        VARCHAR2(20)  NOT NULL,
    filename    VARCHAR2(500) NOT NULL,
    uploaded_by VARCHAR2(200) NOT NULL,
    status      VARCHAR2(20)  DEFAULT 'processing' NOT NULL,  -- processing | indexed | failed
    object_name VARCHAR2(1000),
    chunk_count NUMBER        DEFAULT 0,
    progress    NUMBER(3)     DEFAULT 0,
    created_at  TIMESTAMP     DEFAULT CURRENT_TIMESTAMP,
    indexed_at  TIMESTAMP
);

CREATE TABLE sessions (
    session_id    VARCHAR2(100) PRIMARY KEY,
    cnpj          VARCHAR2(20)  NOT NULL,
    user_id       VARCHAR2(200) NOT NULL,
    created_at    TIMESTAMP     DEFAULT CURRENT_TIMESTAMP,
    expires_at    TIMESTAMP     NOT NULL,
    message_count NUMBER        DEFAULT 0
);

CREATE TABLE messages (
    message_id VARCHAR2(100) PRIMARY KEY,
    session_id VARCHAR2(100) NOT NULL,
    role       VARCHAR2(20)  NOT NULL,  -- user | assistant
    content    CLOB          NOT NULL,
    created_at TIMESTAMP     DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE policies_chunks (
    id        VARCHAR2(200) PRIMARY KEY,  -- {doc_id}_{chunk_index}
    cnpj      VARCHAR2(20),
    text      CLOB,
    metadata  CLOB,  -- JSON: { cnpj, doc_id, chunk_index, filename }
    embedding VECTOR
);

CREATE INDEX idx_chunks_cnpj ON policies_chunks (cnpj);
CREATE INDEX idx_chunks_cnpj_json ON policies_chunks (
    JSON_VALUE(metadata, '$.cnpj' RETURNING VARCHAR2(20))
);
```

### Convenções

- Paths sempre filtrados por `cnpj` — veja `docs/multitenant.md`
- Nunca armazene conteúdo de documentos em `documents` — apenas metadados
- IDs de chunk seguem o padrão `{doc_id}_{chunk_index}` para permitir delete por faixa
- Datas em Oracle `TIMESTAMP` com timezone UTC
- `content` de mensagens em `CLOB` — pode ser longo
- `metadata` de chunks em `CLOB` JSON — sempre inclui o campo `cnpj`

---

## Object Storage — Convenções

```
Bucket: configurado via OCI_BUCKET_NAME em config.py
Namespace: configurado via OCI_BUCKET_NAMESPACE em config.py

Object name: tenants/{cnpj}/documents/{doc_id}/{filename}
Ex:          tenants/12345678000199/documents/a1b2c3-uuid/politica_ferias.pdf
```

- Nunca exponha o `object_name` diretamente na API — use o `doc_id` do Oracle
- O arquivo original é mantido no Object Storage mesmo após a indexação vetorial
- Na deleção de documento: remove do Object Storage + deleta vetores de `policies_chunks` + deleta registro de `documents`

---

## Oracle Vector Store — Convenções

A tabela `policies_chunks` é gerenciada pelo `OracleVS` do LangChain com `DistanceStrategy.COSINE`.

```
Ingestão:
  1. extract_text(file_content, content_type) → texto bruto
  2. chunk_text(text, chunk_size=512, chunk_overlap=50) → lista de chunks
  3. LCDocument(page_content=chunk, metadata={cnpj, doc_id, chunk_index, filename})
  4. OracleVS.add_documents(batch, ids=["{doc_id}_{i}"])
     → gera embedding via OCI GenAI (cohere.embed-multilingual-v3.0)
     → insere em POLICIES_CHUNKS com embedding VECTOR

Retrieval: feito por OracleTenantRetriever no chat
  → filtra por JSON_VALUE(metadata, '$.cnpj') = cnpj
  → ordena por VECTOR_DISTANCE(embedding, query_vec, COSINE)
  → retorna RETRIEVAL_FETCH_K candidatos
  → Flashrank reranking → top RETRIEVAL_TOP_K
```

### Status de um documento

| Valor | Quando |
|---|---|
| `processing` | Upload feito, indexação em background ainda em andamento |
| `indexed` | Indexação concluída — disponível para chat, `progress = 100` |
| `failed` | Erro na extração de texto ou na indexação vetorial |

### Progress de indexação

| Valor | Fase |
|---|---|
| `0` | Registrado, aguardando início do background task |
| `10` | Texto extraído com sucesso |
| `30` | Chunks gerados, iniciando embedding |
| `30–89` | Batches de embedding sendo inseridos no Oracle |
| `100` | Indexação completa |

---

## Pool de Conexões Oracle

O pool é inicializado com wallet-based auth (Oracle Wallet) na primeira requisição.

```python
oracledb.create_pool(
    user=settings.ORACLE_USER,
    password=settings.ORACLE_PASSWORD,
    dsn=settings.ORACLE_DSN,
    config_dir=wallet_dir,
    wallet_location=wallet_dir,
    wallet_password=settings.ORACLE_WALLET_PASSWORD,
    min=1, max=5, increment=1,
)
```

O background task de indexação (`_index_document_background`) adquire uma conexão separada do pool — não reutiliza a conexão da request.

---

## Acesso via Serviços

Nunca acesse Oracle diretamente nos routers. Use sempre os serviços dedicados:

```
TenantService   → toda interação com tenants/tenant_users/api_keys
DocumentService → upload Object Storage + indexação Oracle + metadata documents
ChatService     → sessões, mensagens, retrieval vetorial
```
