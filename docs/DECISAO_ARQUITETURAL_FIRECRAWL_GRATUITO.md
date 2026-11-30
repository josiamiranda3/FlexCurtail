# Decisão arquitetural — Firecrawl sem custos

**Data:** 29/11/2026 · **Custo adicional:** **R$ 0** ·
**Alterações:** **nenhuma** · **Chamadas reais:** **zero**

---

## 1. Situação do plano gratuito

Consultado em `firecrawl.dev/pricing` (29/11/2026):

| Item | Free Plan |
|---|---|
| **Preço** | **$0/mês** |
| Cartão de crédito | **não exige** ("no cost, no card, no hassle") |
| **Créditos** | **1.000/mês** |
| Equivalência | **500 buscas** ou **1.000 páginas** scrape |
| Requisições concorrentes | **2** |
| Rate limit | **"Low rate limits"** (não especificado) |
| Suporte | não |

### Custo por operação

| Operação | Créditos |
|---|---|
| Scrape básico | **1 por página** |
| Map | 1 por chamada |
| **Search** | **2 por 10 resultados** |
| Formatos JSON/Question/Highlight | +4 por página |
| Interact (browser) | 2 por minuto |

**O scrape é a operação mais barata.** 1.000 páginas/mês sem custo.

### Pay-as-you-go

> *"...up to a monthly limit you set. **Paid plans only**."*

**Não há risco de cobrança automática no Free** — o recurso não existe nesse
plano.

---

## 2. Disponibilidade do Threat Protection

### O que a documentação diz

De `docs.firecrawl.dev/features/threat-protection`:

> *"Threat Protection is an **enterprise feature** and is **gated per
> organization**. Contact your Firecrawl account team to have it enabled."*

> *"Modes: **Off (default)** — no checks are performed."*

### Respostas diretas

| # | Pergunta | Resposta |
|---|---|---|
| 1 | O plano atual oferece Threat Protection? | **NÃO** — enterprise |
| 2 | Existe habilitação gratuita por equipe? | **NÃO documentada** |
| 3 | Exige Enterprise? | **SIM**, "gated per organization" |
| 4 | `threat_protection` do SDK v2 é utilizável? | **NÃO** na conta atual |
| 5 | O padrão é `Off`? | **SIM** — "no checks are performed" |
| 6 | Alternativa gratuita para redirects? | **NÃO documentada** |
| 7 | Custos ocultos? | **NENHUM** no Free |

### O endpoint existe, mas retorna 403

A referência da API documenta:

```
GET  /v2/team/threat-protection   → 200 | 403
PUT  /v2/team/threat-protection   → 200 | 403
```

O **403** é justamente o gate enterprise. **Não chamei** o endpoint (consumiria
requisição e não mudaria a decisão).

**Conclusão:** sem plano pago, o Firecrawl Cloud **não bloqueia destinos
internos nem re-checa redirecionamentos**.

---

## 3. Limites e créditos

| Recurso | Free |
|---|---|
| Créditos/mês | 1.000 |
| Scrapes | 1.000 |
| Buscas | 500 |
| Concorrência | 2 |
| Reset | mensal |
| Excedente | **para**, não cobra |

**Saldo insuficiente não gera cobrança** — a requisição falha. Isso é seguro
por construção com orçamento zero.

---

## 4. Análise do Firecrawl Local

### O que é

Do guia oficial de self-host (`docs.firecrawl.dev/contributing/self-host`):

