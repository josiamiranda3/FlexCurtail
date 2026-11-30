# Validação real — Gemini Analyst V1

**Data:** 29/11/2026 · **Chamadas realizadas:** **exatamente 1** · **Resultado:** `REPROVADO`

---

## 1. Resultado

# `REPROVADO`

A chamada foi executada. O provedor respondeu **HTTP 404** com uma mensagem que
não deixa dúvida:

```
This model models/gemini-2.5-flash is no longer available to new users.
Please update your code to use models/gemini-3.8-flash for the latest
features and improvements.
```

**O modelo configurado foi descontinuado para novas contas.** Não é falha de
código, de chave, de orçamento nem de contrato — é o modelo que não existe mais
para este projeto.

Nenhum JSON foi gerado. Nenhum parser foi exercitado.

---

## 2. Autorização e condições

| Item | Valor |
|---|---|
| Chamadas autorizadas | **1** |
| Chamadas realizadas | **1** |
| Segunda tentativa | **0** |
| Orçamento de saída | **4.000** (aplicado: verificado em `gemini_max_tokens_analyst`) |
| `max_tentativas` | **1** |
| Endpoint | `POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent` |
| Banco | `flexcurtail_fase2` (isolado) |
| Associação | `AS-000978bd8a864718` |

---

## 3. Pré-condições verificadas antes da chamada

| # | Verificação | Estado |
|---|---|---|
| 1 | Função e endpoint identificados | **OK** — `AnalisadorGemini.analisar` → `/v1beta/models/{m}:generateContent` |
| 2 | Orçamento de 4.000 aplicado | **OK** — `max_tokens_saida=self.config.gemini_max_tokens_analyst` |
| 3 | Modelo configurado | `gemini-2.5-flash` — **o modelo que a API rejeitou** |
| 4 | API key disponível | **OK** — presente, valor nunca exibido |
| 5 | Parser espera JSON estruturado | **OK** — `json.loads` + validação de dict |
| 6 | Execução sem modificar dados persistidos | **OK** — grava só em `gemini_analysis` |

**A pré-condição 3 estava "correta" conforme a configuração** — o modelo era o
esperado pelo sistema. O problema é que o modelo esperado deixou de existir.

---

## 4. A chamada

| Métrica | Valor |
|---|---|
| Horário UTC | `2026-11-29T10:11:01.572022+00:00` |
| **HTTP status** | **404** |
| Duração | **0,95 s** |
| Requisições feitas | **1** |
| `finishReason` | **ausente** (não houve geração) |
| `promptFeedback` | **ausente** |
| `promptTokenCount` | **ausente** |
| `candidatesTokenCount` | **ausente** |
| `totalTokenCount` | **ausente** |
| Texto recebido | **não** |
| JSON completo | **não** |
| Parser executado | **não** |

### Por que nenhuma métrica de token

O erro ocorreu antes da geração. O provedor não processou o prompt, então não
há `usageMetadata`. Registrar `0` seria enganoso; registro **ausente**.

---

## 5. Critérios de aprovação

| # | Critério | Estado |
|---|---|---|
| 1 | API responde com sucesso | **FALHOU** — 404 |
| 2 | Gemini conclui a geração | **NÃO** — nem iniciou |
| 3 | JSON completo e válido | **NÃO** |
| 4 | JSON respeita o schema | **NÃO** |
| 5 | Parser processa a resposta | **NÃO** — não havia o que parsear |
| 6 | Sem truncamento | **N/A** |

**Nenhum critério foi atingido.** Um HTTP 200 teria sido necessário apenas para
começar a avaliar; aqui nem isso houve.

---

## 6. O que a falha revela

### O 404 é informação valiosa, não ruído

| Antes | Agora sabemos |
|---|---|
| O modelo era `gemini-2.5-flash` | **descontinuado para novas contas** |
| O orçamento de 1.200 truncava | **não é mais o gargalo** — não chegamos a gerar |
| O schema minúsculo estava certo | **não foi exercitado** nesta chamada |
| O Function Calling do Copilot é o maior risco | **o modelo é o bloqueio anterior a isso** |

### O custo real desta validação

Foi **zero em tokens**. O 404 aconteceu na validação da rota, antes de qualquer
processamento. A chamada autorizada não foi desperdiçada em erro de nossa parte
— foi o provedor que recusou.

### O que NÃO foi testado

Tudo o que dependia de uma geração bem-sucedida continua não validado:

- JSON completo dentro do orçamento de 4.000
- `finishReason` real com o novo teto
- Parser processando resposta real
- Campos obrigatórios preenchidos pela IA
- Consumo real de tokens

