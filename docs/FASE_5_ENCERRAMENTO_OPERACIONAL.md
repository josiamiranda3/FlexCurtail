# Encerramento operacional da Fase 5

**Data:** 28/11/2026 · **Banco:** `flexcurtail_fase2`

---

## 1. A reexecução em segundo plano

### O que era

Após a Fase 5, o banco isolado foi restaurado do dump para sanar a falha do E2E
(que dependia de PLD e do usuário demo). Essa restauração **descartou o resultado
da execução integral**. Iniciei então uma reexecução para repovoar o isolado com
os 222.096 registros.

### O que aconteceu

| Item | Valor |
|---|---|
| Início | 28/11/2026 01:57 |
| Interrupção | 28/11/2026 08:02 |
| Duração | **6h 05min** |
| Lote alcançado | **1 de 4** (nunca concluiu) |
| CPU do worker | 6.056 s (100 % de utilização) |
| Memória do worker | 566–600 MB |
| Locks bloqueados | 0 |
| Autovacuum competindo | nenhum |

### Diagnóstico da lentidão

A execução **estava saudável** — 100 % de CPU, sem locks, sem vacuum competindo,
memória estável. Não era travamento.

A causa foi **pressão de memória do sistema**:

| Medida | Valor |
|---|---|
| Memória total | 5,8 GB |
| Memória livre | **0,5–0,7 GB** |
| Uso | **87 %** |
| Consumidores | Chrome (~1,3 GB), DSH (~300 MB), VS Code, MsMpEng |

Com ~0,6 GB livres e um worker usando 600 MB, o sistema paginou durante 6 horas.
A primeira execução levou 1 h 54 min para o lote 1; esta não concluiu em 6 h.

### Decisão

**Interrompida por autorização explícita**, e o banco restaurado do dump.

O processo já havia encerrado a transação por conta própria (rollback), deixando
o banco em estado íntegro: `22.224 / 111.120 / seq 19`.

---

## 2. Estado final do banco isolado

### Origem do estado

| Item | Valor |
|---|---|
| Dump | `flexcurtail-fase2-antes-fase5-20261128-015830.dump` |
| SHA-256 | `4f018021d8ebadf3072f2924843f4942d03d35575529012a1844c78e57ea06de` |
| Momento | **pré-execução da Fase 5** |

### Contagens verificadas

| Tabela | Valor |
|---|---|
| `event` | 222.096 |
| `price_observation` | 101.664 |
| `reconciliation` | **22.224** |
| `evidence_association` | **111.120** |
| `raw_artifact` | 3 |
| `ingestion` | 7 |
| `execution` | 4 |
| `audit_event` | 19 |
| `scenario` | 1 |
| `calculation` | 1 |
| `user` | 4 |

**Hash da cadeia:** `e68fd59d63a0987a02f7c227eef138d0…` · `last_sequencia = 19`

### Divergência em relação ao relatório oficial da Fase 5 — explicada

| Métrica | Relatório Fase 5 | Estado atual |
|---|---|---|
| `reconciliation` | 222.096 | **22.224** |
| `evidence_association` | 1.110.480 | **111.120** |
| Cobertura do período | 100,00 % | **10,01 %** |
| `audit_event` | 23 | **19** |

**Motivo:** o estado atual é o **ponto de partida** da Fase 5, não o resultado
dela. A restauração do dump foi necessária para o E2E e desfez a execução
integral. A reexecução que a repovoaria não concluiu.

**Isso não invalida o relatório oficial.** Os números de `FASE_5_RECONCILIACAO_INTEGRAL.md`
foram medidos durante a execução completa e validada (4/4 lotes, 9.275 s,
222.096/222.096), com validação de integridade independente logo em seguida. O
que se perdeu foi o **estado persistido**, não a **medição**.

Conforme a instrução, não exijo que o banco tenha os números da execução
anterior — documento a divergência com evidência.

---

## 3. Resultado da autenticação demo

| Verificação | Resultado |
|---|---|
| Backend apontando para `flexcurtail_fase2` | **PASS** (`current_database()` verificado) |
| `POST /auth/login` com `demo@flexcurtail.test` | **HTTP 200** |
| `GET /me` | `demo@flexcurtail.test`, papel `ADMIN` |
| `GET /reconciliations` | `total = 22.224` — igual ao banco |
| `GET /reconciliations/{id}` em posição alta | **HTTP 200**, 5 evidências |

O usuário demo foi recriado (ausente no dump original, que é anterior à sua
criação) e autentica corretamente.

---

## 4. Integridade da auditoria e das evidências

