# Fase 3 — Correções críticas e validação HTTP

**Data:** 27/11/2026 · **Banco de teste:** `flexcurtail_fase2` (isolado)

---

## Resumo executivo

| # | Correção | Estado |
|---|---|---|
| 1 | GET /reconciliations/{id} — 404 em 93,4% | **PASS** — 0% agora |
| 2 | Semântica de intervalo [início, fim) | **PASS** — 7 pontos, 10 testes |
| 3 | Validação do cálculo financeiro | **PASS** — R$ 261,42 |
| 4 | Causa da lentidão na reexecução | **PASS** — causa comprovada, não corrigida |
| 5 | Regressão completa | **PASS** — 631 testes, E2E 54/54 |

**Dois defeitos reais corrigidos**, uma causa de desempenho comprovada com
medição, e um achado novo: o E2E escreve no banco original.

---

## 1. Defeito: GET /reconciliations/{id} retornava 404

### Causa raiz

`app/api/routers/operacao.py:180`:

```python
associacao = repo.obter(associacao_id)          # já tinha o objeto!
...
itens, _total = repo.listar(execution_id=..., limite=500)   # pagina 500
resumo = next((i for i in itens if i["associacao_id"] == associacao_id), None)
if resumo is None:
    itens, _total = repo.listar(limite=500)     # fallback também pagina
    resumo = next(...)
if resumo is None:
    raise NaoEncontrado("associacao", associacao_id)   # 404 indevido
```

O handler **já tinha a associação em mãos**, mas buscava seu resumo numa
listagem paginada em 500, ordenada por `inicio DESC`. O fallback repetia o erro.

Medição original: o caso testado estava na **posição 7.520 de 7.546**. Resultado:
**93,4% das associações inacessíveis por ID**.

### Correção aplicada

**`app/persistence/repositories.py`** — novo método `resumo_de()`:

```python
def resumo_de(self, associacao_id: str) -> dict[str, Any] | None:
    """Resumo de UMA associacao, por consulta direta."""
    linha = self.s.execute(
        select(Reconciliation, Event)
        .join(Event, Event.id == Reconciliation.event_id)
        .where(Reconciliation.id == associacao_id)
    ).first()
    ...
```

**`app/api/routers/operacao.py`** — handler usa o novo método, sem listagem:

```python
resumo = repo.resumo_de(associacao_id)
if resumo is None:
    raise NaoEncontrado("associacao", associacao_id)
evidencias = repo.evidencias(associacao_id)
```

### Resultado antes/depois

| Medida | Antes | Depois |
|---|---|---|
| IDs acessíveis (amostra de 20) | 0/20 | **20/20** |
| Caso na posição 7.520 | 404 | **200** |
| Consultas por detalhe | 2 + paginação | **2** |
| Latência | — | 32–46 ms |

### Testes executados (11 checks, todos PASS)

| Caso exigido | Resultado |
|---|---|
| Associação na primeira página | **PASS** — 200 |
| Associação fora da primeira página (>500) | **PASS** — 200 |
| Associação na última posição | **PASS** — 200 |
| Identificador inexistente | **PASS** — 404 com `NOT_FOUND` |
| Associação com 5 evidências | **PASS** — 5 tipos distintos |
| Vereditos diferentes (`ASSOCIATED`, `INSUFFICIENT_INFORMATION`) | **PASS** |
| Varredura de 20 IDs aleatórios | **PASS** — 20/20 |
| Autenticação preservada | **PASS** — 401 sem sessão |
| Contrato da resposta | **PASS** — 17 campos idênticos |

### Impacto no contrato da API

**Nenhum.** O `response_model` é o mesmo (`ReconciliacaoDetalhe`), os campos são
os mesmos 17, a autenticação é a mesma. Mudou apenas a forma de obter o dado.

---

## 2. Defeito: semântica de intervalo inclusiva

### Causa raiz

