# Roteiro do vídeo — 3 minutos

Duração máxima: **3:00**. Falar em ritmo normal (~150 palavras/min) = ~450
palavras. O roteiro abaixo tem ~430 palavras de fala.

---

## 0:00–0:25 — O problema brasileiro (25s)

**Tela:** Landing, hero. Rolar lentamente até o palco visual.

> "Uma usina eólica no Nordeste está pronta para gerar. Mas o operador do sistema
> pede que ela gere menos — a linha de transmissão não aguenta.
>
> Isso acontece milhares de vezes por mês no Brasil. A energia que deixou de ser
> gerada fica registrada em arquivo público. Mas o registro diz **quanto** deixou
> de gerar — e não diz **quanto valia**.
>
> Cruzar esses dois dados é onde tudo dá errado."

**Ação:** ao dizer "arquivo público", apontar o selo "Hack Brasil 2026".

---

## 0:25–0:50 — A proposta (25s)

**Tela:** rolar até a seção "A plataforma".

> "O FlexCurtail é um motor de reconciliação. Ele decide se um evento de
> restrição e um preço de referência **podem** ser associados — verificando cinco
> evidências obrigatórias.
>
> Se falta evidência, ele **recusa**. Se há ambiguidade, ele **recusa**. Não
> inventa um número para preencher a tela.
>
> E mais importante: ele guarda a **prova** de cada decisão."

**Ação:** destacar os quatro cards numerados.

---

## 0:50–1:50 — Demonstração real (60s)

### 0:50–1:05 — Visão geral

**Tela:** `/app/overview` (já logado).

> "São dados reais da ONS: duzentos e vinte e dois mil intervalos semi-horários
> de setembro de 2025.
>
> Cinco mil seiscentos e trinta e cinco foram associados. Mil novecentos e onze
> ficaram como **informação insuficiente** — e isso é correto, não é falha."

**Ação:** apontar os KPIs. Pausar 2s no número.

### 1:05–1:30 — Reconciliação ⭐

**Tela:** `/app/reconciliacao` → aba "Associados" → clicar na 1ª linha.

> "Vamos abrir uma associação. Cinco evidências.
>
> Mesmo subsistema: Nordeste igual a Nordeste. Mesmo instante. Unidades
> compatíveis: megawatt-hora vezes real por megawatt-hora. O preço é declarado
> como CMO — não como PLD, que é outra coisa. E o dado existe.
>
> Cinco de cinco. Por isso: **associado**."

**Ação:** percorrer as 5 linhas de evidência com o cursor. Pausar em cada uma.

### 1:30–1:50 — A recusa ⭐

**Tela:** fechar drawer → aba "Insuficiente" → abrir 1º registro.

> "Agora o contrário. Este aqui falhou: a energia é zero, então não há o que
> valorar.
>
> O sistema **recusa** associar. Ele prefere dizer 'não sei' a produzir um
> número bonito e errado. É essa disciplina que torna o resultado utilizável."

**Ação:** apontar a evidência "Dado" com resultado "Falhou".

---

## 1:50–2:25 — Diferenciais técnicos (35s)

### 1:50–2:08 — Cálculo e memória

**Tela:** `/app/cenarios` → abrir cenário → "Executar cálculo" → `/app/calculos`
→ abrir memória.

> "Escolho um cenário de vinte e cinco por cento. Atenção: o percentual é uma
> **premissa que eu declarei**. Não é elegibilidade, não é direito adquirido.
>
> O cálculo gera esta memória: fórmula, entradas, intermediários, arredondamento.
> E um hash.
>
> Se qualquer campo mudar, o hash não confere."

**Ação:** apontar o hash de 64 caracteres. Selecionar com o mouse.

### 2:08–2:25 — Auditoria

**Tela:** `/app/auditoria`.

> "E a trilha de auditoria é uma cadeia: cada evento referencia o hash do
> anterior.
>
> Mais forte que isso: há um trigger no banco de dados que **bloqueia** qualquer
> tentativa de alterar ou apagar um evento de auditoria. Não é promessa — é
> constraint."

**Ação:** apontar "Cadeia íntegra — 3 eventos verificados" e a coluna de hash.

---

## 2:25–2:50 — Impacto e público (25s)

**Tela:** `/app/fontes`.

> "Quem precisa disso: geradores que querem entender suas restrições,
> comercializadoras, e auditoria independente.
>
> Somos explícitos sobre o que não sabemos. A CCEE não está validada — então
> nenhum dado de PLD aparece aqui. Não inventamos.
>
> Não medimos economia. Medimos **rastreabilidade**."

**Ação:** apontar CCEE como "Operacional" e Sintético marcado.

---

## 2:50–3:00 — Encerramento (10s)

**Tela:** voltar à landing ou ficar em `/app/fontes`.

> "A maioria dos projetos calcula. O FlexCurtail **prova** o cálculo.
>
> Isso é o que diferencia um número de uma decisão defensável."

**Ação:** silêncio de 2s. Fim.

---

## Especificações técnicas da gravação

| Item | Valor |
|---|---|
| Resolução | 1920×1080 |
| Taxa | 30 fps mínimo |
| Áudio | microfone próximo, sem música de fundo competindo |
| Navegador | tela cheia (F11), sem barra de favoritos |
| Zoom | 100% |
| Console | fechado |
| Notificações | silenciadas |
| Cursor | visível, movimentos lentos |

## Ordem exata das telas

```
1. Landing (hero)
2. Landing (seção "A plataforma")
3. /app/overview
4. /app/reconciliacao → aba Associados → drawer
5. /app/reconciliacao → aba Insuficiente → drawer
6. /app/cenarios → criar/abrir → executar cálculo
7. /app/calculos → drawer de memória
8. /app/auditoria
9. /app/fontes
```

## Frases de segurança (se a banca perguntar)

- "Valor de referência, não prejuízo comprovado."
- "Premissa declarada, não elegibilidade regulatória."
- "CCEE operacional — PLD horário real, 31.776 observações."
- "Execução remota das integrações não testada por falta de credencial."
- "538 testes automatizados, 52 verificações end-to-end."

## O que NÃO fazer no vídeo

- Não abrir o terminal mostrando erro.
- Não dizer "está no ar" (não está publicado).
- Não prometer funcionalidade futura.
- Não chamar o valor de "prejuízo" ou "indenização".
- Não falar mais de 20s sem mudar de tela.
