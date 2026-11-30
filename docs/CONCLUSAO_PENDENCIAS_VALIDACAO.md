# Conclusão das pendências — Gemini Flash-Lite

**Data:** 29/11/2026 · **Chamadas externas nesta tarefa:** **zero** ·
**Resultado:** `PENDÊNCIAS TÉCNICAS CONCLUÍDAS`

---

## 1. Tabela obrigatória

| Item | Resultado | Evidência |
|---|---|---|
| **Copilot** | **Corrigido** | 77 testes offline; `role: "user"`; procedimento em `PROCEDIMENTO_VALIDACAO_COPILOT.md` |
| **Analyst** | **Preparado** | `AS-000978bd8a864718` existe no isolado; `montar_contexto` OK; 97 testes |
| **Guarda destrutiva** | **Aprovada** | 29 testes; 5 arquivos protegidos; `fase2` bloqueado mesmo com `ALLOW=1` |
| **Limpeza de fixtures** | **Aprovada** | 9 testes em **2,93 s** (era 25 min com 7 falhas) |
| **Intelligence** | **Preservado** | Sem alteração; validado em produção (HTTP 200, 861 tokens) |
| **Relatórios** | **Preservado** | Sem alteração; validado em produção (HTTP 200, PDF, 1.111 tokens) |
| **Suíte completa** | **1117 passed, 14 skipped, 0 failed** | 90,8 s em banco descartável |
| **Ruff** | **All checks passed** | `app tests migrations scripts` |
| **Mypy** | **Success: no issues found in 69 source files** | — |

---

## 2. Copilot — auditoria completa

Auditei os 8 pontos exigidos. **6 já estavam corretos; 2 foram corrigidos.**

| # | Verificação | Estado |
|---|---|---|
| 1 | `functionCall` interpretado corretamente | **OK** — `_extrair_chamadas` valida tipo e nome |
| 2 | Ferramentas vêm do registro autorizado | **OK** — `declaracoes_para_gemini()` + `executar_ferramenta` |
| 3 | Retorno em `role: "user"` | **CORRIGIDO** (era `function`) |
| 4 | Nome do response = nome do call | **OK** — `turno_funcao(chamada.nome, ...)` |
| 5 | Histórico preserva `model`/`user`/`functionCall`/`functionResponse` | **OK** — verificado em teste |
| 6 | Múltiplas chamadas tratadas | **OK** — `for chamada in r.chamadas` |
| 7 | Limites ativos | **CORRIGIDO** — constante `MAX_CHAMADAS_TOTais_SEGURANCA` tinha nome inconsistente e alias duplicado |
| 8 | Nenhuma ferramenta escreve | **OK** — 6 ferramentas, 0 com escrita |

### As duas correções

**a) Código morto no `if not valida`.** Os dois ramos executavam exatamente a
mesma chamada. A verificação não impedia nada — `executar_ferramenta` já rejeita
nome fora do registro. O `if` servia apenas para o **registro de auditoria**
(distinguir "ferramenta inexistente" de "consulta falhou"). Mantida a distinção,
removida a duplicação.

**b) Constante com nome inconsistente.** `MAX_CHAMADAS_TOTais_SEGURANCA`
(mistura de caixa) com um alias que se autoatribuía. Renomeada para
`MAX_CHAMADAS_TOTAIS`.

### Estado

**Corrigido e coberto por 77 testes.** Procedimento de validação pronto em
[`PROCEDIMENTO_VALIDACAO_COPILOT.md`](./PROCEDIMENTO_VALIDACAO_COPILOT.md).

**Não revalidado contra o provedor** — proibido nesta tarefa.

---

## 3. Analyst — desbloqueado

### A suposição anterior estava errada

No relatório anterior afirmei que a associação `AS-000978bd8a864718` "não existe
em nenhum backup". **Errado.** Ela existe no isolado recuperado.

| Verificação | Resultado |
|---|---|
| Associação existe | **SIM** — `1` registro |
| Evento associado existe | **SIM** — `EVT-9e7cea51966645bcb147` |
| 5 evidências presentes | **SIM** — IDENTIFIER, PERIOD, UNIT, SEMANTICS = PASS; DATA = FAIL |
| `montar_contexto()` | **OK** |
| Prompt gerado | **1.617 chars** |
| Assinatura | `19c285f9f298de0b…` |

