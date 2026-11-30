# Fontes de dados — ONS MCP e CCEE CKAN

Integração automatizada e auditável das fontes públicas. A descoberta é feita
por API: **nenhum `resource_id`, nome de dataset ou ano fica fixo em código**.

---

## 1. ONS — MCP Streamable HTTP (TIAGO Dados Abertos)

### Endpoint e protocolo

| Item | Valor verificado |
|---|---|
| Endpoint | `https://mcp.dados.tiago.ons.org.br/` |
| Transporte | HTTP POST, JSON-RPC 2.0 |
| `Accept` | `application/json, text/event-stream` |
| Protocolo | `2024-11-05` |
| Autenticação | **nenhuma** (público) |
| Servidor | `MCP TIAGO Dados Abertos - ONS v1.0.1` |

### Tools (schema lido de `tools/list`, não presumido)

| Tool | Argumentos |
|---|---|
| `listar_datasets` | `orgao?` |
| `buscar_dataset` | **`tema`** (obrigatório), `orgao?` |
| `descrever_dataset` | `nome_dataset` (obrigatório) |
| `executar_sql` | `sql_query` (obrigatório), `limit?`, `offset?` |

> **O argumento é `tema`, não `termo`.** Descoberto ao receber `validation error`
> do próprio servidor na primeira chamada. Este é o motivo de o cliente ler
> `tools/list` antes de montar qualquer requisição.

### Fluxo obrigatório implementado

```
buscar_dataset(tema)  →  descrever_dataset(nome)  →  montar SQL  →  executar_sql
```

Nenhum SQL é montado sem ler o contrato antes. O contrato informa tipos,
unidades, `CAST` necessário e padrões SQL prontos.

### Paginação

`executar_sql` devolve rodapé:

```
*[Paginacao: exibindo 1-5 | has_more=True | next_offset=5]*
```

O cliente lê `has_more` e `next_offset` e itera até `has_more=False`. Detecta
estagnação: se `next_offset` não avançar, **aborta** em vez de duplicar.

### Proveniência (obrigatória)

Cada resposta traz dois blocos capturados pelo cliente:

````
```result-schema
{"query_id": "q_...", "datasets": [...], "columns": [{... "unit": "R$/MWh"}]}
```

```tiago-dados-abertos-sources
{"sources": [{"dataset": "cmo-semi-horario", "portal_url": "https://dados.ons.org.br/dataset/cmo-semi-horario"}]}
```
````

Resultado **sem** esses blocos é **recusado** — sem proveniência não há auditoria.

### Datasets descobertos (filtro de relevância)

A descoberta traz até 10 resultados por tema, incluindo datasets só
marginalmente relacionados. O filtro `_interessa` mantém apenas constrained-off
eólico e CMO:

```
restricao_coff_eolica_usi          constrained-off por conjunto
coff_eolica_usi_intrasemihora      detalhamento intra-semi-horário
restricao_coff_eolica_detail       detalhamento por usina
cmo-semi-horario                   CMO semi-horário
cmo-semanal                        CMO semanal
```

Excluídos: fotovoltaica (outro agregado), carga, capacidade, CVU, ENA,
importação.

### Consulta real verificada

```sql
SELECT id_subsistema, din_instante, TRY_CAST(val_cmo AS DOUBLE) AS cmo
FROM read_parquet('s3://ons-aws-prod-opendata/dataset/cmo_tm/*.parquet',
                  union_by_name=true)
WHERE din_instante >= '2025-09-01' AND din_instante < '2025-09-01 04:00:00'
ORDER BY din_instante, id_subsistema
```

Resultado: **4 páginas, 32 linhas** (8 intervalos × 4 subsistemas), proveniência
capturada, unidade `R$/MWh`. `TRY_CAST` é obrigatório porque `val_cmo` é VARCHAR
no Parquet — o contrato avisa disso.

---

## 2. CCEE — Dados Abertos (API pública CKAN)

### Endpoints

