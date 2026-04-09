# Arquitetura — Agent Policies API (LangChain + Oracle)

## Visão Geral

API multi-tenant de RAG para consulta de políticas empresariais. Cada tenant é uma empresa identificada pelo CNPJ. A API é consumida pela plataforma LGPD (sistema externo) — não é acessada diretamente por usuários finais.

---

## Stack

| Camada | Tecnologia |
|----|---|
| API | FastAPI (Python 3.12) |
| Embeddings | OCI GenAI Inference — `cohere.embed-multilingual-v3.0` via LangChain |
| Vector Store | Oracle Autonomous Database — coluna `VECTOR` + distância COSINE |
| Chunking | Local — `RecursiveCharacterTextSplitter` adaptado (512 tokens, overlap 50) |
| LLM | OCI GenAI Inference — `cohere.command-r-plus` via LangChain `ChatOCIGenAI` |
| Retrieval | Multi-query expansion + Flashrank reranking (top-k configurável) |
| Documentos originais | OCI Object Storage (prefixo por CNPJ) |
| Sessões e histórico | Oracle Autonomous Database (tabelas `sessions` + `messages`) |
| Metadados (tenants/users/docs/keys) | Oracle Autonomous Database |
| Auth | API Key por tenant (hash SHA-256) |

---

## Componentes e Dependências

```mermaid
graph TB
    Client["Cliente (Plataforma LGPD)"]

    subgraph API ["FastAPI"]
        Auth["Middleware Auth\napp/middleware/auth.py"]
        RouterDoc["Router /documents\napp/routers/documents.py"]
        RouterChat["Router /chat\napp/routers/chat.py"]
        RouterAdmin["Router /admin\napp/routers/admin.py"]
        SvcDoc["Service: document\napp/services/document.py"]
        SvcChat["Service: chat\napp/services/chat.py"]
        SvcTenant["Service: tenant\napp/services/tenant.py"]
        Deps["DI Providers\napp/dependencies.py"]
        OCIAI["OCI AI Wrappers\napp/oci_ai.py"]
    end

    subgraph Oracle ["Oracle Autonomous Database"]
        OracleTables["Tabelas relacionais\n(tenants, api_keys, tenant_users,\ndocuments, sessions, messages)"]
        OracleVectors["policies_chunks\n(id, cnpj, text, metadata, embedding VECTOR)"]
    end

    subgraph OCI ["Oracle Cloud Infrastructure"]
        ObjStorage["Object Storage\n(arquivos originais\npor prefixo CNPJ)"]
        GenAIEmbed["GenAI Inference\ncohere.embed-multilingual-v3.0"]
        GenAILLM["GenAI Inference\ncohere.command-r-plus"]
    end

    Client -->|"X-API-Key + X-User-Id"| Auth
    Auth -->|"valida chave"| OracleTables
    Auth -->|"TenantContext(cnpj, user_id)"| RouterDoc
    Auth -->|"TenantContext(cnpj, user_id)"| RouterChat
    Client -->|"X-Service-Key"| RouterAdmin

    RouterDoc --> SvcDoc
    RouterChat --> SvcChat
    RouterAdmin --> SvcTenant

    SvcDoc -->|"upload original"| ObjStorage
    SvcDoc -->|"salva metadata"| OracleTables
    SvcDoc -->|"extrai texto + chuna"| OCIAI
    OCIAI -->|"gera embeddings"| GenAIEmbed
    OCIAI -->|"indexa vetores"| OracleVectors

    SvcChat -->|"salva/recupera sessão + histórico"| OracleTables
    SvcChat -->|"busca vetores filtrados por CNPJ"| OracleVectors
    SvcChat -->|"multi-query + rerank + prompt"| OCIAI
    OCIAI -->|"gera resposta"| GenAILLM

    SvcTenant -->|"CRUD tenants/users/keys"| OracleTables

    Deps -.->|"injeta conexão Oracle"| RouterDoc
    Deps -.->|"injeta conexão Oracle"| RouterChat
    Deps -.->|"injeta clientes OCI"| RouterDoc
```

---

## Princípio de Isolamento Multi-tenant

O CNPJ é o escopo máximo e imutável de toda operação. Nenhuma operação cruza essa fronteira.

