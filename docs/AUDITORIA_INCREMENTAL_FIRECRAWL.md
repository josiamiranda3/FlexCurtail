# Auditoria incremental — integração Firecrawl

**Data:** 29/11/2026 · **Alterações:** **nenhuma** ·
**Chamadas externas:** **zero**

---

## 1. Resumo executivo

**O cliente está pronto. Falta o consumidor — e encontrei uma lacuna de
segurança que precisa ser corrigida antes de expor a coleta a URLs do usuário.**

| Item | Estado |
|---|---|
| Cliente v2 | **IMPLEMENTADO** (641 linhas, não alterado desde 28/11) |
| Métodos `coletar`/`buscar` | **funcionais** |
| Consumidor no backend | **AUSENTE** |
| Rota de coleta | **AUSENTE** |
| Consumo no frontend | **AUSENTE** |
| **Proteção SSRF** | ⚠️ **INCOMPLETA** — ver seção 9 |

### A descoberta que muda a prioridade

A validação `url_publica_valida()` bloqueia `localhost`, `127.*`, `0.0.0.0`,
`::1` e `*.local` — mas **não bloqueia**:

| Faixa | Bloqueada? | Risco |
|---|---|---|
| `10.0.0.0/8` | ❌ **não** | rede privada classe A |
| `192.168.0.0/16` | ❌ **não** | rede privada classe C |
| `172.16.0.0/12` | ❌ **não** | rede privada classe B |
| `169.254.0.0/16` | ❌ **não** | **link-local — metadata de cloud** |

Testei com URLs reais. `http://169.254.169.254/x` (endpoint de metadados da AWS)
**passa pela validação** e é enviado ao Firecrawl.

**Isso não é explorável hoje** — não há rota que aceite URL do usuário. Mas
**seria a primeira coisa a corrigir** antes de criar essa rota.

---

## 2. Estado atual do cliente v2

`backend/app/infrastructure/firecrawl.py` — **641 linhas, 28/11 19:50**.

**Não foi alterado** desde a auditoria anterior.

| Aspecto | Valor |
|---|---|
| Versão da API | **v2** |
| Scrape | `POST /v2/scrape` |
| Search | `POST /v2/search` |
| Timeout | **45 s** |
| Retry | `MAX_TENTATIVAS = 2` |
| Limite de resultados | 8 |
| Limite de consulta | 400 chars |
| Limite de conteúdo | 2 MB |
| Origem | `"FIRECRAWL_EXTERNO"` |
| `confiavel` | **`False` constante** |

### Métodos

| Método | Retorno | Nunca levanta? |
|---|---|---|
| `coletar(url, ...)` | `ResultadoColetaPublica` | **sim** |
| `buscar(consulta, ...)` | `ResultadoBusca` | **sim** |
| `.configurado` | `bool` | — |

**Detalhe importante:** `coletar()` **não levanta exceção**. Devolve um estado:

```python
ok, motivo = url_publica_valida(url)
if not ok:
    return ResultadoColetaPublica(estado=EstadoColeta.URL_INVALIDA, ...)
```

Estados possíveis: `URL_INVALIDA`, `NAO_CONFIGURADO`, `FALHA_PROVEDOR`,
`COLETADA` (e outros de `EstadoColeta`).

### `para_artefato_externo()`

| Uso | Onde |
|---|---|
| Definição | `firecrawl.py:159` e `:196` (duas dataclasses) |
| Consumido por | **apenas testes** (`test_firecrawl.py:87`, `test_integracoes_fase8.py:100`) |

**Nenhum código de produção o chama.**

---

## 3. Estado atual do cliente legado

`backend/app/infrastructure/integracoes.py` — **234 linhas, 26/11 09:23**.

### O que exporta

```python
__all__ = [
    "ResultadoNotificacao",
    "ResultadoColeta",
    "enviar_alerta",
    "coletar_pagina",
]
```

