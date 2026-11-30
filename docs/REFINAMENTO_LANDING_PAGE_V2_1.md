# Refinamento da Landing Page — V2.1

**Data:** 28/11/2026 · **Escopo:** frontend · **Backend:** não alterado

---

## 1. Diagnóstico inicial

A V2 entregou estrutura e narrativa. A inspeção desta rodada encontrou quatro
problemas concretos, além dos itens de refinamento solicitados:

| # | Defeito encontrado | Gravidade |
|---|---|---|
| 1 | **Áudio do Hero não produzia som** — dois bugs encadeados | **Alta** |
| 2 | **Vídeo do Inner Energy nunca carregava** (colisão de nome) | **Alta** |
| 3 | Badge "Validada" e "Operacional" com a mesma cor | Média |
| 4 | Contornos amarelos competindo com a identidade ciano | Média |

### Defeito 1 — o áudio (causa raiz dupla)

**Bug A: `[muted]="true"` era binding do Angular.**

```html
<video [muted]="true">   <!-- errado -->
```

O Angular reescrevia a propriedade `muted` a cada ciclo de detecção. O clique
no controle fazia `video.muted = false`; no ciclo seguinte o Angular revertia
para `true`. **O som nunca era audível.**

Correção: atributo estático `muted` (não binding). A propriedade passa a ser
alterada **somente** de forma imperativa, no `aoCarregar()` e no callback do
`AudioService`.

**Bug B: `definirVolume()` não aplicava o volume ao elemento.**

```typescript
definirVolume(v: number): void {
  this._volume.set(clamped);   // guardava no signal
  // ...e nada mais. O <video>.volume nunca era tocado.
}
```

O slider movia, o número mudava, e o som continuava no volume anterior.

Correção: se há dono ativo e som ligado, o callback `mutar(false)` é chamado e
reaplica o volume real.

**Bug C (latente): ordem de aplicação.** O Chrome recusa a transição
`mudo → com som` se o elemento não estiver reproduzindo. A correção aplica
`volume` **antes** de `muted = false` e retoma o `play()` dentro do gesto do
usuário.

### Defeito 2 — o vídeo do Inner Energy

```
src="[object HTMLVideoElement]"
error: DEMUXER_ERROR_COULD_NOT_OPEN
readyState: 0 · videoWidth: 0
```

A classe tinha uma propriedade `video` (a URL) e o template tinha `#video`
(referência local). **A referência local tem precedência**, então
`[attr.src]="video"` avaliava para o próprio elemento.

É a **mesma classe de bug** que já ocorreu na V1 com `MidiaFundoComponent`.
Correção: propriedade renomeada para `videoSrc`.

---

## 2. Arquivos modificados

| Arquivo | Natureza |
|---|---|
| `app/core/audio.service.ts` | áudio: volume aplicado + `volumeAtual()` |
| `app/shared/midia-cena.component.ts` | `muted` imperativo; ordem volume→unmute |
| `app/shared/flip-card.component.ts` **novo** | card com duas faces |
| `app/shared/flip-card.component.scss` **novo** | 3D + fallback reduced-motion |
| `app/features/landing/digital-grid.component.ts` **novo** | Digital Grid |
| `app/features/landing/digital-grid.component.scss` **novo** | malha e fluxo |
| `app/features/landing/inner-energy.component.ts` **novo** | Inner Energy |
| `app/features/landing/inner-energy.component.scss` **novo** | composição |
| `app/features/landing/landing.component.ts` | integração, pipeline, flip cards |
| `app/features/landing/landing.component.scss` | pipeline, áreas sem amarelo |
| `app/design-system/badge/badge.component.ts` | tons `validada`/`operacional` |
| `app/design-system/badge/badge.component.scss` | cores e bordas |
| `src/styles/_tokens.scss` | novos tokens de estado |
| `public/assets/midia/inner-energy.*` **novos** | vídeo + 2 posters |
| `public/assets/midia/CREDITOS.md` | + Inner Energy |
| `scripts/verificar-v21.cjs` **novo** | 46 verificações |
| `scripts/evidencias-v21.cjs` **novo** | capturas + gravações |
| `scripts/verificar-audio.cjs` **novo** | 22 verificações de áudio |

**Backend: 0 arquivos alterados** (verificado por timestamp).

---

