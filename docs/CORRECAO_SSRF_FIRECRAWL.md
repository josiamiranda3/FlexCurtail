# Correção SSRF — cliente Firecrawl v2

**Data:** 29/11/2026 · **Correção:** `CONCLUÍDA` ·
**Testes novos:** 66 · **Suíte:** `1282 passed`

---

## 1. Causa raiz

### A validação anterior

`app/infrastructure/firecrawl.py`, `url_publica_valida()`:

```python
internos = {
    "localhost", "127.0.0.1", "0.0.0.0", "::1",
    "metadata.google.internal",
}
if host in internos or host.startswith("127.") or host.endswith(".local"):
    return False, f"host interno nao permitido: {host}"
```

**Dois defeitos:**

1. **Lista fixa** — só reconhece o que está escrito nela.
2. **`startswith("127.")`** — comparação textual, cobre apenas um dos muitos
   caminhos para loopback.

**Nada verificava faixas de IP.** `10.0.0.0/8`, `172.16.0.0/12`,
`192.168.0.0/16` e `169.254.0.0/16` passavam.

### O impacto medido

| URL | Antes | Depois |
|---|---|---|
| `http://10.0.0.1/x` | **aceita** ❌ | rejeitada ✅ |
| `http://192.168.0.1/x` | **aceita** ❌ | rejeitada ✅ |
| `http://169.254.169.254/x` | **aceita** ❌ | rejeitada ✅ |

`169.254.169.254` é o **endpoint de metadados de instância cloud** — o alvo
clássico de SSRF. Enviá-lo ao Firecrawl faria o serviço remoto buscar dados da
própria infraestrutura de nuvem.

**Não era explorável** porque não havia rota aceitando URL de usuário. Mas
seria a primeira brecha ao criar uma.

### Por que passou despercebido

A auditoria anterior testou `localhost`, `127.0.0.1` e `file://` — **todos
bloqueados**. Concluí que a proteção funcionava. Não testei faixas privadas.

**Foi o teste com `10.0.0.1` que revelou o problema.**

---

## 2. Estratégia adotada

### `ipaddress` em vez de comparação textual

```python
checagens = (
    (ip.is_unspecified, "endereco nao especificado"),
    (ip.is_loopback, "loopback"),
    (ip.is_link_local, "link-local"),
    (ip.is_multicast, "multicast"),
    (ip.is_private, "rede privada"),
    (ip.is_reserved, "endereco reservado"),
)
```

**Por que importa:** `127.0.0.1`, `0x7f000001`, `2130706433` e `::ffff:127.0.0.1`
são todos loopback. `ipaddress` normaliza e classifica por faixa real — a
comparação textual só pegaria a primeira forma.

### IPv4 mapeado em IPv6

```python
if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
    ip = ip.ipv4_mapped
```

`::ffff:127.0.0.1` é loopback disfarçado de IPv6. Sem desembrulhar, `is_loopback`
do IPv6 retornaria `False`.

### DNS: validar todos os registros

```python
for familia, _, _, _, sockaddr in infos:
    ...
    motivo = _ip_proibido(ip)
    if motivo:
        return False, f"host {host} resolve para {motivo} ({bruto})"
```

**Se qualquer registro for privado, a URL inteira é rejeitada.**

**Por que:** quem controla o DNS controla a ordem da resposta. Aceitar "o
primeiro é público" deixa o destino ao sabor do atacante.

### Credenciais e portas

```python
if partes.username is not None or partes.password is not None:
    return False, "url com credenciais embutidas nao permitida"
```

`http://user:senha@host` é vetor de confusão: parsers diferentes leem hosts
diferentes. Rejeitar é mais seguro que tentar normalizar.

Porta é validada na faixa 1–65535.

---

## 3. Cobertura IPv4 e IPv6

| Categoria | IPv4 | IPv6 |
|---|---|---|
| **Loopback** | `127.0.0.0/8` | `::1` |
| **Privado RFC 1918** | `10/8`, `172.16/12`, `192.168/16` | — |
| **Unique-local** | — | `fc00::/7` |
| **Link-local** | `169.254.0.0/16` | `fe80::/10` |
| **Multicast** | `224/4` | `ff00::/8` |
| **Não especificado** | `0.0.0.0` | `::` |
| **Reservado** | `0/8`, `240/4` | `::/128` |
| **IPv4 mapeado** | — | `::ffff:a.b.c.d` |

**Todas as 8 categorias cobertas para as duas famílias.**

---

## 4. Tratamento de DNS

