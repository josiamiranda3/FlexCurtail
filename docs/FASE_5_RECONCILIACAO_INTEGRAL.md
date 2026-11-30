# Fase 5 — Reconciliação integral de setembro/2025

**Data:** 27–28/11/2026 · **Banco:** `flexcurtail_fase2` (isolado)

---

## Resumo executivo

| Critério | Resultado | Estado |
|---|---|---|
| Cobertura integral | **222.096 / 222.096 (100%)** | **PASS** |
| Correção dos vereditos | 0 violações de coerência | **PASS** |
| Cinco evidências | 1.110.480 (222.096 × 5) | **PASS** |
| Rastreabilidade | 222.096/222.096 com hash do artefato | **PASS** |
| Idempotência | 0 novas, 7.392 atualizadas | **PASS** |
| Cadeia de auditoria | 0 elos quebrados | **PASS** |
| Estabilidade em escala | 23,9 eventos/s em 2h34 | **PASS** |
| Recuperação HTTP | 6 casos, todos 200 | **PASS** |
| Banco original | intacto, hash idêntico | **PASS** |
| Regressão | 631 testes, E2E 54/54 | **PASS** |

**A meta de 222.096 eventos avaliados foi atingida exatamente.** A estimativa de
24 eventos/s foi confirmada por medição: **23,9 eventos/s**.

---

## 1. Escopo e ambiente

| Item | Valor |
|---|---|
| Período | `[2025-09-01T00:00:00Z, 2025-10-01T00:00:00Z)` |
| Semântica | semiaberta — inclui início, exclui fim |
| Volume inventariado | 222.096 eventos |
| Fonte | ONS (restrição eólico constrained-off + CMO semihorário) |
| Banco | `flexcurtail_fase2` |
| PostgreSQL | 16.2, porta 59239 |

### Confirmação de identidade — por consulta, não por nome

| Verificação | Resultado |
|---|---|
| `FLEXCURTAIL_DATABASE_URL` contém `flexcurtail_fase2` | **PASS** |
| `current_database()` == `flexcurtail_fase2` | **PASS** |
| `inet_server_port()` == 59239 | **PASS** |
| Original tem 7.546 reconciliações · isolado tinha 22.224 | **distintos** |

---

## 2. Backup e integridade inicial

| Item | Valor |
|---|---|
| Arquivo | `flexcurtail-fase2-antes-fase5-20261128-015830.dump` |
| Tamanho | **15.008.245 bytes (14,31 MB)** |
| SHA-256 | `4f018021d8ebadf3072f2924843f4942d03d35575529012a1844c78e57ea06de` |
| Integridade | `pg_restore --list` → 137 linhas de índice |

### Contagens iniciais

| Tabela | Antes |
|---|---|
| `event` | 222.096 |
| `price_observation` | 101.664 |
| `reconciliation` | 22.224 |
| `evidence_association` | 111.120 |
| `raw_artifact` | 3 |
| `ingestion` | 7 |
| `execution` | 4 |
| `audit_event` | 19 |
| `scenario` | 1 |
| `calculation` | 1 |
| `calculation_memory` | 1 |

**Hash inicial da cadeia:** `e68fd59d63a0987a02f7c227eef138d0…` · `last_sequencia = 19`

---

## 3. Total inventariado

| Verificação | Medida |
|---|---|
| Eventos no período `[01/09, 01/10)` | **222.096** |
| Eventos na base inteira | **222.096** |
| Eventos exatamente em 01/10 00:00 (excluídos) | **0** |
| Base == período? | **Sim** — sem eventos fora do mês |

### Disponibilidade de CMO

| Medida | Valor |
|---|---|
| CMO no período | **5.760** observações |
| Pares evento+CMO (mesmo instante e subsistema) | **222.096** |
| Cobertura | **222.096 / 222.096 (100%)** |

> **Nota:** 5.760 CMO para 222.096 eventos porque cada CMO é compartilhado por
> todos os eventos daquele subsistema naquele instante. A cobertura vem da
> cardinalidade dos pares, não da contagem de preços.

---

## 4. Estratégia de processamento

### Por que em lotes

O endpoint `POST /reconciliations/run` impõe `LIMITE_DIAS_RECONCILIACAO = 31`. O
mês tem 30 dias, então **caberia em uma chamada**. Dividi em 4 lotes por duas
razões operacionais:

1. **Progresso observável** — uma execução de 2h34 sem marcos é indistinguível de
   travamento.
2. **Recuperação** — se um lote falhasse, o estado até ali estaria persistido.

### Os lotes

| Lote | Intervalo | Dias | Eventos |
|---|---|---|---|
| 1 | `[01/09, 09/09)` | 8 | 59.424 |
| 2 | `[09/09, 17/09)` | 8 | 59.184 |
| 3 | `[17/09, 25/09)` | 8 | 59.136 |
| 4 | `[25/09, 01/10)` | 6 | 44.352 |
| | **Soma** | **30** | **222.096** |

**Contiguidade verificada:** soma dos lotes == total do período. Sem lacuna, sem
sobreposição — a semântica semiaberta garante que `[a,b)` + `[b,c)` = `[a,c)`.

---

## 5. Resultados por lote

| Lote | Avaliados | Persistidas | Atualizadas | ASSOCIATED | INSUFFICIENT | Tempo | ms/evento |
|---|---|---|---|---|---|---|---|
| 1 | 59.424 | 37.200 | **22.224** | 44.850 | 14.574 | 6.866,7 s | **115,55** |
| 2 | 59.184 | 59.184 | 0 | 42.403 | 16.781 | 907,1 s | **15,33** |
| 3 | 59.136 | 59.136 | 0 | 42.639 | 16.497 | 920,2 s | **15,56** |
| 4 | 44.352 | 44.352 | 0 | 36.175 | 8.177 | 581,1 s | **13,10** |
| **Total** | **222.096** | **199.872** | **22.224** | **166.067** | **56.029** | **9.275,1 s** | **41,76** |

### O achado de desempenho mais importante da fase

**O lote 1 foi 7,6× mais lento que o lote 2**, com volume praticamente idêntico
(59.424 vs 59.184 eventos).

| | Lote 1 | Lote 2 |
|---|---|---|
| Eventos | 59.424 | 59.184 |
| **Atualizadas** | **22.224** | **0** |
| ms/evento | **115,55** | **15,33** |

**A causa é o caminho UPDATE.** O lote 1 inclui 01–03/09, que já haviam sido
reconciliados na Fase 4 (22.224 associações). Nesses casos o motor executa
`UPDATE` + `DELETE` 5 evidências + `INSERT` 5 evidências. Nos lotes 2–4 é só
`INSERT`.

**Isso confirma empiricamente**, em produção e em escala, a causa identificada
na Fase 3 por microbenchmark: reescrever evidências é ~6–7× mais caro que
inserir.

> Não é defeito de correção — os vereditos estão corretos em ambos. É custo de
> atualização. A otimização é da Fase 6, conforme o limite desta autorização.

---

## 6. Cobertura integral

| Verificação | Medida | Estado |
|---|---|---|
| Eventos no período | 222.096 | — |
| Eventos com resultado | **222.096** | **PASS** |
| Eventos sem resultado | **0** | **PASS** |
| Cobertura | **100,00%** | **PASS** |
| Associações fora do período | **0** | **PASS** |
| Soma dos vereditos == cobertura | 222.096 == 222.096 | **PASS** |

**Nenhuma diferença a explicar.** A meta foi atingida exatamente.

---

## 7. Distribuição dos vereditos

| Veredito | Quantidade | % |
|---|---|---|
| `ASSOCIATED` | **166.067** | 74,77% |
| `INSUFFICIENT_INFORMATION` | **56.029** | 25,23% |
| `NO_MATCH` | 0 | — |
| `INCOMPATIBLE` | 0 | — |
| `SYNTHETIC` | 0 | — |

### Por que 25% não são associados

A causa é verificável: **56.029 eventos têm `energia_restringida_mwh = 0`**, o
que faz a evidência `DATA` falhar por dado insuficiente.

| Evidência DATA | Quantidade |
|---|---|
| `PASS` | 165.448 |
| `WARN` | 619 |
| **`FAIL`** | **56.029** |

`56.029 FAIL == 56.029 INSUFFICIENT_INFORMATION`. A correspondência é exata.

**Não alterei regra de negócio para aumentar a taxa de associação.** Energia zero
significa que a restrição foi registrada mas resultou em zero MWh não gerados —
não há base para valorar.

### Sobre os 619 `WARN`

São **preços negativos** — válidos por regra (C1), sinalizados com atenção e
confiança `MEDIUM`. Confirmado: **271 CMO negativos** preservados em
`price_observation` (a diferença 619 vs 271 vem de eventos compartilhando o mesmo
preço negativo).

