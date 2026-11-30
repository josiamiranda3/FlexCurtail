# Auditoria técnica — Devin v3 e Firecrawl

**Data:** 29/11/2026 · **Alterações:** **nenhuma** ·
**Chamadas externas:** **zero**

---

## 1. Resumo executivo

| Integração | Cliente | Credencial | Teste real | No produto |
|---|---|---|---|---|
| **Devin v3** | ✅ completo (559 linhas) | ✅ chave + org_id | ❌ **nunca** (v1 deu 403) | ❌ **nenhum consumidor** |
| **Firecrawl** | ⚠️ **dois clientes** | ✅ | ✅ `/v2/search` 200 | ❌ **nenhum consumidor** |

### As três descobertas que mudam o diagnóstico

**1. Firecrawl tem DOIS clientes coexistentes.**

| Arquivo | Versão | Linhas | Importado por | Consumido por |
|---|---|---|---|---|
| `infrastructure/firecrawl.py` | **v2** | 641 | ninguém | **ninguém** |
| `infrastructure/integracoes.py` | **v1** (legado) | 234 | `test_integracoes.py` | **ninguém** |

O teste real de 28/11 usou o **v2** (`/v2/search`). O `integracoes.py` é legado
e só sobrevive porque um teste o importa.

**2. `source.origem` só aceita `REAL` ou `SYNTHETIC`.**

```sql
CHECK (origem IN ('REAL', 'SYNTHETIC'))
```

**Não existe valor para conteúdo externo.** Qualquer fluxo que registre uma
fonte Firecrawl precisa de **migration** — ou de não usar `source`.

**3. Não há rota de ingestão HTTP.**

As rotas de `fontes.py` são `check`, `discover`, `resources`, `health`,
`integrations`. **Nenhuma ingere.** A ingestão só existe como script/serviço.

---

## 2. Estado real do Devin v3

### O cliente está tecnicamente completo

`app/infrastructure/devin.py` — 559 linhas.

| Aspecto | Implementação |
|---|---|
| Versão | **v3** (`VERSAO_API = "v3"`) |
| Base | `https://api.devin.ai` |
| Criação | `POST /v3/organizations/{org_id}/sessions` |
| Consulta | `GET /v3/organizations/{org_id}/sessions/{session_id}` |
| Auth | `Authorization: Bearer <cog_...>` |
| Payload | `SessionCreateRequest` — só `prompt` obrigatório |
| Sucesso | **200** (não 201, conforme contrato v3) |
| Erros | `ProblemDetail` (RFC 9457) |
| Timeout | **30 s** |
| Retry | **nenhum** — deliberado |

### Por que sem retry

Documentado no próprio código:

> *"429 e 5xx devolvem resultado com o código, e cabe ao chamador decidir.
> Retentar automaticamente em 429 pioraria o limite; em 5xx, criaria sessões
> duplicadas."*

### Tratamento de erro por código

```python
400: "requisicao malformada"
401: "credencial invalida ou ausente"
403: "sem permissao. A criacao exige 'UseDevinSessions'"
404: "organizacao ou endpoint nao encontrado"
409: "conflito de estado"
422: "validacao de campo falhou"
429: "limite de requisicoes excedido (sem retry automatico)"
```

### Campos deliberadamente nunca enviados

| Campo | Motivo |
|---|---|
| `create_as_user_id` | exigiria `ImpersonateOrgSessions` |
| `repos` | não há GitHub conectado |
| `playbook_id`, `secret_ids` | recursos não provisionados |
| `idempotent` | **não existe no v3** (era v1) |

### Proteção de segredo

```python
def _limpar_segredo(texto: str, segredo: str) -> str:
    if segredo and segredo in texto:
        return texto.replace(segredo, "[REDACTED]")
    return texto
```

Aplicada em **todo** detalhe de erro e falha de rede.

### Status: `IMPLEMENTADO` + `CONFIGURADO` + `TESTADO COM MOCK`

---

## 3. O erro 403 e a permissão `UseDevinSessions`