| Cenário | Comportamento |
|---|---|
| IP literal | classificado direto, sem DNS |
| Hostname público | resolvido, todos os IPs validados |
| Hostname → privado | **rejeitado** |
| Múltiplos registros, um privado | **rejeitado** |
| Múltiplos registros, todos públicos | aceito |
| Falha de resolução | **rejeitado** |
| Resolução vazia | **rejeitado** |
| Registro IPv6 privado | **rejeitado** |

**Nenhum teste faz requisição real.** `socket.getaddrinfo` é mockado.

---

## 5. Garantias e limitações sobre redirecionamentos

### O que o Firecrawl oferece — e o que NÃO oferece

Pesquisei a documentação oficial (`docs.firecrawl.dev/features/threat-protection`).
O texto é explícito:

> *"Threat Protection is an **enterprise feature** and is gated per
> organization."*
>
> *"**Off (default)** — no checks are performed."*
>
> *"If a request is redirected to a different URL — including a same-site
> redirect onto a different page — the destination is **re-checked**, and
> content from a blocked destination is never returned."*

### A conclusão que preciso registrar

| Controle | Disponível? |
|---|---|
| Re-checagem de redirecionamento | ✅ — **mas só com Threat Protection ativa** |
| Bloqueio de destino privado | ✅ — idem |
| Threat Protection no plano atual | ❌ **enterprise, desligada por padrão** |

**Na configuração atual, o Firecrawl NÃO bloqueia destinos internos.** A
documentação diz que, sem Threat Protection, "no checks are performed".

### O que esta correção garante — e o que não garante

| Vetor | Protegido? |
|---|---|
| URL inicial apontando para IP privado | **SIM** — validado localmente |
| Hostname que resolve para IP privado | **SIM** — DNS validado |
| **DNS rebinding** (registro muda entre validação e requisição) | **NÃO** |
| **Redirecionamento 302 para `169.254.169.254`** | **NÃO** |
| Firecrawl buscando destino interno | **NÃO** sem Threat Protection |

### Por que não é possível garantir localmente

A requisição HTTP é executada pela **infraestrutura remota do Firecrawl**, não
por este processo. Entre a minha validação e a resolução de DNS do Firecrawl,
o registro pode mudar. E o Firecrawl segue `Location` no servidor dele.

**Nenhuma validação local pode cobrir isso.** Afirmar o contrário seria falso.

### Controles compensatórios recomendados

Antes de expor `POST /sources/collect` publicamente:

| # | Controle | Efeito |
|---|---|---|
| **C1** | Habilitar Threat Protection no Firecrawl | re-checa redirecionamentos |
| **C2** | Usar `onlyMainContent` + `formats=["markdown"]` | reduz superfície |
| **C3** | Não seguir o resultado se o provedor sinalizar bloqueio | defesa em profundidade |
| **C4** | Rate limit por usuário no endpoint | limita volume de tentativas |
| **C5** | Registrar toda URL solicitada em auditoria | permite investigação |
| **C6** | TTL curto + validação no momento do uso | reduz janela de rebinding |

**C1 e C4 são os mais importantes.** C1 fecha o vetor de redirecionamento; C4
limita a exploração por força bruta.

**Nenhum deles foi implementado** — fora do escopo desta tarefa.

---

## 6. Arquivos modificados

| Arquivo | Alteração |
|---|---|
| `backend/app/infrastructure/firecrawl.py` | `_ip_proibido()`, `_resolver_e_validar()`, `url_publica_valida()` reescrita; imports `ipaddress` e `socket` |
| `backend/tests/test_firecrawl_ssrf.py` | **novo** — 66 testes |

**Dois arquivos.** Nenhuma rota, nenhum frontend, nenhuma migration.

---

## 7. Contratos preservados

| Item | Valor | Estado |
|---|---|---|
| `TIMEOUT_PADRAO` | `45.0` | ✅ |
| `MAX_TENTATIVAS` | `2` | ✅ |
| `MAX_BYTES_CONTEUDO` | `2 * 1024 * 1024` | ✅ |
| `MAX_RESULTADOS_BUSCA` | 8 | ✅ |
| `confiavel: bool = False` | constante | ✅ |
| `para_artefato_externo()` | inalterada | ✅ |
| `coletar()` / `buscar()` | assinaturas iguais | ✅ |
| `_transporte` (injeção para teste) | preservado | ✅ |
| Cliente legado | **não tocado** | ✅ |

**O cliente não foi reconstruído.** Só a função de validação mudou.

---

## 8. Testes

`backend/tests/test_firecrawl_ssrf.py` — **66 testes**.