---

## 8. Evidências

| Verificação | Medida | Estado |
|---|---|---|
| Total de evidências | **1.110.480** | — |
| Esperado (222.096 × 5) | 1.110.480 | **PASS** |
| Associações com exatamente 5 | 222.096 / 222.096 | **PASS** |
| Associações fora do padrão | **0** | **PASS** |
| Duplicata (associação + tipo) | **0** | **PASS** |

### Por tipo e resultado

| Tipo | PASS | WARN | FAIL |
|---|---|---|---|
| `IDENTIFIER` | 222.096 | 0 | 0 |
| `PERIOD` | 222.096 | 0 | 0 |
| `UNIT` | 222.096 | 0 | 0 |
| `SEMANTICS` | 222.096 | 0 | 0 |
| `DATA` | 165.448 | 619 | **56.029** |

As quatro evidências estruturais passaram em **100%** dos casos. A única variação
está em `DATA`, e é explicada pela energia.

---

## 9. Auditoria

| Verificação | Medida | Estado |
|---|---|---|
| `audit_event` | **23** | — |
| `last_sequencia` | **23** | **PASS** (coerente) |
| Elos quebrados | **0** | **PASS** |
| Hash final | `5784efe20735305d25c04b2a465a486c…` | — |

### Evolução da cadeia

`19 → 23` — quatro eventos, um por lote. Cada execução é um fato auditado, com
`parametros.de` e `parametros.ate` registrados no `execution` correspondente.

### Rastreabilidade

| Verificação | Medida | Estado |
|---|---|---|
| Eventos com `hash_artefato` | **222.096 / 222.096** | **PASS** |
| Artefatos distintos | 3 (CMO, restrição, PLD) | — |
| Hash do artefato de restrição | `2e4faf78d0808a9b…` (49.348.964 bytes) | — |

Todos os 222.096 eventos apontam para o mesmo artefato de origem, com SHA-256
verificável.

---

## 10. Idempotência

Testada sobre **amostra de 1 dia** (15/09), não sobre o mês inteiro — conforme a
instrução de não repetir o processamento mensal para testar idempotência.

| Verificação | Antes | Depois | Estado |
|---|---|---|---|
| `reconciliation` | 222.096 | **222.096** | **PASS** |
| `evidence_association` | 1.110.480 | **1.110.480** | **PASS** |
| `audit_event` | 23 | **24** | **PASS** (+1 por execução) |
| `last_sequencia` | 23 | **24** | **PASS** (coerente) |

| Verificação | Resultado | Estado |
|---|---|---|
| Novas associações | **0** | **PASS** |
| Atualizadas | **7.392 de 7.392** | **PASS** |
| Duplicidades | **0** | **PASS** |
| 5 evidências preservadas | **0 fora do padrão** | **PASS** |
| Cadeia íntegra | **0 elos quebrados** | **PASS** |
| Artefatos reutilizados | **3** (não duplicados) | **PASS** |

### Estabilidade do conteúdo

Caso `AS-0001001692aa4969`:

| | Veredito | Confiança |
|---|---|---|
| Antes | `ASSOCIATED` | `HIGH` |
| Depois | `ASSOCIATED` | `HIGH` |

Veredito e confiança **estáveis** após reexecução.

Tempo da reexecução de 1 dia: **702,4 s** (95,0 ms/evento) — consistente com o
lote 1, confirmando que o caminho UPDATE é o fator dominante.

---

## 11. Recuperação HTTP

Testado contra backend em `:8010` apontando para o banco isolado.

### Verificação de que a API serve o banco correto

```
total via API          : 222,096
total no banco isolado : 222,096
OK — API serve o banco isolado
```

### Casos consultados

| Caso | ID | Posição na listagem | Status | Evidências |
|---|---|---|---|---|
| Primeira parte do período | `AS-929d30f4f9b040ef` | **222.025** | **200** | 5 |
| Posição intermediária | `AS-51b95310aa2b4b37` | **111.052** | **200** | 5 |
| Próximo do final | `AS-2aea220cbed74238` | **63** | **200** | 5 |
| Com cinco evidências | `AS-0000914b98bc4fa2` | 62.305 | **200** | 5 |
| Veredito `ASSOCIATED` | `AS-dab0c9eb9c3f431f` | 157.943 | **200** | 5 |
| Veredito `INSUFFICIENT` | `AS-cba36b6c19734e5f` | 157.873 | **200** | 5 |
| Identificador inexistente | `AS-NAOEXISTE…` | — | **404** | — |