| Constante/URL | Valor |
|---|---|
| `RESEND_URL` | `https://api.resend.com/emails` |
| `FIRECRAWL_URL` | **`https://api.firecrawl.dev/v1/scrape`** ← v1 |

### Quem depende dele

| Consumidor | Tipo |
|---|---|
| `tests/test_integracoes.py` | **o único** — 10 testes |

**Produção não usa nada deste módulo.** Verifiquei por import direto em todo
`app/`, `tests/` e `scripts/`: **zero** ocorrências fora do teste.

### Por que ainda existe

**Nenhum motivo técnico.** É legado da Fase 8: quando o Firecrawl v2 foi
implementado, o `integracoes.py` ficou para trás — mas seus testes continuaram.

### Risco de remover futuramente

| Item | Avaliação |
|---|---|
| Produção quebra? | **não** |
| Testes quebram? | **10** — precisariam migrar |
| Migração viável? | **sim** — os 10 testes cobrem comportamento que o v2 já tem |

**Os testes migráveis:**

| Teste legado | Equivalente no v2? |
|---|---|
| não envia sem credencial | ✅ `test_firecrawl.py` cobre |
| não faz chamada de rede sem chave | ✅ idem |
| não coleta sem credencial | ✅ idem |
| alerta de ingestão tem contexto | ⚠️ Resend — o v2 não tem e-mail |
| corpo é texto simples | ⚠️ idem |
| falha de rede não vira sucesso | ✅ `test_firecrawl.py` cobre |

**Atenção:** `enviar_alerta` e `montar_alerta_*` são de **e-mail**, não de
Firecrawl. O `resend.py` os substituiu, mas os testes continuam aqui.

**Para remover `integracoes.py` seria preciso:** migrar os testes de Firecrawl
para o v2 **e** os de e-mail para `resend.py`. Não é uma remoção trivial.

---

## 4. Auditoria do backend

### Procurei por comportamento, não por nome

Varredura em todo `app/` por: `coletar(`, `buscar(`, `FirecrawlCliente(`,
`coletar_pagina(`.

| Ocorrência | Natureza |
|---|---|
| `firecrawl.py:243` `def coletar` | a definição |
| `firecrawl.py:429` `def buscar` | a definição |
| `integracoes.py:166` `def coletar_pagina` | legado |
| `ons_mcp.py:293` `def buscar` | **consulta SQL ao ONS**, não web |

**`ons_mcp.buscar` é falso positivo** — é busca dentro do servidor MCP do ONS,
não coleta HTTP de página externa.

### `app/services/` não existe

O projeto usa **`app/application/`**. Verifiquei os 15 arquivos:

`analise_gemini`, `auditoria`, `calculos`, `copilot_gemini`, `copilot_tools`,
`fontes`, `ingestao`, `ingestao_ccee`, `intelligence_gemini`,
`reconciliacao`, `relatorios_consolidacao`, `relatorios_pdf`,
`relatorios_servico`, `status_integracoes`.

**Nenhum instancia o `FirecrawlCliente`.**

### `ingestao.py` — a pista mais próxima

Encontrei um fluxo de download real:

```python
# ingestao.py:125-131
url = url_eventos(ano, mes)
artefato = baixar_artefato(url)
```

**Mas a URL é fixa do ONS:**

```python
# ons.py:69
def url_eventos(ano, mes) -> str:
    arquivo = EVENTOS_EOLICA.padrao_arquivo.format(ano=ano, mes=mes)
    return f"{s.onss_s3_base}/{EVENTOS_EOLICA.prefixo_s3}/{arquivo}"
```

**`baixar_artefato(url)` aceita URL arbitrária** e **não tem proteção SSRF** —
mas só é chamado com URLs construídas pelo próprio código.

**É um segundo caminho de coleta, sem proteção, mas não exposto ao usuário.**
Registro como observação, não como vulnerabilidade ativa.

---

## 5. Auditoria do frontend

### Módulo Fontes

| Arquivo | Linhas |
|---|---|
| `fontes.component.ts` | 182 |
| `fontes.component.scss` | 90 |

