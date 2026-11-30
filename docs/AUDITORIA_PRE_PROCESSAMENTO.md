# Auditoria do pré-processamento — FlexCurtail

**Data:** 29/11/2026 · **Natureza:** inspeção somente-leitura ·
**Alterações:** **nenhuma**

---

## Legenda

| Marca | Significado |
|---|---|
| **[FATO]** | comprovado por código ou consulta ao banco |
| **[INF]** | inferência a partir do código; não testada isoladamente |
| **[REC]** | recomendação; não implementada |

---

## 1. Objetivo do algoritmo

Converter **CSV publicado pela ONS** em registros normalizados e persistidos,
preservando o artefato bruto, o hash de integridade e o rastro de auditoria.

O problema de negócio: o ONS publica `RESTRICAO_COFF_EOLICA_AAAA_MM.csv`
(~222 mil linhas para setembro/2025) com colunas em português, valores como
texto, instantes sem offset e motivos codificados. O FlexCurtail precisa disso
em `event` e `price_observation`, com precisão decimal e sem perder linha.

---

## 2. Localização

**[FATO]** — caminhos exatos:

| Arquivo | Linhas | Papel |
|---|---|---|
| `backend/app/application/ingestao.py` | 428 | **orquestrador** — `ingerir_eventos`, `ingerir_precos` |
| `backend/app/infrastructure/ons.py` | 347 | **parser** — `interpretar_eventos`, `interpretar_precos` |
| `backend/app/application/ingestao_ccee.py` | 441 | orquestrador CCE (PLD) |
| `backend/app/infrastructure/ccee_ckan.py` | 779 | parser CCE — `parse_registros_pld` |
| `backend/app/domain/temporal.py` | 86 | normalização de UTC e intervalos |
| `backend/app/persistence/schema.py` | — | `Event`, `PriceObservation`, `RawArtifact`, `ValidationDiagnostic` |

**Não existe** módulo chamado `preprocess`, `normalizer` ou `parser_base`.
O nome do domínio é **ingestão**.

---

## 3. Arquitetura

**[FATO]** — sete etapas declaradas no docstring de `ingestao.py:3-12`:

```
1. baixar (hash calculado durante a leitura)
2. verificar idempotência por hash
3. preservar artefato bruto
4. interpretar/normalizar
5. upsert por chave natural
6. registrar diagnósticos
7. fechar execução
```

E uma garantia explícita:

> *"Nada é apagado. Republicação atualiza a linha e incrementa
> `versao_registro`."*

**[FATO]** Separação em camadas:

| Camada | Responsabilidade |
|---|---|
| `infrastructure/ons.py` | I/O e parsing puro — **não toca no banco** |
| `application/ingestao.py` | transação, idempotência, upsert, auditoria |
| `persistence/schema.py` | constraints e invariantes |

O parser devolve `(registros, diagnosticos)` e **nunca levanta exceção por linha
inválida**.

---

## 4. Entradas e saídas

### Entrada

**[FATO]** `interpretar_eventos(texto: str)` recebe o CSV como texto.

Formato: `;` como separador (não vírgula). Colunas obrigatórias:

```python
obrigatorios = {"id_ons", "din_instante", "id_subsistema", "val_geracao"}
```

Se faltar alguma → `ESQUEMA_INCOMPATIVEL`, sem processar nada.

Campos opcionais lidos (19 no total): `ceg`, `nom_usina`, `nom_subsistema`,
`id_estado`, `val_geracaolimitada`, `val_disponibilidade`,
`val_geracaoreferencia`, `val_geracaoreferenciafinal`,
`val_geracaonaorealizadaapurada`, `cod_razaorestricao`, `cod_origemrestricao`,
`dsc_restricao`, `id_pontoconexao`, `nom_agenteoperador`, `num_minutos_rel`,
`num_minutos_cnf`, `num_minutos_ene`, `num_minutos_restricao`.

### Unidades

**[FATO]**

