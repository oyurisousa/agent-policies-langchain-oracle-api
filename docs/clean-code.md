# Guia de Clean Code

## Regra Absoluta

**NÃO FAÇA COMENTÁRIOS NO CÓDIGO EM HIPÓTESE ALGUMA.**

Código limpo não precisa de comentários. Se você sentiu necessidade de comentar, o problema é o código — renomeie, extraia uma função, simplifique. Comentários mentem com o tempo; o código não.

---

## Nomenclatura

Nomes devem revelar intenção. Se o nome precisa de explicação, ele está errado.

**Funções:** verbo + substantivo, descrevem ação
```python
# ❌
def process(data): ...
def handle(x): ...

# ✅
def ingest_document(file: UploadFile): ...
def resolve_tenant_by_api_key(api_key: str): ...
def retrieve_chunks_for_tenant(cnpj: str, query: str): ...
```

**Variáveis:** substantivos que revelam o que contêm
```python
# ❌
d = get_doc()
tmp = result["cnpj"]
x = embeddings_client.embed(text)

# ✅
document = get_document()
tenant_cnpj = result["cnpj"]
query_embedding = embeddings_client.embed_query(text)
```

**Booleanos:** prefixo `is_`, `has_`, `can_`
```python
# ❌
active = True
valid = check_key(key)

# ✅
is_active = True
is_valid_key = check_key(key)
```

---

## Funções

Cada função faz **uma coisa** e faz bem.

```python
# ❌ faz muita coisa
def upload_and_process_and_index(file, cnpj):
    content = file.read()
    text = extract_text(content)
    chunks = chunk_text(text)
    embeddings = generate_embeddings(chunks)
    save_to_storage(content, cnpj)
    index_vectors(embeddings, cnpj)
    save_metadata(file.filename, cnpj)

# ✅ responsabilidades separadas
def upload_documents(...) -> list[tuple[DocumentResponse, ...]]:
    ...  # registro síncrono — retorna tuples para enfileirar background tasks

def _index_document_background(doc_id, cnpj, filename, file_content, content_type) -> None:
    ...  # extração + chunking + embedding + Oracle — roda em background
```

Tamanho ideal: cabe na tela sem scroll. Se precisar de scroll, provavelmente faz coisas demais.

---

## Classes e Módulos

Princípio da responsabilidade única: uma razão para mudar.

```python
# ❌ mistura responsabilidades
class DocumentService:
    def upload(self): ...
    def extract_text(self): ...
    def generate_embedding(self): ...
    def query_vector_search(self): ...
    def manage_session(self): ...

# ✅ separado por responsabilidade
# app/services/document.py  → upload, chunking, indexação, metadata
# app/services/chat.py      → retrieval, rerank, prompt, sessão, histórico
# app/services/tenant.py    → CRUD tenants, usuários, API keys
```

---

## Estrutura de Arquivos

Cada arquivo tem um propósito único e claro. O nome do arquivo já deve dizer o que ele faz.

```
routers/chat.py        → apenas endpoints de chat
routers/documents.py   → apenas endpoints de documentos
services/document.py   → upload + chunking + indexação
services/chat.py       → retrieval + rerank + sessão + LLM
services/tenant.py     → CRUD tenants e usuários
middleware/auth.py     → apenas autenticação
oci_ai.py              → apenas wrappers LangChain OCI
db/oracle.py           → apenas pool e schema Oracle
```

---

## Tratamento de Erros

Erros devem ser explícitos e rastreáveis. Nunca silencie exceções.

```python
# ❌
try:
    result = do_something()
except:
    pass

# ❌
try:
    result = do_something()
except Exception as e:
    return None

# ✅
try:
    result = do_something()
except oracledb.DatabaseError as exc:
    raise InternalServiceError("oracle_unavailable") from exc
```

Use exceções customizadas com nomes que revelam o problema:
```python
class TenantNotFoundError(Exception): ...
class InvalidApiKeyError(Exception): ...
class DocumentIngestionError(Exception): ...
```

---

## Retornos

Funções devem retornar tipos consistentes. Nunca retorne `None` misturado com objetos.

```python
# ❌
def get_document(doc_id: str):
    row = cursor.fetchone()
    if not row:
        return None
    return row

# ✅
def get_document(cnpj: str, doc_id: str, conn: oracledb.Connection) -> DocumentResponse:
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return _row_to_response(row)
```

---

## Tamanho e Complexidade

- Função: máximo ~20 linhas
- Arquivo: máximo ~200 linhas — se passar, está fazendo coisa demais
- Nesting: máximo 2 níveis de indentação — se precisar de mais, extraia funções
- Parâmetros: máximo 4 — se precisar de mais, use um objeto/dataclass

---

## Idioma

Todo o código **deve ser em inglês** — sem exceção.

Isso inclui: nomes de variáveis, funções, classes, campos de schema, chaves de dicionário, e nomes de arquivos.

**Exceção:** mensagens de erro expostas ao usuário final (valor de `detail` em `HTTPException`) devem ser **em português**, pois aparecem diretamente no front-end.

Português é permitido apenas em: documentação (`docs/`), `detail` de `HTTPException`, e comentários de git commit.

---

## O que NUNCA fazer

- Comentários de qualquer tipo — nem `# TODO`, nem `# fix`, nem `# workaround`
- Código morto comentado — delete, o git guarda o histórico
- Variáveis `_`, `tmp`, `data`, `result` sem contexto
- Funções `process_data`, `handle_request`, `do_stuff`
- Lógica de negócio em routers
- Acesso direto ao Oracle fora dos serviços dedicados
- `print()` para debug — use o logger configurado
