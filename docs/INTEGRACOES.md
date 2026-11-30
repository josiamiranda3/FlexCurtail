# Integrações externas — FlexCurtail Reconciliation

Regra que governa todas as integrações deste projeto: **nenhuma é simulada**.
Sem credencial, a função devolve `configurada=False` e **não faz chamada de
rede**. Há teste que instala um cliente HTTP que levanta exceção para garantir
esse contrato (`tests/test_integracoes.py`, `tests/test_devin.py`).

| Integração | Papel | Estado sem chave | Dependência do produto |
|---|---|---|---|
| **ONS** (CKAN/S3) | Ingestão estruturada | — (pública, sem chave) | **essencial** |
| **Resend** | Alertas por e-mail | `configurada=False` | opcional |
| **Firecrawl** | Coleta de páginas não tabulares | `configurada=False` | opcional |
| **Devin** | Apoio de engenharia | `configurada=False` | **nenhuma** |
| **CCEE** | PLD horário | **validada** (CKAN público) | nenhuma |

---

## 1. ONS — ingestão estruturada (essencial)

Fonte principal da demonstração. Não é "integração opcional": é o pipeline.

### Endpoints usados (verificados em execução)

| Dataset | URL | Formato |
|---|---|---|
| Constrained-off eólico | `.../dataset/restricao_coff_eolica_tm/RESTRICAO_COFF_EOLICA_<ano>_<mes>.csv` | CSV `;` |
| CMO semi-horário | `.../dataset/cmo_tm/CMO_SEMIHORARIO_<ano>.csv` | CSV `;` |

**Descoberta relevante:** o CMO é publicado em arquivo **anual**, não mensal. A
primeira implementação assumia `CMO_SEMIHORARIO_2025_09.csv`, que responde 404.
O erro era silencioso (a ingestão marcava `FAILED`, mas ninguém olhava o
histórico). Corrigido após listar `?list-type=2&prefix=dataset/cmo_tm/` no bucket.

### Garantias implementadas

- **Hash SHA-256** calculado durante a leitura, antes de qualquer parsing.
- **Artefato preservado** com URL de origem, tamanho e data de coleta.
- **Idempotência por hash**: reingestão do mesmo arquivo é marcada `DUPLICATE` e
  não reprocessa.
- **Diagnóstico por linha**: linha inválida não é descartada em silêncio; gera
  `validation_diagnostic` com número de linha, campo e valor bruto.
- **Versão do registro**: republicação atualiza a linha e incrementa
  `versao_registro`, sem apagar histórico.

### Evidência de execução

```
CMO_SEMIHORARIO_2025.csv        69.888 precos, 0 rejeitados, hash 82262cb8…
RESTRICAO_COFF_EOLICA_2025_09.csv  222.096 registros, 0 rejeitados, hash 2e4faf78…
```

Comando: `python -m app.cli_ons --ano 2025 --mes 9`

---

## 2. Resend — alertas operacionais

### Finalidade

Notificar falha de ingestão e falha de processamento. Não é canal de produto.

### Implementação (`app/infrastructure/integracoes.py`)

```python
enviar_alerta(destinatario, assunto, corpo_texto) -> ResultadoNotificacao
```

- `POST https://api.resend.com/emails` com `Authorization: Bearer`.
- Corpo em **texto simples** (sem HTML): evita injeção e funciona em qualquer
  cliente.
- `ResultadoNotificacao` carrega `configurada`, `enviada`, `detalhe`,
  `id_mensagem` — nunca um booleano solto que esconda o motivo.

### Templates

```python
montar_alerta_falha_ingestao(dataset, url, erro, ingestion_id) -> (assunto, corpo)
montar_alerta_falha_processamento(execucao_id, tipo, erro) -> (assunto, corpo)
```

### Tratamento de falha

| Situação | Retorno |
|---|---|
| Sem `RESEND_API_KEY` | `configurada=False`, **sem chamada de rede** |
| Erro de rede | `configurada=True, enviada=False, detalhe="falha de rede: …"` |
| HTTP ≥ 400 | `configurada=True, enviada=False, detalhe` com o status |
| Sucesso | `enviada=True` e `id_mensagem` |

### Verificação sem enviar e-mail

`GET /api/v1/config/integrations/status` faz uma chamada de **leitura**
(`GET /domains`) para validar a chave. Nenhuma mensagem é enviada a terceiros.

### Estado nesta execução

`NOT TESTED` — sem `RESEND_API_KEY`. Todos os caminhos sem credencial foram
testados (10 testes em `test_integracoes.py`).

---

## 3. Firecrawl — coleta assistida

### Finalidade e limite