### O que o 403 de 28/11 realmente era

| Item | Valor |
|---|---|
| Endpoint testado | `POST https://api.devin.ai/**v1**/sessions` |
| HTTP | **403** `{"detail":"Unauthorized"}` |
| Interpretação | **versão errada**, não permissão ausente |

A credencial tem prefixo `cog_` — **Service User**. A documentação oficial diz
que ela autentica **apenas** em `/v3/organizations/{org_id}/*`. O 403 no v1 era
esperado.

### A permissão correta (correção da premissa)

O código já documenta a distinção (`devin.py:51-71`):

| Permissão | O que controla |
|---|---|
| **`UseDevinSessions`** (`org.devins.use`) | **criar sessões**; listar knowledge/pastas/playbooks |
| `ManageOrgSessions` | enviar mensagens, terminar, arquivar |

Citação da documentação no código:

> *"Requires a service user or personal access token with the
> `UseDevinSessions` (`org.devins.use`) permission at the organization level."*

**`ManageOrgSessions` não é a permissão de criação.**

### O que o projeto NÃO sabe

```python
# devin.py:69-71
# "Não afirmo que `org_admin` possui `UseDevinSessions`. Não há evidência
#  disponível no código ou na documentação consultada."
```

| Verificação | Estado |
|---|---|
| Chave existe | ✅ |
| `org_id` existe | ✅ |
| Service User identificado | ✅ (`cog_`) |
| **`org_admin` inclui `UseDevinSessions`?** | **desconhecido** |
| **v3 já foi chamado?** | **nunca** |

### Ação exata necessária (externa, manual)

```
1. Acessar app.devin.ai
2. Settings → Organization → Service Users
3. Localizar o Service User cuja credencial está no `.env`
4. Verificar se o role atribuído inclui `org.devins.use`
5. Se não incluir: adicionar a permissão `UseDevinSessions`
6. Salvar e aguardar propagação (pode levar alguns minutos)
```

**Não há como contornar por código.** A alternativa — usar credencial pessoal em
vez de Service User — mudaria a identidade da sessão e não é desejável.

### Status: `BLOQUEADO POR PERMISSÃO EXTERNA`

---

## 4. Evidências de testes do Devin

| Tipo | Existe? | Detalhe |
|---|---|---|
| **Unitário com mock** | ✅ **53 testes** | `test_devin.py` (42) + `test_devin_seguranca.py` (11) |
| Teste de conexão | ❌ | — |
| Teste autenticado | ❌ | — |
| **Criação real de sessão** | ❌ | **nunca** |
| Consulta de resultado | ❌ | — |

### O que os 53 testes cobrem

- Contrato v3 (payload, resposta, `session_id`)
- Ausência de `idempotent` (campo v1)
- `created_at` como inteiro Unix (não ISO)
- Cada código de erro com mensagem própria
- Segredo nunca em mensagem de erro
- Sem retry em 429/5xx
- Timeout → "a sessão PODE ter sido criada"

### O que nenhum teste cobre

**Nenhuma sessão real foi criada.** Os testes usam `httpx.MockTransport`.

**Consequência:** não sabemos se `UseDevinSessions` está concedida. O código pode
estar perfeito e ainda assim falhar com 403 no primeiro uso real.

---

## 5. Estado real do Firecrawl

### Dois clientes, um legado

#### Cliente canônico: `infrastructure/firecrawl.py` (v2)

| Aspecto | Implementação |
|---|---|
| Versão | **v2** |
| Scrape | `POST /v2/scrape` |
| Search | `POST /v2/search` |
| Chave | `firecrawl_api_key: SecretStr` |
| Timeout | **45 s** |
| Retry | `MAX_TENTATIVAS = 2` |
| Limites | 8 resultados, 400 chars de consulta, 2 MB de conteúdo |
| **SSRF** | bloqueia `localhost`, loopback, esquemas não-HTTP |

**Proteção SSRF verificada** (linhas 100-118):

> *"Rejeita esquemas não HTTP(S) e endereços internos/loopback"*