| Grupo | Testes | Cobre |
|---|---|---|
| IPv4 literal | 14 | loopback, RFC 1918, link-local, não especificado, multicast, reservado, público |
| IPv6 | 10 | loopback, link-local, unique-local, multicast, IPv4 mapeado |
| Esquemas | 8 | `file://`, `ftp://`, `javascript:`, `data:`, `gopher://`, `ws://` |
| Credenciais | 3 | `user:senha@`, `user@` |
| Portas | 3 | 0, 70000, válida |
| DNS | 7 | público, privado, múltiplos, falha, vazio, IPv6 |
| Malformados | 10 | vazio, sem host, `[invalido]`, não-string |
| Regressão | 11 | os 9 casos antigos + público |

### Resultados

| Execução | Resultado |
|---|---|
| `test_firecrawl_ssrf.py` | **66 passed** |
| `test_firecrawl.py` (regressão) | **42 passed** |
| **Suíte completa** | **1282 passed** (era 1216) |
| Ruff | **All checks passed** |
| Mypy | **Success em 69 arquivos** |

### Nenhuma requisição real

DNS mockado com `monkeypatch.setattr(socket, "getaddrinfo", ...)`. Nenhum
pacote saiu da máquina durante os testes.

---

## 9. Preservação

| Item | Estado |
|---|---|
| Banco local | **7.546 / 2 sources** · `0f59ea1888091452` |
| Supabase | **não tocado** |
| `.env` | 29/11 07:25 — **não alterado** |
| Migrations | **nenhuma** |
| Frontend | **não alterado** |
| Rota `POST /sources/collect` | **não criada** (fora do escopo) |
| Cliente legado | **não tocado** |
| Chamadas ao Firecrawl | **zero** |
| Backups | **intactos** |

---

## 10. Critério de conclusão

> *"A correção só será considerada concluída quando os endereços não públicos
> forem rejeitados nos testes e as limitações da coleta remota estiverem
> documentadas."*

| Requisito | Estado |
|---|---|
| IPv4 privado RFC 1918 rejeitado | ✅ 6 testes |
| IPv4 link-local (`169.254.169.254`) rejeitado | ✅ 3 testes |
| IPv6 loopback, link-local, unique-local rejeitados | ✅ 8 testes |
| IPv4 mapeado em IPv6 rejeitado | ✅ 2 testes |
| Multicast e reservados rejeitados | ✅ 4 testes |
| Esquemas não-HTTP rejeitados | ✅ 8 testes |
| Credenciais embutidas rejeitadas | ✅ 3 testes |
| DNS privado rejeitado | ✅ 7 testes |
| **Limitações de redirecionamento documentadas** | ✅ seção 5 |
| Nenhuma requisição real nos testes | ✅ mockado |
| Contratos preservados | ✅ 9 itens |

**Correção concluída.**

---

## 11. Limitações remanescentes

| # | Limitação | Mitigação |
|---|---|---|
| **L1** | **DNS rebinding** não é detectável localmente | validação no momento do uso + TTL curto |
| **L2** | **Redirecionamento** para destino interno não é bloqueado localmente | **habilitar Threat Protection** (enterprise) |
| **L3** | Firecrawl sem Threat Protection não bloqueia destinos internos | idem |
| **L4** | Sem rate limit por usuário (endpoint não existe) | ao criar a rota |
| **L5** | Sem auditoria de URLs solicitadas | ao criar a rota |

### L2 e L3 são os mais sérios

**A validação local cobre a URL inicial e o DNS no momento da validação. Não
cobre o que o Firecrawl faz depois.**

Para fechar isso, é preciso **Threat Protection** — que a documentação descreve
como enterprise e desligada por padrão.

**Não posso afirmar proteção SSRF completa.** A correção é sólida para o vetor
local (URL direta e DNS), mas o destino final acessado pelo serviço remoto
permanece fora do meu controle.

**Registro isso explicitamente**, como o critério de conclusão exige.

---

## 12. Próximo passo recomendado

Antes de criar `POST /sources/collect`:

| # | Ação | Depende de |
|---|---|---|
| 1 | Avaliar habilitar Threat Protection no Firecrawl | decisão de custo/plano |
| 2 | Implementar rate limit no endpoint | código |
| 3 | Registrar URLs solicitadas em auditoria | código |
| 4 | Criar a rota com validação + limite | código |
| 5 | Tela em Fontes com selo "conteúdo externo" | frontend |

**O passo 1 é o único que fecha L2/L3.** Sem ele, a proteção contra
redirecionamento fica na dependência do provedor — hoje inexistente.
