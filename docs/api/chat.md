# API — Chat

Endpoints de conversação RAG e consulta de histórico de sessão. O pipeline de retrieval é gerenciado localmente — multi-query expansion + Flashrank reranking sobre Oracle Vector Store, com LLM via OCI GenAI.

---

## Autenticação

| Header | Obrigatório | Descrição |
|---|---|---|
| `X-API-Key` | sim | API Key do tenant — resolve para um CNPJ |
| `X-User-Id` | sim | Identificador do usuário dentro do tenant |

---

## POST /tenants/chat

Envia uma mensagem e recebe uma resposta gerada com base nos documentos indexados do tenant.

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
| `page_numbers` | array[int] | Sempre `[]` — não disponível com chunking local |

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
      "page_numbers": []
    },
    {
      "doc_id": "f9e8d7c6-uuid",
      "title": "politica-rh-2024.pdf",
      "source_text": "O gozo das férias deve ser comunicado com antecedência mínima de 30 dias...",
      "page_numbers": []
    }
  ]
}
```

### Nota sobre sessões

A sessão expira após `SESSION_TTL_HOURS` (padrão: 24h). Após a expiração, o backend cria uma nova sessão automaticamente e retorna o novo `session_id`. O histórico da sessão anterior permanece no Oracle mas não é carregado na nova sessão.

Quando `message_count + 2 > SESSION_MAX_MESSAGES` (padrão: 50), a API retorna **400** com instrução para iniciar nova sessão.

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