Lista de bloqueio inclui `"localhost"`.

#### Cliente legado: `infrastructure/integracoes.py` (v1)

| Aspecto | Implementação |
|---|---|
| Versão | **v1** (`/v1/scrape`) |
| Função | `coletar_pagina()` |
| Importado por | **apenas** `test_integracoes.py` |
| Consumido por | **ninguém** |

**É dívida técnica.** Não deve ser usado para nada novo.

### Quarentena: `confiavel=False` é constante

```python
@dataclass
class ResultadoColetaPublica:
    confiavel: bool = False
    pode_ingerir: bool = False

    def para_artefato_externo(self):
        return {
            "origem": "FIRECRAWL_EXTERNO",
            "confiavel": False,
            "pode_ingerir": False,
        }
```

**Não é calculado — é literal.** Nenhum caminho no código eleva esse valor.

### A garantia contra mistura com dado oficial

Docstring (`firecrawl.py:15-22`):

> *"- `confiavel = False` no objeto de resultado, sempre.*
> *- O conteúdo é **dado**, nunca instrução executável.*
> *- **Não há função que escreva conteúdo coletado em tabela de domínio.***
> *- Misturar com dado oficial é impossível por construção: não há caminho."*

**Verifiquei:** de fato, nenhuma função de `firecrawl.py` faz `session.add` ou
`commit`. O isolamento é real.

### Teste real de 28/11

| Item | Valor |
|---|---|
| Endpoint | `POST https://api.firecrawl.dev/**v2/search**` |
| HTTP | **200** |
| Resultados | **3** |
| Tempo | 3,23 s |
| Todos `confiavel=False` | **True** |

**O `coletar()` (scrape) nunca foi validado em produção** — endpoint, payload e
custo diferentes.

### Status: `IMPLEMENTADO` + `CONFIGURADO` + `TESTADO EM AMBIENTE REAL` (search) + `PENDENTE DE IMPLEMENTAÇÃO` (consumo)

---

## 6. Localização do cliente e seus métodos

### `firecrawl.py` — API pública

| Símbolo | Tipo | Função |
|---|---|---|
| `FirecrawlCliente` | classe | cliente principal |
| `.configurado` | property | a chave existe? |
| `.coletar(url, ...)` | método | scrape de uma página |
| `.buscar(consulta, ...)` | método | busca web |
| `ResultadoColetaPublica` | dataclass | resultado do scrape |
| `ResultadoBusca` | dataclass | resultado da busca |
| `CandidatoBusca` | dataclass | item individual |
| `ORIGEM_CONTEUDO_EXTERNO` | const | `"FIRECRAWL_EXTERNO"` |
| `EstadoColeta` | enum | estados do resultado |

---

## 7. Investigação da ausência de consumidor

### Varredura completa

```
grep -r "FirecrawlCliente|from app.infrastructure.firecrawl" app/
  → APENAS firecrawl.py:51 (no __all__) e :226 (a definição)
```

### Onde Firecrawl aparece hoje

| Local | O que faz |
|---|---|
| `config.py:77-80` | status em `/config/integrations` |
| `config.py:157-162` | idem (segundo bloco) |
| `fontes.py:30` | comentário |
| `status_integracoes.py:132-152` | status com `_http_alive` |

**Nenhum desses instancia o cliente.** Só verificam se a chave existe.

### Módulos verificados

| Módulo | Relação com Firecrawl |
|---|---|
| **Ingestão** | **nenhuma** — usa `ons.py` e `ccee_ckan.py` |
| **Sources** | **nenhuma** — fonte = ONS/CCEE, por migration |
| **Events** | **nenhuma** |
| **Evidence** | **nenhuma** |
| **Reconciliation** | **nenhuma** |

### Rotas de fontes existentes

| Rota | O que faz |
|---|---|
| `GET /sources/integrations` | status das integrações |
| `GET /sources/health` | estado de cada fonte |
| `POST /sources/check` | verifica disponibilidade |
| `POST /sources/discover` | descobre recursos |
| `GET /sources/{fonte}/resources` | lista recursos |

