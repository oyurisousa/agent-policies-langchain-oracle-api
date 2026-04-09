# Guia de Autenticação

## Modelo de Dois Níveis

### Nível 1 — Tenant (API Key)
Identifica qual empresa está fazendo a requisição. Enviada no header `X-API-Key`. Resolve para um CNPJ. Gerenciada via endpoints `/admin/tenants`.

### Nível 2 — Usuário (X-User-Id)
Identifica qual funcionário dentro da empresa. Enviado no header `X-User-Id`. Pertence ao banco da plataforma LGPD — a API apenas valida que ele existe no escopo do CNPJ.

---

## Regras Absolutas

1. O CNPJ **sempre** vem da API Key — nunca do body ou query params
2. O `user_id` é validado **dentro do escopo do CNPJ** — um user_id de outro tenant é tratado como inexistente
3. Toda operação downstream recebe o CNPJ via contexto injetado pelo middleware — nunca via parâmetro do cliente
4. API Key inválida ou desativada → 401
5. user_id fora do escopo do CNPJ → 403

---

## Fluxo do Middleware

```
Request chega com:
  Header: X-API-Key: {key}
  Header: X-User-Id: {user_id}

Middleware executa:
  1. Extrai key do header X-API-Key
  2. Busca key no Oracle: SELECT cnpj, is_active FROM api_keys WHERE key_hash = SHA256(key)
  3. Se não encontrar ou is_active=0 → 401
  4. Extrai cnpj do registro
  5. Valida user_id no Oracle: SELECT 1 FROM tenant_users WHERE cnpj = ? AND user_id = ?
  6. Se não encontrar → 403
  7. Injeta TenantContext(cnpj, user_id) na request
```

---

## TenantContext

Objeto injetado pelo middleware e disponível em toda a request via FastAPI Depends:

```python
class TenantContext(BaseModel):
    cnpj: str
    user_id: str
```

Routers e serviços recebem esse objeto — nunca recebem CNPJ como parâmetro direto do cliente.

---

## Autenticação de Admin (Service Key)

Os endpoints `/admin/...` são protegidos por uma chave de serviço separada, configurada na variável de ambiente `ADMIN_SERVICE_KEY`. Enviada no header `X-Service-Key`.

```
Request chega com:
  Header: X-Service-Key: {key}

Middleware verifica:
  1. Compara X-Service-Key com ADMIN_SERVICE_KEY em memória
  2. Se diferente ou ausente → 401
```

A service key nunca é armazenada no banco — comparação direta com o valor em `settings`.

---

## Gestão de API Keys

### Criação
```
POST /admin/tenants
Body: { cnpj, company_name }

→ Gera token aleatório (secrets.token_urlsafe) como key
→ Salva hash SHA-256 da key no Oracle (tabela api_keys)
→ Salva estrutura do tenant em tenants
→ Retorna a key (única vez que aparece em plaintext)
```

### Estrutura no Oracle
```sql
CREATE TABLE api_keys (
    key_hash  VARCHAR2(200) PRIMARY KEY,
    cnpj      VARCHAR2(20)  NOT NULL,
    is_active NUMBER(1)     DEFAULT 1 NOT NULL
);
```

A key em plaintext nunca é armazenada — apenas o hash SHA-256.

---

## Sincronização de Usuários

A plataforma LGPD deve notificar a API quando um usuário é criado ou removido:

```
POST   /admin/tenants/{cnpj}/users/{user_id}  → registra usuário no escopo
DELETE /admin/tenants/{cnpj}/users/{user_id}  → remove usuário do escopo
```

Esses endpoints são protegidos por `X-Service-Key`, não pela API Key de tenant.
