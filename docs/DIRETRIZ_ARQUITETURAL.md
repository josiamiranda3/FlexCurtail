# Diretriz arquitetural — versão atual

Registra a decisão de escopo e o estado de validação. Substitui qualquer
planejamento anterior que tratasse a Plataforma de Integração restrita da CCEE
como requisito obrigatório.

---

## 1. Escopo das fontes

| Fonte | Situação |
|---|---|
| **ONS — MCP público** | **Em escopo**, implementada e validada |
| **CCEE — API pública CKAN** | **Em escopo**, implementada e validada |
| CCEE Plataforma de Integração (`PLDBSv1`) | **Fora de escopo** nesta versão |

### Por que PLDBSv1 está fora

É um produto distinto do portal de Dados Abertos. Exige:

- adesão formal à CCEE como agente ou consultoria com representação;
- certificado digital cadastrado;
- perfil de agente autorizado;
- autenticação mTLS + UsernameToken.

Nenhum desses requisitos está disponível neste ambiente. Mais importante: **nada
do núcleo de negócio depende dele**. O PLD horário completo — 2021 a 2026, mais o
histórico 2001–2020 — é publicado integralmente na API pública.

Implementar PLDBSv1 sem credencial legítima significaria simular autenticação.
Isso viola a regra de não fabricar evidência.

**Decisão:** não implementado. Reavaliar apenas se houver necessidade funcional
comprovada que a API pública não atenda.

---

## 2. O que foi preservado

| Item | Estado |
|---|---|
| Integração ONS MCP | **preservada** |
| Integração CCEE CKAN | **preservada** |
| Descoberta dinâmica de datasets/resources | **preservada** |
| Ingestão de 31.776 registros PLD (2026) | **preservada** |
| 35.040 registros PLD (2025) | **preservada** |
| CMO do ONS (69.888 observações) | **preservado** |
| 222.096 eventos ONS | **preservados** |
| Separação CMO / PLD | **verificada** |
| Proveniência, hashes, auditoria, idempotência | **verificadas** |
| Migrações e estrutura PostgreSQL | **inalteradas** (migration 0013 aditiva) |

Nenhum reset, limpeza destrutiva ou reconstrução de arquitetura foi executada
durante a auditoria.

---

## 3. Critérios de conclusão — verificação

| # | Critério | Estado | Evidência |
|---|---|---|---|
| 1 | ONS MCP funciona com dados reais | **PASS** | handshake 200, 4 tools, paginação real (4 páginas, 32 linhas), proveniência capturada |
| 2 | CCEE CKAN funciona com dados reais | **PASS** | 200, 7 resources descobertos, 31.776 obs. ingeridas, 0 rejeições |
| 3 | PLD e CMO separados | **PASS** | 0 registros cruzados em ambas as direções |
| 4 | Testes backend e frontend passam | **PASS** | 621 backend; build 274,51 kB; E2E 54/54 |
| 5 | Testes de integração e regressão passam | **PASS** | auditoria 40/40 contra fontes reais |
| 6 | Auditoria comprova integridade | **PASS** | 18 eventos, 0 elos quebrados; idempotência: 0 inseridos, total inalterado |
| 7 | Integrações adicionais com status individual | **PASS** | `/api/v1/sources/integrations`, 5 itens separados |

---

## 4. Proibições — conformidade

| Proibição | Situação |
|---|---|
| Não implementar PLDBSv1 | **cumprida** — ausente do código |
| Não exigir certificado para ingestão pública | **cumprida** — ambas as fontes sem autenticação |
| Não exigir perfil de agente | **cumprida** — nenhuma referência |
| Não criar dependência do PLDBSv1 | **cumprida** — importável sem nada da CCEE restrita |
| Não substituir CKAN por scraping | **cumprida** — só API documentada |
| Não inventar registros | **cumprida** — 0 sintéticos entre dados reais |
| Não marcar AVAILABLE sem validação real | **cumprida** — estado vem de verificação datada, com HTTP status |
| Não declarar teste externo aprovado sem execução | **cumprida** — auditoria executada, com timestamps |

---

## 5. Integrações adicionais

| Integração | Requer credencial | Estado | Bloqueia núcleo |
|---|---|---|---|
| ONS MCP | Não | conforme verificação | — (é o núcleo) |
| CCEE CKAN | Não | conforme verificação | — (é o núcleo) |
| Resend | Sim | `NOT_CONFIGURED` sem chave | **Não** |
| Firecrawl | Sim | `NOT_CONFIGURED` sem chave | **Não** |
| Devin | Sim | `NOT_CONFIGURED` sem chave | **Não** |

Ausência de credencial é `NOT_CONFIGURED` — estado próprio, não
"indisponibilidade". O núcleo roda completo sem qualquer uma delas.

Status em `GET /api/v1/sources/integrations`, com motivo por item.

---

## 6. Bugs encontrados e corrigidos na auditoria

A auditoria de regressão não foi formalidade: encontrou três defeitos reais.

### 6.1 SQL destrutivo virava "consulta vazia"

O servidor MCP bloqueia corretamente (`[ERRO] Comando bloqueado`), mas o cliente
interpretava a resposta como **sucesso com 0 linhas** — sem tabela, sem linhas.

Era exatamente o padrão proibido: *"nenhum erro vira `[]` silenciosamente"*. Um
bloqueio de segurança parecia consulta sem resultados.

Verificado com `DROP`, `DELETE`, `INSERT`, `CREATE`, `UPDATE`, `ATTACH`, `COPY` e
multi-statement. **Todos os 8 agora levantam `ConsultaRecusada`.** Consulta
legítima não é afetada (20 testes de regressão, incluindo falsos positivos).

### 6.2 Reingestão falhava por violação de unicidade

`raw_artifact` tem `UNIQUE(hash_sha256)`. Reingerir o mesmo arquivo tentava criar
**outro** artefato com o mesmo hash → `UniqueViolation`.

O correto é reutilizar o artefato existente: mesmo conteúdo, mesmo artefato.
**Corrigido:** reingestão agora resulta em 0 inseridos, 31.776 atualizados, total
inalterado.

### 6.3 Teste de endpoint esbarrava no rate limiter

Meu teste criava um segundo `TestClient`; o login consumia o limiter global e
retornava 429. A solução correta não foi afrouxar o limite, e sim **não criar
outro cliente**: os testes de endpoint foram para `test_api.py`, que já tem a
fixture autenticada.

---

## 7. Classificação

| Dimensão | Estado |
|---|---|
| Núcleo de negócio | **PASS** — opera sem qualquer credencial externa |
| Fontes ONS e CCEE | **PASS** — medidas contra as fontes reais |
| Integrações adicionais | **PREPARED** — aguardam credenciais |
| Deploy | **NOT TESTED** — sem acesso a host |
| CI remoto | **NOT TESTED** — sem acesso |

# `NÚCLEO VALIDADO; INTEGRAÇÕES EXTERNAS PREPARADAS`

As pendências restantes dependem de credenciais e acessos que não existem neste
ambiente. Nenhuma delas impede a operação do núcleo.
