# Validação real do Devin

**Data:** 28/11/2026 · **Chamadas realizadas:** **exatamente 1** · **Resultado:** `REPROVADO`

---

## 1. Resultado

# `REPROVADO`

A API do Devin **rejeitou** a autenticação. Nenhuma sessão foi criada.

```
HTTP 403  {"detail":"Unauthorized"}
```

Não foi 401 (credencial ausente ou malformada) nem 200. Foi **403** — a
credencial foi reconhecida como credencial, mas **não autorizada** para o
endpoint chamado.

---

## 2. Evidências técnicas

| Item | Valor |
|---|---|
| Horário UTC | `2026-11-28T23:42:25.506919+00:00` |
| Endpoint | `POST https://api.devin.ai/v1/sessions` |
| Método | `POST` |
| **Código HTTP** | **403** |
| **Corpo** | `{"detail":"Unauthorized"}` |
| Tempo de resposta | **0,94 s** |
| Identificador de sessão | **nenhum** |
| URL de sessão | **nenhuma** |
| `configurada` | `True` |
| `criada` | **`False`** |
| Repositório enviado | **não** |

---

## 3. Garantia de tentativa única

`criar_sessao()` **não tem loop de retry**. Verificado por inspeção:

```bash
grep -E "for tentativa|retry|max_tentativas" devin.py   # → nenhum resultado
```

É um único `cliente.post(...)` com `try/except` em volta. Timeout e erro de rede
retornam resultado, não retentam.

**Uma requisição real.** Nenhuma segunda tentativa.

---

## 4. A causa provável — e por que não corrigi

### O que eu havia notado antes da chamada

A credencial tem **prefixo `cog_`** (56 caracteres).

A própria docstring do módulo diz:

> Versão: **v1** (legada). A v3 (`/v3/organizations/{org_id}/sessions`) existe e é
> a recomendada para novos projetos, mas exige token de service user (**`cog_`**)
> e `org_id`.

**Há uma contradição interna no projeto:**

| Evidência | Aponta para |
|---|---|
| Prefixo da credencial `cog_` | **v3** (service user) |
| Código implementado | **v1** (`/v1/sessions`) |
| `org_id` nas configurações | **ausente** |
| Documentação (`INTEGRACOES.md`) | **v1** |

O `403 Unauthorized` é consistente com essa hipótese: um token de service user
apresentado ao endpoint v1 é reconhecido como token válido, mas sem permissão
para aquela rota — o que produz 403, não 401.

### Por que não corrigi

O protocolo é explícito:

> Se houver incompatibilidade entre a implementação e a API, não improvisar
> endpoints nem alterar o código para forçar o teste. Interromper e documentar o
> impedimento.

Migrar para v3 exigiria:
1. Adicionar `devin_org_id` à configuração (**alterar `.env`** — proibido).
2. Reescrever `criar_sessao` para `/v3/organizations/{org_id}/sessions`
   (**alterar código** — proibido).
3. Adaptar o parsing da resposta (`session_id` → estrutura v3).

São três alterações fora do escopo autorizado. **Não fiz nenhuma.**

---

## 5. O que a chamada comprova

| # | Pergunta | Resposta |
|---|---|---|
| 1 | O endpoint `/v1/sessions` existe? | **SIM** — respondeu, não deu 404 |
| 2 | Chegamos à API do Devin? | **SIM** — resposta JSON com `detail` |
| 3 | A credencial é aceita pela v1? | **NÃO** — 403 |
| 4 | O cliente monta o payload corretamente? | **não verificável** — rejeitado antes |
| 5 | É possível criar sessão sem repo? | **não verificável** nesta credencial |

**O item 1 é informação útil:** o código não está apontando para uma rota
inexistente. O problema é de autorização, não de URL.

---

## 6. Critérios de aprovação

| # | Critério | Estado |
|---|---|---|
| 1 | Credencial aceita pela API | **FALHOU** — 403 |
| 2 | API confirma criação da sessão | **FALHOU** |
| 3 | Identificador da sessão registrado | **N/A** |
| 4 | Sessão criada sem repositório | **N/A** |
| 5 | Exatamente uma chamada | **PASS** |
| 6 | Nenhuma alteração no projeto ou banco | **PASS** |

Quatro de seis não puderam ser cumpridos porque o critério 1 falhou primeiro.
Isso não é falha de execução — é o diagnóstico correto.

---

