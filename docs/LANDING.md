# Landing page — as 13 seções

Estrutura verificada nominalmente por `data-secao` no E2E
(`frontend/scripts/e2e.cjs`). A contagem de `<section>` não é usada como prova:
ela aceitaria qualquer estrutura. Cada seção precisa existir **com seu nome e na
ordem correta**.

Ordem verificada: primeira = `hero`, última = `footer`, total = 13.

---

## 1. `hero` — Hero cinematográfico

`<section id="hero" data-secao="hero">`

- Título display: reconciliação entre restrição de geração e preço de referência.
- Palco audiovisual com **três experiências**:

| ID | Rótulo | Composição |
|---|---|---|
| `wind` | Wind Energy | Turbinas com pás em rotação lenta sobre malha |
| `infrastructure` | Energy Infrastructure | Nós e ramos de transmissão com pulso |
| `intelligence` | Energy Intelligence | Grade de dados convergindo em valor |

- **Seletor de experiência** (`role="tablist"`), indicador da ativa via
  `aria-selected`.
- **Play/pause**: alterna `data-landing-pausada` no `<html>`, que pausa as
  animações CSS via `animation-play-state`.
- **Mute**: botão com `aria-pressed`.
- **Transcrição**: `<details>` com descrição textual da composição.
- **Fallback**: `prefers-reduced-motion` desliga as animações automaticamente.
- Três fatos: 5 evidências, 5 vereditos, SHA-256 na auditoria.

> **Sobre o vídeo.** Não existe arquivo de vídeo neste ambiente. Em vez de
> apontar para uma URL fictícia, a composição é **SVG animado próprio**, sem
> dependência externa. O componente já aceita `videoSrc`: quando houver arquivo
> local em `public/assets/video/`, o `<video>` é montado com poster e o SVG
> deixa de ser usado. A ausência está declarada no README.

## 2. `problema` — O problema

`<section id="problema" data-secao="problema">`

Três cards: granularidades diferentes, republicação silenciosa, ausência de
trilha.

## 3. `curtailment` — Contexto técnico

`<section id="curtailment" data-secao="curtailment">`

Explica constrained-off, GNRa autoritativa versus calculada, e a fórmula de
energia. Bloco de código com as duas fórmulas.

## 4. `plataforma` — A plataforma

`<section id="plataforma" data-secao="plataforma">`

Quatro pilares numerados: evidência antes de conclusão, snapshot imutável,
memória com hash, cadeia auditável.

## 5. `como-funciona` — Como funciona

`<section id="como-funciona" data-secao="como-funciona">`

Cinco passos numerados: coleta, normalização, cinco evidências, veredito e
cenário, cálculo e memória.

## 6. `pipeline` — Pipeline de dados

`<section id="pipeline" data-secao="pipeline">`

Oito etapas: coleta, preservação, normalização, validação, reconciliação,
cálculo, auditoria, apresentação.

## 7. `inteligencia` — Inteligência e análise

`<section id="inteligencia" data-secao="inteligencia">`

Cenários paramétricos com exemplo aritmético explícito (4,160 MWh × R$ 244,00 →
R$ 1.015,04; 25% → R$ 253,76). O texto declara que é exemplo, não caso real.

## 8. `rastreabilidade` — Rastreabilidade

`<section id="rastreabilidade" data-secao="rastreabilidade">`

Quatro cards + painel de memória de cálculo com campos reais (`formula`,
`entradas`, `quantum`, `arredondamento`, `versao_regras`, `hash`).

## 9. `metodologia` — Metodologia

`<section id="metodologia" data-secao="metodologia">`

- **Fórmulas** em bloco de código.
- **Unidades e precisão**: MWh, BRL/MWh, horas decimais, decimal precisão 28,
  quantum 0,01, preço negativo válido.
- **Limites de interpretação**: não é prejuízo, indenização, compensação,
  crédito, liquidação nem elegibilidade.

## 10. `fontes` — Fontes de dados

`<section id="fontes" data-secao="fontes">`

Tabela com ONS (validada), CCEE (validada) e gerador interno (sintético).
Três cards explicando REAL / SINTÉTICO / NÃO VALIDADO.

## 11. `seguranca` — Segurança e confiabilidade

`<section id="seguranca" data-secao="seguranca">`

Quatro cards (cookie HttpOnly, RBAC no servidor, hash chain, idempotência) e um
bloco de **limitações declaradas** — incluindo CCEE, concorrência multi-host e
particionamento.

## 12. `cta` — Chamada para ação

`<section id="cta" data-secao="cta">`

Título, texto sobre dados públicos/sintéticos e dois botões.

## 13. `footer` — Rodapé

`<footer id="footer" data-secao="footer">`

Marca, descrição, três colunas de navegação e dois avisos: projeto de
demonstração; dados da ONS são públicos e valores são exercícios paramétricos.

---

## Navegação

O menu fixo aponta para `#problema`, `#plataforma`, `#pipeline`, `#metodologia`
e `#fontes` — todos existem como âncora. `scroll-padding-top` compensa o header
fixo (88 px).

## Identidade Grid Pulse

- Malha em perspectiva no hero (`transform: perspective(600px) rotateX(56deg)`)
  com `mask-image` para não competir com o texto.
- Glow radial em Energy Teal.
- Tipografia Manrope (interface) e DM Mono (números, hashes).
- Selo de marca: três barras crescentes em CSS, sem imagem.