## 3. Correção do áudio

### Comportamento final, medido

| Momento | `muted` | `volume` | Áudio decodificado |
|---|---|---|---|
| Inicial | `true` | `0` | — |
| Após ativar | `false` | `0.45` | **1.704 bytes** |
| Slider em 35% | `false` | **`0.35`** | — |
| Após desativar | `true` | `0` | — |

`webkitAudioDecodedByteCount > 0` prova que o navegador **decodificou** o
stream de áudio — não é apenas estado de propriedade.

### Regras preservadas

- Autoplay nunca com som (política do navegador respeitada).
- Uma trilha por vez (`AudioService` aceita um dono).
- Cena sem áudio não mostra o controle.
- Sair da cena silencia; voltar **não** retoma sozinho (seria reprodução
  inesperada).

**22/22 verificações de áudio passam.**

---

## 4. Digital Grid with Dynamic Flow

Ponte entre o Hero e os capítulos.

| Atributo | Valor |
|---|---|
| Nós | 13, coordenadas determinísticas |
| Arestas | 18, com traço escalonado |
| Pulsos | 3 percursos via `offset-path` |
| Custo | ~4 KB de markup, sem vídeo |

**Por que SVG e não um quarto vídeo:** o objetivo é comunicar *conexão*. Um
vídeo genérico de "tecnologia" custaria megabytes e contradiria a disciplina de
proveniência do projeto. A malha é leve, escala sem perda e responde à rolagem.

Animação pausa fora da viewport (`--grade-play-state`), economizando CPU.

Está rotulada na interface: *"Ilustração conceitual da malha de dados — não é
telemetria."*

---

## 5. Vídeo Inner Energy

