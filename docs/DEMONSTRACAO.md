# Demonstração para a banca

Guia de apresentação do FlexCurtail Reconciliation. Escrito para quem **nunca
ouviu falar** de CMO, GNRa ou constrained-off.

---

## 1. O problema, em linguagem simples

Uma usina eólica no Nordeste está pronta para gerar. Mas o operador do sistema
pede que ela gere **menos** — porque a linha de transmissão não aguenta, ou por
segurança do sistema elétrico.

Isso se chama **constrained-off** (ou "curtailment"): a usina poderia gerar, mas
foi mandada parar. A energia que deixou de ser gerada fica registrada em um
arquivo público, a cada meia hora, usina por usina.

Agora o problema real: esse registro diz **quanto** deixou de gerar, mas não diz
**quanto valia**. Para chegar ao valor, é preciso cruzar esse evento com o preço
de referência do mesmo subsistema e do mesmo instante.

E é aqui que a coisa desanda na prática:

| Dificuldade | Consequência |
|---|---|
| Fontes com granularidades diferentes | Cruzar por "horário aproximado" gera erro |
| Uma usina pode ter dois preços candidatos | Sem critério, a escolha é arbitrária |
| A fonte corrige o arquivo depois | O número muda e o histórico se perde |
| Nada prova de onde veio o valor | A conclusão não é auditável |

**O FlexCurtail resolve isso** — e, mais importante, **prova** que resolveu.

---

## 2. A proposta

Não é um dashboard que soma energia e multiplica por preço.

É um **motor de reconciliação** que:

1. Decide se dois registros **podem** ser associados, verificando **cinco
   evidências obrigatórias**;
2. Recusa associar quando falta evidência ou quando há ambiguidade;
3. Guarda a **prova** de cada decisão — com hash verificável;
4. Impede que o histórico seja alterado — há um trigger no banco que bloqueia
   `UPDATE` e `DELETE` na tabela de auditoria.

**A frase-chave para a banca:**

> Não basta calcular. É preciso poder provar o cálculo depois.

---

## 3. As cinco evidências

Para um evento e um preço serem considerados **associados**, cinco verificações
precisam passar:

| Evidência | Pergunta que responde |
|---|---|
| **Identificador** | São do mesmo subsistema? (NE = NE, não "Nordeste" = "NE") |
| **Período** | Cobrem exatamente o mesmo intervalo? |
| **Unidade** | MWh e R$/MWh são compatíveis? |
| **Semântica** | O preço é declarado como CMO? (e não PLD, que é outra coisa) |
| **Dado** | O valor existe e é maior que zero? |

Se as cinco passam: **ASSOCIATED**.
Se alguma falha: **INCOMPATIBLE** ou **INSUFFICIENT_INFORMATION**.
Se há dois candidatos válidos: **INCOMPATIBLE** (ambiguidade não é sucesso).

> **CMO não é PLD.** O CMO é custo marginal de operação — referência operacional.
> O PLD é preço de liquidação. Confundir os dois é erro grave, e o sistema
> carrega o tipo do preço em cada registro, sem nunca renomear.

---

## 4. Roteiro de telas — o que gravar, na ordem

### Tela 1 — Landing (0:00–0:20)

`http://localhost:4300`

- Role até o hero. Mostre o **seletor de três experiências** (Wind Energy →
  Energy Infrastructure → Energy Intelligence).
- **Fale:** "O problema é brasileiro: a usina poderia gerar, mas foi mandada
  parar. Falta saber quanto valia."

### Tela 2 — Visão geral (0:20–0:40)

`Login → /app/overview`

Credenciais: `demo@flexcurtail.test` / `demo12345`

- **Aponte os KPIs:** `222.096` eventos, `5.635` associados, `1.911` com
  informação insuficiente.
- **Fale:** "São dados reais da ONS de setembro de 2025. 222 mil intervalos
  semi-horários."
- **Aponte o rodapé:** "Valores de referência não representam prejuízo nem
  elegibilidade regulatória." — diga isso em voz alta. É honestidade, não
  fragilidade.

### Tela 3 — Eventos (0:40–1:05)

`/app/eventos`

- Mostre a tabela com 222 mil registros paginados.
- **Filtre por subsistema = Nordeste.** Total cai de 222.096 para ~200 mil.
- Digite `CJU` na busca. Total cai mais.
- **Clique na primeira linha** → drawer abre.
- **Aponte o campo "Hash do artefato"** — 64 caracteres.
- **Fale:** "Cada linha aponta para o arquivo original, identificado por hash.
  Se a ONS republicar o arquivo, o hash muda e sabemos."

### Tela 4 — Reconciliação (1:05–1:40) ⭐ **momento central**

`/app/reconciliacao`

- Mostre as **6 abas**: Todas + os 5 vereditos.
- Clique em **"Associados"** → 5.635 registros.
- **Clique na primeira linha** → drawer abre.
- **Percorra as 5 evidências** uma a uma, em voz alta:
  - Identificador: `NE = NE` ✓
  - Período: mesma data/hora ✓
  - Unidade: `MWh × BRL/MWh` ✓
  - Semântica: `tipo_preco = CMO` ✓
  - Dado: energia > 0 ✓
- **Fale:** "Cinco de cinco. Por isso este é ASSOCIATED."
- Feche. Clique na aba **"Insuficiente"** (1.911 registros) e abra uma.
- **Aponte a evidência que falhou** (normalmente "Dado": energia = 0).
- **Fale:** "Aqui o sistema **recusa** associar. Não inventa um valor. Essa é a
  diferença entre um sistema confiável e uma planilha."