**A associação na posição 222.025 — a última da ordenação — retornou 200.** Antes
da correção da Fase 3, qualquer posição acima de 500 retornava 404.

Latência: **15–47 ms** por consulta.

---

## 12. Desempenho

| Métrica | Medida |
|---|---|
| Tempo total | **9.275,1 s = 154,6 min (2h34min36s)** |
| Eventos avaliados | 222.096 |
| **Eventos/segundo** | **23,9** |
| **ms por evento (média)** | **41,76** |
| Associações persistidas | 199.872 |
| Associações atualizadas | 22.224 |
| Evidências escritas | 1.110.480 |

### Por lote

| Lote | Tempo | ms/evento | Caminho |
|---|---|---|---|
| 1 | 6.866,7 s | 115,55 | UPDATE (22.224) + INSERT (37.200) |
| 2 | 907,1 s | 15,33 | só INSERT |
| 3 | 920,2 s | 15,56 | só INSERT |
| 4 | 581,1 s | 13,10 | só INSERT |

### Memória

| Momento | Uso |
|---|---|
| Lote 1 (pico) | **574 MB** |
| Lote 2–4 | 118–240 MB |

O pico no lote 1 reflete o acúmulo de associações + evidências na unidade de
trabalho antes do commit. Cada lote é uma transação só.

### Gargalos identificados (para a Fase 6)

1. **Caminho UPDATE** — 7,6× mais caro que INSERT (medido em escala).
2. **Reescrita incondicional de evidências** — 5 DELETE + 5 INSERT por associação,
   mesmo quando nada mudou.
3. **Uma transação por lote** — acúmulo de memória proporcional ao lote.
4. **N+1 na busca de candidatos** — 1 consulta por evento (medido na Fase 3:
   4,07 consultas/evento no total).

Nenhuma otimização aplicada, conforme o limite desta autorização.

---

## 13. Comparação com a estimativa

| Item | Estimativa (Fase 4) | Medido (Fase 5) | Diferença |
|---|---|---|---|
| Eventos/segundo | 24 | **23,9** | **−0,4%** |
| Tempo total | 2h34min | **2h34min36s** | **+0,4%** |
| Eventos | 222.096 | **222.096** | exato |

**A estimativa estava correta dentro de 0,4%.** Foi derivada da taxa medida na
amostra de 3 dias (24 ev/s) e se sustentou em escala 30× maior.

### Mas a distribuição interna divergiu

A estimativa supunha taxa uniforme. A realidade mostrou **duas taxas**:

| Caminho | ms/evento | Ocorrências |
|---|---|---|
| INSERT | 13–16 | 199.872 (90%) |
| UPDATE | 115 | 22.224 (10%) |

O total coincidiu porque a média ponderada caiu perto de 24 ev/s. **A estimativa
acertou o total por compensação, não porque o modelo estivesse certo.** Registro
isso porque uma execução iniciando com mais dados prévios seria bem mais lenta
que a previsão.

---

## 14. Integridade do banco original

### Antes da Fase 5

`event=222.096` · `price_observation=101.664` · `reconciliation=7.546` ·
`scenario=2` · `calculation=2` · `audit_event=20` · hash `9c146e0cdf9a413d…`

### Depois de toda a Fase 5

| Grandeza | Antes | Depois | Estado |
|---|---|---|---|
| `event` | 222.096 | **222.096** | **INTACTO** |
| `price_observation` | 101.664 | **101.664** | **INTACTO** |
| `reconciliation` | 7.546 | **7.546** | **INTACTO** |
| `scenario` | 2 | **2** | **INTACTO** |
| `calculation` | 2 | **2** | **INTACTO** |
| `audit_event` | 20 | **20** | **INTACTO** |
| Hash da cadeia | `9c146e0cdf9a413d…` | `9c146e0cdf9a413d…` | **IDÊNTICO** |

**Todas as escritas ocorreram em `flexcurtail_fase2`.** O hash da cadeia do
original não mudou — prova criptográfica de que nenhum evento de auditoria foi
gravado nele.

Os registros E2E anteriores (2 cenários, 2 cálculos, seq 19–20) permanecem
intactos, não removidos.