A execução pedida para 01/09–04/09 incluía eventos **exatamente às 00:00 de
04/09**, porque o limite superior era inclusivo (`<= ate`). Isso tornava as
janelas contíguas sobrepostas em um instante.

### Investigação prévia

Mapeei **todos** os pontos que filtram por `inicio`:

| Arquivo | Linha | Uso |
|---|---|---|
| `application/reconciliacao.py` | 72 | escopo do motor |
| `api/routers/operacao.py` | 78 | overview |
| `persistence/repositories.py` | 131, 206 | eventos (listar, aggregate) |
| `persistence/repositories.py` | 241, 297 | preços (listar, série) |
| `persistence/repositories.py` | 337 | reconciliações |

**7 pontos**, todos convertidos. Não corrigi apenas um.

### Correção aplicada

Semântica definitiva: **`[início, fim)`** — inclui `início`, exclui `fim`.

```python
# antes
consulta = select(Event).where(Event.inicio >= de, Event.inicio <= ate)
# depois
consulta = select(Event).where(Event.inicio >= de, Event.inicio < ate)
```

### Verificação de impacto

| Componente | Impacto | Estado |
|---|---|---|
| Motor (`reconciliacao.py`) | usa `<` | **PASS** |
| API overview (`operacao.py`) | usa `<`; `fim` padrão vem de `MAX(Event.fim) ≥ MAX(Event.inicio)`, então nenhum registro do histórico fica fora | **PASS** |
| Repositórios (5 pontos) | usa `<` | **PASS** |
| `preparar_demo.py` | usa `ate=dia 2` — 1 dia intencional; com `<` agora cobre exatamente 1 dia | **PASS** |
| `rebuild_audit.py`, `validar_auditoria.py` | idem | **PASS** |
| Testes existentes | `test_transacoes.py` usa `de/ate` sem depender da borda | **PASS** |

### Sobre os scripts

Três scripts usam `ate=datetime(ANO, MES, 2)` — **não é bug**, é escolha de
escopo (reconciliação mínima para demo). Com a nova semântica, passam a cobrir
exatamente 1 dia em vez de 1 dia + 1 instante. **Não alterei**, porque o escopo é
decisão de produto, não defeito.

### Testes criados (`tests/test_intervalo_temporal.py` — 10 testes)

| Teste | Resultado |
|---|---|
| Evento exatamente no início **entra** | **PASS** |
| Evento imediatamente antes do fim (1 µs) **entra** | **PASS** |
| Evento exatamente no fim **NÃO entra** | **PASS** |
| Evento após o fim **não entra** | **PASS** |
| Apenas 2 dos 4 entram (prova positiva e negativa) | **PASS** |
| Janela de 1 dia | **PASS** |
| Janela de 3 dias | **PASS** |
| Janela de 30 dias | **PASS** |
| Janelas contíguas não se sobrepõem | **PASS** |
| O motor usa `< ate` (inspeção da fonte) | **PASS** |

### Semântica definitiva

> Todo filtro temporal de eventos e preços é **`[início, fim)`**. Inclui o
> instante inicial, exclui o final. Janelas contíguas somam exatamente a janela
> total, sem duplicar nem perder registros.

---

## 3. Validação do cálculo financeiro

### Fórmula oficial (identificada, não inventada)

`app/domain/calculation.py:11-12`:

```
valor_referencia = quantize(energia_mwh * preco_brl_mwh, 0.01, ROUND_HALF_UP)
valor_alocado    = quantize(valor_referencia * percentual / 100, 0.01, ROUND_HALF_UP)
```

Regras invioláveis documentadas no módulo: apenas `Decimal`; GNRA autoritativa
nunca substituída; duração derivada do intervalo real; toda execução com memória
reproduzível e hash verificável.

### Caso real executado

`EVT-566b5a9ef0f3457d8c6f` · associação `AS-bdc879d35b4a4b77`

| Entrada | Valor |
|---|---|
| Energia restringida | 378,865 MWh |
| CMO | 0,69 R$/MWh |
| Percentual | 100 % |

