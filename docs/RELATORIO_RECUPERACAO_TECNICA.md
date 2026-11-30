# Recuperação técnica do ambiente local

**Data:** 29/11/2026 · **Resultado:** `CAUSA RAIZ CORRIGIDA`

---

## 1. Causa raiz confirmada

**A hipótese da auditoria anterior estava correta.** Confirmei no código-fonte
instalado do `pgserver`, não por suposição.

### O mecanismo

`pgserver.get_server()` tem `cleanup_mode='stop'` como padrão
(`postgres_server.py:34`). O pacote mantém um registro em disco —
`<pgdata>/.handle_pids.json` — com os PIDs que "seguram" o cluster. Quando o
último handle é liberado, o `atexit` do processo roda:

```python
# postgres_server.py:203-220
def _cleanup(self) -> None:
    pids = self.global_process_id_list.get_and_remove(os.getpid())
    if pids != [os.getpid()]:
        return
    if self.cleanup_mode is None:
        return
    if self._postmaster_info is not None:
        if self._postmaster_info.process.is_running():
            pg_ctl(['-w', 'stop'], pgdata=self.pgdata, user=self.system_user)
```

### A sequência que derrubou o banco

O script antigo fazia:

```
get_server()  →  valida conexão  →  uvicorn falha (WinError 10048)  →  exit
                                                                        ↓
                                                              atexit → pg_ctl stop
                                                                        ↓
                                                  PostgreSQL PARA para todos
```

**Qualquer backend já em execução perdia o banco** e passava a responder
`HTTP 503 {"status":"degraded","banco":false}` — exatamente o sintoma relatado.

### Evidência direta

O registro em disco, no momento da auditoria:

```
.handoe_pids.json → [22820, 2560, 15388]
```

| PID | Estado |
|---|---|
| 22820 | **MORTO** |
| 2560 | **MORTO** |
| 15388 | vivo (era o `iniciar_backend.py`) |

Dois de três handles eram de processos mortos. O `_cleanup` só dispara quando
o **último** handle sai — bastava o 15388 terminar para o PostgreSQL morrer.

### A segunda falha

O script adquiria o PostgreSQL **antes** de verificar a porta HTTP. Erro de
ordem: consumia o handle e, ao falhar, disparava o cleanup.

---

## 2. As cinco defesas implementadas

`backend/scripts/iniciar_backend.py` foi reescrito.

### Defesa 1 — `cleanup_mode=None`

```python
servidor = get_server(str(data_dir), cleanup_mode=None)
```

O `pgserver` deixa de registrar o `atexit` de encerramento. **O PostgreSQL
sobrevive ao fim do processo Python.**

### Defesa 2 — a porta é verificada ANTES do PostgreSQL

```
1. Já existe backend saudável?  → reutiliza e sai (não toca no PG)
2. Porta livre?                 → se não, falha SEM tocar no PG
3. Adquire o cluster
```

Antes era: adquirir → descobrir que a porta está presa → morrer → derrubar.

### Defesa 3 — reutilização em vez de duplicata

Um backend só é considerado saudável se responder
`{"status":"ready","banco":true}`. Um 503 com `banco:false` **não** conta — é
justamente o sintoma a corrigir.

### Defesa 4 — distinção de três estados da porta

| Estado | Significado |
|---|---|
| `livre` | o bind funciona |
| `ocupada` | há processo respondendo HTTP |
| `orfa` | aceita TCP e não responde HTTP (socket de processo morto) |

### Defesa 5 — validação de conexão antes do FastAPI

Uma leitura comparando `current_database()` com o banco pedido. Falha cedo em
vez de subir um servidor que responderia 503 em toda consulta.

---

## 3. Sobre o estado da máquina

**A máquina NÃO reiniciou.** Verifiquei: último boot em **22/11/2026 17:54**,
uptime de 6,8 dias. A premissa do enunciado ("após desligar e ligar") não se
confirmou nesta sessão.

### Os sockets órfãos persistem

```
TCP  0.0.0.0:8000     LISTENING  24868   ← backend atual
TCP  127.0.0.1:8000   LISTENING  23668   ← MORTO
TCP  127.0.0.1:8000   LISTENING  2952    ← MORTO
```

**Testei `SO_REUSEADDR` com um servidor HTTP real:** o bind funcionou, e
**0 de 1 conexões foram capturadas** pelo socket novo. O tráfego continua indo
para os sockets mortos.

