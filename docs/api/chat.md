# API — Chat

Endpoints de conversação RAG e consulta de histórico de sessão. O pipeline de retrieval usa multi-query expansion + embeddings paralelos + Flashrank reranking sobre Oracle Vector Store, com LLM via OCI GenAI (Cohere Command R+).

---

## Autenticação

| Header | Obrigatório | Descrição |
|---|---|---|
| `X-API-Key` | sim | API Key do tenant — resolve para um CNPJ |
| `X-User-Id` | sim | Identificador do usuário dentro do tenant |

---

## POST /tenants/chat

Envia uma mensagem e recebe a resposta completa (não-streaming) gerada com base nos documentos indexados do tenant.

### Request body (`application/json`)

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `message` | string | sim | Mensagem do usuário |
| `session_id` | string | não | ID de sessão existente para continuar uma conversa. Omitir cria uma nova sessão. |

### Respostas

| Status | Descrição |
|---|---|
| **200** | Resposta gerada com sucesso |
| **400** | Limite de mensagens da sessão atingido (`SESSION_MAX_MESSAGES`) — inicie uma nova sessão |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |
| **422** | Body inválido ou campo obrigatório ausente |

### Response body (200)

| Campo | Tipo | Descrição |
|---|---|---|
| `session_id` | string | ID da sessão (nova ou a mesma enviada no request) |
| `answer` | string | Resposta gerada pelo LLM com base nos documentos do tenant |
| `sources` | array | Chunks usados como contexto para gerar a resposta |

#### `sources[*]`

| Campo | Tipo | Descrição |
|---|---|---|
| `doc_id` | string | UUID do documento de origem |
| `title` | string | Nome do arquivo de origem (`filename`) |
| `source_text` | string | Trecho do chunk usado como contexto |
| `page_numbers` | array[int] | Página(s) de origem do chunk — disponível para PDFs indexados após suporte a page tracking. `[]` para TXT/DOCX ou PDFs antigos. |

`sources` contém os chunks selecionados após multi-query + rerank (até `RETRIEVAL_TOP_K`). O mesmo documento pode aparecer múltiplas vezes se mais de um chunk for relevante.

### Exemplo

```json
{
  "session_id": "a1b2c3d4-uuid",
  "answer": "Você tem direito a 30 dias corridos de férias após cada período aquisitivo de 12 meses.",
  "sources": [
    {
      "doc_id": "f9e8d7c6-uuid",
      "title": "politica-rh-2024.pdf",
      "source_text": "O colaborador tem direito a 30 dias corridos de férias após cada período aquisitivo...",
      "page_numbers": [4]
    }
  ]
}
```

---

## POST /tenants/chat/stream

Envia uma mensagem e recebe a resposta via **Server-Sent Events (SSE)**, com tokens transmitidos em tempo real conforme o LLM os gera.

Mesmo contrato de autenticação e sessão do `POST /tenants/chat`.

### Request body (`application/json`)

Idêntico ao `POST /tenants/chat`.

### Response (`text/event-stream`)

A resposta é um stream SSE. Cada linha segue o formato `data: <json>\n\n`. Existem três tipos de evento:

#### Evento `token`

Emitido para cada fragmento de texto gerado pelo LLM.

```
data: {"type": "token", "content": "Após"}
data: {"type": "token", "content": " cinco"}
data: {"type": "token", "content": " tentativas..."}
```

| Campo | Tipo | Descrição |
|---|---|---|
| `type` | string | `"token"` |
| `content` | string | Fragmento de texto gerado |

#### Evento `done`

Emitido uma única vez ao final do stream, após todos os tokens e após salvar a mensagem no banco.

```
data: {"type": "done", "session_id": "a1b2c3d4-uuid", "sources": [...]}
```

| Campo | Tipo | Descrição |
|---|---|---|
| `type` | string | `"done"` |
| `session_id` | string | ID da sessão (nova ou existente) |
| `sources` | array | Mesmo schema de `sources` do endpoint não-streaming |

#### Evento `error`

Emitido quando há erro antes ou durante a geração (ex: limite de sessão atingido).

```
data: {"type": "error", "message": "Limite de mensagens da sessão atingido."}
```

### Notas de implementação

- Use `fetch` com leitura incremental do `ReadableStream` — `EventSource` não suporta POST.
- O retrieval (embedding + SQL) ocorre antes do primeiro token; espere alguns segundos antes do stream iniciar.
- O evento `done` sempre é emitido, mesmo que `sources` seja vazio.

---

## GET /tenants/chat/{session_id}/messages

Retorna o histórico completo de mensagens de uma sessão.

### Path parameters

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `session_id` | string | UUID da sessão |

### Respostas

| Status | Descrição |
|---|---|
| **200** | Histórico retornado com sucesso |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |
| **404** | Sessão não encontrada no escopo do tenant |
| **410** | Sessão expirada — histórico existe mas sessão não está mais ativa |

### Response body (200)

| Campo | Tipo | Descrição |
|---|---|---|
| `session_id` | string | UUID da sessão |
| `messages` | array | Lista de mensagens em ordem cronológica |

#### `messages[*]`

| Campo | Tipo | Descrição |
|---|---|---|
| `message_id` | string | UUID da mensagem |
| `role` | string | `"user"` ou `"assistant"` |
| `content` | string | Conteúdo da mensagem |
| `created_at` | string (ISO 8601) | Timestamp de criação |

### Exemplo

```json
{
  "session_id": "a1b2c3d4-uuid",
  "messages": [
    {
      "message_id": "m1-uuid",
      "role": "user",
      "content": "Quantos dias de férias tenho direito?",
      "created_at": "2024-03-15T10:29:45Z"
    },
    {
      "message_id": "m2-uuid",
      "role": "assistant",
      "content": "Você tem direito a 30 dias corridos de férias...",
      "created_at": "2024-03-15T10:29:47Z"
    }
  ]
}
```

---

## Nota sobre sessões

A sessão expira após `SESSION_TTL_HOURS` (padrão: 24h). Após a expiração, o backend cria uma nova sessão automaticamente e retorna o novo `session_id`.

Quando `message_count + 2 > SESSION_MAX_MESSAGES` (padrão: 50), a API retorna **400** (non-streaming) ou evento `error` (streaming) com instrução para iniciar nova sessão.