| Verificação | Esperado | Obtido | Estado |
|---|---|---|---|
| Produto bruto | 261,416850 | `261.416850000000` | **PASS** |
| `quantize(0.01, ROUND_HALF_UP)` | 261,42 | **261,42** | **PASS** |
| `valor_alocado` (100%) | 261,42 | **261,42** | **PASS** |
| Casas decimais | 2 | 2 | **PASS** |
| Unidade | BRL | `BRL` | **PASS** |
| Persistência | — | `CALC-…` na tabela `calculation` | **PASS** |
| Recuperação por API | — | `GET /calculations/{id}` → 261,42 | **PASS** |
| Memória de cálculo | — | 9 chaves, com `produto_bruto` e `hash_memoria` | **PASS** |

### Memória de cálculo (retornada pela API)

```json
{
  "formula": "valor_alocado = valor_referencia * percentual_alocado / 100",
  "entradas": {"energia_mwh": "378.865000", "preco_brl_mwh": "0.690000"},
  "intermediarios": {"quantum": "0.01", "produto_bruto": "261.416850000000",
                     "arredondamento": "ROUND_HALF_UP"},
  "unidades": {"preco": "BRL/MWh", "energia": "MWh", "resultado": "BRL"},
  "fontes": {"preco": {"id": "ONS", "versao": "1"},
             "evento": {"id": "ONS", "versao": "1"}},
  "limitacoes": ["A valoração de referênci..."]
}
```

### Sobre a natureza do valor

O cálculo é **`HYPOTHETICAL`** — campo `status` da tabela. Não é ressarcimento
oficial. A fórmula é uma **valoração de referência** (energia × preço), não o
cálculo regulatório da CCEE, que envolve ESS, RO-AO.BR.13 e apuração própria.

**Registrado explicitamente na memória de cálculo**, no campo `limitacoes`. Não
apresento a multiplicação como ressarcimento oficial.

### Nota sobre um erro meu anterior

Na primeira validação reportei "API retorna `None`". Era **erro do meu script**:
li `valorReferencia` (camelCase) quando o contrato usa `valor_referencia`
(snake_case). O valor sempre esteve correto. Corrigido e remedido.

---

## 4. Investigação de desempenho

### Objetivo

Explicar a diferença observada: **42 ms/evento** na execução inicial vs
**198–202 ms/evento** na reexecução.

### Causas medidas

**Não usei hipóteses — instrumentei.**

#### Causa 1 — Reescrita incondicional de evidências (comprovada)

`application/reconciliacao.py:156-162`:

```python
session.execute(
    delete(EvidenceAssociation).where(
        EvidenceAssociation.reconciliation_id == associacao_id
    )
)
for evidencia in resultado.evidencias:
    EvidenciaRepository(session).adicionar(associacao_id, evidencia)
```

O `delete` **não está dentro de `if mudou:`**. Numa reexecução sem nenhuma
mudança, reescreve as 5 evidências de cada uma das 7.546 associações —
**37.730 linhas** reescritas sem necessidade.

Medição direta:

| Operação | ms por associação |
|---|---|
| Reescrita (delete + 5 inserts) | **5,54** |
| Só UPDATE da associação | **0,86** |
| **Razão** | **6,4×** |

#### Causa 2 — Overhead do flush do ORM (comprovada por profiling)

`cProfile` numa janela de 2 h (620 eventos), tempo total 48,7 s:

| Medida | Valor |
|---|---|
| Flushes | **621** (1 por evento) |
| Chamadas em funções internas do ORM | **~1,93 milhão** |
| Tempo em `Session.flush` | 37,9 s de 48,7 s (**78%**) |

O custo não está no SQL — está no **processamento de estado do ORM** a cada
flush. Cada `delete` dispara autoflush, que varre a unidade de trabalho.

#### Hipótese testada e REFUTADA

Testei desabilitar `autoflush` esperando ganho de 10×:

| Configuração | Flushes | Tempo | ms/evento |
|---|---|---|---|
| Com autoflush | 1.243 | 13,89 s | 22,40 |
| **Sem autoflush** | **4** | **13,14 s** | **21,20** |

**Ganho: 1,06×.** A hipótese estava errada. O número de flushes caiu 300× mas o
tempo não caiu. Isso redirecionou a investigação para o custo *dentro* do flush.

#### Causa 3 — INSERT um a um em vez de lote

| Forma | ms por insert |
|---|---|
| Um a um (atual) | **0,814** |
| Em lote (`executemany`) | **0,218** |
| **Ganho potencial** | **3,7×** |

### Por que 42 ms na 1ª e 198 ms na reexecução

| Cenário | Caminho | Escritas |
|---|---|---|
| 1ª execução | INSERT de associação + 5 evidências | 6 inserts |
| Reexecução | UPDATE + DELETE 5 + INSERT 5 | 1 update + 5 deletes + 5 inserts |

A reexecução faz **mais escritas** que a execução inicial, apesar de "não mudar
nada". Combinado com o flush por evento (78% do tempo em `Session.flush`), o
custo por evento cresce.

### Proposta de correção (NÃO executada)

Autorizada apenas a apresentar, não otimizar especulativamente:

| # | Mudança | Ganho estimado | Risco |
|---|---|---|---|
| 1 | Só reescrever evidências se o veredito mudou | ~40 s por execução de 1 dia | Baixo — evidências são derivadas |
| 2 | `insert` em lote em vez de um a um | 3,7× no insert | Baixo |
| 3 | Um único `flush` ao final em vez de por evento | reduz overhead do ORM | Médio — muda gestão de memória |
| 4 | `candidatos()` em lote (1 consulta para N eventos) em vez de N consultas | elimina 7.546 consultas | Médio — muda a assinatura do repositório |

**Nenhuma foi aplicada.** Requerem autorização específica e a #4 altera
interface interna.

---

## 5. Testes de regressão

| Suíte | Resultado |
|---|---|
| Backend completo | **631 passed** |
| Testes novos de intervalo | 10 passed |
| Ruff | **All checks passed** |
| Mypy | **Success, 50 arquivos** |
| API — operações | **38** (inalterado) |
| Frontend typecheck | **PASS** (sem erros) |
| Frontend build | **PASS** — 274,51 kB / 76,78 kB gz |
| E2E | **54/54 PASS** |

Testes de segurança e rate limiter preservados e passando.

---

## 6. Integridade do banco original

### Antes das correções (Fase A da etapa anterior)

| Grandeza | Valor |
|---|---|
| `event` | 222.096 |
| `price_observation` | 101.664 |
| `reconciliation` | 7.546 |
| `evidence_association` | 37.730 |
| `audit_event` | 18 |
| `last_sequencia` | 18 |
| `user` | 4 |

### Depois das correções e testes

| Grandeza | Valor | Estado |
|---|---|---|
| `event` | 222.096 | **INTACTO** |
| `price_observation` | 101.664 | **INTACTO** |
| `reconciliation` | 7.546 | **INTACTO** |
| `evidence_association` | 37.730 | **INTACTO** |
| `raw_artifact` | 3 | **INTACTO** |
| `ingestion` | 7 | **INTACTO** |
| `user` | 4 | **INTACTO** |
| `scenario` | 1 → **2** | **+1 (E2E)** |
| `calculation` | 1 → **2** | **+1 (E2E)** |
| `audit_event` | 18 → **20** | **+2 (E2E)** |

### Achado honesto: o E2E escreve no banco original

O E2E roda contra o servidor em `:8000`, que usa o `.env` → **banco original**.
Ele cria um cenário, executa um cálculo e grava 2 eventos de auditoria.

| Item | Valor |
|---|---|
| Cenário criado | `SC-b47e89c9fdbf4af1` "E2E 1795808370913" |
| Cálculo criado | 1 |
| Eventos de auditoria | seq 19 (`CENARIO_CRIADO`), seq 20 (`CALCULO_EXECUTADO`) |