**Veredito:** `SO_REUSEADDR` **não** resolve. O handle pertence ao kernel.

### Por que não liberei

| Alternativa | Por que não |
|---|---|
| `netsh int ip reset` | **destrutivo**, exige reboot, altera toda a rede |
| `net stop/start TCPIP` | derruba a conectividade da máquina inteira |
| Trocar a porta | proibido pela tarefa |

**Registrei como pendência que exige reinício da máquina.** Não é falha de
código.

---

## 4. O script degrada com segurança

Quando `127.0.0.1` está preso mas `0.0.0.0` está livre, o script:

1. Usa `0.0.0.0` (a **porta continua 8000**)
2. **Avisa explicitamente** que `127.0.0.1` e `localhost` não responderão
3. Avisa que o proxy do Angular será afetado

**Não esconde o problema.** O usuário vê a causa, não um timeout silencioso.

---

## 5. Testes

`backend/tests/test_iniciar_backend.py` — **23 testes**, todos passando.

| Grupo | Testes | Trava |
|---|---|---|
| Utilidades | 5 | normalização de URI, mascaramento, extração de porta |
| **Porta antes do PG** | 3 | `get_server` **não** é chamado quando a porta está presa |
| **cleanup_mode** | 3 | análise AST: o kwarg só pode ser `None` |
| **Reutilização** | 4 | backend saudável não duplica; `banco:false` não conta |
| Estado da porta | 3 | sockets reais; `livre` vs `ocupado` |
| Validação | 2 | falha de banco não inicia o FastAPI |
| Ambiente do filho | 3 | URL só no env do filho; padrão = original; não escreve no `.env` |

### O teste central

```python
def test_porta_orfa_bloqueia_sem_tocar_no_pg(self, ...):
    """Socket órfão: sai com código 2 e NÃO chama get_server."""
    monkeypatch.setattr(m, "_estado_da_porta", lambda p, h="127.0.0.1": "orfa")
    monkeypatch.setitem(sys.modules, "pgserver", falso_com_asserção)
    assert m.main() == 2
    assert chamou["get_server"] is False
```

Se alguém reintroduzir a ordem antiga, este teste falha.

---

## 6. Resultados reais

| Verificação | Resultado |
|---|---|
| **Suíte completa** | **1169 passed, 14 skipped, 0 failed** (72,5 s) |
| Testes do inicializador | **23 passed** |
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 69 source files** |
| Build Angular produção | **PASS** — 289,32 kB (81,75 kB gzip) |
| Typecheck TypeScript | **PASS** |

### Cenários de inicialização validados

| Cenário | Comportamento | Resultado |
|---|---|---|
| Porta presa por órfão | Recusa, código 2, **PG intocado** | ✅ |
| Porta ocupada por outro | Recusa, código 2 | ✅ |
| Backend já saudável | Reutiliza, código 0, **não adquire PG** | ✅ |
| Porta livre | Inicia normalmente | ✅ |
| Banco indisponível | Falha antes do FastAPI | ✅ |

### Prova do ciclo de vida

Encerrei **8 processos** Python de uma vez:

```
PG antes: PID 9504
[8 processos encerrados]
PG depois: PID 9504    ← sobreviveu
```

Depois, encerrei o script novamente:

```
PG antes: PID 9504
[script encerrado]
PG depois: PID 9504    ← sobreviveu
```

**Com o código antigo, o PostgreSQL teria morrido nas duas.**

---

## 7. Validação dos endpoints

Backend em `0.0.0.0:8000`, banco original.

| Endpoint | Resultado |
|---|---|
| `GET /health` | **200** `{"status":"ok","version":"0.4.0"}` |
| `GET /health/ready` | **200** `{"status":"ready","banco":true}` |
| `GET /api/docs` | **200** |
| `POST /api/v1/auth/login` | **200** · `demo@flexcurtail.test` |
| `GET /api/v1/reconciliations` | **200** · **7.546** |
| `GET /api/v1/overview/summary` | **200** |
| `POST /api/v1/auth/logout` | **204** |

### Rotas: o 404 era correto

`/docs` está em **`/api/docs`** por configuração em `app/main.py`:

```python
docs_url="/api/docs",
openapi_url="/api/openapi.json",
```