---

## 15. Testes de regressão

| Suíte | Resultado |
|---|---|
| Backend completo | **631 passed** |
| Ruff | **All checks passed** |
| Mypy | **Success, 50 arquivos** |
| Frontend typecheck | **PASS** |
| Frontend build | **PASS** — 274,51 kB / 76,78 kB gz |
| E2E (`scripts/e2e-isolado.ps1`) | **54/54 PASS** |
| API — operações | **38** |

### Confirmação de que os testes não tocaram o original

Após a suíte completa (que inclui `alembic downgrade base`), o original
permaneceu em `222096 / 7546 / 2 / 2 / 20` com hash `9c146e0c…`.

O E2E rodou pelo script isolado: 54/54, original intacto, `exit=0`.

### Achado durante a regressão

O E2E falhou inicialmente **44/49** porque o banco isolado havia sido resetado
pelos testes de migração e, ao restaurá-lo do backup da Fase 5, faltavam o
usuário `demo@flexcurtail.test` e os dados de PLD. Corrigido restaurando o dump
correto e recriando o usuário.

**Isso é fragilidade do processo de teste, não do produto:** o isolado precisa ser
restaurado entre a suíte de backend e o E2E. Documentado como pendência.

---

## 16. Pendências identificadas

| # | Pendência | Impacto | Bloqueia? |
|---|---|---|---|
| 1 | Caminho UPDATE 7,6× mais lento | Reexecuções caras | Não — Fase 6 |
| 2 | Reescrita incondicional de evidências | ~40 s por execução de 1 dia | Não — Fase 6 |
| 3 | Uma transação por lote (pico 574 MB) | Lotes grandes acumulam memória | Não |
| 4 | N+1 na busca de candidatos | 4,07 consultas/evento | Não — Fase 6 |
| 5 | Isolado precisa ser restaurado entre etapas | E2E falha sem isso | Não — processual |
| 6 | `descricao_restricao` devolve código, não texto | UI mostra código | Não |
| 7 | 56.029 eventos com energia 0 | 25% em `INSUFFICIENT` | Não — dado real |
| 8 | PLD 2025 não ingerido | Teste evento×PLD impossível | Sim, para essa análise |
| 9 | Granularidade PLD 60min × evento 30min | Agregação exigiria decisão | Sim — decisão de negócio |

---

## Classificação

| Critério | Estado |
|---|---|
| Todo o período processado | **PASS** — 4/4 lotes |
| Todos os eventos elegíveis avaliados | **PASS** — 222.096/222.096 |
| Evidências íntegras | **PASS** — 5 por associação, 0 desvio |
| Sem duplicidades indevidas | **PASS** — 0 em três verificações |
| Auditoria íntegra | **PASS** — 0 elos quebrados |
| API recupera as reconciliações | **PASS** — até posição 222.025 |
| Banco original intacto | **PASS** — hash idêntico |
| Testes de regressão | **PASS** — 631 + E2E 54/54 |
| Idempotência | **PASS** |
| Cálculo de ressarcimento oficial | **NOT TESTED** (fora de escopo) |
| Otimização de desempenho | **NOT TESTED** (Fase 6) |

# `PASS`

---

## Números efetivamente medidos

```
Período processado     [2025-09-01, 2025-10-01)
Eventos avaliados      222.096 / 222.096  (100,00%)
Lotes                  4 (contíguos, sem sobreposição)
Tempo total            9.275,1 s  (2h 34min 36s)
Taxa                   23,9 eventos/s   (estimativa era 24 — erro 0,4%)

ASSOCIATED             166.067   (74,77%)
INSUFFICIENT_INFO       56.029   (25,23%)  — todos com energia = 0
NO_MATCH                    0
INCOMPATIBLE                0
SYNTHETIC                   0

Associações            222.096
Evidências             1.110.480  (5 por associação, 0 desvio)
Auditoria              23 → 24 (1 por lote + 1 na reexecução)
Elos quebrados         0

Banco original         222096 / 7546 / 2 / 2 / 20  — INTACTO
Hash do original       9c146e0cdf9a413d…  — IDÊNTICO
```

---

## Aguardo autorização

Não iniciada a Fase 6. Não executado: PLD 2025, agregação de granularidade,
alteração de regras, otimização de desempenho, integrações complementares, IA,
deploy.

**Pronto para a Fase 6** com quatro gargalos documentados e quantificados.
