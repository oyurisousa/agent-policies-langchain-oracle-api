# API — Documents

Endpoints de ingestão e consulta de documentos do tenant.

---

## Autenticação

| Header | Obrigatório | Descrição |
|---|---|---|
| `X-API-Key` | sim | API Key do tenant — resolve para um CNPJ |
| `X-User-Id` | sim | Identificador do usuário dentro do tenant |

---

## POST /tenants/documents

Faz upload de um ou mais documentos para o Object Storage e dispara a indexação vetorial em background no Oracle.

O request é assíncrono — retorna 202 com `status: processing`. A indexação pode levar alguns segundos a minutos dependendo do tamanho do documento. Use `GET /tenants/documents/{doc_id}` para acompanhar o progresso.

### Request body (`multipart/form-data`)

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `files` | file[] | sim | Um ou mais arquivos a serem indexados. Formatos suportados: PDF, TXT, DOCX. |

### Restrições

| Restrição | Valor |
|---|---|
| Máximo de arquivos por request | 10 |
| Tamanho máximo por arquivo | 5 MB |
| Formatos aceitos | PDF, TXT, DOCX |

### Respostas

| Status | Descrição |
|---|---|
| **202** | Upload concluído, indexação disparada em background — status `processing` |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |
| **409** | Um ou mais arquivos já existem com esse nome no tenant |
| **413** | Um ou mais arquivos excedem o limite de 5 MB |
| **422** | Nenhum arquivo enviado, batch excede 10 arquivos, ou formato não suportado |

### Response body (202)

Array de `DocumentResponse` — um por arquivo enviado.

---

## GET /tenants/documents

Lista todos os documentos do tenant, ordenados por data de criação (mais recente primeiro).

### Respostas

| Status | Descrição |
|---|---|
| **200** | Lista de documentos (pode ser vazia) |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |

### Response body (200)

Array de `DocumentResponse`.

---

## GET /tenants/documents/{doc_id}

Retorna o status, progresso e metadados de um documento específico.

### Parâmetros de path

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `doc_id` | string | UUID do documento |

### Respostas

| Status | Descrição |
|---|---|
| **200** | Documento encontrado |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |
| **404** | Documento não encontrado no escopo do tenant |

---

## DELETE /tenants/documents/{doc_id}

Remove o documento do Object Storage, exclui seus vetores de `POLICIES_CHUNKS` e remove o registro do Oracle.

### Parâmetros de path

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `doc_id` | string | UUID do documento |

### Respostas

| Status | Descrição |
|---|---|
| **204** | Documento removido |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |
| **404** | Documento não encontrado no escopo do tenant |

---

## GET /tenants/documents/{doc_id}/download

Faz download do arquivo original armazenado no Object Storage.

### Parâmetros de path

| Parâmetro | Tipo | Descrição |
|---|---|---|
| `doc_id` | string | UUID do documento |

### Respostas

| Status | Descrição |
|---|---|
| **200** | Arquivo retornado com `Content-Type` correto |
| **401** | `X-API-Key` ausente, inválida ou desativada |
| **403** | `X-User-Id` não pertence ao tenant da API Key |
| **404** | Documento não encontrado no escopo do tenant |

---

## Modelo `DocumentResponse`

| Campo | Tipo | Descrição |
|---|---|---|
| `doc_id` | string | UUID do documento |
| `filename` | string | Nome original do arquivo enviado |
| `uploaded_by` | string | `user_id` de quem fez o upload |
| `status` | string | Estado atual da ingestão — ver tabela abaixo |
| `chunk_count` | integer | Número de chunks gerados (0 até a indexação concluir) |
| `progress` | integer | Percentual de progresso da indexação (0–100) |
| `created_at` | string (ISO 8601) | Timestamp de criação do registro |
| `indexed_at` | string (ISO 8601) \| null | Timestamp de conclusão da indexação — `null` se não indexado |

### Status de ingestão

| Valor | Descrição |
|---|---|
| `processing` | Upload concluído, indexação vetorial em andamento — ainda não disponível para chat |
| `indexed` | Indexação concluída, `progress = 100` — documento disponível para consulta via chat |
| `failed` | Erro na extração de texto ou na indexação vetorial — documento não disponível |

### Progresso de indexação

| Valor | Fase |
|---|---|
| `0` | Registrado, aguardando início |
| `10` | Texto extraído com sucesso |
| `30` | Chunks gerados, iniciando embedding |
| `30–89` | Batches de embedding sendo inseridos no Oracle |
| `100` | Indexação completa |

### Exemplo

```json
{
  "doc_id": "a1b2c3d4-uuid",
  "filename": "politica-rh-2024.pdf",
  "uploaded_by": "usr_alice",
  "status": "indexed",
  "chunk_count": 42,
  "progress": 100,
  "created_at": "2024-03-15T10:29:45Z",
  "indexed_at": "2024-03-15T10:30:12Z"
}
```