## 7. Distinção importante

**Não afirmo que o Devin não funciona.** Afirmo que:

- A credencial configurada **não autoriza** o endpoint v1.
- Nenhuma sessão foi criada.
- Nenhuma tarefa foi executada pelo Devin.
- Se o Devin tivesse concluído algo, eu não saberia — e não é o caso.

Sobre "Devin concluiu a tarefa": **não houve tarefa.** A sessão nunca nasceu.

---

## 8. Integridade do ambiente

| Verificação | Estado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico ao baseline |
| Hash da cadeia de auditoria | `0f59ea1888091452` — **idêntico** |
| `.env` | **hash `AE06C0E0…`** — **não alterado** |
| Código (`devin.py`) | **não modificado** (08:46, anterior à execução) |
| Migrations | **nenhuma** |
| Porta 8000 | **intacta** — responde 200 |
| GitHub | **não conectado** |
| Firecrawl / Resend / Gemini | **não chamados** |
| Deploy | **nenhum** |
| Script auxiliar | **removido** após uso |
| Credencial exposta | **não** |

---

## 9. Chamadas externas realizadas nesta validação

| # | Método | Endpoint | HTTP | Efeito |
|---|---|---|---|---|
| 1 | `POST` | `api.devin.ai/v1/sessions` | **403** | nenhum — rejeitado |

Consultas à documentação pública (`docs.devin.ai`) não são chamadas à API e não
consomem crédito.

---

## 10. O que desbloqueia

### Caminho A — confirmar o tipo de token

Se a credencial é de **service user** (`cog_`), ela é da v3. Nesse caso:

1. Obter o `org_id` da organização (painel Devin → Settings → Organization).
2. Adicionar `FLEXCURTAIL_DEVIN_ORG_ID` ao `.env`.
3. Implementar `/v3/organizations/{org_id}/sessions`.

Isso é **mudança de código + configuração** — exige autorização separada.

### Caminho B — obter token de usuário para a v1

Se preferir manter a implementação atual (v1), será necessário um token de
**usuário pessoal** (`apk_`), gerado em app.devin.ai → Settings → API Keys.

Isso também exige alterar o `.env`.

### Caminho C — verificar se a conta tem permissão

Um 403 também pode significar conta sem plano ativo ou sem permissão de criação
de sessões. Vale confirmar no painel antes de qualquer mudança de código.

**Não recomendo escolher por conta própria.** A decisão depende de qual tipo de
credencial você tem acesso.

---

## 11. Situação da integração Devin

| Aspecto | Estado |
|---|---|
| Cliente implementado | **sim** |
| Contrato v1 documentado | **sim** |
| Testes offline | **passando** |
| Chamada real | **executada e rejeitada** |
| Autenticação | **FALHOU — 403** |
| Criação de sessão | **nunca ocorreu** |

# `REPROVADO`

---

## 12. Comparação com as outras validações reais

| Serviço | Resultado | Causa |
|---|---|---|
| **Firecrawl** | **APROVADO** | contrato correto, chave aceita |
| **Resend** | **APROVADO** (2ª tentativa) | 1ª bloqueada por domínio `.local` |
| **Devin** | **REPROVADO** | credencial `cog_` × endpoint v1 |

Padrão observado: as três validações revelaram algo que teste offline não pega.
No Firecrawl, nada — o contrato estava certo. No Resend, um domínio inválido. No
Devin, uma credencial do tipo errado para a versão implementada.

**Esse é o valor da chamada real.** Mock valida lógica; produção valida
configuração.

---

## 13. Confirmações finais

- **Exatamente uma chamada de criação de sessão.** Nenhuma segunda.
- **Nenhuma sessão criada.** O Devin não executou tarefa alguma.
- **Nenhuma alteração no projeto ou no banco original.**
- **Nenhuma credencial exposta.**
- **Nenhuma correção aplicada.** Nada foi alterado para "fazer funcionar".
- **GitHub não conectado.**

---

## 14. Pendências

| # | Pendência | Depende de |
|---|---|---|
| 1 | Identificar tipo real da credencial Devin | você (painel Devin) |
| 2 | `org_id` para a v3, ou token `apk_` para a v1 | você |
| 3 | Migrar cliente para v3 (se aplicável) | autorização de código |
| 4 | Validar criação de sessão sem repo | nova chamada real |

Aguardo autorização separada. Não farei nova chamada nem alterarei código.