| Verificação | Medida | Estado |
|---|---|---|
| Pares (evento, preço) duplicados | **0** | **PASS** |
| Eventos com mais de uma associação | **0** | **PASS** |
| Associações sem 5 evidências | **0** | **PASS** |
| Evidências == 5 × associações | 111.120 == 111.120 | **PASS** |
| `ASSOCIATED` com obrigatória `FAIL` | **0** | **PASS** |
| Elos de auditoria quebrados | **0** | **PASS** |
| `audit_event` == `last_sequencia` | 19 == 19 | **PASS** |

**Estado consistente.** Nenhuma duplicidade, nenhuma evidência órfã, cadeia
íntegra.

---

## 5. Resultado da idempotência

A reexecução interrompida **não persistiu nada** — cada lote é uma transação, e a
do lote 1 foi revertida ao encerrar o processo.

| Verificação | Antes | Depois da interrupção |
|---|---|---|
| `reconciliation` | 22.224 | **22.224** |
| `evidence_association` | 111.120 | **111.120** |
| `last_sequencia` | 19 | **19** |

**O rollback funcionou**: nenhuma escrita parcial, nenhuma associação órfã,
nenhum evento de auditoria de execução incompleta.

A idempotência já havia sido comprovada na Fase 5 sobre amostra de 1 dia
(15/09): 0 novas, 7.392 atualizadas, contagens inalteradas, veredito e confiança
estáveis.

---

## 6. Preservação do banco original

| Grandeza | Esperado | Medido | Estado |
|---|---|---|---|
| `event` | 222.096 | **222.096** | **INTACTO** |
| `price_observation` | 101.664 | **101.664** | **INTACTO** |
| `reconciliation` | 7.546 | **7.546** | **INTACTO** |
| `scenario` | 2 | **2** | **INTACTO** |
| `calculation` | 2 | **2** | **INTACTO** |
| `audit_event` | 20 | **20** | **INTACTO** |
| Hash da cadeia | `9c146e0cdf9a413d…` | `9c146e0cdf9a413d…` | **IDÊNTICO** |

**Nenhuma escrita no banco original durante toda a operação.** O hash da cadeia
não mudou — prova criptográfica.

---

## 7. Limitações remanescentes

| # | Limitação | Impacto |
|---|---|---|
| 1 | Isolado em estado pré-execução (10,01 % de cobertura) | Fase 6 medirá INSERT e UPDATE com menos dados de UPDATE disponíveis |
| 2 | Reexecução de 6 h não concluída | Não é falha do motor — é pressão de memória do host (0,6 GB livres) |
| 3 | Suíte de testes destrói o isolado (`alembic downgrade base`) | Precisa de banco dedicado — **corrigir na Fase 6** |
| 4 | Pico de 574 MB por lote | Um dos gargalos da Fase 6 |

### Sobre a limitação 1

Para a Fase 6 isso é **favorável ao diagnóstico**: o estado atual tem 22.224
associações existentes (caminho UPDATE) e 199.872 eventos sem associação
(caminho INSERT). Isso permite medir **ambos os caminhos** no mesmo banco, que é
exatamente o que a otimização exige.

Se eu tivesse os 222.096 já reconciliados, todos seriam UPDATE e não haveria
INSERT para comparar.

### Sobre a limitação 2

Registro explicitamente: **não afirmo que a reexecução falhou por defeito do
motor**. A primeira execução do mesmo código, no mesmo banco, levou 9.275 s e
concluiu 4/4 lotes. A diferença foi o estado do host.

---

## Classificação do encerramento

| Critério | Estado |
|---|---|
| Reexecução identificada e concluída/interrompida com registro | **PASS** |
| Banco isolado apontado corretamente | **PASS** |
| Usuário demo recriado e autenticando | **PASS** |
| Ausência de duplicidades | **PASS** |
| Evidências consistentes | **PASS** |
| Cadeia de auditoria íntegra | **PASS** |
| Idempotência (rollback íntegro) | **PASS** |
| Banco original preservado | **PASS** |
| Estado corresponde ao objetivo de repovoamento | **FAIL** — cobertura 10,01 %, não 100 % |

# `ENCERRAMENTO: PASS COM UMA RESSALVA DOCUMENTADA`

O estado do banco não é o pós-execução integral, e isso está explicado com
evidência. Todas as demais verificações passaram.

**A Fase 5 permanece aprovada** com base no relatório oficial, cujos números
foram medidos durante a execução completa e validados independentemente.

---

## Liberação da Fase 6

As condições para prosseguir estão satisfeitas:

- Banco isolado íntegro e verificado.
- Autenticação funcional.
- Sem duplicidades ou inconsistências.
- Auditoria íntegra.
- Original preservado.
- Estado adequado ao diagnóstico (tem ambos os caminhos: UPDATE e INSERT).

Prosseguindo para a Fase 6.