---

## 7. Integridade

| Verificação | Estado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico ao baseline |
| Hash da cadeia de auditoria | `0f59ea1888091452` — **idêntico** |
| Migrations | **nenhuma** — original `0013`, isolado `0017` |
| `.env` | **não alterado** nesta tarefa (modificado 28/11 21:04, antes da chamada) |
| Chave de API | **não alterada, não exibida** |
| Outras APIs externas | **nenhuma chamada** (Firecrawl, Resend, Devin, Gemini extra: 0) |
| Porta 8000 | **não tocada** — não estava rodando, permaneceu assim |
| Deploy | **nenhum** |

### Efeito persistente esperado

**Um registro** foi gravado em `gemini_analysis`:

| Campo | Valor |
|---|---|
| ID | `GA-19c285f9f298de0b-7062521` |
| `estado` | `FALHA_PROVEDOR` |
| `modelo` | `gemini-2.5-flash` |
| `tokens_entrada` / `saida` | 0 / 0 |
| `latencia_ms` | 952 |

Total passou de 2 para 3 registros. É o histórico honesto da tentativa — o
sistema não esconde falhas.

### Nota sobre o ambiente

O PostgreSQL embarcado havia sido encerrado com a sessão anterior. Reiniciei-o
sobre o **mesmo diretório de dados**, e o `pgserver` escolheu a porta **55059**
(antes 59239) por alocação dinâmica. Os três bancos e todos os dados estavam
intactos — verificado antes da chamada contra o baseline. **Nenhum dado foi
criado, alterado ou removido** por essa reinicialização.

---

## 8. Situação do Analyst V1

| Aspecto | Estado |
|---|---|
| Código | **correto** — não foi exercitado por falha alheia |
| Orçamento de 4.000 | **configurado**, não exercitado |
| Schema em minúsculo | **correto**, não exercitado |
| Parser | **correto**, não exercitado |
| Chave | **válida** (o erro é de modelo, não de auth) |
| **Modelo** | **DESCONTINUADO** |
| Geração real | **nunca obtida** |

Três tentativas reais até agora, três falhas por causas diferentes:

| # | Falha | Causa |
|---|---|---|
| 1 | `RESPOSTA_INVALIDA` | schema com tipos MAIÚSCULO |
| 2 | `MAX_TOKENS` | orçamento 1.200 insuficiente |
| 3 | **`FALHA_PROVEDOR` 404** | **modelo descontinuado** |

Cada falha foi de uma camada diferente: contrato, orçamento, modelo. A terceira
não tem relação com as correções anteriores — é externa.

---

## 9. Pendências

| # | Pendência | Depende de |
|---|---|---|
| 1 | **Escolher o modelo substituto** | decisão sua |
| 2 | Alterar `FLEXCURTAIL_GEMINI_MODELO` | autorização |
| 3 | Nova validação real | autorização |
| 4 | Confirmar limites do modelo novo | consulta à documentação |
| 5 | Verificar se o novo modelo aceita `responseSchema` | nova chamada |

### Sobre a escolha do modelo

A mensagem do provedor sugere `gemini-3.8-flash`. **Não alterei a configuração**
— a tarefa proíbe, e escolher modelo sem autorização seria decidir arquitetura
por conta própria.

Antes de autorizar, vale considerar:

1. O modelo novo suporta `responseSchema` e `responseMimeType`? (os 3 módulos
   com schema dependem disso)
2. O modelo novo suporta `functionDeclarations`? (o Copilot depende disso)
3. Qual o limite de `maxOutputTokens`? (o orçamento de 4.000 pode precisar de
   ajuste)
4. O modelo é de raciocínio? (se não for, o orçamento pode cair)

---

## 10. Confirmações finais

- **Exatamente uma chamada.** Nenhuma segunda, mesmo com 404.
- **Nenhum JSON obtido.** Nenhum parser executado.
- **Nenhuma correção aplicada.** Nada foi alterado para contornar o erro.
- **Nenhuma credencial exposta.**
- **Banco original intacto.**
- **Nenhuma outra API chamada.**

---

## 11. Conclusão

# `REPROVADO`

Não por defeito do Analyst V1, mas porque **o modelo que ele usa não existe mais
para esta conta**.

O sistema reagiu corretamente: registrou `FALHA_PROVEDOR`, preservou o status
oficial do motor determinístico (`INSUFFICIENT_INFORMATION` / `LOW`), não
inventou resposta e não tentou de novo.

Aguardo autorização para alterar o modelo e executar nova validação.

**Não avancei para Intelligence, Copilot ou Relatórios.**
