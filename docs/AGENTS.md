Esta pasta contém toda a documentação de referência do projeto.

Arquivos e quando ler cada um:
| Arquivo | Leia quando... |
|---|---|
| `agentic-guide.md` | **Primeiro arquivo a ler.** Mapeia situações para os docs corretos. |
| `architecture.md` | Precisar entender o sistema como um todo, fluxos, decisões de design |
| `auth.md` | Trabalhando com API Key, middleware, TenantContext, X-User-Id, admin service key |
| `multitenant.md` | Acessando qualquer dado — regras de isolamento por CNPJ |
| `persistence.md` | Trabalhando com Oracle DB — schema de tabelas, convenções de acesso |
| `langchain-rag.md` | Integrando com LangChain, OCI GenAI Embeddings/LLM, Oracle Vector Store, multi-query e rerank |
| `testing.md` | Criando ou modificando testes |
| `clean-code.md` | Revisando qualidade de código — leia antes de qualquer PR |
| `api/admin.md` | Referência completa dos endpoints `/admin/...` |
| `api/chat.md` | Referência completa dos endpoints `/tenants/chat` |
| `api/documents.md` | Referência completa dos endpoints `/tenants/documents` |

Restrição: Não modifique docs de arquitetura sem alinhamento — eles são fonte de verdade para decisões de design.
