# Relatório de segurança

Revisão objetiva do FlexCurtail Reconciliation. Registra o que foi **verificado
com teste** e o que permanece não testado — sem mecanismos fictícios.

Data: 26/11/2026 · Ambiente: `dev`/`test`, PostgreSQL local.

---

## 1. Autenticação

| Controle | Estado | Evidência |
|---|---|---|
| Sessão em cookie `HttpOnly` | **PASS** | `test_cookie_e_httponly_e_samesite` |
| `SameSite=Lax` | **PASS** | mesmo teste |
| `Secure` em produção | **PASS** | `secure=s.ambiente == "prod"` |
| Assinatura HMAC-SHA256 | **PASS** | `core/security.py` |
| Token adulterado rejeitado | **PASS** | `test_token_adulterado_e_rejeitado` |
| Nada em `localStorage` | **PASS** | busca no frontend: nenhuma ocorrência |
| Senha com PBKDF2 (260k iterações) | **PASS** | `core/security.py` |
| Comparação em tempo constante | **PASS** | `hmac.compare_digest` |

### Limitação declarada

PBKDF2-HMAC-SHA256 em vez de Argon2id. É adequado, mas Argon2id seria preferível
contra ataque com GPU. Não é bloqueador para o hackathon; está registrado.

---

## 2. Autorização (RBAC)

Hierarquia: `VIEWER` < `AUDITOR` < `ANALYST` < `ADMIN`.

| Controle | Estado | Evidência |
|---|---|---|
| VIEWER não executa reconciliação | **PASS** | 403 `INSUFFICIENT_ROLE` |
| VIEWER não cria cenário | **PASS** | 403 |
| VIEWER não executa cálculo | **PASS** | 403 |
| VIEWER pode ler | **PASS** | 200 |
| Papel não escala pelo corpo | **PASS** | `test_login_ignora_campo_papel` |
| Papel lido do banco em cada request | **PASS** | `usuario_atual` resolve por id |

**O frontend apenas oculta o que o papel não pode fazer.** A barreira real é o
`requer_papel(...)` no servidor — testado com o papel mais baixo.

---

## 3. Exposição de dados

| Controle | Estado | Evidência |
|---|---|---|
| 11 rotas de leitura exigem sessão | **PASS** | parametrizado, todas 401 |
| Sem sessão não vaza `items` | **PASS** | asserção explícita |
| Erro 404 não expõe stack trace | **PASS** | busca por `traceback`, `sqlalchemy`, `psycopg` |
| Erro 500 não expõe exceção | **PASS** | `handler_generico` devolve só código + correlationId |
| Erro sempre traz `correlationId` | **PASS** | `test_erro_tem_correlation_id` |
| Logs não contêm senha/token | **PASS** | busca automatizada no `app/` |
| Chave Devin não vaza em erro | **PASS** | `test_segredo_nao_vaza_no_detalhe` |

---

## 4. CORS

| Controle | Estado | Evidência |
|---|---|---|
| Origem não autorizada não recebe `Allow-Origin` | **PASS** | `test_origem_nao_autorizada...` |
| Origem autorizada recebe | **PASS** | `test_origem_autorizada...` |
| Configurável por ambiente | **PASS** | `FLEXCURTAIL_CORS_ORIGINS` |
| `allow_credentials=True` com origem explícita | **PASS** | não usa `*` com credenciais |

---

## 5. Rate limiting

| Controle | Estado | Evidência |
|---|---|---|
| Janela deslizante de 60s por IP | **PASS** | `main.py` |
| Excesso retorna 429 `RATE_LIMITED` | **PASS** | `test_excesso_de_requisicoes_retorna_429` |

### Limitação declarada

O contador é **em memória do processo**. Com múltiplas instâncias, cada uma tem
seu próprio contador — o limite efetivo é `N × limite`. Para produção
multi-instância, exigiria Redis. **Não é bloqueador para a demonstração**, mas
está registrado.

---

## 6. Injeção de SQL

| Controle | Estado | Evidência |
|---|---|---|
| Nenhum `f-string` em `text(...)` | **PASS** | busca automatizada: 0 achados |
| Consultas via ORM parametrizado | **PASS** | SQLAlchemy `select()` |
| Validação de entrada por Pydantic | **PASS** | schemas da API |
| Parâmetros de query validados por `pattern` | **PASS** | ex.: `subsistema` só aceita `N|NE|S|SE` |

---

## 7. Banco de dados

| Controle | Estado | Evidência |
|---|---|---|
| Trigger append-only em `audit_event` | **PASS** | bloqueia UPDATE e DELETE |
| Cadeia de hash detecta adulteração | **PASS** | `CONTEUDO_ALTERADO` |
| `statement_timeout` | **PASS** | 120s |
| `idle_in_transaction_session_timeout` | **PASS** | 300s |
| Rollback em todos os caminhos | **PASS** | `dependencia_sessao` |
| Guarda de operação destrutiva | **PASS** | 17 testes |
| Constraints de domínio | **PASS** | `verify_c1_and_constraints.py` |

### Guarda de operação destrutiva

Cinco scripts desativam o trigger e apagam auditoria. Exigem **duas**
confirmações: `AMBIENTE` ∈ {test, dev} e `ALLOW_DESTRUCTIVE=1`. Verificado que
recusa em `prod` mesmo com a flag.

---

## 8. Segredos

| Controle | Estado | Evidência |
|---|---|---|
| `.env` no `.gitignore` | **PASS** | `.gitignore` |
| `.env.example` sem valores | **PASS** | todas as chaves vazias |
| Nenhum segredo no pacote | **PASS** | `empacotar.py` verifica antes de gravar |
| Varredura de padrões (`re_`, `fc-`, `cog_`, `sk-`) | **PASS** | 3 falsos positivos investigados e confirmados como dev |
| `SecretStr` para chaves | **PASS** | `config.py` |

O empacotador **recusa gerar o ZIP** se encontrar padrão de segredo. Ele já
bloqueou uma geração durante esta sessão, por três URLs de banco com senha de
desenvolvimento — que foram confirmadas como placeholders, não segredos.

---

## 9. Dependências

| Controle | Estado |
|---|---|
| `pip audit` / `npm audit` | **NOT TESTED** — ferramenta não executada |
| Versões travadas | **PASS** — `requirements.txt` com pin exato |
| Dependências de produção | mínimas (FastAPI, SQLAlchemy, psycopg, Pydantic, httpx) |

Não executei auditoria de vulnerabilidades de dependências. Declarar isso como
"limpo" seria alegação sem evidência.

---

## 10. Itens não testados

| Item | Estado | Motivo |
|---|---|---|
| TLS/HTTPS ponta a ponta | **NOT TESTED** | sem deploy |
| `Secure` cookie em produção real | **NOT TESTED** | depende de HTTPS |
| Rate limit distribuído | **NOT TESTED** | single-process |
| WAF / DDoS | **NOT TESTED** | infraestrutura |
| Pentest externo | **NOT TESTED** | fora do escopo |
| Auditoria de dependências | **NOT TESTED** | ferramenta não executada |
| RLS do PostgreSQL | **N/A** | autorização é na aplicação, não no banco |

---

## 11. Resumo

**Implementado e testado:** autenticação, autorização, CORS, rate limit (local),
proteção contra injeção, integridade de auditoria, guarda de operação
destrutiva, sanitização de erro, gestão de segredos.

**25 testes de segurança automatizados** + 17 da guarda de ambiente.

**Não testado:** tudo que depende de infraestrutura publicada. Não há
vulnerabilidade conhecida em aberto; há itens cuja verificação exige ambiente que
não temos.