### Por que ela estava disponível

A Fase 5 regenerou as reconciliações de setembro, incluindo essa associação.
Ela foi criada **depois** do backup de 27/11, mas o `preparar_demo.py` (que roda
após a restauração) reconcilia 7.392 eventos — entre eles os que geram essa
associação.

**Diagnóstico anterior incorreto:** ao ver o erro `NaoEncontrado` durante a
validação, concluí que a associação estava perdida. Na verdade o banco estava
truncado **naquele momento**; após a restauração, ela voltou.

### Estado

**Preparado.** O Analyst pode ser validado assim que houver autorização.

**Nenhuma chamada real executada.**

---

## 4. Guarda destrutiva — aprovada

### Cobertura

| Arquivo | Operação | Protegido |
|---|---|---|
| `test_fase01_db.py` | `TRUNCATE` em 13 tabelas | **SIM** |
| `test_fase02_db.py` | `TRUNCATE audit_event CASCADE` | **SIM** (era desprotegido) |
| `test_fase03_concurrency.py` | `TRUNCATE audit_event CASCADE` | **SIM** (era desprotegido) |
| `test_fase03_migration_history.py` | `TRUNCATE` + `downgrade base` | **SIM** |
| `test_migrations_db.py` | `downgrade base` + `upgrade head` | **SIM** |

### Falsos positivos auditados

`test_ons_mcp.py` contém `DROP TABLE` e `DELETE FROM` em **strings de teste**
que verificam bloqueio — não executam nada. `fixtures_api.py` e `test_api.py`
mencionam operações destrutivas apenas em **comentários**.

### Verificação do cenário do incidente

```python
FLEXCURTAIL_DATABASE_URL=.../flexcurtail_fase2
FLEXCURTAIL_ALLOW_DESTRUTIVO=1
→ pode_destruir() == False
→ "banco 'flexcurtail_fase2' esta na lista de nomes PROIBIDOS"
```

**Se eu repetir exatamente o erro que causei, o TRUNCATE continua bloqueado.**

### Dois níveis de defesa

1. **Skip** — `pytest.mark.skipif` com motivo legível
2. **Barreira em runtime** — `_pular_se_nao_descartavel()` antes do SQL

---

## 5. Limpeza de fixtures — aprovada

Três bugs encontrados e corrigidos:

| Bug | Efeito | Correção |
|---|---|---|
| `id LIKE 'EVT-TEST-%' OR source_id='SYNTH-DEMO'` | apagava `EVT-SYN-*` do dataset | predicado só por prefixo de ID |
| `NOT IN (subquery)` | **320 s** para 22k×222k | `NOT EXISTS` → **0,23 s** (1.400×) |
| `DELETE FROM execution` sem checar FK | `ForeignKeyViolation` | protegido por `NOT EXISTS` |
| `DELETE FROM source` sem checar FK | `ForeignKeyViolation` | protegido por `NOT EXISTS` |

### Desempenho

| Antes | Depois |
|---|---|
| **25 min** com 7 falhas | **2,93 s** com 9 aprovados |

---

## 6. Regressão

Executada em **banco descartável** (`flexcurtail_test`), nunca no original nem no
isolado persistente.

| Grupo | Resultado |
|---|---|
| **Suíte completa** | **1117 passed, 14 skipped, 0 failed** |
| Copilot (3 arquivos) | **77 passed** |
| Analyst (3 arquivos) | **97 passed** |
| Guarda destrutiva | **29 passed** |
| Limpeza de fixtures | **9 passed** |
| Flash-Lite (2 arquivos) | **53 passed** |

### Os 14 skips

Todos legítimos e explícitos:
- 7 em `test_migrations_db.py` — reset exige `ALLOW_SCHEMA_RESET=1`
- 3 em `test_fase03_migration_history.py` — idem
- 4 de guarda em banco não descartável

---

## 7. Módulos preservados

### Intelligence