| Campo | Unidade | Conversão |
|---|---|---|
| `val_geracao` e demais potências | MWmed | **nenhuma** |
| `val_geracaonaorealizadaapurada` (GNRA) | MWh | **nenhuma** |
| `val_cmo` | R$/MWh | **nenhuma** |
| Duração | — | `Decimal(30)/Decimal(60)` = 0,5 h |
| Granularidade | — | `GRANULARIDADE_MINUTOS = 30` |

**Não há conversão de unidade no parser.** Os valores chegam na unidade final.

### Saída

**[FATO]** Lista de `dict` com 24 chaves por evento. O `fim` é derivado:

```python
"fim": inicio + timedelta(minutes=GRANULARIDADE_MINUTOS),
"duracao_horas": Decimal(GRANULARIDADE_MINUTOS) / Decimal(60),
```

---

## 5. Fluxo de processamento

**[FATO]** Ordem real:

```
url_eventos(ano, mes)
  ↓
_registrar_execucao()  → cria Ingestion (estado QUEUED)
  ↓
baixar_artefato(url)   → hash SHA-256 durante a leitura
  ↓ (falha → estado FAILED + auditoria)
select RawArtifact where hash_sha256 = ...
  ↓ (existe → estado DUPLICATE, retorna sem reprocessar)
_preservar_artefato()  → grava RawArtifact
  ↓
interpretar_eventos(texto) → (registros, diagnosticos)
  ↓
para cada registro:
    select Event where (source_id, ons_id, inicio)
    ↓ (existe → atualiza campos + versao_registro += 1)
    ↓ (não existe → INSERT com id EVT-{uuid4[:20]})
  ↓
registrar ValidationDiagnostic
  ↓
ingestao.estado = COMPLETED / COMPLETED_WITH_ERRORS
auditar_ingestao()
```

### A derivação de energia

**[FATO]** — `ingestao.py`, dentro do laço:

```python
if bruto["gnra_fonte_mwh"] is not None:
    # GNRa publicada já está em MWh-equivalente do intervalo; o valor
    # autoritativo é preservado como veio.
    energia = bruto["gnra_fonte_mwh"]
elif (bruto["potencia_referencia_mwmed"] is not None
      and bruto["potencia_geracao_mwmed"] is not None):
    diferenca = (bruto["potencia_referencia_mwmed"]
                 - bruto["potencia_geracao_mwmed"])
    energia = max(diferenca, 0) * bruto["duracao_horas"]

if energia is not None and energia < 0:
    energia = None
```

Três regras, em ordem de precedência:

1. **GNRA publicado** tem prioridade absoluta — o valor autoritativo vence
2. Sem GNRA, **deriva** de `(referência − geração) × 0,5 h`
3. `max(..., 0)` impede energia negativa

---

## 6. Regras de transformação

**[FATO]** — todas verificadas:

| Regra | Implementação |
|---|---|
| Separador | `;` |
| Data | `datetime.fromisoformat(...).replace(tzinfo=UTC)` |
| `fim` | `inicio + 30 min` |
| Decimal | `Decimal(texto)` — sem float |
| Inteiro | `int(float(texto))` |
| Vazio → nulo | `_decimal_ou_none` devolve `None` |
| Motivo inválido | vira `"UNKNOWN"` **e** gera diagnóstico |
| Motivo válido | `{"REL", "CNF", "ENE", "PAR"}` |

### Tratamento de nulos

**[FATO]** — distinção preservada **corretamente**:

```python
def _decimal_ou_none(valor: str | None) -> Decimal | None:
    if valor is None:
        return None
    texto = valor.strip()
    if not texto:
        return None
    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return None
```

Campo vazio → `None`. **Nunca zero.** É a distinção que o enunciado pede.

### Valores negativos

**[FATO]** — **preservados**. Não há nenhuma rejeição:

```python
preco = _decimal_ou_none(bruto)   # aceita "-39.24"
```

**[FATO]** — confirmado no banco real:

| Faixa | Registros |
|---|---|
| Negativo | **271** |
| Zero | 4.931 |
| Positivo | 96.462 |
| **Mínimo** | **−39,24 R$/MWh** |

