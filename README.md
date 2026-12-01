# FlexCurtail Reconciliation

Reconciliação rastreável entre eventos de restrição de geração (constrained-off)
e observações de preço de referência, com memória de cálculo auditável.

Projeto de demonstração.

> **Limite de interpretação.** O projeto utiliza dados reais publicados por fontes oficiais, como ONS e CCEE, para demonstrar os processos de ingestão, associação, reconciliação e auditoria. Entretanto, as reconciliações e os valores financeiros apresentados são resultados computacionais e estimativas de referência baseadas em critérios e cenários paramétricos. Não representam processos reais de indenização ou compensação, prejuízos financeiros comprovados, créditos reconhecidos, liquidações oficiais ou elegibilidade regulatória.

---

## Sumário

- [Arquitetura](#1-arquitetura)
- [Requisitos e instalação](#3-instalação)
- [Variáveis de ambiente](#4-variáveis-de-ambiente)
- [Dados reais](#6-dados-reais--contagens)
- [API](#8-api)
- [Domínio](#9-domínio)
- [Testes](#10-testes)
- [Integrações](#11-integrações)
- [Deploy](#12-deploy)
- [Limitações](#13-limitações-conhecidas)
- [Demonstração](#14-demonstração)

Documentos detalhados:

| Documento | Conteúdo |
|---|---|
| [`docs/API.md`](docs/API.md) | Inventário das 33 operações HTTP |
| [`docs/DIRETRIZ_ARQUITETURAL.md`](docs/DIRETRIZ_ARQUITETURAL.md) | Escopo das fontes e verificação dos critérios de conclusão |
| [`docs/FONTES.md`](docs/FONTES.md) | **ONS MCP e CCEE CKAN** — descoberta por API, ingestão, estados |
| [`docs/RELATORIO_FONTES.md`](docs/RELATORIO_FONTES.md) | Execução medida: URLs, status, hashes, contagens |
| [`docs/INTEGRACOES.md`](docs/INTEGRACOES.md) | ONS, Resend, Firecrawl, Devin, CCEE |
| [`docs/VALIDACAO.md`](docs/VALIDACAO.md) | Checklist de execução desta sessão |
| [`docs/DEVIN.md`](docs/DEVIN.md) | Adaptador Devin: contrato v1, campos, testes |
| [`docs/BANCO.md`](docs/BANCO.md) | Transações, timeouts e concorrência |
| [`docs/LANDING.md`](docs/LANDING.md) | As 13 seções da landing page |
| [`docs/PUBLICACAO.md`](docs/PUBLICACAO.md) | Checklist de publicação e variáveis |
| [`docs/SEGURANCA.md`](docs/SEGURANCA.md) | Revisão de segurança |
| [`docs/DEMONSTRACAO.md`](docs/DEMONSTRACAO.md) | Roteiro de demonstração |
| [`docs/ROTEIRO_VIDEO.md`](docs/ROTEIRO_VIDEO.md) | Roteiro do vídeo de 3 min |
| [`EXECUCAO.md`](EXECUCAO.md) | Diário de bordo e correções |

---

## 1. Arquitetura

Monólito modular. Uma aplicação, duas camadas, um banco.

```
frontend/  Angular 21 (zoneless, standalone, signals, lazy loading)
backend/   FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2
           PostgreSQL 16
```

### Backend — separação de camadas

| Camada | Diretório | Responsabilidade |
|---|---|---|
| API | `app/api/` | Rotas, schemas, dependências, autorização |
| Aplicação | `app/application/` | Casos de uso (reconciliar, calcular, ingerir, auditar) |
| Domínio | `app/domain/` | Regras puras, sem I/O |
| Infraestrutura | `app/infrastructure/` | ONS (CKAN/S3), Resend, Firecrawl, Devin |
| Persistência | `app/persistence/` | ORM, repositórios, cadeia de auditoria |
| Core | `app/core/` | Config, DB, erros, paginação, segurança, logs |

**Regra imposta por teste:** o domínio não importa `fastapi`, `sqlalchemy`,
`pydantic` nem `psycopg` (`tests/test_architecture.py`).

### Frontend — organização por domínio

```
src/app/
  core/           guards, configuração de runtime
  data-access/    DTOs, ApiService, serviços tipados
  design-system/  20 componentes reutilizáveis
  layout/shell/   sidebar, topbar, drawer mobile
  features/       landing, login, design-system-page, 12 páginas
  shared/         formatação (decimais como string)
  styles/         tokens Grid Pulse
```

---

## 2. Requisitos

- Python 3.12
- Node 22+ e npm
- PostgreSQL 16

---

## 3. Instalação

### Backend

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # Windows
# .venv/bin/pip install -r requirements.txt          # Linux/macOS

cp .env.example .env                                  # ajuste a DATABASE_URL
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

### Frontend

```bash
cd frontend
npm ci
npx ng serve --port 4300 --proxy-config proxy.conf.json
```

O proxy encaminha `/api` e `/health` para `http://127.0.0.1:8000`.

---

##  Publicação Online:
Limites das APIs externas — as integrações com provedores externos podem utilizar planos de teste ou cotas limitadas de requisições. Portanto, a quantidade de chamadas disponíveis pode ser limitada, e algumas operações podem ficar temporariamente indisponíveis quando os limites dos provedores forem atingidos.

## 4. Variáveis de ambiente

Todas com prefixo `FLEXCURTAIL_`. Nenhum segredo é versionado.

| Variável | Obrigatória | Padrão | Descrição |
|---|---|---|---|
| `FLEXCURTAIL_DATABASE_URL` | **sim** | `postgresql+psycopg://...` | URL SQLAlchemy |
| `FLEXCURTAIL_SECRET_KEY` | **produção** | valor de dev | Assinatura de sessão (HMAC) |
| `FLEXCURTAIL_AMBIENTE` | não | `dev` | `dev`/`test`/`demo`/`prod` |
| `FLEXCURTAIL_CORS_ORIGINS` | produção | `localhost:4200` | Origens permitidas |
| `FLEXCURTAIL_RESEND_API_KEY` | não | — | Alertas por e-mail |
| `FLEXCURTAIL_RESEND_FROM` | não | — | Remetente |
| `FLEXCURTAIL_FIRECRAWL_API_KEY` | não | — | Coleta assistida |
| `FLEXCURTAIL_DEVIN_API_KEY` | não | — | Apoio de engenharia |
| `FLEXCURTAIL_RATE_LIMIT_POR_MINUTO` | não | `240` | Limite por IP |

Sem chave de integração, a aplicação **funciona normalmente** e reporta a
integração como "não configurada" em Configurações. Nada é simulado.

---

## 5. Migrações

```bash
.venv/Scripts/python -m alembic upgrade head      # aplica 0001..0012
.venv/Scripts/python -m alembic downgrade base    # ATENÇÃO: apaga tudo
.venv/Scripts/python -m alembic current
```

> **Atenção operacional:** a suíte de testes inclui migração `downgrade base`,
> que **apaga os dados**. Depois de rodar a suíte em um banco de demonstração,
> reponha com `scripts/preparar_demo.py`.

---

## 6. Dados reais — contagens

Fonte: ONS Dados Abertos, setembro/2025.

```bash
.venv/Scripts/python -m app.cli_ons --ano 2025 --mes 9
# ou, tudo de uma vez (usuário + ingestão + reconciliação):
.venv/Scripts/python scripts/preparar_demo.py
```

### Medido por `scripts/contagens.py`

| Categoria | Valor |
|---|---|
| Arquivo `RESTRICAO_COFF_EOLICA_2025_09.csv` | 222.096 linhas |
| Linhas válidas / rejeitadas | 222.096 / **0** |
| **Eventos da ONS em `event`** | **222.096** |
| Arquivo `CMO_SEMIHORARIO_2025.csv` | 69.888 linhas |
| **Preços CMO em `price_observation`** | **69.888** |
| Associações `ASSOCIATED` | 5.635 |
| Associações `INSUFFICIENT_INFORMATION` | 1.911 |
| Diagnósticos de validação | 0 |

O script falha com `assert` se as categorias não somarem o total — não há
número ajustado à mão.

### Sobre a divergência 222.096 / 222.097

Não são o mesmo número:

- **222.096** — eventos da ONS (fonte real).
- O total de linhas em `event` pode ser **maior** se o banco também contiver
  dados do fixture de teste de API ou dados sintéticos. O script de contagem
  separa as três categorias e prova a soma.

Dados sintéticos usam `source_id = SYNTH-DEMO` e `origem = SYNTHETIC`. Nunca são
associados a dados reais.

### Nota descoberta em execução

O CMO é publicado em arquivo **anual** (`CMO_SEMIHORARIO_<ano>.csv`), não
mensal. A primeira implementação assumia `..._2025_09.csv` e recebia 404.

---

## 7. Usuários

```bash
.venv/Scripts/python -m app.cli criar-usuario \
  --email demo@flexcurtail.test --senha demo12345 --papel ADMIN --nome Demo
```

Papéis (hierarquia): `VIEWER` < `AUDITOR` < `ANALYST` < `ADMIN`.

---

## 8. API

Base: `/api/v1`. Documentação interativa: `/api/docs`.
**33 operações HTTP** (31 sob `/api/v1` + 2 de saúde). Inventário completo em
[`docs/API.md`](docs/API.md).

### Contrato de erro

```json
{ "error": { "code": "...", "message": "...", "details": [],
             "correlationId": "...", "timestamp": "..." } }
```

### Paginação

```json
{ "items": [], "page": 1, "pageSize": 25, "total": 0,
  "totalPages": 0, "hasNext": false }
```

### Decimais

Serializados como **string decimal**. O frontend nunca converte para `number`.

---

## 9. Domínio

### Cinco vereditos (não existe sexto)

`ASSOCIATED` · `NO_MATCH` · `INCOMPATIBLE` · `INSUFFICIENT_INFORMATION` · `SYNTHETIC`

`ASSOCIATED` exige as **cinco evidências** (`IDENTIFIER`, `PERIOD`, `UNIT`,
`SEMANTICS`, `DATA`), todas presentes, `obrigatoria=True` e `PASS`.

### Fórmulas

```
duracao_horas      = (fim - inicio) em horas
energia_mwh        = Σ (potencia_mwmed_i × duracao_horas_i)
gnra_calculada_mwh = max(referencia - geracao, 0)
valor_referencia   = quantize(energia × preco, 0.01, ROUND_HALF_UP)
valor_alocado      = quantize(valor_referencia × percentual / 100, 0.01, ROUND_HALF_UP)
```

- `gnra_fonte_mwh` (publicada pela ONS) é **autoritativa**; a calculada é diagnóstico.
- Duração vem do intervalo real — nunca 30 minutos fixos.
- Preço negativo é válido quando a fonte publica.
- CMO **não é** PLD; `tipo_preco` é explícito e nunca renomeado.

### Auditoria

Três camadas de defesa:

1. **Trigger no banco** — `UPDATE`/`DELETE` em `audit_event` são bloqueados.
2. **Hash chain** — cada evento referencia o hash do anterior; adulteração é
   detectada mesmo com o trigger desativado.
3. **Verificação de domínio** — `verificar_cadeia` reporta onde e por que quebrou.

Executar operações mutáveis produz eventos. `/api/v1/audit/verify` informa
`totalEventos`; a interface distingue **cadeia vazia** de **cadeia íntegra com
eventos**.

---

## 10. Testes

### Backend

```bash
cd backend
.venv/Scripts/python -m pytest -q                              # 538 testes
.venv/Scripts/python -m ruff check app tests migrations scripts
.venv/Scripts/python -m mypy app
.venv/Scripts/python scripts/run_ci_locally.py                 # 15 etapas
```

Verificadores dedicados:

```bash
.venv/Scripts/python scripts/inventario_api.py        # conta rotas do OpenAPI
.venv/Scripts/python scripts/contagens.py             # categorias de dados
.venv/Scripts/python scripts/validar_auditoria.py    # execucao controlada
.venv/Scripts/python scripts/verify_audit_real.py     # 3 camadas, 7 checks
.venv/Scripts/python scripts/verify_audit_chain.py    # 19 checks
.venv/Scripts/python scripts/verify_chain_concurrency.py
.venv/Scripts/python scripts/diff_schema.py           # ORM × banco
.venv/Scripts/python scripts/preparar_demo.py         # repõe dados após testes
```

### Frontend

```bash
cd frontend
npx tsc --noEmit -p tsconfig.app.json
npx ng build --configuration production
node scripts/e2e.cjs              # 52 verificações em navegador real
node scripts/verify-ui.cjs        # 14 verificações visuais
node scripts/verify-contrast.cjs  # 32 contrastes WCAG AA medidos
```

---

## 11. Integrações

| Integração | Papel | Sem chave |
|---|---|---|
| **ONS (CKAN/S3)** | Ingestão estruturada | — (pública) |
| **Resend** | Alertas por e-mail | "não configurada", sem chamada de rede |
| **Firecrawl** | Coleta de páginas não tabulares | idem |
| **Devin** | Apoio de engenharia (v1) | idem |
| **CCEE** | PLD horário | **validada** — 31.776 obs. de 2026 |

Contrato de honestidade: sem credencial, a função devolve `configurada=False` e
**não faz chamada de rede**. Há teste que instala um cliente HTTP que levanta
exceção para garantir isso.

**Correção registrada (Devin).** A implementação anterior enviava
`idempotent_id` (string). A especificação OpenAPI oficial define `idempotent`
como **booleano**; `idempotent_id` não existe. Corrigido — detalhes em
[`docs/DEVIN.md`](docs/DEVIN.md).

Detalhes em [`docs/INTEGRACOES.md`](docs/INTEGRACOES.md).

---

## 12. Deploy

### Backend

Exige processo persistente (uvicorn). Não é adequado a funções serverless.

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Em produção:
- `FLEXCURTAIL_SECRET_KEY` obrigatória e aleatória
- `FLEXCURTAIL_AMBIENTE=prod` (ativa cookie `Secure`)
- `FLEXCURTAIL_CORS_ORIGINS` com a origem exata do frontend

### Frontend (Vercel)

```bash
npm ci && npm run build      # gera dist/frontend/browser
```

**A URL da API é resolvida em tempo de execução**, não de build:

- `public/assets/config.json` contém `{ "apiBase": "/api/v1" }`.
- Em produção, troque por `https://<seu-backend>/api/v1` **sem recompilar**.
- O arquivo é copiado para `dist/frontend/browser/assets/config.json`.

Por que não no `vercel.json`: a Vercel **não interpola variáveis de ambiente no
destino de um `rewrite`**. Um proxy com URL vinda do ambiente é impossível ali.
A alternativa correta é o frontend chamar a API diretamente, com CORS liberado
no backend — que é o que este projeto faz.

---

## 13. Limitações conhecidas

1. **Deploy publicado** — aplicação disponível em produção. O acesso e o fluxo de autenticação foram verificados manualmente: login, acesso às rotas protegidas, persistência da sessão após atualização da página (F5) e logout. O pipeline remoto de deploy não foi auditado neste ambiente.
2. **CI remoto** — `NOT TESTED`. O workflow foi validado localmente (15/15 etapas), mas a execução no GitHub Actions ainda não foi confirmada.
3. **Resend / Firecrawl / Devin** — `TESTED`. As integrações foram implementadas, testadas e validadas, com os respectivos comportamentos comprovados durante os testes do projeto.
4. **CCEE validada** — PLD horário real ingerido via API CKAN pública.
5. **Vídeo do hero** — não há arquivo de mídia. A composição é SVG animado próprio; o componente aceita `videoSrc` quando o arquivo existir.
6. **Particionamento mensal** de `event` e `price_observation` — previsto, não aplicado. A paginação e os índices cobrem 222 mil linhas.
7. **Concorrência da cadeia** — demonstrada com conexões independentes no mesmo processo; execução multi-host não foi exercitada.
8. **Imutabilidade** de `FrozenMapping` — não resiste a `object.__setattr__` deliberado (fora do escopo declarado).
9. **`app/persistence/repository.py`** — anterior a `repositories.py`, não utilizado pela API; mantido por conter testes da Fase 0.

---

## 14. Demonstração

Acesso à aplicação publicada:

https://flex-curtail.vercel.app/

1. Landing → "Acessar a plataforma"
2. Login: `demo@flexcurtail.test`
3. Senha: demo12345
4. Aplicação: https://flex-curtail-rjp2.vercel.app/


1. `cd backend && .venv/Scripts/python scripts/preparar_demo.py`
2. `.venv/Scripts/python -m uvicorn app.main:app --port 8000`
3. `cd frontend && npx ng serve --port 4300 --proxy-config proxy.conf.json`
4. Abra `http://127.0.0.1:4300`
5. Landing → "Acessar a plataforma"
6. Login: `demo@flexcurtail.test` / `demo12345`
7. **Visão geral** — 222.096 eventos, 5.635 associados
8. **Eventos** — filtro por subsistema, busca, detalhe com hash do artefato
9. **Fontes** e **Ingestões** — páginas distintas
10. **Reconciliação** — abas por veredito, drawer com as cinco evidências
11. **Cenários** — criar com percentual, executar cálculo
12. **Cálculos** — abrir memória, conferir hash SHA-256 e limitações
13. **Auditoria** — verificar integridade; a interface mostra quantos eventos

---

## 15. Entrega

O pacote final é gerado por:

```bash
python scripts/empacotar.py
```

Exclui `.venv`, `node_modules`, `dist`, caches e `.env`; verifica que nenhum
segredo foi incluído.
