# Guia de Testes

## Princípios

- Testes cobrem comportamento, não implementação
- Nomes de teste descrevem o cenário completo: `test_{contexto}_{cenário}_{resultado_esperado}`
- Sem comentários — o nome do teste é a documentação
- Um teste, uma asserção principal

---

## Estrutura

```
tests/
├── unit/
│   ├── services/
│   │   ├── test_chat.py
│   │   ├── test_document.py
│   │   └── test_tenant.py
│   └── middleware/
│       └── test_auth.py
└── conftest.py
```

---

## Nomenclatura

```python
# ❌
def test_auth():
def test_chat_works():
def test_1():

# ✅
def test_resolve_tenant_with_valid_api_key_returns_cnpj():
def test_resolve_tenant_with_invalid_api_key_raises_401():
def test_chat_with_user_from_different_tenant_raises_403():
def test_retriever_always_filters_by_cnpj_in_oracle_query():
def test_ingest_document_uploads_to_correct_prefix_in_object_storage():
def test_chunk_text_respects_chunk_size_and_overlap():
def test_session_expired_creates_new_session_automatically():
def test_session_exceeding_message_limit_raises_400():
```

---

## O que testar

### Middleware de Auth
- API Key válida → retorna TenantContext com CNPJ correto
- API Key inválida → levanta 401
- API Key de tenant inativo → levanta 401
- user_id válido no tenant correto → passa
- user_id de outro tenant → levanta 403
- user_id inexistente → levanta 403

### Isolamento Multi-tenant (crítico)
- `OracleTenantRetriever` sempre inclui filtro `cnpj` na query SQL
- Upload salva objeto no prefixo `tenants/{cnpj}/` correto
- `get_document` com CNPJ A e doc_id do CNPJ B → levanta 404
- Chunks indexados sempre têm `cnpj` no metadata

### Serviço de Chat
- Cria nova sessão quando `session_id` é None
- Reutiliza sessão existente quando `session_id` válido é fornecido
- Sessão expirada → cria nova sessão automaticamente
- Sessão com `message_count + 2 > SESSION_MAX_MESSAGES` → levanta 400
- Fontes (sources) têm `doc_id`, `title` e `source_text` do chunk correto

### Serviço de Documento
- Upload gera `object_name` com prefixo correto
- `chunk_text` respeita `chunk_size` e `chunk_overlap`
- Arquivo duplicado (mesmo filename no tenant) → levanta 409
- Formato não suportado → levanta 422
- Progresso é atualizado de 0 → 10 → 30 → 89 → 100 durante indexação
- Deleção remove vetores do Oracle + objeto do Object Storage

---

## O que NÃO testar

- Implementação interna de funções privadas
- Código de terceiros (oracledb, LangChain, OCI SDK)
- Getters e setters triviais
- Configurações (testadas indiretamente)

---

## Mocks

Use mocks apenas para dependências externas (Oracle, OCI GenAI, Object Storage). Nunca mocke lógica de negócio própria.

```python
# ✅ mock de dependência externa
@patch("app.services.chat.get_llm")
def test_chat_includes_cnpj_filter_in_retriever(mock_llm):
    mock_llm.return_value.invoke.return_value = ...
    ...

# ✅ mock de conexão Oracle
@patch("app.services.document.get_connection")
def test_index_document_background_marks_failed_on_extraction_error(mock_conn):
    ...

# ❌ nunca mocke sua própria lógica
@patch("app.services.chat._build_prompt")
def test_something(mock_build): ...
```

---

## Fixtures (conftest.py)

```python
@pytest.fixture
def tenant_context_empresa_a():
    return TenantContext(cnpj="12345678000199", user_id="usr_maria")

@pytest.fixture
def tenant_context_empresa_b():
    return TenantContext(cnpj="99999999000100", user_id="usr_joao")

@pytest.fixture
def mock_oracle_connection():
    conn = MagicMock()
    conn.cursor.return_value.__enter__ = lambda s: s
    conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    return conn
```
