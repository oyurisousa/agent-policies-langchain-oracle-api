# Guia LangChain RAG — OCI GenAI + Oracle Vector

## Serviços e Componentes

| Componente | Uso |
|---|---|
| `OCIGenAIEmbeddings` | Gera embeddings via OCI GenAI Inference — `cohere.embed-multilingual-v3.0` |
| `ChatOCIGenAI` | LLM para geração de resposta e multi-query — `cohere.command-r-plus` |
| `OracleVS` | Vector store LangChain sobre Oracle — `POLICIES_CHUNKS`, distância COSINE |
| `OracleTenantRetriever` | Retriever customizado com filtro obrigatório de CNPJ |
| `FlashrankRerank` | Reranker cross-encoder para precisão do top-k final |

Configurações de modelos e endpoints em `app/config.py`. Wrappers LangChain em `app/oci_ai.py`.

---

## Autenticação OCI (LangChain)

O LangChain usa as mesmas credenciais OCI (key file RSA):

```python
oci_config = {
    "user":        settings.OCI_USER_OCID,
    "key_file":    settings.OCI_PRIVATE_KEY_PATH,
    "fingerprint": settings.OCI_FINGERPRINT,
    "tenancy":     settings.OCI_TENANCY_OCID,
    "region":      settings.OCI_REGION,
}
```

---

## Embeddings — OCIGenAIEmbeddings

```python
from langchain_community.embeddings import OCIGenAIEmbeddings

embeddings = OCIGenAIEmbeddings(
    auth_type="API_KEY",
    auth_profile=oci_config,
    model_id=settings.OCI_EMBEDDING_MODEL,      # cohere.embed-multilingual-v3.0
    service_endpoint=settings.OCI_GENAI_ENDPOINT,
    compartment_id=settings.OCI_COMPARTMENT_ID,
)
```

Usado em dois contextos:
- **Ingestão:** `OracleVS.add_documents()` chama `embeddings.embed_documents()`
- **Retrieval:** `OracleTenantRetriever._get_relevant_documents()` chama `embeddings.embed_query()`

---

## LLM — ChatOCIGenAI

```python
from langchain_community.chat_models import ChatOCIGenAI

llm = ChatOCIGenAI(
    auth_type="API_KEY",
    auth_profile=oci_config,
    model_id=settings.OCI_LLM_MODEL,           # cohere.command-r-plus
    service_endpoint=settings.OCI_GENAI_ENDPOINT,
    compartment_id=settings.OCI_COMPARTMENT_ID,
    model_kwargs={"max_tokens": settings.OCI_LLM_MAX_TOKENS},
)
```

Usado em dois contextos:
- **Multi-query:** `_generate_query_variants()` — gera variações da pergunta do usuário
- **Resposta final:** `chat_with_session()` — invoca o LLM com prompt completo

---

## Oracle Vector Store — OracleVS

```python
from langchain_community.vectorstores.oraclevs import OracleVS
from langchain_community.vectorstores.utils import DistanceStrategy

vector_store = OracleVS(
    client=conn,                        # oracledb.Connection
    embedding_function=get_embeddings(),
    table_name="POLICIES_CHUNKS",
    distance_strategy=DistanceStrategy.COSINE,
)
```

### Ingestão em batch

O `id` segue o padrão `{doc_id}_{chunk_index}` para permitir exclusão por documento.

LangChain's `OracleVS` não conhece a coluna `cnpj` — ela é populada com um `executemany` UPDATE imediatamente após cada batch, antes do próximo batch. Isso garante que o retriever (`WHERE cnpj = :1`) encontre os chunks assim que forem inseridos:

```python
for batch_start in range(0, total, _EMBED_BATCH_SIZE):
    batch = lc_docs[batch_start:batch_start + _EMBED_BATCH_SIZE]
    batch_ids = ids[batch_start:batch_start + _EMBED_BATCH_SIZE]
    vector_store.add_documents(batch, ids=batch_ids)
    cursor.executemany(
        "UPDATE policies_chunks SET cnpj = :1 WHERE id = :2",
        [(cnpj, chunk_id) for chunk_id in batch_ids],
    )
    conn.commit()
```

Na deleção:
```python
ids_to_delete = [f"{doc_id}_{i}" for i in range(chunk_count)]
vector_store.delete(ids=ids_to_delete)
```

---

## OracleTenantRetriever

Retriever LangChain customizado que executa busca vetorial com filtro obrigatório de CNPJ:

```python
class OracleTenantRetriever(BaseRetriever):
    conn: oracledb.Connection
    embeddings: Any
    cnpj: str
    k: int

    def _get_relevant_documents(self, query: str, ...) -> list[LCDocument]:
        query_vector = self.embeddings.embed_query(query)
        vec = array.array("f", query_vector)

        cursor.execute(
            """
            SELECT text, metadata
            FROM POLICIES_CHUNKS
            WHERE cnpj = :1
            ORDER BY VECTOR_DISTANCE(embedding, :2, COSINE)
            FETCH FIRST :3 ROWS ONLY
            """,
            [self.cnpj, vec, self.k],
        )
```

**O filtro `cnpj` é obrigatório em toda chamada.** Sem ele, o retriever retorna chunks de todos os tenants.

