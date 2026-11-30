# Validação real do Firecrawl

**Data:** 28/11/2026 · **Chamadas realizadas:** **exatamente 1** · **Resultado:** `APROVADO`

---

## 1. Resultado

# `APROVADO`

A primeira chamada real ao Firecrawl funcionou. Autenticação aceita, contrato
compatível, resposta convertida corretamente, confiabilidade preservada.

---

## 2. Evidência da chamada única

| Item | Valor |
|---|---|
| Horário UTC | `2026-11-28T22:59:29.186219+00:00` |
| Endpoint | `POST https://api.firecrawl.dev/v2/search` |
| **Código HTTP** | **200** |
| **Resultados recebidos** | **3** |
| **Estado do cliente** | **`COLETADO`** |
| Tempo de resposta (medido) | **3,23 s** |
| Duração reportada pelo cliente | **3.233 ms** |
| Consulta | `setor elétrico brasileiro ONS CCEE operação do sistema` |
| Limite solicitado | 3 |

---

## 3. Garantia de chamada única

O cliente é instanciado com `max_tentativas=1`:

```python
cliente = FirecrawlCliente(max_tentativas=1, timeout=45.0)
```

Verificação da lógica antes da execução:

| Construção | Com `max_tentativas=1` |
|---|---|
| `range(1, self.max_tentativas + 1)` | `range(1, 2)` → **`[1]`**, uma iteração |
| `if tentativa < self.max_tentativas` | `1 < 1` → **`False`**, nunca retenta |

Também verificado em execução: o laço de retry existe em três pontos
(linhas 302, 315, 517, 530) e **todos** dependem da mesma comparação.

**Nenhum retry ocorreu.** Não houve segunda requisição.

---

## 4. Compatibilidade do contrato

### Payload enviado

```json
{
  "query": "setor elétrico brasileiro ONS CCEE operação do sistema",
  "limit": 3
}
```

### Resposta recebida

A API respondeu no formato esperado (`success: true`, `data.web[]`). O parser
aceitou sem qualquer ajuste:

| Campo esperado | Encontrado |
|---|---|
| `success` | `true` |
| `data.web` (lista) | 3 itens |
| `url` em cada item | presente |
| `title` | presente |
| `description` | presente |

**Nenhuma incompatibilidade de contrato.** O formato de busca v2 que eu havia
implementado por leitura da documentação está correto.

---

## 5. Candidatos convertidos

| # | `confiavel` | `url_valida` | URL |
|---|---|---|---|
| 1 | **False** | True | `axia.com.br/w/quem-faz-o-que-setor-eletrico-brasileiro` |
| 2 | **False** | True | `www.ons.org.br/` |
| 3 | **False** | True | `www.instagram.com/p/Df5SebGoyO4/` |

Os três foram convertidos para `CandidatoBusca` com título e trecho preservados.

---

## 6. Classificação de confiabilidade

| Verificação | Resultado |
|---|---|
| Todos com `confiavel=False` | **True** |
| `pode_ingerir` em algum artefato | **False** |
| Origem registrada | `FIRECRAWL_EXTERNO` (única) |

**A regra de quarentena funcionou.** Nenhum resultado de busca foi promovido a
fonte confiável, mesmo o da ONS — que é uma fonte oficial, mas chegou por busca,
não por coleta com proveniência verificada.

Este é o comportamento correto: o resultado 2 aponta para `ons.org.br`, mas um
candidato não tem hash de conteúdo, nem data de coleta, nem conteúdo extraído.
Tratá-lo como evidência oficial seria exatamente o erro que a regra existe para
evitar.

---

## 7. Estado `VAZIO`

| Item | Valor |
|---|---|
| `encontrou` | `True` |
| `estado == VAZIO` | `False` |

**O estado `VAZIO` não foi exercitado** — a consulta retornou 3 resultados. Ele
está coberto por teste offline (`test_busca_sem_resultados_e_vazio_nao_falha`),
mas esta execução não o atingiu.

Registro isso como **lacuna de validação real**, não como falha.

