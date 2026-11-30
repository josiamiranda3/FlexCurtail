# Fase 4 — Isolamento definitivo e revalidação da amostra

**Data:** 27/11/2026 · **Banco de teste:** `flexcurtail_fase2`

---

## Resumo executivo

| # | Item | Estado |
|---|---|---|
| 1 | Causa do direcionamento incorreto do E2E | **PASS** — identificada |
| 2 | Correção aplicada | **PASS** — script com URL explícita |
| 3 | Prova de isolamento | **PASS** — 0 escritas no original |
| 4 | Registros E2E anteriores | **PASS** — identificados, preservados |
| 5 | Testes automatizados | **PASS** — 631 testes, E2E 54/54 |
| 6 | Nova amostra (3 dias) | **PASS** — 22.224 eventos |
| 7 | Comparação com execução anterior | **PASS** — diferenças explicadas |
| 8 | Integridade do banco original | **PASS** — idêntico |

**A amostra mudou de 22.379 para 22.224 eventos.** A diferença de **155** é
exatamente o número de eventos às 00:00 de 04/09 que a correção temporal passou a
excluir. Não é regressão — é a correção funcionando.

---

## 1. Causa do direcionamento incorreto do E2E

### Como o E2E funciona

```
e2e.cjs  →  frontend:4300  →  proxy.conf.json  →  backend:8000  →  PostgreSQL
```

O `e2e.cjs` usa `FC_URL` (padrão `http://127.0.0.1:4300`). O `proxy.conf.json`
encaminha `/api` para `http://127.0.0.1:8000`. O backend lê a URL do banco do
**próprio ambiente de processo**.

### Onde a URL se perde

| Etapa | O que acontece |
|---|---|
| `.env` do backend | contém `postgresql+psycopg://usuario:senha@127.0.0.1:5432/flexcurtail` — **um placeholder** |
| `config.py` | `Settings` com `env_file=".env"`, mas **variável de ambiente tem precedência** |
| `uvicorn` iniciado | foi lançado ad-hoc, sem `FLEXCURTAIL_DATABASE_URL` explícita no comando |
| resultado | herdou a variável do shell de origem, que apontava para o **banco original** |

O `.env` não é a fonte real da URL — a variável de ambiente do processo é. É por
isso que auditar o arquivo não revela o problema.

### Fatores agravantes

1. **Não havia script orquestrador.** Backend e frontend eram iniciados
   manualmente, cada um herdando o ambiente de quem os lançou.
2. **`Start-Process -Environment`** só existe no PowerShell 7 — no 5.1 não há como
   passar ambiente ao filho diretamente, o que favorece o "deixa herdar".
3. **Nada verificava o alvo.** O E2E nunca perguntou qual banco estava servindo.

### Prova do direcionamento (medida antes da correção)

| Consulta ao servidor `:8000` | Resultado |
|---|---|
| `GET /api/v1/events` | `total=222096` |
| `GET /api/v1/reconciliations` | `total=7546` |
| `GET /api/v1/scenarios` | `total=2` |

222.096 eventos é a assinatura do banco **original** (o isolado estava resetado
pelos testes de migração naquele momento). Confirmado.

---

## 2. Correção aplicada

### Novo script: `scripts/e2e-isolado.ps1`

Cinco etapas, com verificação em vez de confiança:

| Etapa | O que faz |
|---|---|
| 1 | Sobe backend em **`:8010`** com `FLEXCURTAIL_DATABASE_URL` fixada **no mesmo processo** (`cmd /c set ... && python -m uvicorn`) |
| 2 | Gera proxy temporário apontando para `:8010` e sobe frontend em **`:4310`** |
| 3 | **Comprova**: compara `total` de eventos servidos pela API com `count(*)` do banco isolado. Se divergir, aborta |
| 4 | Roda o E2E contra `:4310` |
| 5 | Verifica que `scenario`, `calculation` e `audit_event` do **original** não mudaram |

### Decisões técnicas

**Definir a URL no mesmo processo que sobe o uvicorn.** Usar `set` via `cmd`
garante que a variável chega ao filho, independentemente de `.env` ou do ambiente
do shell.

**Portas dedicadas (8010/4310).** Não colidem com o ambiente de desenvolvimento
(8000/4300) e tornam impossível confundir qual servidor está atendendo.

**Abortar se o banco servido não for o isolado.** A etapa 3 é uma guarda real, não
um comentário.

### Duas falhas de implementação corrigidas no caminho