O login é **POST** com prefixo `/api/v1`. **Nenhuma alteração de configuração
foi necessária** — o 404 não era bug.

---

## 8. Integridade do banco

| Grandeza | Baseline | Agora | Estado |
|---|---|---|---|
| Reconciliações | 7.546 | **7.546** | ✅ |
| Associações | 37.730 | **37.730** | ✅ |
| Evidências | 32 | **32** | ✅ |
| Hash da cadeia | `0f59ea1888091452` | **`0f59ea1888091452`** | ✅ |
| PostgreSQL | PID 9504 | **PID 9504** | ✅ mesmo processo |
| `.env` | 29/11 07:25 | **inalterado** | ✅ |
| Migrations | nenhuma | **nenhuma** | ✅ |
| Escritas no banco | 0 | **0** | ✅ |

---

## 9. Frontend

| Item | Estado |
|---|---|
| `API_BASE_PADRAO` | `/api/v1` (relativo) |
| Proxy `/api` | → `http://127.0.0.1:8000` |
| Build de produção | **PASS** |
| Typecheck | **PASS** |

**A configuração está correta** — aponta para `127.0.0.1:8000`, o endereço
canônico.

**O proxy não alcança o backend por causa do socket órfão**, não por
configuração errada. Alterar o `proxy.conf.json` para outro IP mascararia o
problema; não fiz isso.

---

## 10. Arquivos

| Arquivo | Ação |
|---|---|
| `backend/scripts/iniciar_backend.py` | **reescrito** — 5 defesas, ~340 linhas |
| `backend/tests/test_iniciar_backend.py` | **criado** — 23 testes |

**Nenhum outro arquivo foi alterado.** Backend, frontend, `.env`, migrations e
configuração: intocados.

---

## 11. Pendência que permanece

| # | Item | Depende de |
|---|---|---|
| 1 | Sockets órfãos em `127.0.0.1:8000` | **reiniciar a máquina** |

### O que isso afeta

Enquanto os sockets existirem, `127.0.0.1:8000` e `localhost:8000` não
respondem, e o proxy do Angular (que usa `127.0.0.1`) fica bloqueado.

**O backend funciona** — em `0.0.0.0:8000`, acessível por qualquer IP da
máquina (`http://192.168.0.102:8000`).

**Após reiniciar**, `--host 127.0.0.1` volta a funcionar e o proxy do Angular
passa a alcançar sem qualquer alteração.

---

## 12. Instruções mínimas

```bash
cd backend
source .venv/Scripts/activate
python scripts/iniciar_backend.py
```

O script:
- descobre a porta do PostgreSQL em tempo de execução
- valida a conexão antes de subir
- não derruba o banco ao sair
- recusa iniciar se a porta estiver presa (sem tocar no PostgreSQL)

Opções:

```bash
python scripts/iniciar_backend.py --recarregar
python scripts/iniciar_backend.py --port 8010
python scripts/iniciar_backend.py --banco flexcurtail_fase2
```

---

## 13. Critérios de conclusão

| Critério | Estado |
|---|---|
| Causa real identificada | ✅ `cleanup_mode='stop'` + ordem errada |
| Inicializador corrigido | ✅ 5 defesas |
| PostgreSQL original preservado | ✅ 7.546 / `0f59ea18` |
| Conexão estável | ✅ 200 após múltiplos ciclos |
| Backend na porta 8000 | ✅ em `0.0.0.0` |
| Health checks | ✅ `/health` e `/health/ready` |
| Login funciona | ✅ `demo@flexcurtail.test` |
| Rotas principais | ✅ 7.546 reconciliações |
| Proxy Angular | ⚠️ **bloqueado por socket órfão** — requer reboot |
| Frontend inicia | ✅ build e typecheck |
| Build de produção | ✅ PASS |
| Testes automatizados | ✅ 1169 passed |
| Sem processos duplicados | ✅ apenas pai/filho do uvicorn |
| Sem perda de dados | ✅ hash idêntico |

**Um critério não está plenamente atendido:** o proxy Angular depende de
`127.0.0.1`, que está preso. **Isso não é falha de código** — é um handle de
kernel que só o reboot libera.

**A causa raiz do problema relatado está corrigida e provada.** O ambiente
funciona; o que falta é liberar um socket que o Windows não devolve.