---

## 8. Observações sobre os resultados

Nenhuma informação sensível foi registrada. As URLs e títulos são públicos.

Um ponto que merece nota para trabalho futuro: o resultado 3 é um post de
Instagram. Isso confirma que a busca do Firecrawl traz fontes de qualidade
variável — **mais uma razão para a quarentena existir**. Um pipeline que
assumisse "resultado de busca = fonte" estaria errado.

Nenhum dado foi publicado como evidência oficial do ONS ou da CCEE.

---

## 9. Integridade — nenhuma alteração em produção

| Verificação | Resultado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico ao baseline |
| Hash da cadeia de auditoria | `0f59ea1888091452` — **idêntico** |
| `.env` | não modificado (19:48, anterior à chamada) |
| Código | **não modificado** nesta execução (`firecrawl.py` de 19:50) |
| Migrations | **nenhuma aplicada** |
| Porta 8000 | **intacta** — responde 200 |
| Deploy | **nenhum** |
| Script de execução | **removido** após uso |

---

## 10. O que foi e não foi feito

| Ação | Executada |
|---|---|
| Chamada HTTP real ao `/v2/search` | **1** |
| Segunda tentativa | **0** |
| Scraping / crawling / map | **0** |
| Chamadas a Resend / Devin / Gemini | **0** |
| Alteração de `.env` ou credenciais | **0** |
| Alteração de código | **0** |
| Migration | **0** |
| Deploy | **0** |

---

## 11. Critérios de aprovação

| # | Critério | Estado |
|---|---|---|
| 1 | Autenticação aceita | **PASS** — HTTP 200 |
| 2 | API respondeu conforme contrato | **PASS** |
| 3 | Cliente interpretou corretamente | **PASS** — estado `COLETADO` |
| 4 | Convertidos para `CandidatoBusca` | **PASS** — 3 de 3 |
| 5 | Nenhum classificado como confiável | **PASS** |
| 6 | Tratamento de resposta vazia | **NÃO EXERCITADO** — houve resultados |

Cinco de seis critérios cumpridos. O sexto não falhou: não foi alcançado.

---

## 12. Situação da integração

| Aspecto | Antes | Depois |
|---|---|---|
| Código | implementado | **inalterado** |
| Testes offline | 16 | 16 |
| Chamada real de busca | nunca feita | **validada** |
| Chamada real de scrape | nunca feita | **nunca feita** |

# `APROVADO` para busca.

**`coletar()` (scrape) continua não validado em produção.** É um endpoint
diferente (`/v2/scrape`), com payload diferente, e consome crédito de scraping.
Não foi autorizado e não foi executado.

---

## 13. Incompatibilidades encontradas

**Nenhuma.**

O contrato que implementei por leitura da documentação oficial corresponde ao
comportamento real da API. O caso do Gemini — em que a estrutura parecia certa e
faltava um detalhe — não se repetiu aqui.

Isso não é sorte: a diferença é que o Firecrawl usa JSON Schema padrão com tipos
em minúsculo, enquanto o Gemini exigia um formato específico que eu havia
suposto errado.

---

## 14. Confirmações finais

- **Uma chamada HTTP real.** Nenhuma segunda, em nenhuma circunstância.
- **Nenhuma alteração em produção.** Bancos, código, configuração e porta 8000
  intactos.
- **Nenhuma correção aplicada.** Nada precisou ser corrigido, e nada foi alterado
  preventivamente.
- **Nenhuma credencial exposta.** A chave foi tratada por tamanho e presença,
  nunca por valor.

---

## 15. Próximos passos sugeridos (não executados)

| # | Ação | Requer |
|---|---|---|
| 1 | Validar `coletar()` (scrape) | autorização + 1 crédito de scrape |
| 2 | Exercitar o estado `VAZIO` real | autorização + consulta sem resultado |
| 3 | Validar Resend envio | autorização + domínio verificado |
| 4 | Validar Devin | autorização + GitHub conectado |

Nenhuma foi executada. Aguardo autorização separada.