| Problema | Causa | Correção |
|---|---|---|
| `-Environment` não reconhecido | recurso do PowerShell 7; o ambiente usa 5.1 | `cmd /c set VAR=... &&` |
| Proxy rejeitado (`InvalidSymbol`) | `Set-Content -Encoding UTF8` grava **BOM** no PS 5.1 | `[System.IO.File]::WriteAllText` com `UTF8Encoding($false)` |

Ambas foram descobertas por execução, não por leitura.

---

## 3. Prova de isolamento

### Execução do E2E com o script corrigido

```
[3/5] comprovando qual banco o backend serve ...
      eventos servidos pelo backend de teste: 222096
      eventos no banco flexcurtail_fase2     : 222096
      OK - backend serve o banco isolado

[4/5] executando E2E ...
      RESULTADO E2E: 54/54 PASS

[5/5] verificando o banco original ...
      scenario    esperado=2 obtido=2
      calculation esperado=2 obtido=2
      audit_event esperado=20 obtido=20
      OK - banco original intacto

exit=0
```

### Onde as escritas foram parar

| Banco | scenario | calculation | audit_event |
|---|---|---|---|
| **Original** — antes | 2 | 2 | 20 |
| **Original** — depois | **2** | **2** | **20** |
| **Isolado** — antes | 1 | 1 | 18 |
| **Isolado** — depois | **2** | **2** | **20** |

O isolado recebeu exatamente **+1 cenário, +1 cálculo, +2 eventos de auditoria** —
as mesmas operações que antes vazavam. **O original não mudou em nenhum campo.**

### Prova adicional: a suíte de testes

A suíte completa (631 testes, incluindo `alembic downgrade base`) rodou apontando
para o isolado. O isolado foi reduzido a 3 eventos (schema recriado), e o
original permaneceu em `222096,7546,2,2,20`.

---

## 4. Registros E2E anteriores no banco original

Conforme instruído: **identificados e preservados, não removidos**.

### Cenários

| ID | Nome | Percentual | Associação | Autor | Criado em |
|---|---|---|---|---|---|
| `SC-57abd565e7ef4d74` | E2E 1795789667642 | 25,00 | `AS-915eb8145162454b` | `USR-46441a94396f485e` | 27/11 14:27:47 |
| `SC-b47e89c9fdbf4af1` | E2E 1795808370913 | 25,00 | `AS-915eb8145162454b` | `USR-46441a94396f485e` | 27/11 19:39:31 |

Ambos com snapshot: energia 8,886 MWh · preço 306,53 R$/MWh · valor 2.723,83.

### Cálculos

| ID | Cenário | Status | Referência | Alocado |
|---|---|---|---|---|
| `CALC-95c5b6be49c4455f` | `SC-57abd…` | HYPOTHETICAL | 2.723,83 | 680,96 |
| `CALC-b243f8204c854d68` | `SC-b47e8…` | HYPOTHETICAL | 2.723,83 | 680,96 |

### Eventos de auditoria

| Seq | Ação | Entidade | Autor | Quando |
|---|---|---|---|---|
| 19 | `CENARIO_CRIADO` | `scenario/SC-b47e89c9fdbf4af1` | `USR-46441a94396f485e` | 27/11 19:39:31 |
| 20 | `CALCULO_EXECUTADO` | `calculation/CALC-b243f8204c854d68` | `USR-46441a94396f485e` | 27/11 19:39:37 |

> Observação: os registros de seq 1–18 são anteriores aos testes E2E (incluem a
> execução de reconciliação original). Apenas 19 e 20 têm origem E2E inequívoca.

### Natureza do impacto

Nenhum dado de **ONS ou CCEE** foi alterado. Os registros são aditivos, de
domínio `HYPOTHETICAL`, com nome "E2E", e estão registrados na cadeia de
auditoria. Não afetam reconciliação, preços ou eventos.

---

## 5. Testes automatizados

| Suíte | Resultado |
|---|---|
| Backend completo | **631 passed** |
| Ruff | **All checks passed** |
| Mypy | **Success, 50 arquivos** |
| Frontend typecheck | **PASS** |
| Frontend build | **PASS** — 274,51 kB / 76,78 kB gz |
| E2E (isolado) | **54/54 PASS** |
| API — operações | **38** (inalterado) |

Autenticação, autorização, rate limiter e demais controles preservados — os testes
de segurança (`test_seguranca.py`, 25 testes) passaram sem alteração.

---

## 6. Nova amostra — 3 dias com `[início, fim)`

### Escopo