O parâmetro `k` recebe `RETRIEVAL_FETCH_K` (padrão 20) — candidatos para o reranker antes de selecionar o top-k final.

---

## Multi-query Expansion

Gera `MULTIQUERY_VARIANTS` (padrão 3) variações da pergunta do usuário para aumentar o recall do retrieval:

```python
def _generate_query_variants(message: str, n: int) -> list[str]:
    llm = get_llm()
    prompt = (
        f"Gere {n} variações da pergunta abaixo, reformuladas de formas diferentes "
        f"para melhorar a recuperação semântica em documentos corporativos formais. "
        f"Retorne apenas as variações, uma por linha, sem numeração.\n\nPergunta: {message}"
    )
    response = llm.invoke([HumanMessage(content=prompt)])
    return lines[:n]
```

O retrieval é executado para cada query (original + variantes). Os chunks são deduplicados por `doc_id + chunk_index` antes do reranking.

---

## Flashrank Reranking

Após a deduplicação dos candidatos, o `FlashrankRerank` reordena por relevância semântica real:

```python
compressor = FlashrankRerank(top_n=settings.RETRIEVAL_TOP_K)
docs = compressor.compress_documents(candidate_docs, message)
```

O Flashrank usa um modelo cross-encoder local (sem custo de API) que avalia cada par `(pergunta, chunk)` diretamente. Seleciona os `RETRIEVAL_TOP_K` (padrão 5) chunks mais relevantes para o prompt final.

---

## Extração de Texto

```python
def extract_text(file_content: bytes, content_type: str) -> str:
    if content_type == "text/plain":
        return file_content.decode("utf-8")
    if content_type == "application/pdf":
        reader = PdfReader(BytesIO(file_content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if content_type == "application/.../wordprocessingml.document":
        doc = Document(BytesIO(file_content))
        return "\n".join(p.text for p in doc.paragraphs)
    raise HTTPException(422, "Tipo de arquivo não suportado. Use PDF, TXT ou DOCX.")
```

### Formatos suportados

| Formato | Content-Type | Biblioteca |
|---|---|---|
| PDF | `application/pdf` | `pypdf.PdfReader` |
| TXT | `text/plain` | decode UTF-8 |
| DOCX | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` | `python-docx` |

---

## Chunking

```python
def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    separators = ["\n\n", "\n", ". ", " "]
    # Divisão recursiva preferindo quebras naturais (parágrafo, linha, frase, palavra)
    # Overlap de chunk_overlap chars entre chunks adjacentes
```

| Parâmetro | Valor padrão | Configurável |
|---|---|---|
| `CHUNK_SIZE` | 1800 chars (~360 tokens PT) | sim |
| `CHUNK_OVERLAP` | 150 chars | sim |

Separadores em ordem de preferência: parágrafo `\n\n` → linha `\n` → frase `. ` → palavra ` `.

---

## Prompt de Chat

O prompt enviado ao LLM segue esta estrutura:

```
{system_instructions}

Contexto (trechos relevantes das políticas):
---
{chunk_1}
---
{chunk_2}
---

Histórico da conversa:
Usuário: {msg_anterior}
Assistente: {resposta_anterior}

Pergunta atual:
{message}
```

O system prompt instrui o LLM a responder com base nos trechos fornecidos, usar **negrito** para destacar termos-chave, e responder em português.

---

## Sessões e Histórico

Sessões têm TTL configurável (`SESSION_TTL_HOURS`, padrão 24h) e limite de mensagens (`SESSION_MAX_MESSAGES`, padrão 50).

```
Criar sessão:
  INSERT INTO sessions (session_id, cnpj, user_id, created_at, expires_at, message_count)

Verificar sessão:
  SELECT expires_at WHERE session_id = ? AND cnpj = ? AND user_id = ?
  → expires_at <= now → cria nova sessão automaticamente
  → message_count + 2 > SESSION_MAX_MESSAGES → 400

Salvar mensagens:
  INSERT INTO messages (message_id, session_id, role='user', content)
  INSERT INTO messages (message_id, session_id, role='assistant', content)
  UPDATE sessions SET message_count = message_count + 2
```

Ao contrário da POC OCI, o histórico persiste no Oracle após a expiração da sessão — pode ser consultado via `GET /tenants/chat/{session_id}/messages` (retorna 410 se expirada).

---

## Limites e Configurações

| Parâmetro | Valor padrão | Config |
|---|---|---|
| Session TTL | 24h | `SESSION_TTL_HOURS` |
| Máx. mensagens por sessão | 50 | `SESSION_MAX_MESSAGES` |
| Chunk size | 1800 chars (~360 tokens) | `CHUNK_SIZE` |
| Chunk overlap | 150 chars | `CHUNK_OVERLAP` |
| Candidatos retrieval | 20 | `RETRIEVAL_FETCH_K` |
| Top-k final (após rerank) | 5 | `RETRIEVAL_TOP_K` |
| Variantes multi-query | 3 | `MULTIQUERY_VARIANTS` |
| Max tokens LLM | 1024 | `OCI_LLM_MAX_TOKENS` |
| Batch size embedding | 5 docs | `_EMBED_BATCH_SIZE` (hardcoded) |
| Batch upload máx. | 10 arquivos | `BATCH_UPLOAD_LIMIT` (hardcoded) |
| Tamanho máx. por arquivo | 5 MB | validado no router |
