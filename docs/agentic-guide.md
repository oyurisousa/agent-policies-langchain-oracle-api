# Guia Agêntico — Agent Policies API (LangChain + Oracle)

Este guia mapeia situações de desenvolvimento para os arquivos de referência corretos.
Leia apenas o que for relevante para a tarefa em execução.

Como usar este guia:
Antes de iniciar qualquer tarefa, identifique o contexto abaixo e leia **somente** os arquivos indicados.
Não analise o projeto inteiro — use os AGENTS.md de cada diretório para se orientar localmente.

---

## Mapa de Contextos

### 1. Autenticação e Multi-tenant
**Situação:** Trabalhando com API Keys, resolução de tenant, middleware de auth, escopo por CNPJ, service key de admin
**Leia:**
- `docs/auth.md` — regras de autenticação, fluxo de API Key → CNPJ → X-User-Id, service key
- `docs/multitenant.md` — isolamento por tenant, regras de escopo obrigatório

### 2. Endpoints de Admin
**Situação:** Criando ou modificando endpoints de gerenciamento de tenants e usuários
**Leia:**
- `docs/auth.md` — autenticação via X-Service-Key
- `docs/api/admin.md` — contrato completo dos endpoints `/admin/...`

### 3. Persistência e Banco de Dados
**Situação:** Trabalhando com Oracle DB, tabelas, queries com filtro de CNPJ
**Leia:**
- `docs/persistence.md` — schema Oracle, convenções de acesso, tabelas de sessão e vetores

### 4. Upload e Ingestão de Documentos
**Situação:** Upload de arquivos (batch), extração de texto, chunking, embedding e indexação
**Leia:**
- `docs/langchain-rag.md` — pipeline de ingestão, chunking, OCI GenAI Embeddings, Oracle Vector Store
- `docs/persistence.md` — onde metadados de documentos são salvos
- `docs/api/documents.md` — contrato dos endpoints de upload

### 5. Chat e RAG
**Situação:** Endpoint de chat, retrieval com multi-query + rerank, sessões, histórico
**Leia:**
- `docs/langchain-rag.md` — OracleTenantRetriever, multi-query, Flashrank rerank, prompt building, LLM
- `docs/api/chat.md` — contrato dos endpoints de chat e histórico de sessão

### 6. Configuração e Ambiente
**Situação:** Variáveis de ambiente, configuração do projeto, credenciais OCI e Oracle
**Leia:**
- `app/config.py` — todas as configurações centralizadas aqui
- `.env.example` — variáveis necessárias

### 7. Testes
**Situação:** Criando ou modificando testes
**Leia:**
- `docs/testing.md` — convenções de teste, estrutura, o que testar e o que não testar

### 8. Clean Code e Qualidade
**Situação:** Revisando código, refatorando, criando novas classes ou funções
**Leia:**
- `docs/clean-code.md` — regras obrigatórias de qualidade de código

### 9. Arquitetura Geral
**Situação:** Entendendo o sistema como um todo, decisões de design, fluxos end-to-end
**Leia:**
- `docs/architecture.md` — visão geral, fluxos de ingestão e chat, decisões técnicas

---

## Restrições Gerais (sempre válidas)

- **NUNCA** faça comentários no código — veja `docs/clean-code.md`
- **NUNCA** acesse dados fora do escopo do CNPJ — veja `docs/multitenant.md`
- **NUNCA** aceite CNPJ vindo do body da requisição — o CNPJ vem sempre da API Key
- **NUNCA** omita o filtro de CNPJ nas queries Oracle e no retriever
- **NUNCA** logue conteúdo de mensagens ou documentos — apenas metadados
- **NUNCA** crie lógica de negócio dentro de routers — routers só orquestram, serviços executam
- **NUNCA** acesse Oracle diretamente nos routers — use sempre os serviços dedicados