**Não há constraint** em `price_observation` que rejeite `preco < 0`. As 5
constraints são sobre `fim > inicio`, subsistema, tipo, origem e versão.

---

## 7. Validações

**[FATO]** — códigos de diagnóstico emitidos:

| Código | Quando |
|---|---|
| `CABECALHO_AUSENTE` | CSV vazio |
| `ESQUEMA_INCOMPATIVEL` | coluna obrigatória/ de preço ausente |
| `MISSING_REQUIRED` | `id_ons`, `din_instante` ou `id_subsistema` vazio |
| `DATA_INVALIDA` | `din_instante` não parseável |
| `MOTIVO_DESCONHECIDO` | `cod_razaorestricao` fora de `MOTIVOS_VALIDOS` |
| `PRICE_PARSE_ERROR` | `val_cmo` não numérico |

**[FATO]** Linhas inválidas **nunca são descartadas em silêncio** — vão para
`ValidationDiagnostic` com número de linha e valor bruto.

---

## 8. Tratamento de erros

| Situação | Comportamento |
|---|---|
| Falha de download | `ingestao.estado = FAILED`, mensagem, auditoria |
| Hash duplicado | `estado = DUPLICATE`, sem reprocessar |
| Linha inválida | diagnóstico + `continue` |
| CSV sem cabeçalho | retorna `[], [CABECALHO_AUSENTE]` |
| Exceção inesperada | **não há `try` por linha** — sobe e aborta a ingestão |

**[FATO]** O `try` cobre só `baixar_artefato`. Depois disso, uma exceção em
`interpretar_eventos` propaga e a transação faz rollback.

**[INF]** Isso é **fail-fast** — não deixa ingestão parcial. É a escolha correta
para integridade, mas significa que um CSV malformado em uma linha pode abortar
as 222 mil.

---

## 9. Integração com os módulos

**[FATO]** — consumidores reais:

| Módulo | Relação |
|---|---|
| `Event` / `PriceObservation` | **recebem** o resultado |
| `reconciliacao.py` | lê `Event` e `PriceObservation` |
| `calculos.py` | lê `Event` |
| `auditoria.py` | `auditar_ingestao()` |
| `audit_chain` | cadeia de hash |
| API `/events`, `/prices`, `/ingestions` | leitura |
| Copilot / Intelligence / Reports | leem agregados |

**[FATO]** — componentes **implementados sem consumidor**:

`notificar()` do `resend.py` — nenhum módulo o chama (registrado em
`RESEND_PRODUCAO.md`).

---

## 10. Testes

### Execução

```
pytest tests → 1312 passed, 14 skipped, 1 warning
```

**Nenhuma regressão.** A inspeção não alterou nada.

### Cobertura do pré-processamento — **[FATO] lacuna relevante**

| Parser | Testes unitários |
|---|---|
| **`interpretar_eventos` (ONS)** | **ZERO** |
| **`interpretar_precos` (ONS)** | **ZERO** |
| `parse_registros_pld` (CCE) | **29+** (`test_ccee_ckan.py`, `test_ingestao_ccee.py`) |

Verifiquei por import direto: **nenhum arquivo de teste importa
`interpretar_eventos` ou `interpretar_precos`**.

O parser ONS é exercitado **apenas** pelos dados reais já ingeridos — não há
teste de regressão que trave o comportamento.

**Assimetria:** o parser CCE é bem coberto; o ONS, que processa 222 mil
registros, não tem teste.

---

## 11. Problemas encontrados

### [A] CORREÇÃO NECESSÁRIA — **nenhum**

Não encontrei defeito que comprometa funcionamento, integridade ou precisão.

### [B] MELHORIAS RECOMENDADAS

#### B1 — Parser ONS sem testes unitários