### `FontesService`

```typescript
listar()  → GET /sources
status()  → GET /sources/status
```

**Dois métodos. Nenhum de coleta.**

### O componente

Verifiquei por `url`, `colet`, `collect`, `input`:

| Ocorrência | Natureza |
|---|---|
| L24 | comentário: *"execuções de coleta pertence à página Ingestões"* |
| L101-102 | exibe `ultima_coleta_em` de uma fonte |
| L104-106 | exibe a URL de origem da fonte (somente leitura) |

**Não há campo de entrada de URL.** O componente só **exibe** dados.

### Modelos TypeScript

Existem `Fonte` e `FonteStatus`. **Não existe** modelo para resultado de coleta
(`ColetaOut` ou equivalente).

---

## 6. Estado das rotas

`app/api/routers/fontes.py` — 168 linhas, **5 rotas**:

| Rota | Método | O que faz |
|---|---|---|
| `/sources/integrations` | GET | status das integrações |
| `/sources/health` | GET | estado de cada fonte |
| `/sources/check` | POST | verifica disponibilidade |
| `/sources/discover` | POST | descobre recursos |
| `/sources/{fonte}/resources` | GET | lista recursos |

**Nenhuma coleta conteúdo de URL arbitrária.**

`/sources/check` e `/sources/discover` operam sobre **fontes cadastradas**
(ONS, CCEE), não sobre uma URL fornecida.

**`POST /sources/collect` não existe.**

---

## 7. Estado dos serviços

`app/application/fontes.py` — **o serviço de fontes**:

| Função | O que faz |
|---|---|
| `clientes_disponiveis()` | lista fontes com cliente |
| `verificar_fonte(session, fonte)` | chama `cliente.descobrir()` |
| `descobrir_recursos(session, fonte)` | persiste recursos descobertos |
| `estado_das_fontes(session)` | consulta estado |

**`_cliente(fonte)` retorna clientes de ONS/CCEE** — não Firecrawl.

**Não há `coletar_pagina` nem equivalente.**

---

## 8. Análise da persistência e do banco

### As três constraints continuam presentes

```sql
source.origem             CHECK (origem IN ('REAL', 'SYNTHETIC'))
raw_artifact.ingestion_id NOT NULL
ingestion.source_id       NOT NULL
```

### A cadeia de impedimento

```
Para gravar conteúdo externo em raw_artifact:
  raw_artifact.ingestion_id  → NOT NULL (precisa de um ingestion)
      ↓
  ingestion.source_id        → NOT NULL (precisa de um source)
      ↓
  source.origem              → CHECK (REAL, SYNTHETIC)  ← BLOQUEIO
```

**Não há valor para conteúdo externo.** Persistir exigiria migration.

### Não há tabela alternativa

Procurei por `%artifact%`, `%collect%`, `%external%`:
**só `raw_artifact` existe.**

### Conclusão: processamento em memória continua adequado

**A recomendação anterior se mantém** — e por três razões:

1. Evita migration (o Hack Brasil não justifica alterar schema)
2. Preserva o isolamento: conteúdo externo nunca entra no banco oficial
3. O `confiavel=False` deixa de ser uma promessa e passa a ser estrutural

---

## 9. Análise de segurança

### O que funciona

| Proteção | Estado |
|---|---|
| Esquema não-HTTP (`file://`) | ✅ bloqueado |
| `localhost` | ✅ bloqueado |
| `127.0.0.1` e `127.*` | ✅ bloqueado |
| `0.0.0.0` | ✅ bloqueado |
| `::1` | ✅ bloqueado |
| `*.local` | ✅ bloqueado |
| `metadata.google.internal` | ✅ bloqueado |
| Timeout 45 s | ✅ |
| Retry limitado a 2 | ✅ |
| Limite de 2 MB | ✅ |
| `confiavel=False` | ✅ constante |

### O que NÃO funciona — lacuna confirmada

Testei as URLs no cliente real:

| URL | Resultado |
|---|---|
| `http://localhost/x` | **URL_INVALIDA** ✅ |
| `http://127.0.0.1/x` | **URL_INVALIDA** ✅ |
| `file:///etc/passwd` | **URL_INVALIDA** ✅ |
| **`http://10.0.0.1/x`** | **passa** ❌ |
| **`http://192.168.0.1/x`** | **passa** ❌ |
| **`http://169.254.169.254/x`** | **passa** ❌ |

O código da validação:

```python
internos = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal"}
if host in internos or host.startswith("127.") or host.endswith(".local"):
    return False
```

**Não há verificação de faixas IP privadas.** Se o usuário puder fornecer uma
URL, `169.254.169.254` (metadados de instância cloud) seria enviado ao
Firecrawl — que faria a requisição de dentro da infraestrutura dele.

### Por que não é explorável hoje

**Não há rota que aceite URL do usuário.** O único chamador possível seria um
endpoint que ainda não existe.

**Mas seria a primeira correção** ao criar `POST /sources/collect`.

### Prompt injection

Continua sem proteção textual. **O isolamento é arquitetural:**

- Nenhuma função de `firecrawl.py` faz `session.add` ou `commit`
- Não há caminho `firecrawl → reconciliation`
- O conteúdo é dado, não instrução

**Se um dia for passado a um modelo de IA, exigirá sanitização explícita.**
Hoje não é passado.

---

## 10. Matriz de status

| Etapa | Estado |
|---|---|
| **IMPLEMENTADO** | ✅ cliente v2 completo |
| **CONFIGURADO** | ✅ chave no `.env` |
| **TESTADO COM MOCK** | ✅ 24 testes (`test_firecrawl.py`) |
| **TESTADO EM AMBIENTE REAL** | ✅ `/v2/search` 200, 3 resultados (28/11) |
| **CONSUMIDO PELO BACKEND** | ❌ **nenhum serviço o instancia** |
| **CONSUMIDO PELO FRONTEND** | ❌ |
| **DISPONÍVEL AO USUÁRIO** | ❌ |
| **PENDENTE DE IMPLEMENTAÇÃO** | ✅ rota + serviço + tela |

**Teste real da API ≠ integração funcional ao produto.** O primeiro existe; o
segundo não.

---

## 11. Lacunas confirmadas

| # | Lacuna | Severidade |
|---|---|---|
| **L1** | **SSRF incompleta** (10/8, 172.16/12, 192.168/16, 169.254/16) | **alta** — bloqueia criar a rota |
| L2 | Nenhum consumidor no backend | alta |
| L3 | `POST /sources/collect` não existe | alta |
| L4 | Nenhum modelo TypeScript de resultado | média |
| L5 | Nenhum componente de coleta | média |
| L6 | Cliente legado v1 coexiste | média — manutenção |
| L7 | `coletar()` (scrape) nunca testado em produção | média |
| L8 | `para_artefato_externo()` só usado em teste | baixa |

---

## 12. Menor plano de implementação

### Ordem corrigida — L1 vem primeiro

A auditoria anterior propunha o endpoint direto. **Isso mudou:** a lacuna SSRF
precisa ser fechada **antes** de aceitar URL de usuário.

### Etapa A — Backend (2 arquivos)

| # | Arquivo | Mudança | Linhas |
|---|---|---|---|
| **A0** | `app/infrastructure/firecrawl.py` | **fechar SSRF** — bloquear faixas privadas | ~15 |
| A1 | `app/api/schemas_fontes.py` | `ColetaIn` / `ColetaOut` | ~20 |
| A2 | `app/api/routers/fontes.py` | `POST /sources/collect` | ~35 |

**A0 é pré-requisito.** Sem ela, o endpoint nasce vulnerável.

**Detalhe do A0:** usar `ipaddress.ip_address(host)` e checar
`.is_private`, `.is_loopback`, `.is_link_local`, `.is_reserved`.

### Etapa B — Testes (~25)

