# Guia de Infraestrutura OCI — Agent Policies API

Tudo pelo painel da OCI (console.cloud.oracle.com). Nenhum CLI necessário.

---

## O que precisa ser criado

| Recurso | Para que serve |
|---|---|
| Compartimento | Agrupa todos os recursos do projeto |
| Autonomous Database 23ai | Banco de dados principal (tenants, documentos, vetores) |
| Bucket — Object Storage | Armazena os arquivos originais (PDF, TXT, DOCX) |
| Usuário de serviço + API Key | Credenciais que a aplicação usa para acessar a OCI |
| Políticas IAM | Autorizam o usuário de serviço a usar Object Storage e GenAI |

---

## 1. Compartimento

**Identity & Security → Compartments → Create Compartment**

- Name: `agent-policies`

Após criar, clicar no compartimento e copiar o **OCID** (começa com `ocid1.compartment...`). Vai ser usado em vários lugares.

---

## 2. Autonomous Database 23ai

**Oracle Database → Autonomous Database → Create Autonomous Database**

Campos que importam:

| Campo | Valor |
|---|---|
| Workload type | Transaction Processing |
| **Database version** | **23ai** ← obrigatório |
| Password do ADMIN | (senha forte) |

> O tipo `VECTOR` que a aplicação usa para embeddings só existe no 23ai.

### Criar usuário dedicado

Após o banco subir, abrir o **SQL Worksheet** (botão "Database Actions" no painel do ADB) e executar:

```sql
CREATE USER agent_policies_user IDENTIFIED BY "<senha-forte>";
GRANT CONNECT, RESOURCE, UNLIMITED TABLESPACE TO agent_policies_user;
GRANT CREATE TABLE, CREATE INDEX TO agent_policies_user;
```

Não usar o usuário ADMIN na aplicação.

### Wallet

**No painel do ADB → DB Connection → Download Wallet**

- Wallet type: Instance Wallet
- Definir uma senha para o wallet

Baixar o `.zip` e **nos mandar junto com a senha**. Nós extraímos e configuramos o caminho.

O DSN que a aplicação precisa está dentro do zip, no arquivo `tnsnames.ora` — o nome do alias que termina em `_tp` (ex: `agentepolicies_tp`). Nos informar esse nome também.

---

## 3. Object Storage

**Storage → Object Storage → Buckets → Create Bucket**

- Compartment: `agent-policies`
- Bucket Name: `agent-policies-docs`
- Demais campos: deixar padrão

Dois valores que precisamos:

1. **Nome do bucket**: `agent-policies-docs`
2. **Namespace**: aparece no topo da listagem de buckets — `Object Storage Namespace: xxxxxxxx`

---

## 4. Usuário de serviço e API Key

A aplicação precisa de um usuário IAM próprio para se autenticar com Object Storage e GenAI.#!/bin/bash
set -e
echo "Running migrations..."
alembic upgrade heads
echo "Starting server..."
exec uvicorn main:app --host 0.0.0.0 --port 8000

### Criar usuário

**Identity & Security → Users → Create User**

- Name: `svc-agent-policies`

### Gerar API Key

**Users → svc-agent-policies → API Keys → Add API Key → Generate API Key Pair**

1. Clicar em **Download Private Key** → salvar o arquivo `.pem`
2. Clicar em **Add**

O console exibe um bloco assim logo após:

```
user=ocid1.user.oc1..xxxxxxx
fingerprint=aa:bb:cc:dd:...
tenancy=ocid1.tenancy.oc1..xxxxxxx
region=sa-saopaulo-1
```

**Nos mandar o arquivo `.pem` + esse bloco completo.**

---

## 5. Políticas IAM

**Identity & Security → Policies → Create Policy**

- Compartment: **root** (não o compartimento do projeto — políticas ficam sempre no root)
- Name: `pol-agent-policies-api`

Criar um grupo primeiro:

**Identity & Security → Groups → Create Group** → nome: `grp-agent-policies-api`

Depois: **Groups → grp-agent-policies-api → Add User to Group → svc-agent-policies**

Agora criar a policy com estes 3 statements (substituir `agent-policies` pelo nome do compartimento se for diferente):

```
Allow group grp-agent-policies-api to manage objects in compartment agent-policies where target.bucket.name='agent-policies-docs'
Allow group grp-agent-policies-api to read buckets in compartment agent-policies
Allow group grp-agent-policies-api to use ai-service-generative-ai-family in compartment agent-policies
```

---

## 6. GenAI — verificar disponibilidade na região

Tentar acessar **AI Services → Generative AI** no console. Se aparecer normalmente, o serviço está disponível.

Se **não** aparecer, o serviço não está na região atual. Nesse caso usar a região `us-chicago-1` só para o GenAI — nos avisar que isso aconteceu para ajustar a configuração.

---

## Resumo — o que nos enviar

| Item | Como enviar |
|---|---|
| Wallet `.zip` + senha do wallet | Arquivo + senha (canal seguro) |
| Nome do alias `_tp` do `tnsnames.ora` | Ex: `agentepolicies_tp` |
| Senha do usuário `agent_policies_user` | Canal seguro |
| Arquivo `oci_key.pem` | Arquivo (canal seguro) |
| Bloco de config da API Key (`user`, `fingerprint`, `tenancy`, `region`) | Texto |
| OCID do compartimento | Texto |
| Namespace do Object Storage | Texto |
| Região onde o GenAI está disponível | Ex: `sa-saopaulo-1` ou `us-chicago-1` |