Coletar páginas públicas **não tabulares** (documentação, notas técnicas) e
preservar conteúdo + hash. **Não substitui** a ingestão estruturada da ONS: o
fluxo principal continua sendo CSV via S3/CKAN.

### Implementação

```python
coletar_pagina(url) -> ResultadoColeta
```

- `POST https://api.firecrawl.dev/v1/scrape` com `formats: ["markdown"]`.
- Calcula `hash_sha256` do conteúdo retornado.
- Preserva `url`, `coletado_em` e o conteúdo — mesma disciplina de proveniência
  da ingestão ONS.

### Estado nesta execução

`NOT TESTED` — sem `FIRECRAWL_API_KEY`. Caminhos sem credencial testados.

---

## 4. Devin — apoio de engenharia

### Enquadramento

Devin é **plataforma de engenharia autônoma**, não serviço de domínio. Ela não
participa da reconciliação, do cálculo nem da auditoria. Nenhuma funcionalidade
do produto depende dela.

### Implementação (`app/infrastructure/devin.py`)

```python
criar_sessao(prompt, titulo=None, idempotent_id=None) -> ResultadoDevin
consultar_sessao(sessao_id) -> EstadoSessaoDevin
```

- `POST https://api.devin.ai/v1/sessions` — cria sessão.
- `GET  https://api.devin.ai/v1/sessions/{id}` — consulta estado.
- `idempotent_id` evita duplicar sessão em retry (a operação não é gratuita).

### Operações suportadas — e não suportadas

| Operação | Suportada | Observação |
|---|---|---|
| Criar sessão | **sim** | `POST /v1/sessions` |
| Consultar estado | **sim** | `GET /v1/sessions/{id}` |
| Enviar mensagem a sessão | **não** | não implementado por falta de confirmação documental |
| Cancelar sessão | **não** | idem |

Operações não confirmadas **não foram inventadas**.

### Isolamento

Teste automatizado garante que o adaptador não importa `app.domain`,
`reconciliation` nem `calculation` (`test_devin.py::TestIsolamento`).

### Testes (10, todos passando)

- Sem chave: `configurada=False`, `criada=False`, **e nenhum cliente HTTP
  instanciado** (o teste substitui `httpx.Client` por uma classe que levanta).
- Prompt vazio rejeitado sem chamada de rede.
- Resposta 200 **sem** `session_id` → `criada=False` (não confunde com sucesso).
- HTTP 401 → `criada=False`.
- Falha de rede → `criada=False`.
- `DESCRICAO_INTEGRACAO` declara explicitamente que não participa da
  reconciliação.

### Estado nesta execução

**Implementação:** concluída e testada localmente.
**Execução remota:** `NOT TESTED` — sem `DEVIN_API_KEY`.

Não há alegação de sessão criada. O que existe é um adaptador conforme a API
pública, com todos os caminhos de falha verificados.

---

## 5. CCEE — validada (CKAN público)

Fonte de PLD horário, integrada por API pública.

- Descoberta automática por `package_search`/`package_show` — nenhum
  `resource_id` fixo em código.
- 7 resources encontrados: histórico 2001–2020 e anual de 2021 a 2026.
- Datastore ativo; fallback para o CSV pela `url` exata do catálogo.
- Ingestão executada: **67 mil observações** (2025: 35.040; 2026: 31.776),
  zero rejeições, `tipo_preco=PLD`, `origem=REAL`.
- Estado medido por verificação datada (`source_check`), nunca por constante.

Detalhes completos em [`FONTES.md`](FONTES.md).

**Plataforma de Integração** (SOAP `PLDBSv1`, mTLS + certificado digital) é
produto distinto, destinado a agentes aderidos. Não implementada: exige adesão
à CCEE e certificado. Sua ausência não bloqueia o acesso público.

Inventar um PLD para "completar" a demonstração seria fabricar dado
regulatório — o produto não faz isso. Os dados exibidos vêm da fonte.

---

## 6. Configuração

```bash
# Resend
FLEXCURTAIL_RESEND_API_KEY=re_...
FLEXCURTAIL_RESEND_FROM=alertas@seu-dominio.com

# Firecrawl
FLEXCURTAIL_FIRECRAWL_API_KEY=fc-...

# Devin
FLEXCURTAIL_DEVIN_API_KEY=...
```

Nenhuma chave é versionada. `.env.example` lista as variáveis com valores vazios.

### Estado observável na interface

`Configurações → Integrações` lê `GET /api/v1/config/integrations`, que deriva o
estado **do ambiente do servidor**. Não há valor hardcoded: se a chave não
estiver presente, aparece "Não configurada".