| Item | Valor |
|---|---|
| `de` | 2025-09-01 00:00 UTC (inclusivo) |
| `ate` | 2025-09-04 00:00 UTC (**exclusivo**) |
| Banco | `flexcurtail_fase2` |
| Execução | `REC-169187dc3453419c` |

### Limites temporais — medidos, não presumidos

| Medida | Valor |
|---|---|
| Eventos com `inicio >= 01/09` e `< 04/09` | **22.224** |
| Eventos **exatamente** em 04/09 00:00 (excluídos) | **155** |
| Eventos imediatamente antes (03/09 23:30, incluídos) | 155 |
| Eventos exatamente no início (01/09 00:00, incluídos) | 154 |
| Eventos de 04/09 inteiro (excluídos) | 7.440 |
| Total na base | 222.096 |

**A semântica é verificável nos dois sentidos:** há eventos no limite superior
para excluir (155), e eles foram excluídos.

### Resultado

| Medida | Valor |
|---|---|
| Eventos avaliados | **22.224** |
| Tempo | **915,31 s** (15 min 15 s) |
| ms por evento | **41,19** |
| Eventos/segundo | **24** |
| Persistidas (novas) | **14.678** |
| Atualizadas | 7.546 |

### Vereditos

| Veredito | Quantidade |
|---|---|
| `ASSOCIATED` | **17.496** |
| `INSUFFICIENT_INFORMATION` | **4.728** |
| `NO_MATCH` | 0 |
| `INCOMPATIBLE` | 0 |
| `SYNTHETIC` | 0 |

### Distribuição por dia

| Dia | `ASSOCIATED` | `INSUFFICIENT_INFORMATION` | Total |
|---|---|---|---|
| 01/09 | 5.520 | 1.872 | 7.392 |
| 02/09 | 6.024 | 1.368 | 7.392 |
| 03/09 | 5.952 | 1.488 | 7.440 |
| **04/09** | **—** | **—** | **0** |

**A linha de 04/09 desapareceu.** Na execução anterior (semântica inclusiva),
apareciam 114 `ASSOCIATED` e 41 `INSUFFICIENT_INFORMATION` em 04/09 00:00.

### Integridade

| Verificação | Resultado |
|---|---|
| Pares (evento, preço) duplicados | **0** |
| Eventos com mais de uma associação | **0** |
| Associações sem 5 evidências | **0** |
| `ASSOCIATED` com obrigatória `FAIL` | **0** |
| `INSUFFICIENT_INFORMATION` sem `FAIL`/`WARN` | **0** |
| Elos de auditoria quebrados | **0** |
| `audit_event` == `last_sequencia` | 19 == 19 |
| Associações fora do escopo (>= 04/09) | **0** |

`73.390 = 14.678 × 5` — exatamente 5 evidências por nova associação.

### Reprodutibilidade

O hash da cadeia avançou de `18 → 19` (um evento de auditoria por execução). A
reexecução da mesma janela produziria 0 novas e 22.224 atualizadas — comportamento
já comprovado na Fase 2/6.

---

## 7. Comparação com a execução anterior

### Diferenças quantitativas

| Métrica | Fase 2 (inclusiva) | Fase 4 (semiaberta) | Diferença |
|---|---|---|---|
| Eventos avaliados | 22.379 | **22.224** | **−155** |
| `ASSOCIATED` | 17.610 | **17.496** | −114 |
| `INSUFFICIENT_INFORMATION` | 4.769 | **4.728** | −41 |
| Persistidas | 14.833 | **14.678** | −155 |
| Evidências | 74.165 | **73.390** | −775 |
| Tempo | 937,55 s | **915,31 s** | −22,2 s |
| ms/evento | 41,894 | **41,19** | −0,7 |

### Explicação aritmética da diferença

**155 eventos** = exatamente os eventos de 04/09 00:00 UTC.
**114 + 41 = 155** — a soma dos dois vereditos perdidos.
**775 = 155 × 5** — as evidências correspondentes.

A diferença **fecha exatamente**. Não há eventos "desaparecidos" sem explicação.

### Diferenças na auditoria

| Item | Fase 2 | Fase 4 |
|---|---|---|
| `audit_event` após execução | 19 | **19** |
| `last_sequencia` | 19 | **19** |
| Hash final | `bfdb2ac2…` | `e68fd59d…` |

O hash difere porque o **escopo** difere (o `parametros.ate` do registro de
execução é diferente), o que muda o payload auditado. É o comportamento correto —
auditoria registra o que foi feito.

> Nota: na Fase 2 o `audit_event` partiu de 18 e chegou a 19. Aqui, o isolado foi
> restaurado do backup (18) e chegou a 19. Mesmo delta.