**Nenhuma ingere conteúdo.** A ingestão existe como serviço/script, não como
rota HTTP.

---

## 8. Fluxo funcional recomendado para o Firecrawl

### O que já existe

| Etapa | Existe? |
|---|---|
| Receber URL | ❌ |
| Coletar pelo Firecrawl | ✅ `coletar()` |
| Extrair/normalizar | ❌ |
| Identificar origem | ✅ `ORIGEM_CONTEUDO_EXTERNO` |
| Registrar fonte | ⚠️ `source` existe, mas constraint bloqueia |
| Associar a evidências | ❌ |
| Exibir no produto | ❌ |

### O bloqueio estrutural

```sql
-- source.origem
CHECK (origem IN ('REAL', 'SYNTHETIC'))
```

**Não há `EXTERNO`.** Registrar uma fonte Firecrawl em `source` exigiria
**migration**.

### O caminho que NÃO exige migration

`raw_artifact` já tem o que é preciso:

| Coluna | Serve? |
|---|---|
| `url_origem: Text` | ✅ guarda a URL |
| `hash_sha256` | ✅ deduplicação |
| `content_type` | ✅ |
| `tamanho_bytes` | ✅ |
| `ingestion_id` → FK | ⚠️ **exige um `ingestion`** |

E `ingestion.source_id` → `source` → constraint bloqueia.

**Conclusão:** o caminho `raw_artifact` **também** esbarra na constraint, porque
exige um `ingestion` que exige um `source` com origem válida.

### As duas opções

| Opção | Migration? | Custo |
|---|---|---|
| **A. Adicionar `EXTERNO` ao CHECK** | **SIM** (1 migration) | altera schema; 2 linhas de DDL |
| **B. Não persistir; devolver em memória** | **NÃO** | resultado não sobrevive ao restart |

### Recomendação: **Opção B para o Hack Brasil**

O Firecrawl é **ferramenta de coleta**, não fonte de verdade. Persistir conteúdo
externo no banco oficial cria risco de confusão — exatamente o que o projeto
vem evitando.

**Um endpoint que devolve o resultado em memória** (sem gravar) atende ao
requisito de demonstração sem tocar no schema:

```
POST /sources/collect
  body: {"url": "https://..."}
  → {origem: "FIRECRAWL_EXTERNO", confiavel: false, url, conteudo, hash}
```

O resultado é exibido na tela com o selo de "conteúdo externo, não confiável" e
**não é ingerido**.

### Onde o conteúdo externo apareceria

`source.origem = 'REAL'` já existe. O conteúdo coletado **não precisa virar
fonte** — aparece como resultado transitório, com origem distinta.

**O isolamento fica garantido pela arquitetura, não por um CHECK.**

---

## 9. Arquivos e componentes que seriam envolvidos

### Para o Firecrawl (Opção B — sem migration)

| Arquivo | Mudança | Esforço |
|---|---|---|
| `app/api/schemas_fontes.py` | schema `ColetaIn`/`ColetaOut` | novo |
| `app/api/routers/fontes.py` | `POST /sources/collect` | +30 linhas |
| — | *nada mais* | — |

**O cliente já está pronto.** Não precisa de alteração.

| Componente | Reutilizado |
|---|---|
| `FirecrawlCliente.coletar()` | ✅ |
| `ResultadoColetaPublica` | ✅ |
| `para_artefato_externo()` | ✅ |
| Proteção SSRF | ✅ |

### Para o Devin (após permissão)

| Arquivo | Mudança | Esforço |
|---|---|---|
| — | **nenhuma** | — |

**O cliente está pronto.** Basta a permissão ser concedida e uma chamada real.