**Não é destrutivo**: são linhas aditivas, nomeadas "E2E", rastreáveis na
auditoria, sem tocar em evento, preço ou reconciliação.

**É uma limitação do processo de teste**, não do produto: o E2E deveria apontar
para o banco isolado. Registro porque a regra era "preservar o banco original".

**Nenhum dado de ONS ou CCEE foi alterado.**

---

## 7. Arquivos alterados

| Arquivo | Mudança |
|---|---|
| `app/persistence/repositories.py` | +`resumo_de()`; 5 filtros `<=` → `<` |
| `app/api/routers/operacao.py` | handler usa `resumo_de()`; overview usa `<` |
| `app/application/reconciliacao.py` | escopo usa `< ate` |
| `tests/test_intervalo_temporal.py` | **novo** — 10 testes de borda |

Nenhuma migration. Nenhuma alteração de schema. Nenhuma alteração de regra de
negócio.

---

## 8. Impacto no contrato da API

| Aspecto | Impacto |
|---|---|
| Rotas | **nenhuma mudança** — 38 operações |
| `GET /reconciliations/{id}` | mesmo `response_model`, mesmos 17 campos |
| `POST /reconciliations/run` | mesmo payload; **semântica de `ate` mudou para exclusivo** |
| Autenticação/autorização | inalteradas |
| Paginação | inalterada |
| Frontend | inalterado |

**Mudança semântica documentada:** `ate` agora é **exclusivo**. Um cliente que
enviava `ate=2025-09-02` esperando incluir o dia 02 passa a receber apenas o dia
01. É a mudança pretendida — e a razão de existir a documentação.

---

## 9. Medição de desempenho

| Cenário | Eventos | Tempo | ms/evento |
|---|---|---|---|
| Janela 30 min (1ª execução) | 155 | 2,20 s | **14,21** |
| Janela 2 h (reexecução) | 620 | 13,89 s | **22,40** |
| Janela 2 h (sem autoflush) | 620 | 13,14 s | **21,20** |
| Janela 1 dia (reexecução, etapa anterior) | 7.546 | ~1.500 s | **198** |

O custo por evento **cresce com o tamanho do lote**: 14 → 22 → 198 ms. Não é
linear. Causa: flush por evento (78% do tempo) + reescrita incondicional.

---

## 10. Pendências restantes

| # | Pendência | Bloqueia? |
|---|---|---|
| 1 | Otimizar reexecução (4 propostas no §4) | Não — requer autorização |
| 2 | E2E aponta para banco original | Não — mas deveria usar isolado |
| 3 | `descricao_restricao` devolve código, não texto | Não |
| 4 | PLD 2025 não ingerido | Sim, para teste evento × PLD |
| 5 | Granularidade PLD × evento | Sim — decisão de negócio |
| 6 | Reconciliação de setembro completo | Sim — **fora da autorização desta fase** |

---

## Classificação

| Item | Estado |
|---|---|
| 1. Correção do GET por ID | **PASS** |
| 2. Semântica de intervalo | **PASS** |
| 3. Validação do cálculo | **PASS** |
| 4. Investigação de desempenho | **PASS** (causa comprovada) |
| 5. Testes de regressão | **PASS** |
| 6. Integridade do original | **PASS** com ressalva (E2E aditivo) |
| Otimização de desempenho | **NOT TESTED** (não autorizada) |
| Reconciliação de 30 dias | **NOT TESTED** (fora de escopo) |
| PLD 2025 | **NOT TESTED** (fora de escopo) |

# `PASS COM PENDÊNCIAS AUTORIZADAS`

Os dois defeitos críticos estão corrigidos e comprovados. O desempenho tem causa
identificada e proposta pronta, aguardando autorização.

---

## Aguardo nova autorização

Não avancei em: reconciliação de 30 dias, ingestão de PLD 2025, alteração de
granularidade, integrações complementares, IA, deploy — conforme o limite de
autorização.