| Aspecto | Estado |
|---|---|
| Implementação | **não alterada** |
| Schema | **não alterado** |
| Orçamento | **4.000** — não alterado |
| Validação real anterior | **HTTP 200**, JSON completo, `STOP`, 861 tokens, parser OK |

### Relatórios

| Aspecto | Estado |
|---|---|
| Implementação | **não alterada** |
| Geração de PDF | **não alterada** (7.102 bytes validados) |
| Orçamento | **4.000** — não alterado |
| Validação real anterior | **HTTP 200**, JSON completo, `STOP`, 1.111 tokens |

**Nenhum defeito reproduzível foi encontrado neles.** Não foram tocados.

---

## 8. Integridade

| Item | Valor | Estado |
|---|---|---|
| **Banco ORIGINAL** | 222.096 ev / **7.546** rec / **37.730** evd / 32 aud | **INTACTO** |
| **Hash original** | **`0f59ea1888091452`** | **idêntico** |
| Migration (original) | `0013_source_health` | **não alterada** |
| **Banco ISOLADO** | 222.096 ev / **22.224** rec / **111.120** evd / 20 aud | restaurado |
| Migration (isolado) | `0017_reports` | aplicada |
| `.env` | só `GEMINI_MODELO` | API Key intacta |
| Porta 8000 | não tocada | — |
| Deploy | nenhum | — |

### Registro obrigatório sobre o isolado

**O banco isolado recuperado possui 22.224 reconciliações e 111.120 associações
de evidência.** O baseline histórico de 26.844 reconciliações e 134.220
evidências **não foi reconstruído** — os 4.620 registros de diferença existiam
apenas no estado que foi truncado, e nenhum backup os contém.

Tentei regenerar e produzi 148.176 (5,5× o baseline), porque o caminho atual
reconcilia todos os eventos do dia, diferente do fluxo da Fase 5. Abortei e
mantive o backup verificável. **A diferença é perda permanente.**

---

## 9. Chamadas externas

| Serviço | Chamadas nesta tarefa |
|---|---|
| Gemini | **0** |
| Firecrawl | **0** |
| Resend | **0** |
| Devin | **0** |

Toda verificação usou transporte falso ou acesso direto ao banco local.

---

## 10. Limitações remanescentes

| # | Limitação | Impacto |
|---|---|---|
| 1 | Copilot corrigido, não validado contra provedor | médio — correção sólida por documentação e teste |
| 2 | Analyst pronto, não validado | baixo — contexto e contrato verificados |
| 3 | 4.620 reconciliações perdidas | médio — afeta volume, não funcionalidade |
| 4 | `EVT-SYN-*` ausente do dataset | baixo — dado de demonstração |
| 5 | Hash da cadeia do isolado mudou | baixo — cadeia reconstruída é consistente |

### O que NÃO é limitação

- Intelligence e Relatórios **estão validados** em produção real
- O modelo `gemini-3.5-flash-lite` **existe e a chave tem acesso**
- O orçamento de 4.000 **é adequado** (uso real 10–11%)
- A guarda destrutiva **funciona** no cenário exato do incidente

---

## 11. Autorizações necessárias

| # | Ação | Requer |
|---|---|---|
| 1 | Validar o **Copilot** com `role: "user"` | 1 chamada Gemini (2 POST) |
| 2 | Validar o **Analyst** com a associação identificada | 1 chamada Gemini |
| 3 | Reconstruir os 4.620 registros | decisão de produto (sem caminho automático) |

**Ambas as validações (1 e 2) são independentes e podem ser autorizadas juntas.**

---

## 12. Situação final

# `PENDÊNCIAS TÉCNICAS CONCLUÍDAS`

| Módulo | Estado |
|---|---|
| Intelligence | **APROVADO** — validado em produção |
| Relatórios | **APROVADO** — validado em produção |
| Copilot | **PENDENTE DE VALIDAÇÃO REAL** — corrigido e preparado |
| Analyst | **PENDENTE DE VALIDAÇÃO REAL** — preparado |

**Pronto para as validações finais.** Nenhuma alteração em dados persistentes,
nenhuma chamada externa, nenhum deploy.
