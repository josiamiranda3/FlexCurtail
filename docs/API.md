# Inventário da API — FlexCurtail Reconciliation

Gerado a partir do registro efetivo da aplicação (`app.openapi()`), não por
contagem manual de decorators. Reproduza com:

```bash
cd backend
python scripts/inventario_api.py
```

## Contagem

| Categoria | Quantidade |
|---|---|
| **Total de operações HTTP** | **33** |
| Sob `/api/v1` | 31 |
| Fora do prefixo (saúde) | 2 |

> **Correção de registro.** O relatório anterior declarava 34. A revisão
> independente encontrou 31 decorators + 2 de health. O número efetivo,
> medido no OpenAPI, é **33** — a revisão contou corretamente os 31 de `/api` e
> os 2 de saúde, mas o total real é a soma (33), não 31. Nenhum endpoint
> artificial foi criado.

## Operações

| # | Método | Caminho | Router | Finalidade | Auth | Teste |
|---|---|---|---|---|---|---|
| 1 | GET | `/health` | `main` | Liveness | pública | `test_api::test_health` |
| 2 | GET | `/health/ready` | `main` | Readiness (banco) | pública | `test_api::test_ready_com_banco` |
| 3 | GET | `/api/v1/sources` | `dados` | Lista fontes | VIEWER | `test_api::test_listar_fontes` |
| 4 | GET | `/api/v1/sources/status` | `dados` | Estado das fontes | VIEWER | `test_api::test_ccce_nao_e_apresentada_como_ativa` |
| 5 | GET | `/api/v1/events` | `dados` | Lista eventos | VIEWER | `test_api::test_listar_eventos_paginado` |
| 6 | GET | `/api/v1/events/aggregate` | `dados` | Agregação diária | VIEWER | `test_api::test_agregado_eventos` |
| 7 | GET | `/api/v1/events/{id}` | `dados` | Detalhe do evento | VIEWER | `test_api::test_evento_detalhe` |
| 8 | GET | `/api/v1/prices` | `dados` | Lista preços | VIEWER | `test_api::test_listar_precos_com_decimal_string` |
| 9 | GET | `/api/v1/prices/series` | `dados` | Série para gráfico | VIEWER | `test_api::test_listar_precos_com_decimal_string` |
| 10 | GET | `/api/v1/ingestions` | `dados` | Histórico de ingestões | VIEWER | E2E `ingestoes` |
| 11 | GET | `/api/v1/ingestions/{id}` | `dados` | Detalhe da ingestão | VIEWER | E2E `ingestoes` |
| 12 | GET | `/api/v1/ingestions/{id}/errors` | `dados` | Diagnósticos | VIEWER | E2E `ingestoes` |
| 13 | GET | `/api/v1/overview/summary` | `operacao` | Panorama agregado | VIEWER | `test_api::test_overview` |
| 14 | GET | `/api/v1/reconciliations` | `operacao` | Lista associações | VIEWER | `test_api::test_listar_reconciliacoes` |
| 15 | GET | `/api/v1/reconciliations/summary` | `operacao` | Contagem por veredito | VIEWER | E2E `reconciliacao` |
| 16 | GET | `/api/v1/reconciliations/{id}` | `operacao` | Detalhe + evidências | VIEWER | `test_api::test_detalhe_reconciliacao_tem_evidencias` |
| 17 | POST | `/api/v1/reconciliations/run` | `operacao` | Executa reconciliação | **ANALYST** | `test_api::test_reconciliacao_escopo_maximo` |
| 18 | GET | `/api/v1/scenarios` | `operacao` | Lista cenários | VIEWER | E2E `cenarios` |
| 19 | POST | `/api/v1/scenarios` | `operacao` | Cria cenário | **ANALYST** | `test_api::test_fluxo_cenario_calculo_memoria` |
| 20 | GET | `/api/v1/scenarios/{id}` | `operacao` | Detalhe do cenário | VIEWER | E2E `cenarios` |
| 21 | GET | `/api/v1/calculations` | `operacao` | Lista cálculos | VIEWER | E2E `calculos` |
| 22 | POST | `/api/v1/calculations/run` | `operacao` | Executa cálculo | **ANALYST** | `test_api::test_fluxo_cenario_calculo_memoria` |
| 23 | GET | `/api/v1/calculations/{id}` | `operacao` | Detalhe do cálculo | VIEWER | `test_api::test_fluxo_cenario_calculo_memoria` |
| 24 | GET | `/api/v1/calculations/{id}/memory` | `operacao` | Memória de cálculo | VIEWER | `test_api::test_fluxo_cenario_calculo_memoria` |
| 25 | GET | `/api/v1/executions` | `operacao` | Histórico de execuções | VIEWER | E2E `execucoes` |
| 26 | GET | `/api/v1/audit` | `operacao` | Eventos de auditoria | VIEWER | `test_api_auditoria` |
| 27 | GET | `/api/v1/audit/verify` | `operacao` | Verifica cadeia | VIEWER | `test_api_auditoria::test_cadeia_integra_com_eventos` |
| 28 | GET | `/api/v1/config/integrations` | `config` | Estado das integrações | VIEWER | E2E `configuracoes` |
| 29 | GET | `/api/v1/config/integrations/status` | `config` | Testa conectividade | VIEWER | E2E `configuracoes` |
| 30 | GET | `/api/v1/config/limites` | `config` | Limites operacionais | VIEWER | E2E `configuracoes` |
| 31 | POST | `/api/v1/auth/login` | `operacao` | Autentica | pública | `test_api::test_login_valido_e_me` |
| 32 | POST | `/api/v1/auth/logout` | `operacao` | Encerra sessão | pública | `test_api::test_logout_invalida_sessao` |
| 33 | GET | `/api/v1/me` | `operacao` | Usuário da sessão | VIEWER | `test_api::test_login_valido_e_me` |

## Autenticação

Apenas três rotas dispensam sessão: `GET /health`, `GET /health/ready` e
`POST /auth/login`. `POST /auth/logout` é idempotente e não exige sessão válida.

Todas as demais exigem cookie `fc_session` (`HttpOnly`, `SameSite=Lax`,
assinado com HMAC-SHA256).

## Autorização por papel

| Papel | Nível | Pode |
|---|---|---|
| `VIEWER` | 1 | Todas as leituras |
| `AUDITOR` | 2 | + verificação de integridade |
| `ANALYST` | 3 | + `POST /reconciliations/run`, `POST /scenarios`, `POST /calculations/run` |
| `ADMIN` | 4 | + configurações e gestão de usuários |

As três rotas mutáveis de domínio exigem `ANALYST`. A verificação ocorre no
servidor (`requer_papel(...)`); o frontend apenas oculta o que o papel não pode
executar — nunca é a única barreira.

## Contrato de erro

```json
{ "error": { "code": "NOT_FOUND", "message": "...", "details": [],
             "correlationId": "...", "timestamp": "..." } }
```

## Paginação

```json
{ "items": [], "page": 1, "pageSize": 25, "total": 0,
  "totalPages": 0, "hasNext": false }
```

## Decimais

Serializados como **string decimal**. O frontend nunca converte para `number`
em valor monetário ou de energia.