Se quiser expor no produto, seria `POST /integrations/devin/session` — mas
**Devin não participa do fluxo do produto** (declarado no código: *"Não
participa da reconciliação, do cálculo nem da auditoria"*).

---

## 10. Lacunas confirmadas

### Firecrawl

| # | Lacuna | Severidade |
|---|---|---|
| F1 | **Nenhum consumidor** | alta |
| F2 | **Dois clientes coexistem** (v1 legado + v2) | média — confusão |
| F3 | `confiavel=False` é constante, não validado | **por desenho, correto** |
| F4 | `coletar()` (scrape) nunca testado em produção | média |
| F5 | Sem proteção explícita contra prompt injection | **ver seção 4** |
| F6 | `source.origem` não aceita valor externo | alta (se persistir) |

### Devin

| # | Lacuna | Severidade |
|---|---|---|
| D1 | **Nunca chamado no v3** | alta |
| D2 | `UseDevinSessions` não confirmada | **bloqueador externo** |
| D3 | Nenhum consumidor no produto | baixa (não é requisito) |

### Sobre F5 — prompt injection

Não há função de sanitização. **Mas** o isolamento é estrutural:

- O conteúdo **nunca** é escrito em tabela de domínio
- Não há caminho de `firecrawl` → `reconciliation`
- O resultado é devolvido como dado, não como instrução

**A proteção é arquitetural, não textual.** Se um dia o conteúdo for passado a um
modelo de IA, será preciso sanitização explícita — hoje não é.

---

## 11. Plano de implementação por integração

### Firecrawl — 3 passos, ~1 hora

| # | Passo | Migration? |
|---|---|---|
| 1 | Remover `integracoes.py` legado (pós-aprovação) | não |
| 2 | `POST /sources/collect` devolvendo em memória | **não** |
| 3 | Tela em Fontes com selo "conteúdo externo" | não |

### Devin — 2 passos, bloqueado

| # | Passo | Depende de |
|---|---|---|
| 1 | **Conceder `UseDevinSessions` no painel Devin** | **você** |
| 2 | Chamar `criar_sessao()` uma vez e validar | permissão |

**Nenhum código precisa mudar.**

---

## 12. Critérios objetivos de conclusão

### Firecrawl

| # | Critério | Como verificar |
|---|---|---|
| 1 | `POST /sources/collect` responde 200 | curl |
| 2 | Resultado tem `confiavel: false` | inspecionar JSON |
| 3 | URL original preservada | inspecionar JSON |
| 4 | Nada gravado em tabela de domínio | `SELECT count(*)` antes/depois |
| 5 | Tela exibe o conteúdo com aviso | manual |

### Devin

| # | Critério | Como verificar |
|---|---|---|
| 1 | `UseDevinSessions` concedida | painel Devin |
| 2 | `criar_sessao()` devolve `criada=True` | execução única |
| 3 | `session_id` presente | inspecionar resultado |
| 4 | `consultar_sessao()` devolve estado | execução única |
| 5 | HTTP 200 em ambas | log |

---

## 13. Riscos, dependências e custos

| Item | Risco | Dependência | Custo |
|---|---|---|---|
| Devin: permissão | **não sei se `org_admin` a tem** | painel Devin | 1 sessão (~ACU) |
| Devin: sessão duplicada em timeout | documentado no código | — | ACU duplicado |
| Firecrawl: scrape pago | `coletar()` consome crédito | — | 1 crédito/scrape |
| Firecrawl: conteúdo malicioso | isolamento arquitetural | — | — |
| Firecrawl: dois clientes | manutenção | — | — |

### Custos estimados das validações

| Ação | Custo |
|---|---|
| Devin: 1 sessão | consome ACU da organização |
| Firecrawl: 1 scrape | 1 crédito (free tier: 500/mês) |
| Firecrawl: 1 search | já validado |

**Menos de US$ 0,01 em ambos.**

---

## 14. Matriz final de status

| Etapa | Devin v3 | Firecrawl |
|---|---|---|
| **IMPLEMENTADO** | ✅ 559 linhas | ✅ 641 linhas (v2) |
| **CONFIGURADO** | ✅ chave + org_id | ✅ chave |
| **TESTADO COM MOCK** | ✅ **53 testes** | ✅ 24 + 35 testes |
| **TESTADO EM AMBIENTE REAL** | ❌ | ✅ `/v2/search` 200 |
| **INTEGRADO AO PRODUTO** | ❌ | ❌ |
| **BLOQUEADO POR PERMISSÃO EXTERNA** | ✅ **`UseDevinSessions`** | — |
| **PENDENTE DE IMPLEMENTAÇÃO** | (não é requisito) | ✅ endpoint + tela |

---

## Respostas objetivas

### 1. O Devin v3 está tecnicamente pronto e depende só de autorização externa?

**Sim e não.**

**Sim** para o código: cliente v3 completo, contrato verificado, 53 testes
offline, tratamento de erro por código, sem retry deliberado.

**Não** porque falta a **evidência de execução real**. O v3 nunca foi chamado.
O 403 foi no v1 — versão errada. Não sabemos se o Service User tem
`UseDevinSessions`.

**Tecnicamente pronto: SIM. Validado: NÃO.**

### 2. Qual ação exata libera `UseDevinSessions`?

```
app.devin.ai
  → Settings → Organization → Service Users
  → localizar o Service User da credencial no .env
  → verificar/atribuir a permissão `UseDevinSessions` (org.devins.use)
  → salvar e aguardar propagação
```

**Não verificável por código.** Requer acesso ao painel.

### 3. O Firecrawl já tem tudo no cliente para ser consumido?

**Sim.** `coletar()` e `buscar()` estão implementados, com:
- Proteção SSRF
- Timeout 45 s
- Retry com limite
- Estrutura de resultado pronta (`para_artefato_externo()`)
- `confiavel=False` constante

**Falta apenas o consumidor** — um endpoint que o chame.

### 4. Qual módulo é o ponto de integração mais adequado?

**`Fontes de dados`** (`app/api/routers/fontes.py`).

Motivos:
- É onde o status do Firecrawl já aparece
- É a tela de "origem de dados", semanticamente correta
- Já tem `POST /sources/check` e `/discover` — mesma família
- Não contamina `Eventos`, `Reconciliação` ou `Evidências`

### 5. É possível integrar Firecrawl sem alterar o banco?

**Sim — se o resultado não for persistido.**

Para devolver em memória: **não precisa de migration**.

Para **persistir**: precisa. `source.origem` só aceita `REAL`/`SYNTHETIC`, e
`raw_artifact` exige um `ingestion` que exige um `source` válido.

**Recomendação: não persistir.** Firecrawl é coleta, não verdade. Persistir
conteúdo externo no banco oficial cria o risco que o projeto evita.

### 6. Quais arquivos precisariam ser modificados?

**Firecrawl (Opção B, sem migration):**

| Arquivo | Mudança |
|---|---|
| `app/api/schemas_fontes.py` | **novo** — `ColetaIn`/`ColetaOut` |
| `app/api/routers/fontes.py` | **+30 linhas** — `POST /sources/collect` |
| `frontend/src/app/features/fontes/*` | **tela** com selo |

**Devin:** **nenhum arquivo.** Só conceder a permissão.

### 7. Menor implementação funcional para o Hack Brasil?

**Firecrawl:** um endpoint `POST /sources/collect` que:
1. Recebe URL
2. Chama `FirecrawlCliente.coletar()`
3. Devolve `{origem: "FIRECRAWL_EXTERNO", confiavel: false, url, hash, conteudo}`
4. **Não grava nada**

**+30 linhas em um arquivo.** Demonstra a integração, preserva o isolamento,
não toca no banco.

**Devin:** conceder a permissão + 1 chamada controlada. **Zero código.**

### 8. Ordem recomendada

```
1. [VOCÊ]  Conceder UseDevinSessions no painel Devin
2. [EU]    Validar Devin v3 com 1 sessão real
3. [EU]    Implementar POST /sources/collect (Firecrawl)
4. [EU]    Testar o endpoint
5. [EU]    Tela de coleta em Fontes com selo
6. [VOCÊ]  Autorizar 1 scrape real para validar coletar()
```

**Passos 1 e 2 são independentes de 3–5.** Podem correr em paralelo.