```
GET /api/3/action/package_search?q=<termo>
GET /api/3/action/package_show?id=<dataset>
GET /api/3/action/datastore_search?resource_id=<id>&limit=&offset=
GET <url do resource>          # fallback CSV, URL exata do catálogo
```

### Por que não copiar a biblioteca de referência

A biblioteca `Dados-Abertos-Setor-Eletrico-Brasileiro` usa `package_show` +
`datastore_search` assumindo que todo resource tem Datastore, e **converte erro
em lista vazia**. Isso classifica falha como ausência de dados — o pior erro
possível num produto de auditoria.

Aqui cada falha tem estado próprio, e há fallback explícito para o CSV.

### Resources descobertos (2021–2026 + histórico)

Descoberta real em 27/11/2026:

| Resource | Formato | Datastore | Registros |
|---|---|---|---|
| `pld_historico_semanal_2001_2020` | CSV | ativo | 12.312 |
| `pld_horario_2021` | CSV | ativo | 35.040 |
| `pld_horario_2022` | CSV | ativo | 35.040 |
| `pld_horario_2023` | CSV | ativo | 35.040 |
| `pld_horario_2024` | CSV | ativo | 35.136 |
| `pld_horario_2025` | CSV | ativo | 35.040 |
| `pld_horario_2026` | CSV | ativo | 31.776 |

Licença: **Creative Commons Attribution 4.0**.
Um ano novo publicado passa a ser descoberto **sem alteração de código**.

### Schema real (verificado nos dados, não presumido)

| Coluna | Conteúdo real |
|---|---|
| `MES_REFERENCIA` | `AAAAMM` (ex.: `202611`) |
| `SUBMERCADO` | `SUDESTE`/`SUL`/`NORDESTE`/`NORTE` |
| `PERIODO_COMERCIALIZACAO` | inteiro sequencial |
| `DIA` | **apenas o número do dia** (`27`, não `27/11/2026`) |
| `HORA` | inteiro 0..23 |
| `PLD_HORA` | decimal, R$/MWh |

> **Divergência com a documentação.** O dicionário sugere `DIA` como
> `DD/MM/AAAA`. Os dados reais, em **todos** os anos de 2021 a 2026 e no
> histórico, trazem apenas o número do dia; o mês/ano vêm de `MES_REFERENCIA`.
> O parser aceita os dois formatos, mas o caminho real é o numérico.

### Dois bugs reais encontrados com dados de produção

**1. `HORA=0` era descartada.** O código fazia `str(valor or "")`. Em Python,
`0 or ""` devolve `""` — zero é falsy. Todo registro de meia-noite virava
"HORA vazia" e era rejeitado: **4,2% das linhas**. Corrigido com `_texto()`, que
preserva zero.

**2. CSV e Datastore divergiriam.** Eram dois caminhos de parsing separados.
Unificados em `parse_registros_pld`, usado pelos dois — assim não há como um
aceitar o que o outro rejeita. Verificado: 2.000/2.000 preços idênticos entre
os caminhos.

### Ingestão real executada

| Ano | Registros | Rejeitados | Período | Preço min/max |
|---|---|---|---|---|
| 2025 | 35.040 | 0 | 01/01 – 31/12/2025 | R$ 58,60 – 1.421,87 |
| 2026 | 31.776 | 0 | 01/01 – 27/11/2026 | R$ 57,31 – 1.611,04 |

Caminho: `datastore`. Submercados: N, NE, S, SE. `origem=REAL`,
`tipo_preco=PLD`, `unidade=BRL/MWh`, `duracao=1h`.

---

## 3. Estados de fonte

Oito estados. Colapsar tudo em `disponivel=False` impede distinguir "o portal
nos bloqueia" de "a fonte está fora" de "o contrato mudou" — e cada um exige
ação diferente do operador.