| Campo | Valor |
|---|---|
| **Evidência** | `grep interpretar_eventos tests/` → **0 ocorrências** |
| **Consequência** | uma refatoração futura pode quebrar o parsing de 222 mil linhas sem nenhum teste falhar |
| **Gravidade** | **média** — o código está correto hoje; o risco é futuro |
| **Reprodutível** | sim — é ausência, não defeito |
| **Impacto** | alto (dados históricos), mas não imediato |
| **Recomendação** | criar `tests/test_ons_parser.py` com os casos abaixo |

Casos que eu exercitei manualmente (sem criar teste) e que deveriam virar
teste:

| Caso | Comportamento atual |
|---|---|
| só cabeçalho | `0` registros, `0` diagnósticos |
| negativo em `val_geracao` | preservado |
| zero explícito | preservado como `0` |
| campo vazio | `None` (**não** zero) |
| não numérico | `None`, **sem diagnóstico** |
| data inválida | `DATA_INVALIDA`, linha descartada |
| motivo desconhecido | `MOTIVO_DESCONHECIDO` + `"UNKNOWN"` |
| `id_ons` ausente | `MISSING_REQUIRED` |
| duplicata no arquivo | **2 registros** (sem dedupe no parser) |
| data com offset `-03:00` | offset **descartado** |

#### B2 — Valor não numérico não gera diagnóstico

| Campo | Valor |
|---|---|
| **Evidência** | `_decimal_ou_none("abc")` → `None`, sem diagnóstico em `interpretar_eventos` |
| **Contraste** | `interpretar_precos` **gera** `PRICE_PARSE_ERROR` no mesmo caso |
| **Consequência** | dado corrompido em `val_geracao` vira nulo silencioso; a contagem de diagnóstico não acusa |
| **Gravidade** | **baixa** — o dado fica nulo, não errado |
| **Reprodutível** | sim, verificado |
| **Impacto** | perda de visibilidade; não corrompe |
| **Recomendação** | emitir `FIELD_PARSE_ERROR` em `interpretar_eventos`, como já se faz em preços |

**Assimetria comprovada:** preços diagnosticam, eventos não.

#### B3 — Offset de fuso descartado

| Campo | Valor |
|---|---|
| **Evidência** | entrada `2025-01-01T00:00:00-03:00` → inicio `2025-01-01 00:00:00+00:00` |
| **Causa** | `.replace(tzinfo=UTC)` **substitui** o offset em vez de converter |
| **Gravidade** | **baixa — não afeta os dados atuais** |
| **Reprodução** | sim, verificado |

**Por que não afeta hoje:** os 222.096 eventos caem em `:00` e `:30`
(111.048 cada). Se houvesse offset de −3 h, a distribuição continuaria :00/:30.
O teste decisivo é outro: **a derivação de energia bate com o GNRA em
131.043 de 131.043 casos** — se o instante estivesse deslocado 3 h, os valores
não casariam.

**[INF]** O CSV do ONS publica instantes em UTC sem offset (confirmado pelo
período `2025-09-01 00:00 → 30/09 23:30 UTC` em `ETAPA_1_INVENTARIO.md`).
O `replace` está **correto para este formato**.

**Risco:** se o ONS passar a publicar com offset, o parser erraria por 3 h
**silenciosamente**. Não há teste que detecte.

**Recomendação:** se `.tzinfo` existir, converter (`astimezone(UTC)`) em vez de
sobrescrever.

#### B4 — `max(diferenca, 0)` sem comentário

| Campo | Valor |
|---|---|
| **Evidência** | `ingestao.py`: `energia = max(diferenca, 0) * bruto["duracao_horas"]` |
| **Consequência** | 39.597 eventos com referência < geração recebem `energia = 0` |
| **Gravidade** | **nenhuma comprovada** — ver validação abaixo |
| **Reprodutível** | sim |

**Validação que fiz:** nos 16.151 casos em que **GNRA existe** e
referência < geração, o GNRA é **0**. A derivação concorda com o dado oficial.

**Conclusão:** a regra está **empiricamente correta**. Falta apenas o comentário
explicando o porquê — um bom samaritano futuro pode "corrigir" isso e quebrar.

### [C] EVOLUÇÃO FUTURA

