# Guia Multi-tenant

## Princípio Central

O CNPJ é a fronteira de isolamento. Nenhuma operação cruza essa fronteira — sem exceções, sem atalhos, sem "apenas para teste".

---

## Regras de Isolamento

### Oracle — Filtro de CNPJ em todas as queries

Toda query em tabelas de dados (documents, sessions, messages) deve incluir o CNPJ como filtro. Sem esse filtro, o tenant acessa dados de outros tenants.

```sql
-- ✅
SELECT doc_id, filename FROM documents WHERE cnpj = :1 AND doc_id = :2

-- ❌
SELECT doc_id, filename FROM documents WHERE doc_id = :1
```

### Oracle Vector Store — Filtro de CNPJ no retriever

Toda busca vetorial em `POLICIES_CHUNKS` deve filtrar pelo CNPJ via `JSON_VALUE` ou coluna `cnpj`:

```sql
-- ✅
SELECT text, metadata
FROM POLICIES_CHUNKS
WHERE JSON_VALUE(metadata, '$.cnpj') = :cnpj
ORDER BY VECTOR_DISTANCE(embedding, :vec, COSINE)
FETCH FIRST :k ROWS ONLY

-- ❌ retorna chunks de todos os tenants
SELECT text, metadata
FROM POLICIES_CHUNKS
ORDER BY VECTOR_DISTANCE(embedding, :vec, COSINE)
FETCH FIRST :k ROWS ONLY
```

### Object Storage

Todos os objetos sob prefixo do tenant.

```
✅ tenants/{cnpj}/documents/{doc_id}/{filename}   (object name)
❌ documents/{filename}
```

### Metadata dos chunks

O campo `cnpj` no metadata de cada chunk é obrigatório. É o que permite o filtro vetorial por tenant.

```python
LCDocument(
    page_content=chunk,
    metadata={
        "cnpj": cnpj,       # obrigatório
        "doc_id": doc_id,
        "chunk_index": i,
        "filename": filename,
    },
)
```

---

## Validação de Escopo em Serviços

Todo método de serviço que acessa dados deve receber `cnpj` como parâmetro e usá-lo em todas as queries.

```python
# ❌ perigoso — de onde vem o cnpj?
def get_document(doc_id: str) -> DocumentResponse:
    cursor.execute("SELECT * FROM documents WHERE doc_id = :1", [doc_id])

# ✅ seguro — cnpj sempre explícito
def get_document(cnpj: str, doc_id: str, conn: oracledb.Connection) -> DocumentResponse:
    cursor.execute(
        "SELECT * FROM documents WHERE cnpj = :1 AND doc_id = :2",
        [cnpj, doc_id],
    )
```

---

## O que NUNCA fazer

- Aceitar CNPJ no body de requisições públicas
- Omitir o filtro `cnpj` em queries Oracle de documentos, sessões ou mensagens
- Omitir o filtro `cnpj` na busca vetorial em `POLICIES_CHUNKS`
- Fazer upload para Object Storage sem o prefixo `tenants/{cnpj}/`
- Indexar chunks sem o campo `cnpj` no metadata
- Reutilizar `session_id` entre tenants diferentes
- Retornar dados de um tenant em erros de outro

---

## Teste de Isolamento

Para toda nova feature que acesse dados, validar:

1. Tenant A **não consegue** acessar dados do Tenant B mesmo com `doc_id` válido do Tenant B
2. user_id do Tenant A retorna 403 quando usado com API Key do Tenant B
3. Busca vetorial sem filtro de CNPJ deve ser rejeitada pelo serviço antes de chegar ao Oracle
