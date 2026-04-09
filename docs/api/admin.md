# API — Admin

Endpoints de gerenciamento de tenants e usuários. Todos protegidos pelo header `X-Service-Key`.

---

## Autenticação

| Header | Obrigatório | Descrição |
|---|---|---|
| `X-Service-Key` | sim | Chave de serviço configurada em `ADMIN_SERVICE_KEY` |

Ausência do header → **422**. Valor incorreto → **401**.

---

## POST /admin/tenants

Cria um novo tenant e gera sua API Key.

### Request body (`application/json`)

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `cnpj` | string | sim | CNPJ da empresa (apenas dígitos) |
| `company_name` | string | sim | Nome da empresa |

### Respostas

| Status | Descrição |
|---|---|
| **201** | Tenant criado com sucesso |
| **401** | `X-Service-Key` ausente ou inválida |
| **409** | Já existe um tenant com esse CNPJ |
| **422** | Body inválido ou campo obrigatório ausente |

### Response body (201)

| Campo | Tipo | Descrição |
|---|---|---|
| `cnpj` | string | CNPJ do tenant criado |
| `company_name` | string | Nome da empresa |
| `api_key` | string | API Key em plaintext — exibida **uma única vez**, não é armazenada |

---

## POST /admin/tenants/{cnpj}/users/{user_id}

Registra um usuário no escopo de um tenant.

### Path parameters

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `cnpj` | string | CNPJ do tenant |
| `user_id` | string | Identificador do usuário na plataforma LGPD |

### Respostas

| Status | Descrição |
|---|---|
| **201** | Usuário registrado com sucesso |
| **401** | `X-Service-Key` ausente ou inválida |
| **404** | Tenant não encontrado |

### Response body (201)

| Campo | Tipo | Descrição |
|---|---|---|
| `cnpj` | string | CNPJ do tenant |
| `user_id` | string | Identificador do usuário registrado |

---

## DELETE /admin/tenants/{cnpj}/users/{user_id}

Remove um usuário do escopo de um tenant.

### Path parameters

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `cnpj` | string | CNPJ do tenant |
| `user_id` | string | Identificador do usuário |

### Respostas

| Status | Descrição |
|---|---|
| **204** | Usuário removido com sucesso |
| **401** | `X-Service-Key` ausente ou inválida |
| **404** | Usuário não encontrado no escopo do tenant |

---

## DELETE /admin/tenants/{cnpj}

Desativa todas as API Keys de um tenant. O tenant e seus dados não são excluídos — apenas as chaves ficam inativas, impedindo novas requisições.

### Path parameters

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `cnpj` | string | CNPJ do tenant |

### Respostas

| Status | Descrição |
|---|---|
| **204** | Tenant desativado com sucesso |
| **401** | `X-Service-Key` ausente ou inválida |