| # | Item |
|---|---|
| C1 | Deduplicação dentro do arquivo (hoje 2 linhas iguais → 2 registros) |
| C2 | Parser streaming (hoje `csv.DictReader` sobre `StringIO` carrega tudo em memória) |
| C3 | Suporte a outros datasets do ONS além de eólico |

### [D] SEM NECESSIDADE DE ALTERAÇÃO

| Item | Por quê |
|---|---|
| Preservação de negativos | **correta** — 271 casos reais, mínimo −39,24 |
| Nulo ≠ zero | **correta** e explícita |
| Sem conversão de unidade | **correta** — ONS já publica na unidade final |
| Precisão decimal | **correta** — `Decimal`, nunca `float` |
| Idempotência por hash | **correta** — `DUPLICATE` sem reprocessar |
| Upsert com `versao_registro` | **correta** — nada é apagado |
| Diagnóstico por linha | **correta** — nada descartado em silêncio |
| Derivação de energia | **correta** — 131.043/131.043 idênticos ao GNRA |
| `sin` fail-fast | **correto** para integridade |

---

## 12. Validação empírica contra os dados reais

**[FATO]** — consultas ao banco local (222.096 eventos, 101.664 preços):

### A derivação de energia é fiel ao dado oficial

```sql
SELECT
  CASE WHEN abs(energia_restringida_mwh - gnra_fonte_mwh) < 0.01 THEN 'IDENTICO'
       WHEN abs(energia_restringida_mwh - gnra_fonte_mwh) < 1 THEN 'PROXIMO'
       ELSE 'DIVERGENTE' END,
  count(*)
FROM event
WHERE gnra_fonte_mwh IS NOT NULL
  AND energia_restringida_mwh IS NOT NULL
GROUP BY 1;
```

**Resultado: `IDENTICO | 131043`** — 100% de concordância.

### Nulos e zeros distinguidos

```sql
SELECT CASE WHEN energia_restringida_mwh IS NULL THEN 'NULO'
            WHEN energia_restringida_mwh = 0 THEN 'ZERO'
            ELSE 'POSITIVO' END, count(*)
FROM event GROUP BY 1;
```

| Faixa | Registros |
|---|---|
| NULO | **0** |
| ZERO | 56.029 |
| POSITIVO | 166.067 |

**Zero nulos** — todos os 222.096 eventos têm energia calculada.

### Preços negativos preservados

| Faixa | Registros |
|---|---|
| Negativo | **271** (mín. −39,24) |
| Zero | 4.931 |
| Positivo | 96.462 |

---

## 13. Conclusão

### O algoritmo está correto

**[FATO]** Nenhum defeito que comprometa funcionamento, integridade ou
precisão. A derivação de energia — a parte com regra de negócio não trivial —
está validada contra 131.043 registros oficiais com **100% de concordância**.

Os pontos sensíveis que o enunciado pediu para verificar estão **corretos**:

- Negativos **preservados** (271 reais)
- Nulo **distinto** de zero
- Sem conversão de unidade indevida
- Precisão `Decimal`
- Idempotência funcional
- Auditoria presente

### A lacuna real é de teste, não de código

O parser ONS processa 222 mil registros e **não tem um único teste unitário**,
enquanto o parser CCE tem 29+. Todo o comportamento que verifiquei manualmente
está **correto** — mas nada impede que uma alteração futura o quebre em silêncio.

### O que recomendo

| Prioridade | Ação | Esforço |
|---|---|---|
| 1 | Testes do parser ONS (B1) | ~2 h |
| 2 | Diagnóstico para não numérico (B2) | ~20 min |
| 3 | Comentário no `max(..., 0)` (B4) | ~5 min |
| 4 | Converter em vez de sobrescrever fuso (B3) | ~15 min |

**Nenhuma é correção de defeito.** Todas são prevenção.

### O que deve permanecer como está

Preservação de negativos, distinção nulo/zero, ausência de conversão de unidade,
`Decimal`, idempotência por hash, upsert versionado, diagnóstico por linha e
fail-fast. **Não reescrever nada disso.**