| Grupo | Quantos |
|---|---|
| SSRF: faixas privadas bloqueadas | 8 |
| URL válida aceita | 3 |
| `confiavel=False` preservado | 2 |
| Erro do provedor → estado, não exceção | 4 |
| HTTP: 200, 422, 401 | 5 |
| Nada grave no banco | 3 |

### Etapa C — Frontend (2 arquivos)

| # | Arquivo | Mudança |
|---|---|---|
| C1 | `data-access/fontes.model.ts` | tipos `Coleta` |
| C2 | `features/fontes/fontes.component.ts` | campo URL + resultado + selo |

**Reutiliza a página Fontes.** Não cria módulo novo.

### Etapa D — Validação real

| # | Ação | Autorização |
|---|---|---|
| D1 | 1 coleta real de URL pública | **sim** — consome crédito |
| D2 | Confirmar `confiavel=false` na tela | não |
| D3 | `SELECT count(*)` antes/depois | não |

---

## 13. Arquivos que precisariam ser alterados

| Arquivo | Etapa | Natureza |
|---|---|---|
| `app/infrastructure/firecrawl.py` | **A0** | correção de segurança |
| `app/api/schemas_fontes.py` | A1 | **novo** |
| `app/api/routers/fontes.py` | A2 | +35 linhas |
| `tests/test_firecrawl_ssrf.py` | B | **novo** |
| `tests/test_fontes_collect.py` | B | **novo** |
| `frontend/src/app/data-access/fontes.model.ts` | C1 | **novo** |
| `frontend/src/app/features/fontes/fontes.component.ts` | C2 | alteração |

**Nenhuma migration. Nenhum arquivo de banco.**

---

## 14. Critérios de conclusão

| # | Critério | Como verificar |
|---|---|---|
| 1 | Faixas privadas bloqueadas | teste com `169.254.169.254` → `URL_INVALIDA` |
| 2 | `POST /sources/collect` responde 200 | curl |
| 3 | Resultado tem `confiavel: false` | inspecionar JSON |
| 4 | URL original preservada | idem |
| 5 | Nada gravado | `SELECT count(*)` em `raw_artifact` antes/depois |
| 6 | Tela exibe com selo de externo | manual |
| 7 | Suíte completa passa | `pytest tests` |

---

## Conclusão

### O que já está pronto

**O cliente Firecrawl v2** — 641 linhas, métodos funcionais, timeout, retry,
limites, classificação `confiavel=False`, `para_artefato_externo()`. Testado em
produção (`/v2/search`, HTTP 200).

**A página Fontes** — já existe, com o status do Firecrawl exibido.

### O que está parcialmente pronto

**A proteção SSRF** — funciona para loopback e esquemas, mas **deixa passar
faixas privadas**. Cobre 80% do risco; falta o mais perigoso (`169.254.169.254`).

### O que ainda não existe

- Rota de coleta
- Serviço consumidor
- Modelo TypeScript
- Componente de coleta
- Teste real do `coletar()` (scrape)

### O que precisa ser conectado

**Três pontos:** `fontes.py` (rota) → `firecrawl.py` (cliente, já pronto) →
`fontes.component.ts` (tela).

### A menor alteração necessária

**Quatro arquivos, ~70 linhas de código de produção:**

1. **Fechar a SSRF** (15 linhas, `firecrawl.py`) — pré-requisito
2. **Schema** (20 linhas, arquivo novo)
3. **Rota** (35 linhas, `fontes.py`)
4. **Tela** (`fontes.component.ts` + modelo)

**Zero migrations. Zero alteração de banco.**

### Uma ressalva sobre a recomendação anterior

A auditoria anterior dizia que bastava criar o endpoint. **Estava incompleta:**
não havia detectado a lacuna SSRF, porque testei apenas `localhost` e
`127.0.0.1` — que *são* bloqueados.

**Foi o teste com faixas privadas que revelou o problema.** Registro a correção
da minha própria conclusão.