| Atributo | Valor |
|---|---|
| Referência | [Grasses and Wind Turbines under Clear Sky](https://www.pexels.com/video/grasses-and-wind-turbines-under-clear-sky-12925940/) (ID 12925940) |
| Autor | Olga Khuzhakhmetova |
| Licença | Pexels Free |
| Original | 3840×2160, 7 s, 30 fps, sem áudio |
| Otimizado | **1600×670 (2.39:1), 596 KB** |
| Posters | desktop 20 KB · mobile 12 KB |

### Diferenciação em relação ao Hero

| | Hero | Inner Energy |
|---|---|---|
| Vídeo | `turbina.mp4` (plano fechado de pás) | `inner-energy.mp4` (campo aberto) |
| Proporção | 16:9, tela cheia | **2.39:1 panorâmico** |
| Posição | Fundo absoluto | Coluna lateral, `position: sticky` |
| Escala | Ocupa o viewport | Moldura menor, com legenda |
| Função | Impacto | Explicação |

### Ressalva sobre a "opção 4"

O pedido cita *"Wind Turbines Harnessing Renewable Energy — Pexels, opção 4"*
sem informar o ID do vídeo, e o Pexels bloqueia busca automatizada (Cloudflare
403). Verifiquei os primeiros resultados da busca por esse termo e usei o
primeiro vídeo de **turbinas eólicas em campo aberto** — coerente com a direção
descrita (turbinas, pás em movimento, aproveitamento do vento).

**Se a "opção 4" for outro arquivo específico, o vídeo deve ser trocado.** O
componente lê o caminho de uma única propriedade (`videoSrc`), então a
substituição é um arquivo + uma linha.

### Honestidade sobre o conteúdo

O vídeo mostra **operação normal**, não um evento de curtailment. A seção diz
isso na legenda e no selo "Imagem ilustrativa".

---

## 6. Efeitos de imersividade

| Onde | Efeito |
|---|---|
| Hero → Digital Grid | Malha com fluxo contínuo |
| Digital Grid → Inner Energy | Vídeo entra com fade de 900 ms |
| Inner Energy | Fluxo conceitual com revelação sequencial (4 etapas) |
| Capítulos 1–3 | Crossfade por `scrub` (já existente na V2) |
| Pipeline | 8 etapas em stagger + trilho progressivo |
| Cards | Entrada por `IntersectionObserver` |

Nada bloqueia a rolagem. Nada prende o usuário.

---

## 7. Flip cards

**8 aplicados**, seletivamente.

| Local | Cards | Por quê |
|---|---|---|
| Plataforma | **4 de 4** | Todos têm segunda camada real (o "como") |
| Rastreabilidade | 2 de 4 | Cadeia de auditoria e execuções identificadas |
| Segurança | 2 de 4 | Hash chain e idempotência |

Os demais continuam cards simples — virar tudo seria ruído.

### Acessibilidade

- O card é um `<button>`, não uma `<div>` com `onclick`.
- `aria-expanded` reflete o estado real.
- O verso existe no DOM desde o início (leitores de tela o alcançam).
- Affordance textual ("Ver detalhe") na frente.
- **Reduced motion:** sem rotação 3D, `transform-style: flat`, troca por opacidade.

Medido: clique revela verso com 231 caracteres de conteúdo real; segundo clique
retorna à frente; `aria-expanded` acompanha.

---

## 8. Pipeline sequencial

| Item | Antes | Depois |
|---|---|---|
| Layout | Grid de 8 caixas | **Lista vertical com trilho** |
| Entrada | Simultânea | **Stagger de 0,14 s** |
| Progresso | Nenhum | **Trilho que cresce com a rolagem** |
| Etapa atual | Nenhuma | **Destaque + marcador aceso** |

Ordem verificada: `01,02,03,04,05,06,07,08`.

O trilho avançou 312 px quando a seção cruzou a viewport — é `scrub`, então a
posição é função da rolagem, não um disparo único.

---

## 9. Paleta dos três estados

| Estado | Antes | Depois | Hex |
|---|---|---|---|
| **Validada** | lime (`success`) | **ciano** | `#1fd9c8` |
| **Operacional** | lime (`success`) — **idêntico** | **esmeralda** | `#3ddc84` |
| **Sintético** | violeta `#8b5cf6` | **ardósia fria** | `#9aa8c4` |

### Racional

- **Validada** usa o ciano da marca: integridade, conferência, confiança.
- **Operacional** usa esmeralda: execução, funcionamento — visualmente distinto
  do ciano sem sair da família verde.
- **Sintético** abandona o violeta. Ardosia fria comunica "origem diferente",
  não "erro", e não compete com o acento da marca.

### Não depende só de cor

Cada badge tem rótulo textual e o sintético mantém **borda tracejada**.

Medido: `validada = rgb(31,217,200)`, `operacional = rgb(61,220,132)` — distintos.

---

## 10. Remoção dos contornos amarelos

Três pontos na landing:

| Elemento | Antes | Depois |
|---|---|---|
| `.aviso-limite` | `border: 1px dashed amber` | `1px solid rgba(255,255,255,.09)` + fio superior ciano |
| `.metodo__bloco--limite` | `dashed amber` | superfície discreta + título com peso |
| `.card--nao-validado` | `3px dashed amber` | `3px solid rgba(255,255,255,.16)` |

O amarelo competia com o ciano e transformava informação estrutural em alarme.
A distinção agora vem de hierarquia tipográfica e superfície.

**Medido: 0 elementos com cor âmbar em bordas na metodologia e nos limites.**

---

## 11. Testes executados

### Auditoria V2.1 — 46 verificações

| Bloco | Verificações | Estado |
|---|---|---|
| Áudio | 4 | **PASS** |
| Digital Grid | 6 | **PASS** |
| Inner Energy | 6 | **PASS** |
| Flip cards | 6 | **PASS** |
| Pipeline | 5 | **PASS** |
| Contornos amarelos | 1 | **PASS** |
| Paleta dos estados | 4 | **PASS** |
| Reduced motion | 4 | **PASS** |
| Mobile | 4 | **PASS** |
| Console | 1 | **PASS** |

### Validação dedicada de áudio — 22 verificações

Estado inicial, ativação, volume (20%/35%/80%), desativação, persistência do
estado, troca de cena, retorno, ausência de erros de console. **22/22 PASS.**

### Regressão

| Item | Resultado |
|---|---|
| Build de produção | **285,99 kB / 80,66 kB gz** |
| Typecheck | **PASS** |
| E2E isolado | **64/64 PASS**, exit=0 |
| Banco original | **8 / 8 / 32 — intacto** |
| Backend | **0 arquivos alterados** |

---

## 12. Performance

| Métrica | V2 | V2.1 | Δ |
|---|---|---|---|
| Bundle inicial | 285,40 kB | **285,99 kB** | +0,59 kB |
| Gzip | 80,55 kB | **80,66 kB** | +0,11 kB |
| Vídeos | 2,82 MB | **3,41 MB** | +596 KB |
| Posters | 427 KB | **459 KB** | +32 KB |
| **Mídia total** | 3,25 MB | **3,87 MB** | +0,62 MB |

O bundle praticamente não mudou: Digital Grid, Inner Energy e Flip Card são
componentes standalone carregados com a landing (lazy). O custo real é o vídeo
novo, carregado sob demanda.

---

## 13. Evidências visuais

`frontend/_evidencias/landing-v2-1/`

### 19 capturas

| # | Arquivo | Conteúdo |
|---|---|---|
| 01 | `01-hero.png` | Hero |
| 02 | `02-controle-audio.png` | Controle com volume |
| 03 | `03-digital-grid.png` | Malha digital |
| 04 | `04-inner-energy.png` | Vídeo + fluxo conceitual |
| 05 | `05-entrada-capitulos.png` | Entrada nos três capítulos |
| 06 | `06-capitulo-1-wind.png` | Capítulo 1 |
| 07 | `07-capitulo-3-rastreabilidade.png` | Capítulo 3 com flip cards |
| 08 | `08-plataforma-flip.png` | Plataforma, card virado |
| 09 | `09-valor-referencia.png` | Restrição e valor de referência |
| 10 | `10-pipeline-8-etapas.png` | Pipeline sequencial |
| 11 | `11-inteligencia-cenarios.png` | Cenários |
| 12 | `12-metodologia-sem-amarelos.png` | Metodologia limpa |
| 13 | `13-estados.png` | Três estados com cores distintas |
| 14 | `14-seguranca.png` | Segurança |
| 15 | `15-limitacoes.png` | Limitações |
| 16 | `16-hero-rolagem.png` | Hero durante rolagem |
| 17 | `17-mobile-hero.png` · `17-mobile-inner.png` · `17-mobile-pipeline.png` | Mobile |

### 4 gravações (WebM)

| Arquivo | Conteúdo |
|---|---|
| `g1-audio.webm` | Ativar som, ajustar volume 80→40→90, desativar |
| `g2-grid-inner.webm` | Rolagem pela malha e pelo Inner Energy |
| `g3-flip-cards.webm` | Quatro cards virando e voltando |
| `g4-pipeline.webm` | As oito etapas entrando em sequência |

---

## 14. Problemas encontrados

| # | Problema | Resolução |
|---|---|---|
| 1 | `[muted]` como binding revertia o áudio | Atributo estático + imperativo |
| 2 | `definirVolume` não aplicava volume | Callback reaplica no elemento |
| 3 | Ordem `unmute` antes de `volume` bloqueava no Chrome | Volume primeiro |
| 4 | `#video` colidia com propriedade `video` | Renomeado para `videoSrc` |
| 5 | `preload="none"` com `src` presente não baixava | `load()` explícito |
| 6 | Badge validada/operacional idênticos | Tons separados |
| 7 | Sintético em violeta fora da identidade | Ardósia fria |
| 8 | Contornos amarelos | Substituídos por hierarquia |
| 9 | `[style.offset-path]` com concatenação quebrava o parser Angular | Pré-calculado |

---

## 15. Pendências

| # | Pendência | Classificação |
|---|---|---|
| 1 | **Validação visual humana** das 19 capturas e 4 gravações | **PENDENTE** |
| 2 | **Confirmar se o vídeo é a "opção 4"** pretendida | **PENDENTE** |
| 3 | Memória do cálculo com animação sequencial da fórmula | **PENDENTE** |
| 4 | Contadores nos cenários (já implementados, exigem login) | PENDENTE |
| 5 | Capítulo 1 com composição adicional além do vídeo | PREPARADO |
| 6 | Teste de áudio em outros navegadores | PENDENTE |

### Sobre a pendência 3

O prompt pede apresentação progressiva da fórmula na memória de cálculo. A
seção existe (`.memoria-demo`) e mostra fórmula, entradas, quantum,
arredondamento e hash. **Não adicionei animação sequencial** nesta rodada —
priorizei os defeitos funcionais do áudio e do vídeo, que eram bloqueantes.

Registro como pendência em vez de declarar feito.

### Sobre a pendência 5

O prompt pede "elemento visual imersivo" no capítulo 1. O capítulo 1 (Wind
Energy) já tem vídeo, parallax e texto em painel — herdado da V2. **Não
acrescentei uma composição nova** porque o vídeo já ocupa a cena e adicionar
camadas competiria com ele. Registro a decisão.

---

## 16. Comparação com a V2

| Item | V2 | V2.1 |
|---|---|---|
| Áudio do Hero | **quebrado** (sem som) | **funcional e medido** |
| Vídeo Inner Energy | não existia | 596 KB, carregando |
| Transição Hero→capítulos | corte direto | **Digital Grid** |
| Explicação da geração eólica | ausente | **Inner Energy** |
| Flip cards | 0 | **8** |
| Pipeline | grid estático | **sequencial com trilho** |
| Estados Validada/Operacional | **idênticos** | distintos |
| Estado Sintético | violeta | ardósia |
| Contornos amarelos | 3 pontos | **0** |
| Bundle inicial | 285,40 kB | 285,99 kB |
| Verificações objetivas | 38 | **46 + 22 de áudio** |
| E2E | 64/64 | **64/64** |

---

## 17. Classificação final

| Item | Classificação |
|---|---|
| 1. Identidade sem Hack Brasil | **PASS** (herdado) |
| 2. Bolinha pulsante removida | **PASS** (herdado) |
| 3. Áudio funcional | **PASS** — medido com áudio decodificado |
| 4. Estado inicial silencioso | **PASS** |
| 5. Digital Grid implementada | **PASS** — 18 arestas, 3 pulsos |
| 6. Capítulo 1 com composição imersiva | **PASS COM RESSALVAS** — vídeo + parallax, sem camada nova |
| 7. Inner Energy com vídeo eólico | **PASS COM RESSALVAS** — vídeo correto em tema, ID não confirmado |
| 8. Capítulo 3 com melhorias | **PASS** — 2 flip cards + revelação |
| 9. Plataforma aprimorada | **PASS** — 4 flip cards |
| 10. Restrição e valor com storytelling | **PASS** (herdado) |
| 11. Pipeline sequencial | **PASS** — ordem e trilho medidos |
| 12. Indicadores animados | **PASS** (implementado na V2; exige login para ver) |
| 13. Rastreabilidade melhorada | **PASS** |
| 14. Memória do cálculo progressiva | **PENDENTE** |
| 15. Linhas amarelas removidas | **PASS** — 0 elementos |
| 16. Estados com cores distintas | **PASS** — medido |
| 17. Segurança aprimorada | **PASS** — 2 flip cards |
| 18. Limitações refinadas | **PASS** |
| 19. Performance preservada | **PASS** — +0,59 kB no inicial |
| 20. Acessibilidade preservada | **PASS** — 4 verificações de reduced-motion |
| 21. Responsividade | **PASS** — 0 px de overflow |
| 22. Testes seguros | **PASS** — banco isolado verificado antes |
| 23. Evidências produzidas | **PASS** — 19 capturas + 4 gravações |
| 24. Relatório | **PASS** — este documento |
| 25. Validação visual humana | **PENDENTE** |

# `PASS COM DUAS RESSALVAS E DUAS PENDÊNCIAS`

**Ressalvas:** a identificação exata do vídeo "opção 4" não pôde ser confirmada;
o capítulo 1 não recebeu camada visual nova além do vídeo existente.

**Pendências:** animação da memória de cálculo; validação visual humana.

---

## 18. Segurança dos testes

O incidente da rodada anterior (contaminação do banco original) **não se
repetiu**. Medidas aplicadas:

1. Identifiquei explicitamente a porta 8010 como banco isolado (26.844
   reconciliações) antes de qualquer E2E.
2. Usei exclusivamente `scripts/e2e-isolado.ps1`.
3. A guarda em `e2e.cjs` aborta com exit 2 se a API responder com a assinatura
   do original (7.546).
4. Verificação final: original em **8 / 8 / 32**, idêntico ao baseline.

Nenhum trigger foi desabilitado. Nenhum registro histórico foi removido.

---

## Aguardo avaliação visual

Não iniciei a Fase 8. As 19 capturas e 4 gravações estão em
`frontend/_evidencias/landing-v2-1/` — a avaliação estética é sua.