- **Docker Compose**, release pinada `v2.11.162`
- API em **`http://localhost:3002`**
- `POST /v2/scrape` funcional
- **Auth desabilitada por padrão** ("This trusted-network quickstart disables
  API authentication")

### Componentes do stack

| Serviço | Papel |
|---|---|
| `api` | o serviço Firecrawl |
| `playwright-service` | renderização de página (Chromium) |
| PostgreSQL | fila |
| Redis | cache/fila |
| RabbitMQ | fila durável (opcional no primeiro run) |

### Requisitos — verificados na máquina

| Item | Estado |
|---|---|
| Docker instalado | **SIM** (29.8.2) |
| Docker Compose | **SIM** (v5.5.1) |
| **Daemon do Docker** | **PARADO** |
| RAM total | **5,8 GB** |
| **RAM livre** | **0,6 GB** |
| CPUs | 12 |

### O bloqueio real

**O stack exige Playwright + Chromium + Postgres + Redis simultaneamente.**
Consumo típico: **2–4 GB de RAM** só para o Chromium.

**A máquina tem 0,6 GB livres.** Não há folga para subir o stack sem desligar o
PostgreSQL do projeto, o backend e o frontend.

### O que o self-host NÃO tem (declarado na doc)

> *"...starts without **durable storage, TLS, high availability**, or every
> Firecrawl Cloud capability."*

> *"...is **not a production architecture**."*

| Ausente | Impacto |
|---|---|
| Durable storage | dados perdidos se o container recriar |
| TLS | tráfego local em claro |
| Alta disponibilidade | reinício derruba |
| Auth | **qualquer um na rede pode usar** |

### Compatibilidade com o Render

**Nenhuma.** O Render hospeda o backend FastAPI em container separado. Rodar o
Firecrawl Local junto exigiria:

- Um segundo serviço Docker no Render (plano pago)
- Ou o stack inteiro no mesmo container (complexidade + RAM)

**Não é viável com orçamento zero.**

### Compatibilidade com o cliente v2

| Item | Compatível? |
|---|---|
| `POST /v2/scrape` na 3002 | **SIM** — mesma rota |
| Payload (`url`, `formats`, `onlyMainContent`) | **SIM** |
| Auth `Bearer` | funciona (ou desnecessária) |
| **Trocar a URL base** | **exigiria alterar `firecrawl.py`** |

O cliente tem `FIRECRAWL_URL` como **constante de módulo**:

```python
FIRECRAWL_URL = f"https://api.firecrawl.dev/{VERSAO_API}/scrape"
```

Apontar para `localhost:3002` exigiria torná-la configurável — **alteração de
código**, fora do escopo desta tarefa.

### Veredito

**Tecnicamente possível, operacionalmente inviável nesta máquina.**

| Critério | Avaliação |
|---|---|
| Docker disponível | ✅ |
| Daemon ativo | ❌ |
| RAM suficiente | ❌ **0,6 GB livre** |
| Viável no Render | ❌ |
| Exige alterar o cliente | ⚠️ sim |

---

## 5. Análise de fontes autorizadas

### A proposta

Substituir "qualquer URL" por "somente domínios aprovados".

```python
ALLOWLIST = frozenset({
    "ons.org.br",
    "ccee.org.br",
    "aneel.gov.br",
    "epe.gov.br",
})
```

### Controles que a allowlist cobre

| Vetor | Coberto? | Como |
|---|---|---|
| URL para IP privado | **SIM** | `ipaddress` (já implementado) |
| Hostname → IP privado | **SIM** | DNS validado (já implementado) |
| **Domínio não aprovado** | **SIM** | allowlist |
| Subdomínio malicioso | **SIM** | comparar sufixo, não substring |
| Porta não padrão | **SIM** | só 80/443 |
| Protocolo não HTTP | **SIM** | já implementado |
| **DNS rebinding** | **NÃO** | ver risco residual |
| **Redirect para destino privado** | **NÃO** | ver risco residual |
| Volume de requisições | **parcial** | rate limit por usuário |

### A armadilha do subdomínio

```python
# ERRADO — "ons.org.br.attacker.com" contém "ons.org.br"
if dominio_permitido in host:
    return True

# CERTO — compara o sufixo real
if host == dominio or host.endswith("." + dominio):
    return True
```

**Substring permite `ons.org.br.attacker.com`.** Sufixo com ponto não.

### Risco residual — declarado explicitamente

**A allowlist NÃO é proteção SSRF completa.**

| Cenário | A allowlist impede? |
|---|---|
| Coletar `www.ons.org.br/dados` | não impede (é permitido) |
| `www.ons.org.br` redireciona 302 → `169.254.169.254` | **NÃO IMPEDE** |
| DNS de `www.ons.org.br` muda entre validação e requisição | **NÃO IMPEDE** |

**Por que:** a requisição é executada nos servidores do Firecrawl. Ele resolve o
DNS e segue o `Location` **na infraestrutura dele**. Minha validação acontece
antes, em outra máquina.

**A allowlist reduz a superfície** — de "qualquer domínio do mundo" para "4
domínios de agências públicas". Mas **não fecha** o vetor de redirecionamento.

### Comparação honesta

| Abordagem | Superfície | Fecha redirect? |
|---|---|---|
| Sem allowlist (hoje) | qualquer URL pública | ❌ |
| `ipaddress` + DNS (feito) | URL inicial validada | ❌ |
| **+ allowlist** | **4 domínios** | **❌** |
| + Threat Protection (pago) | idem | **✅** |

**A allowlist melhora, não resolve.**

---

## 6. Matriz comparativa

| Critério | **A. Cloud Free sem controle** | **B. Firecrawl Local** | **C. Cloud Free + allowlist** |
|---|---|---|---|
| **Custo** | R$ 0 | R$ 0 | **R$ 0** |
| Créditos | 1.000/mês | ilimitado | **1.000/mês** |
| SSRF — URL inicial | ✅ `ipaddress` | ✅ independente (local) | ✅ |
| SSRF — DNS | ✅ | ✅ | ✅ |
| **SSRF — redirect** | ❌ | **✅ (local, sem proxy remoto)** | ❌ |
| Superfície de domínios | qualquer | qualquer | **4 domínios** |
| Complexidade | baixa | **alta** (5 containers) | **média** |
| RAM necessária | 0 | **2–4 GB** | **0** |
| RAM disponível | — | **0,6 GB** ❌ | — |
| Cliente v2 compatível | ✅ | ⚠️ exige URL configurável | **✅** |
| Angular compatível | ✅ | ✅ | ✅ |
| Render compatível | ✅ | **❌** | ✅ |
| Adequação Hack Brasil | parcial | **inviável aqui** | **boa** |
| Evolução futura | limitada | alta | alta |

### Análise

**A — Cloud Free sem allowlist.** Simples, mas aceita qualquer domínio público.
Com `ipaddress` + DNS já implementados, o vetor direto está fechado. O redirect
permanece. **Superfície larga demais para expor ao usuário.**

**B — Firecrawl Local.** Seria a única opção que **fecha o redirect** (a coleta
acontece na máquina local, sem proxy remoto — a validação e a requisição usam a
mesma rede). **Mas não cabe na máquina**: 0,6 GB livres contra 2–4 GB
necessários. E não vai ao Render.

**C — Cloud Free + allowlist.** Reduz a superfície de "internet inteira" para
"4 domínios de agências públicas". Não fecha o redirect, mas torna o abuso
**muito menos provável** — e um redirect a partir do site do ONS para
`169.254.169.254` seria um comprometimento do próprio ONS.

---

## 7. Riscos residuais

| # | Risco | Presente em C? | Severidade | Mitigação |
|---|---|---|---|---|
| R1 | Redirect para destino interno | **SIM** | média | aceitar (ver abaixo) |
| R2 | DNS rebinding | **SIM** | baixa | idem |
| R3 | Consumo de créditos | sim | baixa | rate limit + limite mensal |
| R4 | Conteúdo externo tratado como verdade | **NÃO** | — | `confiavel=False` |
| R5 | Prompt injection | **NÃO** | — | não é enviado a IA |

### Por que R1 e R2 são aceitáveis em C

**A superfície exige comprometer um site do governo.** Para explorar o redirect,
o atacante precisaria:

1. Controlar uma página nos 4 domínios aprovados, **ou**
2. Comprometer o DNS de uma agência federal

**Nesse cenário, o SSRF é o menor dos problemas.**

Com a allowlist, o atacante **não escolhe o domínio**. Ele só pode coletar
páginas que já estão nos sites aprovados.

### O que ainda seria necessário para exposição pública real

| # | Controle | Custo |
|---|---|---|
| 1 | Threat Protection | **pago** |
| 2 | Rate limit por usuário | código |
| 3 | Auditoria de URLs | código |
| 4 | Revisão das páginas coletadas | processo |

**O item 1 está fora do orçamento.** Os itens 2–4 são código.

---

## 8. Arquitetura recomendada

### Decisão: **Alternativa C**, com uma restrição adicional

```
┌─────────────────────────────────────────────────────────┐
│  Frontend (Fontes)                                       │
│  campo de URL + selo "conteúdo externo"                  │
└────────────────────┬────────────────────────────────────┘
                     │ POST /sources/collect
                     ▼
┌─────────────────────────────────────────────────────────┐
│  Backend — validação em 3 camadas                        │
│                                                          │
│  1. url_publica_valida()   ← já implementado             │
│     ipaddress IPv4/IPv6 + DNS                            │
│                                                          │
│  2. allowlist de domínios  ← a implementar               │
│     4 domínios.origem pública                            │
│                                                          │
│  3. rate limit por usuário ← a implementar               │
└────────────────────┬────────────────────────────────────┘
                     │ FirecrawlCliente.coletar()
                     ▼
┌─────────────────────────────────────────────────────────┐
│  Firecrawl Cloud Free (1.000 créditos/mês)               │
│  sem Threat Protection → redirect NÃO bloqueado          │
└────────────────────┬────────────────────────────────────┘
                     │ resultado
                     ▼
┌─────────────────────────────────────────────────────────┐
│  Resposta em memória — NADA persiste                     │
│  confiavel=False · origem=FIRECRAWL_EXTERNO              │
└─────────────────────────────────────────────────────────┘
```

### Os quatro pilares

| # | Pilar | Estado |
|---|---|---|
| 1 | Cliente v2 reutilizado | ✅ já existe |
| 2 | Validação `ipaddress` + DNS | ✅ **já implementado** |
| 3 | **Allowlist de domínios** | a implementar |
| 4 | Sem persistência | ✅ por construção |

### A restrição adicional

**Em produção (Render), a funcionalidade permanece DESABILITADA** até que
exista um controle de redirect.

Motivo: o backend público aceitaria requisições de qualquer usuário. Com a
allowlist, o risco é baixo — mas **não é zero**, e não posso comprová-lo como
fechado.

**Em desenvolvimento local, fica habilitada** para demonstração controlada.

### Como implementar a restrição

```python
# config.py
firecrawl_coleta_habilitada: bool = False   # padrão: desligado

# Ao ligar em prod, exigir também a allowlist preenchida
```

**Uma variável de ambiente decide.** Sem ela, o endpoint responde 503 com
mensagem clara.

---

## 9. Custos previstos

| Item | Custo |
|---|---|
| Firecrawl Cloud Free | **R$ 0** |
| 1.000 créditos/mês | **R$ 0** |
| Threat Protection | **não contratado** |
| Firecrawl Local | **R$ 0** (não usado) |
| Render | plano free (já existente) |
| Supabase | plano free (já existente) |
| **TOTAL ADICIONAL** | **R$ 0** |

### Sem risco de cobrança

| Cenário | O que acontece |
|---|---|
| Créditos esgotados | requisição **falha**, não cobra |
| Pay-as-you-go | **não existe** no Free |
| Cartão cadastrado | **não exigido** |
| Excedente | **bloqueado** |

**O plano Free não tem mecanismo de cobrança automática.** É seguro por
construção.

### Orçamento de créditos para validação

| Ação | Créditos |
|---|---|
| 1 scrape de teste | 1 |
| 5 demonstrações | 5 |
| **Total previsto** | **~10 de 1.000** |

**1% do saldo mensal.**

---

## 10. Próximos passos

### Ordem recomendada

| # | Passo | Custo | Altera código? |
|---|---|---|---|
| 1 | Implementar allowlist com comparação de sufixo | R$ 0 | sim |
| 2 | Testes da allowlist (incluindo `ons.org.br.attacker.com`) | R$ 0 | sim |
| 3 | Adicionar `firecrawl_coleta_habilitada` (padrão `False`) | R$ 0 | sim |
| 4 | Criar `POST /sources/collect` com as 3 camadas | R$ 0 | sim |
| 5 | Tela em Fontes com selo e aviso | R$ 0 | sim |
| 6 | **1 scrape real** de página pública do ONS | **1 crédito** | não |
| 7 | Confirmar `confiavel=False` e nada no banco | R$ 0 | não |

**Passos 1–5 não consomem crédito.** O passo 6 gasta **1 crédito** e exige
autorização.

### O que NÃO fazer

| Item | Motivo |
|---|---|
| Contratar Threat Protection | enterprise, pago |
| Instalar Firecrawl Local | 0,6 GB RAM livre |
| Subir o stack Docker | 2–4 GB necessários |
| Habilitar coleta em produção | sem controle de redirect |
| Prometer SSRF completa | seria falso |

### Critério para habilitar em produção

| # | Condição |
|---|---|
| 1 | Allowlist implementada e testada |
| 2 | Rate limit por usuário ativo |
| 3 | Auditoria de URLs solicitadas |
| 4 | OU Threat Protection contratado |

**Sem os quatro, a funcionalidade fica desligada em produção.**

---

## Conclusão

### A decisão

**Alternativa C** — Firecrawl Cloud Free com allowlist de domínios.

**Razões:**

1. **Único caminho com custo zero real** — e sem mecanismo de cobrança
2. **Reutiliza 100% do cliente v2** — zero código novo no cliente
3. **Soma-se à proteção já implementada** (`ipaddress` + DNS)
4. **Reduz a superfície** de "internet" para "4 domínios do governo"
5. **Não persiste nada** — `confiavel=False` estrutural
6. **Compatível com Render, Angular e o cliente atual**

### O que NÃO afirmo

**Não afirmo proteção SSRF completa.** O redirecionamento para destino privado
continua possível na infraestrutura do Firecrawl. A allowlist mitiga, não fecha.

**Por isso a funcionalidade fica desabilitada em produção** até existir um
controle de redirect — que só o Threat Protection enterprise oferece.

### O que está pronto

| Item | Estado |
|---|---|
| Cliente v2 | **IMPLEMENTADO** |
| Validação `ipaddress` IPv4/IPv6 | **IMPLEMENTADO** |
| Validação de DNS | **IMPLEMENTADO** |
| `confiavel=False` | **IMPLEMENTADO** |
| Teste real (`/v2/search`) | **TESTADO EM AMBIENTE REAL** |
| Allowlist | **PENDENTE** |
| Rota de coleta | **PENDENTE** |
| Tela | **PENDENTE** |

**Faltam 3 itens.** Todos custam R$ 0 e reutilizam o que existe.