```mermaid
graph LR
    Key["X-API-Key (header)"]
    Hash["SHA-256(key)"]
    DB["Oracle\napi_keys.key_hash → cnpj, is_active"]
    Ctx["TenantContext\n(cnpj, user_id)"]
    Handler["Handler"]

    Key --> Hash
    Hash -->|"lookup"| DB
    DB -->|"cnpj resolvido"| Ctx
    Ctx -->|"injetado via Depends"| Handler
```

No Object Storage: prefixo `tenants/{cnpj}/`. No Oracle: todas as queries incluem `cnpj` como filtro. No retriever: `JSON_VALUE(metadata, '$.cnpj') = :cnpj` em toda busca vetorial.

---

## Fluxo de Upload de Documentos

```mermaid
sequenceDiagram
    participant C as Cliente
    participant R as Router /documents
    participant S as service/document.py
    participant OS as Object Storage
    participant BG as BackgroundTask
    participant OV as Oracle VECTOR
    participant DB as Oracle DB

    C->>R: POST /tenants/documents (files=[...], até 10 arquivos, 5 MB cada)
    R->>S: upload_documents(cnpj, user_id, files)

    loop para cada arquivo
        S->>OS: PUT tenants/{cnpj}/documents/{doc_id}/{filename}
        S->>DB: INSERT documents (doc_id, status=processing, progress=0)
    end

    S-->>R: list[DocumentResponse] (status=processing)
    R-->>C: 202 Accepted

    par para cada documento (background)
        BG->>BG: extract_text (PDF/TXT/DOCX)
        BG->>DB: SET progress=10
        BG->>BG: chunk_text (chunk_size=512, overlap=50)
        BG->>DB: SET progress=30
        loop batches de 5 chunks
            BG->>OV: add_documents (embedding + insert POLICIES_CHUNKS)
            BG->>DB: SET progress=30..89
        end
        BG->>DB: UPDATE status=indexed, chunk_count, progress=100
    end
```

**Nota:** ingestão é assíncrona via `BackgroundTasks`. O progresso vai de 0 → 10 → 30 → 89 → 100%. O cliente consulta `GET /tenants/documents/{doc_id}` para acompanhar.

---

## Fluxo de Chat (LangChain RAG)

```mermaid
sequenceDiagram
    participant C as Cliente
    participant R as Router /chat
    participant S as service/chat.py
    participant OV as Oracle VECTOR
    participant GenAI as OCI GenAI Inference
    participant DB as Oracle DB

    C->>R: POST /tenants/chat { message, session_id? }
    R->>S: chat_with_session(cnpj, user_id, session_id, message)

    alt session_id ausente ou expirado
        S->>DB: INSERT sessions (session_id, cnpj, user_id, expires_at)
    end

    S->>DB: SELECT message_count (verifica limite SESSION_MAX_MESSAGES)

    S->>GenAI: gera MULTIQUERY_VARIANTS variações da pergunta
    loop original + variantes (total 4 queries)
        S->>GenAI: embed_query(variant)
        S->>OV: SELECT text, metadata WHERE JSON_VALUE(metadata,'$.cnpj')=cnpj ORDER BY VECTOR_DISTANCE COSINE FETCH FIRST RETRIEVAL_FETCH_K ROWS
    end

    S->>S: deduplica chunks por doc_id+chunk_index
    S->>S: FlashrankRerank → top RETRIEVAL_TOP_K chunks

    S->>GenAI: LLM.invoke(system + context + history + message)
    GenAI-->>S: answer

    S->>DB: INSERT messages (user + assistant), UPDATE message_count

    S-->>R: ChatResponse(session_id, answer, sources)
    R-->>C: 200 OK
```

---

## Pipeline RAG Interno