### Impacto da correção temporal

| Aspecto | Efeito medido |
|---|---|
| Eventos duplicados entre janelas contíguas | **eliminados** |
| Precisão do escopo | janela de 3 dias agora cobre **exatamente** 3 dias |
| Fronteira de 04/09 | deixou de ser parcialmente incluída |
| Sobreposição ao encadear execuções | **0** (antes: 1 instante por fronteira) |

### O que **não** mudou

- Distribuição de 01/09: **idêntica** (5.520 / 1.872)
- Distribuição de 02/09: **idêntica** (6.024 / 1.368)
- Distribuição de 03/09: **idêntica** (5.952 / 1.488)
- ms/evento: praticamente **igual** (41,89 vs 41,19)

A correção afetou **apenas a borda**, como esperado. Nenhum veredito de 01–03/09
mudou. Isso confirma que a mudança foi cirúrgica.

> Não afirmo "equivalência" entre as execuções: elas **diferem** em 155 eventos,
> e a diferença está explicada e reconciliada aritmeticamente.

---

## 8. Integridade do banco original

### Antes dos testes

`event=222.096` · `price_observation=101.664` · `reconciliation=7.546` ·
`evidence_association=37.730` · `scenario=2` · `calculation=2` ·
`audit_event=20` · `last_sequencia=20`

### Depois de todos os testes

**Idêntico em todos os campos.**

| Grandeza | Antes | Depois | Estado |
|---|---|---|---|
| `event` | 222.096 | 222.096 | **INTACTO** |
| `price_observation` | 101.664 | 101.664 | **INTACTO** |
| `reconciliation` | 7.546 | 7.546 | **INTACTO** |
| `evidence_association` | 37.730 | 37.730 | **INTACTO** |
| `scenario` | 2 | 2 | **INTACTO** |
| `calculation` | 2 | 2 | **INTACTO** |
| `audit_event` | 20 | 20 | **INTACTO** |
| `last_sequencia` | 20 | 20 | **INTACTO** |
| Schema (`alembic_version`) | `0013_source_health` | `0013_source_health` | **INTACTO** |

Os registros E2E anteriores (2 cenários, 2 cálculos, seq 19–20) permanecem
exatamente como estavam — não foram removidos nem alterados.

---

## 9. Pendências restantes

| # | Pendência | Bloqueia? |
|---|---|---|
| 1 | Reconciliação de setembro completo (30 dias) | Sim — aguarda autorização |
| 2 | Registros E2E residuais no original (aditivos) | Não — documentados |
| 3 | Otimização do motor (causa conhecida, 4 propostas) | Não |
| 4 | PLD 2025 não ingerido | Sim, para teste evento × PLD |
| 5 | Granularidade PLD × evento | Sim — decisão de negócio |
| 6 | `descricao_restricao` devolve código, não texto | Não |
| 7 | E2E exige script dedicado (não é automático) | Não — mas deve virar hábito |

### Sobre a pendência 7

O script `e2e-isolado.ps1` resolve o problema, mas **só se for usado**. Um
`node scripts/e2e.cjs` direto continua batendo no `:8000`. A solução definitiva
seria o `e2e.cjs` **recusar rodar** se a API não declarar explicitamente o banco —
não implementado nesta fase.

---

## Classificação

| Item | Estado |
|---|---|
| 1. Causa do direcionamento do E2E | **PASS** |
| 2. Correção aplicada | **PASS** |
| 3. Prova de isolamento | **PASS** — 0 escritas no original |
| 4. Registros E2E identificados | **PASS** — preservados |
| 5. Testes automatizados | **PASS** |
| 6. Nova amostra | **PASS** |
| 7. Comparação entre execuções | **PASS** |
| 8. Integridade do original | **PASS** — 9 de 9 grandezas |
| Reconciliação de 30 dias | **NOT TESTED** (fora de autorização) |
| PLD 2025 | **NOT TESTED** (fora de autorização) |

# `PASS`

O isolamento está comprovado por medição, a amostra foi reexecutada com a
semântica correta, e a diferença de 155 eventos está reconciliada
aritmeticamente.

---

## Aguardo autorização

Não avancei em: 30 dias completos, PLD 2025, granularidade, otimização do motor,
integrações complementares, IA, deploy — conforme o limite desta autorização.

**Pronto para a execução integral de setembro/2025** quando autorizado. Estimativa
pela taxa medida: 222.096 ÷ 24 eventos/s ≈ **2 h 34 min**.