### Tela 5 — Cenário e cálculo (1:40–2:10) ⭐

`/app/cenarios`

- Clique em **"Novo cenário"**.
- Nome: `Demo banca`.
- Selecione uma associação.
- Percentual: `25`.
- **Fale:** "O percentual é uma **premissa minha**, não uma regra. Não é
  elegibilidade, não é direito adquirido. O sistema registra que eu declarei
  isso."
- Clique em criar → toast verde.
- Abra o cenário criado no drawer.
- Clique em **"Executar cálculo"**.
- **Aponte o resultado:** valor de referência e valor alocado (25% dele).

### Tela 6 — Memória de cálculo (2:10–2:35) ⭐

`/app/calculos` → clique no cálculo

- **Aponte a fórmula:** `valor_alocado = valor_referencia * percentual / 100`.
- **Aponte as entradas:** energia, preço.
- **Aponte os intermediários:** produto bruto, quantum `0.01`,
  `ROUND_HALF_UP`.
- **Aponte o hash SHA-256** — 64 caracteres.
- **Aponte as limitações** — o sistema declara o que **não** afirma.
- **Fale:** "Esta memória tem um hash. Se qualquer campo mudar, o hash não
  confere. É isso que torna o cálculo auditável."

### Tela 7 — Auditoria (2:35–2:50) ⭐

`/app/auditoria`

- **Aponte:** "Cadeia íntegra — 3 eventos verificados."
- **Aponte a tabela:** sequência 1, 2, 3; cada linha tem hash.
- **Fale:** "Cada evento de auditoria referencia o hash do anterior. E há um
  trigger no banco que **bloqueia** tentativa de alterar ou apagar."

### Tela 8 — Fontes (2:50–3:00)

`/app/fontes`

- **Aponte:** ONS = Operacional; **CCEE = Operacional**; Sintético marcado.
- **Fale:** "Somos explícitos sobre o que não validamos. A CCEE não está
  validada, então nenhum dado de PLD aparece. Não inventamos."

---

## 5. Números reais desta execução

Use **estes** números. Não invente.

| Item | Valor |
|---|---|
| Eventos da ONS (set/2025) | **222.096** |
| Intervalos semi-horários | 30 min cada |
| Preços CMO | 69.888 |
| Associados | **5.635** |
| Informação insuficiente | **1.911** |
| Sem correspondência | 0 |
| Incompatíveis | 0 |
| Arquivo de eventos | `RESTRICAO_COFF_EOLICA_2025_09.csv` (49 MB) |
| Arquivo de preços | `CMO_SEMIHORARIO_2025.csv` (2,5 MB) |
| Hash do artefato de eventos | `2e4faf78d0808a9b…` |
| Hash do artefato de preços | `82262cb89a969424…` |

---

## 6. O que NÃO dizer

Frases que a banca pode contestar — não use:

| Não diga | Diga |
|---|---|
| "Calculamos o prejuízo das usinas" | "Calculamos um valor de referência paramétrico" |
| "O sistema dá direito a indenização" | "O sistema não avalia elegibilidade regulatória" |
| "Validamos a CCEE" | "A CCEE não está validada; não exibimos PLD" |
| "Integração com Devin funcionando" | "Adaptador implementado; execução remota não testada" |
| "Deploy publicado" | "Configuração de deploy pronta; publicação não executada" |
| "Zero erros" | "538 testes automatizados, 52 verificações E2E" |
| "Economia de X%" | "O produto permite quantificar; não medimos economia" |

---

## 7. Perguntas prováveis da banca

**"Como sei que o número está certo?"**
Cada cálculo carrega memória com fórmula, entradas, intermediários e hash. A
auditoria é uma cadeia de hashes que o banco impede de alterar. Você pode
recalcular e comparar.

**"E se a ONS corrigir o arquivo?"**
O hash do artefato muda. O registro é versionado (`versao_registro`), não
sobrescrito. O histórico permanece.

**"Por que não usam IA para adivinhar a associação?"**
Porque o produto precisa ser auditável. Uma associação por proximidade temporal
"parece" certa e produz erro silencioso. Preferimos **recusar** a associar.

**"Qual o modelo de negócio?"**
Não é o foco do hackathon. O produto resolve reconciliação auditável; quem
precisa disso são geradores, comercializadoras e auditoria.

**"O que falta?"**
Publicação real (falta credencial), validação remota das três integrações
(faltam chaves) e validação da CCEE (fonte indisponível). Está tudo listado em
`docs/VALIDACAO.md`.

---

## 8. Checklist antes de gravar

```powershell
# 1. Banco com dados reais
cd backend
.venv\Scripts\python.exe scripts\preparar_demo.py

# 2. Backend no ar
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000

# 3. Frontend no ar
cd ..\frontend
npx ng serve --port 4300 --proxy-config proxy.conf.json

# 4. Validar antes de gravar
node scripts\e2e.cjs        # deve dar 52/52
```

- [ ] Navegador em 1920×1080, zoom 100%
- [ ] Console fechado (F12 desligado) — ou aberto se quiser mostrar "sem erros"
- [ ] Notificações do sistema silenciadas
- [ ] Abas do navegador limpas
- [ ] Fonte dos números conferida na tela de Visão geral