```mermaid
graph LR
    subgraph Ingestão ["Ingestão (upload)"]
        OS["Object Storage\ntenants/{cnpj}/"]
        EXT["extract_text\nPDF / TXT / DOCX"]
        CHUNK["chunk_text\n512 chars, overlap 50"]
        EMBED["OCI GenAI\ncohere.embed-multilingual-v3.0"]
        VS["Oracle VECTOR\npolicies_chunks"]
        OS --> EXT --> CHUNK --> EMBED --> VS
    end

    subgraph Chat ["Chat (runtime)"]
        MQ["Multi-query\nLLM gera 3 variações"]
        RET["OracleTenantRetriever\nCOSINE distance + filtro CNPJ"]
        RR["FlashrankRerank\ntop-k = RETRIEVAL_TOP_K"]
        PROMPT["_build_prompt\nsystem + contexto + histórico"]
        LLM["OCI GenAI\ncohere.command-r-plus"]
        MQ --> RET --> RR --> PROMPT --> LLM
    end
```

---

## Estrutura de Diretórios

```
agent-policies-api/
├── app/
│   ├── main.py                  FastAPI app factory
│   ├── config.py                Configurações centralizadas (env vars)
│   ├── dependencies.py          DI providers (conexão Oracle, clientes OCI)
│   ├── oci_ai.py                Wrappers LangChain para OCI GenAI (embeddings + LLM)
│   ├── db/
│   │   └── oracle.py            Pool de conexão Oracle, DDL, setup_schema()
│   ├── middleware/
│   │   └── auth.py              API Key → CNPJ → TenantContext (Oracle)
│   ├── routers/
│   │   ├── chat.py              POST /tenants/chat, GET /tenants/chat/{session_id}/messages
│   │   ├── documents.py         POST · GET /tenants/documents, GET/DELETE /tenants/documents/{doc_id}
│   │   └── admin.py             POST/DELETE /admin/tenants/...
│   ├── services/
│   │   ├── chat.py              OracleTenantRetriever, multi-query, rerank, sessão, histórico
│   │   ├── document.py          Upload Object Storage + chunking + Oracle Vector + metadata Oracle
│   │   └── tenant.py            CRUD de tenants, usuários e API keys (Oracle)
│   ├── models/
│   │   └── schemas.py           Pydantic models (request/response)
│   └── utils/
│       └── crypto.py            SHA-256 para API keys
├── docs/                        Esta documentação
├── pyproject.toml
└── .env.example
```

---

## Decisões de Design

**Por que Oracle Autonomous Database e não SQLite?**
Oracle ADB suporta nativamente o tipo `VECTOR` com busca por distância (COSINE, DOT, EUCLIDEAN). Isso elimina a necessidade de um serviço de vector store separado (Chroma, Pinecone, etc.) — banco relacional e vetorial são o mesmo sistema.

**Por que LangChain e não OCI Agent Runtime direto?**
O OCI Agent Runtime é gerenciado — o pipeline de embedding, chunking e retrieval é opaco. LangChain dá controle total sobre cada etapa: chunking strategy, retrieval k, reranking, prompt. Para a POC, isso facilita experimentação e ajuste fino.

**Por que multi-query expansion?**
Uma única formulação da pergunta pode não capturar todos os chunks relevantes. Gerar 3 variações semânticas aumenta o recall do retrieval vetorial sem custo adicional de embeddings (apenas um invoke extra no LLM).

**Por que Flashrank reranking?**
Vector similarity por COSINE não garante relevância semântica precisa — ranqueia por proximidade geométrica, não por pertinência à pergunta. O reranker cross-encoder avalia cada chunk em relação à pergunta original, melhorando a precisão do top-k final.

**Por que histórico de sessão no Oracle e não no OCI Agent Runtime?**
Oracle permite queries SQL sobre o histórico (por CNPJ, por usuário, por período). O OCI Agent Runtime gerencia histórico opacamente — sem acesso direto e sem persistência após expiração do TTL.

**Por que batch upload (até 10 arquivos)?**
Reduz round-trips para o cliente que precisa indexar múltiplos documentos de uma vez. O registro é síncrono (Object Storage + Oracle metadata) e a indexação vetorial roda em background por arquivo.

**Por que DOCX é suportado aqui e não na POC OCI?**
O OCI Agent Knowledge Base não suporta DOCX nativamente. Com ingestão local via `python-docx`, o suporte é trivial de adicionar.

**Por que chunk_size 512 e não 1000 (como o OCI KB)?**
Chunks menores aumentam a granularidade do retrieval — mais chunks candidatos por consulta, com contexto mais focado. O overlap de 50 chars preserva continuidade entre chunks adjacentes.