| Estado | Significado |
|---|---|
| `AVAILABLE` | Responde e o schema confere |
| `DEGRADED` | Responde, com aviso (latência, página parcial) |
| `BLOCKED_AUTH` | Exige credencial, ou nega acesso (401/403) |
| `NETWORK_ERROR` | DNS, timeout, TLS, conexão recusada |
| `SCHEMA_CHANGED` | Responde, mas as colunas mudaram |
| `STALE` | Responde e o schema confere, mas os dados pararam |
| `NOT_CONFIGURED` | Nunca verificada |
| `UNAVAILABLE` | Sem endpoint externo (sintético) |

Persistidos em `source.estado` + histórico em `source_check` +
catálogo em `source_resource` (migration 0013).

---

## 4. Freshness

**`metadata_modified` não é data do dado.** O portal CCEE anunciava atualização
em 26/11/2026 enquanto o resource 2026 tinha registros até 09/06/2026. O
`frescor()` mede `MAX(inicio)` das observações — a data real do dado.

Valores negativos de `horas_desde_ultimo_dado` são legítimos: o PLD horário é
publicado para o dia inteiro, então o último registro pode estar algumas horas
no futuro.

---

## 5. CLI

```bash
python -m app.cli_fontes fontes-discover [--fonte CCEE|ONS]
python -m app.cli_fontes fontes-check [--fonte CCEE|ONS]
python -m app.cli_fontes fontes-status
python -m app.cli_fontes ingerir-ccee-pld --desde 2026 [--ate 2026] [--limite N] [--csv]
python -m app.cli_fontes ingerir-ons-mcp --desde 2025-09-01 [--ate 2025-09-02]
python -m app.cli_fontes frescor
```

Nenhuma ingestão roda no startup do FastAPI. Tudo é comando explícito.

## 6. API

```
GET  /api/v1/sources/health            estado medido de cada fonte
GET  /api/v1/sources/status            idem (compatibilidade)
POST /api/v1/sources/check             executa verificação (ANALYST)
POST /api/v1/sources/discover          descobre catálogo (ANALYST)
GET  /api/v1/sources/{fonte}/resources recursos já descobertos
```

---

## 7. CCEE Plataforma de Integração (opcional, não implementada)

Distinta de Dados Abertos CKAN. Destinada a **agentes aderidos**, exige
certificado digital e cadastro.

A collection oficial (`devccee/postman-collections`) documenta o serviço SOAP
`PLDBSv1`:

- produção: `https://servicos.ccee.org.br:443/ws/prec/PLDBSv1`
- piloto: `https://piloto-servicos.ccee.org.br:443/ws/prec/PLDBSv1`
- autenticação: UsernameToken + mTLS com certificado previamente cadastrado

**Não implementado.** Requer adesão à CCEE, certificado digital e perfil de
agente — nenhum disponível neste ambiente. Também **não universalizamos OAuth**:
a documentação REST/OAuth cobre outros serviços (ex.: coleta IVV), não prova que
`PLDBSv1` use o mesmo fluxo.

A ausência dessa credencial **não bloqueia** o adaptador público CKAN.

---

## 8. Bloqueio de borda observado

Em 27/11/2026, por volta de 08:35 BRT, o portal CCEE respondeu **HTTP 403** com
HTML (não JSON) para requisições automatizadas — verificado em PowerShell,
`curl.exe` e `httpx`, com e sem User-Agent de navegador. DNS resolvia e TCP 443
conectava: era bloqueio de borda (Akamai), não indisponibilidade da fonte.

Cerca de uma hora depois, as mesmas chamadas passaram a responder **200**. O
cliente trata 403 como `BLOCKED_AUTH` com motivo explícito e reconhece HTML como
bloqueio — nunca como "sem dados".

---

## 9. Configuração

Nenhuma variável obrigatória: ambas as fontes são públicas.

```bash
# Opcional — endpoint alternativo do MCP
FLEXCURTAIL_ONS_MCP_URL=https://mcp.dados.tiago.ons.org.br/
```

Sem segredos, sem certificados, sem tokens. A CCEE Plataforma de Integração
(exigiria certificado) não está implementada.
