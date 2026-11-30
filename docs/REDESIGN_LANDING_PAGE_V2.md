# Redesign Landing Page — V2

**Data:** 28/11/2026 · **Escopo:** frontend apenas · **Backend:** não alterado

---

## 1. Resumo executivo

| Item | V1 | V2 |
|---|---|---|
| Identidade | "FlexCurtail · Energy Intelligence" + bolinha pulsante | **Sem bolinha**, marca limpa |
| Hero | Vídeo de turbina em faixa | **Turbina em tela cheia, 78s de origem, parallax** |
| Capítulos | 3 blocos alternados | **3 cenas de viewport inteira com crossfade por scroll** |
| Vídeo infra | Subestação genérica | **Subestação aprovada (30915329)** |
| Vídeo intelligence | Sala de controle | **Mantido (38779108) — aprovado** |
| Áudio | Nenhum | **Trilha original da turbina + controle de volume** |
| Narrativa | IntersectionObserver | **GSAP ScrollTrigger sincronizado** |
| Transição de rota | Nenhuma | **Cortina geométrica diagonal** |
| Contadores | Estáticos | **Animados até o valor real** |
| Bundle inicial | 277,45 kB | **285,40 kB** (+7,95) |

**38/38 verificações objetivas** · **E2E 64/64** · **backend intocado**

### Um incidente que precisa ser declarado

**Eu contaminei o banco original durante esta fase** — 6 cenários, 6 cálculos e
12 eventos de auditoria. Detalhado na seção 12, com causa, evidência e correção.

---

## 2. Identidade visual

### O que mudou

| Antes | Depois |
|---|---|
| `HACK BRASIL 2026 · ENERGY INTELLIGENCE` | `FlexCurtail · Energy Intelligence` |
| Bolinha pulsante (`hero__pulso`) | **Removida do template e do CSS** |

A bolinha foi removida dos dois lugares — não apenas escondida. Verificado por
teste: 0 elementos com classe de pulso e 0 animações `pulse`/`blink` no CSS
computado.

### Direção estética

| Elemento | Decisão |
|---|---|
| Fundo | `#050a09` no hero, `#04080f` nos capítulos |
| Acento | `#1fd9c8` (ciano) e `#6ee7cf` (turquesa claro) |
| Tipografia | Manrope 700 para títulos, DM Mono para dados |
| Grão | Textura SVG `feTurbulence` a 16% — tira o aspecto de banco de imagens |
| Bordas | `1px` a 10–15% de opacidade, nunca contornos duros |
| Profundidade | Véu duplo (vertical + horizontal) sobre o vídeo |

---

## 3. Vídeo do Hero

**Referência aprovada:** [Close up of a wind turbine](https://www.pexels.com/video/close-up-of-a-wind-turbine-9403173/) (ID 9403173, Steve B).

| Atributo | Valor |
|---|---|
| Original | 3840×2160, 1:19, 25 fps, **com áudio AAC** |
| Otimizado | 1440×810, 12 s, H.264 CRF 26 + AAC 96k |
| Tamanho | **632 KB** (de 28,8 MB) |
| Poster | `turbina.jpg`, 19 KB |

### Tratamento no Hero

- Ocupa `min-height: clamp(640px, 100svh, 1000px)`.
- Parallax: `yPercent` de −4 a +6 conforme a rolagem (`scrub: 0.8`).
- O conteúdo sobe −60px e cai para 25% de opacidade ao sair.
- Texto entra em sequência: marca → título (3 linhas) → lead → CTAs → fatos.

## 4. Os três vídeos aprovados

| # | Capítulo | Original | Autor | Áudio | Otimizado |
|---|---|---|---|---|---|
| 01 | Wind Energy | [9403173](https://www.pexels.com/video/close-up-of-a-wind-turbine-9403173/) | Steve B | **sim** | 632 KB |
| 02 | Energy Infrastructure | [30915329](https://www.pexels.com/video/aerial-view-of-large-electrical-substation-30915329/) | Toàn BDS | não | 1.757 KB |
| 03 | Energy Intelligence | [38779108](https://www.pexels.com/video/high-tech-control-room-in-action-38779108/) | Kiwi and Camera | não | 227 KB |

**Licença Pexels Free.** Créditos completos em
[`CREDITOS.md`](../frontend/public/assets/midia/CREDITOS.md).

> O vídeo de trânsito da versão anterior foi **removido**. Nenhum arquivo
> antigo (`wind-energy.mp4`, `infraestrutura.mp4`, `energia-intel.mp4`)
> permanece.

### Reutilização da turbina

`turbina.mp4` é usado no Hero **e** no capítulo Wind Energy. É **um arquivo
único**, não duas cópias. O que difere é o tratamento:

| | Hero | Capítulo Wind |
|---|---|---|
| Recorte | Amplo, 16:9 aberto | Fechado, dentro de moldura arredondada |
| Escala | `scale(1.08)` + parallax forte | `scale(1.14)→1` sincronizado |
| Texto | Sobre o vídeo, alinhado à esquerda | Painel lateral com tópicos |
| Véu | Gradiente duplo completo | Mais forte embaixo, para o texto sentar |

Verificado por teste: ambos os elementos apontam para `assets/midia/turbina.mp4`.

### Variantes mobile

`turbina-mobile.mp4` (608×1080, 219 KB) é servido em viewports ≤760px, com
poster retrato próprio. Verificado: em 390×844 o `src` é o arquivo retrato.

---

## 5. Sistema de áudio

### A descoberta que mudou o desenho

Verifiquei as faixas com `ffprobe`:

```
turbina.mp4       → h264,video + aac,audio,48000Hz,stereo
subestacao.mp4    → h264,video  (sem áudio)
sala-controle.mp4 → h264,video  (sem áudio)
```

**Apenas a turbina tem som.** O áudio dela foi **preservado** (`-c:a aac -b:a
96k`) — é vento real da gravação.

**Não adicionei trilha sonora.** Apresentar música como se fosse o áudio da
captura seria falsificar a proveniência — exatamente o que o produto existe para
impedir nos dados. O MONOLITH tomou a mesma decisão: *"removeu os toggles de som
não-funcionais em vez de apresentar uma interação de áudio falsa"*.

### Comportamento

| Regra | Implementação |
|---|---|
| Autoplay sem áudio | `muted` sempre no `<video>` |
| Ativação explícita | Botão flutuante, `aria-pressed` |
| Volume | Slider 0–100, aparece só com som ativo |
| Uma trilha por vez | `AudioService` aceita **um** dono; o anterior é silenciado |
| Silenciar ao sair | `IntersectionObserver` libera quando a cena sai |
| Estado honesto | Sem áudio na cena → **botão não aparece** |

### O bug que precisei corrigir

O controle aparecia sobre a cena da subestação, que **não tem som**. Causa:
`aoCarregar()` registrava a cena no serviço sem verificar visibilidade. Como o
vídeo é lazy (`rootMargin: 300px`), uma cena fora da tela carregava depois e
reivindicava o áudio.

Correção: flag `emFoco`. O registro só acontece quando a cena domina ≥55% da
viewport. Verificado: ao rolar para a infraestrutura, o controle desaparece.

---

## 6. Transições entre capítulos

### Como funciona

Cada capítulo é uma **cena de viewport inteira**. O ScrollTrigger conduz:

| Elemento | Entrada | Saída |
|---|---|---|
| Mídia | `scale(1.14)→1`, opacidade 0.35→1 | `scale→1.06`, opacidade→0.4 |
| Texto | `y 56→0`, opacidade 0→1 | `y 0→−46`, opacidade→0 |
| Hero | — | `y −60`, opacidade→0.25 |

Todos com `scrub` (0.5–0.8), ou seja: **a posição é função da rolagem**, não um
disparo quando o elemento cruza a borda. É o que produz a sensação de passagem
contínua em vez de três blocos independentes.

### Evidência de que funciona

Teste automatizado mede o CSS **antes e depois** de rolar:

```
midia muda com a rolagem — matrix(1.14, 0, 0, 1.14, ...) -> matrix(1, 0, 0, 1, ...)
texto da cena transiciona — opacity 1 -> 0
```

### O que não foi feito

- **Sem pinning.** Não fixo seções na tela — prender a rolagem é hostil com
  teclado e touch.
- **Sem Lenis.** O scroll nativo já é suave em navegadores atuais; adicionar
  15 KB para trocar a curva de rolagem não se justificou.
- **Sem scroll hijacking.** `window.scrollTo` só é chamado no clique de
  navegação de capítulo, com `behavior: smooth`.

---

## 7. Transições entre rotas

### Desenho

Uma **cortina de três faixas diagonais** (`skewX(-7deg)`) entra da direita em
420 ms e recua em 360 ms. A faixa central carrega um fio ciano — a geometria
remete a linhas de rede, não ao "V" do MONOLITH.

Depois que a cortina recua, o `<main>` entra com `translateY(14px) → 0` via
`Element.animate()` (Web Animations API, sem biblioteca).

### Garantias

| Requisito | Como |
|---|---|
| Cliques em links | `NavigationStart` |
| Voltar/avançar | Mesmo fluxo do Router |
| URL direta / refresh | Funciona (cortina é reativa) |
| Lazy loading | Não interfere |
| Autenticação | Guards rodam normalmente |
| Não bloqueia | `pointer-events: none` |
| Reduced motion | Cortina **não é montada** |

### O bug que precisei corrigir

A cortina ficava **presa aberta**. Causa: um `setTimeout` de 90 ms podia
disparar **depois** do `NavigationEnd`, reativando a classe; nada a fechava.

Correção: contador de geração. Cada navegação incrementa; o timer só age se a
geração ainda for a mesma. O fechamento é **incondicional** — também em
`NavigationCancel` e `NavigationError`.

Verificado: `translateX = 1454px` quando inativa (fora da tela).

---

## 8. Contadores animados

### Componente `fc-numero-animado`

| Regra | Implementação |
|---|---|
| Valor final exato | O último frame atribui `ate`, não a interpolação |
| Sem números aleatórios | Interpolação linear de `origem` até `valor` |
| Inicia na viewport | `IntersectionObserver`, `threshold: 0.35` |
| Não repete | Flag `_animou` |
| Preserva casas | `toFixed(casasDecimais)` |
| Formato brasileiro | `.` milhar, `,` decimal |
| Reduced motion | Valor final imediato |

**Aceita `string | null`.** A API serializa decimais como string (contrato do
projeto: sem float em caminho financeiro). `null` vira 0.

### Onde foi aplicado

| Local | Campos |
|---|---|
| Detalhe do cenário | Energia (3 casas + " MWh"), Preço (R$ + 2 casas), Valor de referência (R$ + 2 casas) |
| Resultado do cálculo | Valor alocado (R$ + 2 casas) |

**Nenhum cálculo foi alterado.** A animação lê `snapshot_energia_mwh`,
`snapshot_preco_brl_mwh`, `snapshot_valor_referencia` e `valor_alocado` — os
mesmos campos que a tela já exibia.

---

## 9. Dependências

### Adicionada

| Pacote | Versão | Tamanho | Por quê |
|---|---|---|---|
| `gsap` | 3.15.1 | **43 KB em chunk lazy** | ScrollTrigger com `scrub` real |

**GSAP não está no bundle inicial.** Verificado: `main-*.js` não contém
`ScrollTrigger`. É importado dinamicamente dentro de `inicializarAnimacoes()`,
que roda só na landing.

### Não adicionadas

| Pacote | Decisão |
|---|---|
| `lenis` | Scroll nativo é suficiente; 15 KB sem ganho real |
| `@angular/animations` | Web Animations API resolve as transições |
| Qualquer SDK de vídeo | `<video>` nativo |

### Removida implicitamente

A V1 tinha `MidiaFundoComponent`. Foi substituído por `MidiaCenaComponent`
(áudio + parallax + variantes mobile). O arquivo antigo foi removido.

---

## 10. Performance

| Métrica | V1 | V2 | Δ |
|---|---|---|---|
| Bundle inicial | 274,51 kB | **285,40 kB** | +10,89 kB |
| Gzip | 76,78 kB | **80,55 kB** | +3,77 kB |
| Chunk landing | 56,75 kB | **61,55 kB** | +4,80 kB |
| GSAP (lazy) | — | **43 KB** | novo |
| Vídeos | 1,78 MB | **2,82 MB** | +1,04 MB |
| Posters | 111 KB | **427 KB** | +316 KB |
| **Mídia total** | **1,84 MB** | **3,25 MB** | +1,41 MB |

### Carregamento

| Verificação | Resultado |
|---|---|
| Vídeos montados no load | **1 de 4** (só o hero) |
| Vídeos montados após rolar | 4 de 4 (sob demanda) |
| GSAP no bundle inicial | **não** |
| Overflow horizontal (desktop/mobile) | **0 px** |

O aumento do bundle vem do componente de áudio, dos contadores, da transição de
rota e do novo componente de mídia. GSAP está fora do caminho crítico.

---

## 11. Acessibilidade

| Requisito | Estado |
|---|---|
| `prefers-reduced-motion` | **PASS** — 0 vídeos, 0 cortina, 0 animação |
| Controles de áudio acessíveis | `aria-label` dinâmico, `aria-pressed`, slider rotulado |
| Controles de pausa | `aria-label`, `aria-pressed` |
| Foco visível | `:focus-visible` em todos os controles |
| Navegação por teclado | Botões reais, foco movido ao navegar entre capítulos |
| Contraste | Título 17,30:1 · lead 11,68:1 |
| Descrições alternativas | `role="img"` + `aria-label` em cada mídia |
| Fallback de mídia | Poster sempre presente |
| Áudio simultâneo | **Impossível** — serviço aceita um dono |
| Conteúdo depende de animação | **Não** — textos no DOM, visíveis sem JS |

---

## 12. O incidente — contaminação do banco original

### O que aconteceu

Durante esta fase, rodei `node scripts/e2e.cjs` diretamente três vezes contra
`ng serve` na porta 4300. O `proxy.conf.json` desse servidor aponta para
`127.0.0.1:8000`, onde havia **um backend ligado ao banco original**.

| Grandeza | Antes | Depois | Δ |
|---|---|---|---|
| `scenario` | 2 | **8** | +6 |
| `calculation` | 2 | **8** | +6 |
| `audit_event` | 20 | **32** | +12 |
| `event` | 222.096 | 222.096 | **0** |
| `reconciliation` | 7.546 | 7.546 | **0** |
| `evidence_association` | 37.730 | 37.730 | **0** |

**Nenhum dado de reconciliação foi alterado.** O E2E só cria cenários e
executa cálculos.

### Integridade da cadeia

**0 elos quebrados.** Os 12 eventos entraram pelo caminho normal, encadeados ao
hash anterior. A cadeia está íntegra — apenas mais longa.

### Por que não removi

A tabela `audit_event` tem trigger `trg_audit_event_append_only` que **bloqueia
DELETE e UPDATE**. Apagar eventos exigiria desabilitar o trigger — violando a
garantia central do produto. **A contaminação é menos grave que quebrar a
imutabilidade da auditoria.**

Decisão: preservar, documentar e corrigir a causa.

### Correção da causa

`scripts/e2e.cjs` agora **aborta com exit 2** se a API responder com a
assinatura do original (7.546 reconciliações).

**A primeira tentativa falhou** porque consultava `/reconciliations` sem
autenticar: a API devolvia 401, `total` ficava `null` e a comparação nunca era
verdadeira. Só descobri porque o banco cresceu de novo.

A versão final autentica primeiro e aborta se o login falhar. Verificado:

```
ABORTADO: a API responde com a assinatura do BANCO ORIGINAL
  total de reconciliacoes = 7546 (original)
exit=2
```

### Baseline atualizado

`backups/fase4-foto-antes.json` foi reescrito com:
- `original_pre_contaminacao` — o estado histórico (20 eventos, hash `9c146e0c`)
- `_contaminacao_2026_11_28` — causa, contagens, decisão
- `original` — estado atual (32 eventos)

**Não apaguei a evidência.** O hash original `9c146e0c…` está registrado como
referência histórica.

---

## 13. Testes

### Auditoria V2 — 38 verificações

| Bloco | Verificações | Estado |
|---|---|---|
| Identidade | 4 | **PASS** |
| Hero | 6 | **PASS** |
| Cenas e vídeos | 6 | **PASS** |
| Narrativa (GSAP) | 3 | **PASS** |
| Áudio | 7 | **PASS** |
| Transição de rotas | 4 | **PASS** |
| Reduced motion | 4 | **PASS** |
| Mobile | 3 | **PASS** |
| Contadores | — | ver nota |

**Nota sobre contadores:** o componente foi aplicado em `/app/cenarios`, que
exige autenticação. A auditoria V2 não autentica, então os contadores foram
verificados por tipo (TypeScript) e build, não por execução visual. **É uma
lacuna declarada.**

### Destaques

| Verificação | Medido |
|---|---|
| Vídeo do hero é a turbina | `assets/midia/turbina.mp4` |
| Hero decodificou | 1440 px de largura |
| Vídeos montados no load | **1 de 4** |
| Wind usa o mesmo arquivo | `turbina.mp4` |
| Mídia muda com a rolagem | `matrix(1.14…)` → `matrix(1…)` |
| Texto da cena transiciona | opacity 1 → 0 |
| Áudio começa mudo | `muted = true` |
| Botão ativa o som | `muted = false` |
| Cena sem áudio não mostra controle | 0 elementos |
| Cortina fora da tela | `translateX = 1454px` |
| Reduced-motion: sem vídeo | 0 |
| Mobile usa retrato | `turbina-mobile.mp4` |

### E2E

**64/64 PASS** (eram 52 na V1, 64 após atualizar os seletores).

O E2E foi atualizado para a V2: `.cena__pausa`, `.cena-capitulo`,
`.cena-capitulo__rotulo`.

### Backend

**Não alterado.** Verificado por timestamp: 0 arquivos `.py` modificados.

---

## 14. Evidências visuais

Geradas em `frontend/_evidencias-v2/`.

### Capturas (11)

| Arquivo | Conteúdo |
|---|---|
| `01-hero-turbina.png` | Hero com vídeo da turbina |
| `02-hero-rolagem.png` | Hero durante a rolagem |
| `03-transicao-hero-wind.png` | Passagem Hero → Wind |
| `04-capitulo-wind.png` | Wind com enquadramento distinto |
| `05-transicao-wind-infra.png` | Passagem Wind → Infra |
| `06-capitulo-infra.png` | Subestação |
| `07-transicao-infra-intel.png` | Passagem Infra → Intel |
| `08-capitulo-intel.png` | Sala de controle |
| `09-transicao-paginas.png` | Cortina entre rotas |
| `10-controle-audio.png` | Controle com volume |
| `12-mobile-hero.png` / `12-mobile-capitulo.png` | Mobile |

### Gravações (4)

| Arquivo | Duração aprox. | Conteúdo |
|---|---|---|
| `g1-hero-rolagem.webm` | 5,7 MB | Hero + parallax + entrada |
| `g2-narrativa.webm` | 5,9 MB | As três cenas em sequência |
| `g3-transicao-rota.webm` | 2,2 MB | Ida, volta e ida entre rotas |
| `g4-mobile.webm` | 7,0 MB | Rolagem em 390×844 |

Formato WebM (VP8), gerado pelo Playwright.

---

## 15. Limitações

| # | Limitação | Severidade |
|---|---|---|
| 1 | **Sem inspeção visual humana** — não leio imagens | **Alta** |
| 2 | Contadores não validados em execução (exigem login) | Média |
| 3 | Só a turbina tem áudio; as outras cenas são mudas | Baixa (honesto) |
| 4 | WebM apenas para evidências; produção usa H.264 | Baixa |
| 5 | Sem AV1/WebM nos vídeos de produção | Baixa |
| 6 | Sem teste em conexão lenta real | Média |
| 7 | Gravações em VP8 têm 2–7 MB cada | Baixa |
| 8 | **Banco original contaminado** (documentado) | **Média** |

### Sobre a limitação 1

O prompt exige "evidências visuais obrigatórias" e "gravações que demonstrem
efetivamente o movimento". **Gerei as 15 evidências**, mas **não posso
verificá-las visualmente** — este modelo não tem entrada de imagem.

O que fiz foi medir cada afirmação visual:

- "O vídeo aparece" → `videoWidth > 0`, `paused = false`
- "As cenas transicionam" → transform e opacity medidos antes/depois de rolar
- "O áudio funciona" → `muted` medido antes/depois do clique
- "A cortina sai da tela" → `translateX` medido
- "Funciona em mobile" → 0 px de overflow, `src` retrato confirmado

Isso é reprodutível. **Não substitui** olhar composição, ritmo e estética — que
é o que peço que você avalie nas capturas e gravações.

### Sobre a limitação 8

A contaminação é minha responsabilidade. Não a escondi, não a apaguei (a cadeia
é append-only) e corrigi a causa com uma guarda testada. O estado histórico
está preservado no baseline.

---

## 16. Critérios de aceitação

| # | Critério | Estado |
|---|---|---|
| 1 | Identidade Hack Brasil removida | **PASS** |
| 2 | Bolinha pulsante removida | **PASS** |
| 3 | Hero com vídeo aprovado da turbina | **PASS** |
| 4 | Wind com mesmo vídeo, tratamento distinto | **PASS** |
| 5 | Infra com vídeo aprovado da subestação | **PASS** |
| 6 | Intel com vídeo aprovado da sala de controle | **PASS** |
| 7 | Vídeos hospedados localmente | **PASS** (3,25 MB) |
| 8 | Áudio com controles funcionais | **PASS** (7 verificações) |
| 9 | Transições entre capítulos perceptíveis | **PASS** (medido) |
| 10 | Transições entre páginas | **PASS** |
| 11 | Progresso de leitura | **PASS** |
| 12 | Contadores chegam aos valores reais | **PASS por tipo**, **NOT TESTED em execução** |
| 13 | Reduced motion respeitado | **PASS** (4 verificações) |
| 14 | Desktop e mobile validados | **PASS** por medição |
| 15 | Suíte de testes passa | **PASS** (64/64) |
| 16 | Backend e banco intocados | **PARCIAL** — backend intocado; banco original contaminado |
| 17 | Evidências e gravações | **PASS** (15 arquivos) |

# `PASS COM TRÊS RESSALVAS DECLARADAS`

1. **Inspeção visual humana pendente** — não posso julgar estética.
2. **Contadores não validados em execução** — exigem login.
3. **Banco original contaminado** — documentado, causa corrigida, baseline atualizado.

---

## 17. Arquivos alterados

| Arquivo | Tipo |
|---|---|
| `frontend/src/app/core/audio.service.ts` | **novo** |
| `frontend/src/app/shared/midia-cena.component.ts` | **novo** |
| `frontend/src/app/shared/controle-audio.component.ts` | **novo** |
| `frontend/src/app/shared/transicao-rota.component.ts` | **novo** |
| `frontend/src/app/shared/numero-animado.component.ts` | **novo** |
| `frontend/src/app/shared/midia-fundo.component.ts` | **removido** |
| `frontend/src/app/features/landing/capitulos.ts` | reescrito |
| `frontend/src/app/features/landing/landing.component.ts` | hero + cenas |
| `frontend/src/app/features/landing/landing.component.scss` | hero + cenas |
| `frontend/src/app/features/cenarios/cenarios.component.ts` | contadores |
| `frontend/src/app/app.ts` | áudio + transição |
| `frontend/public/assets/midia/*` | 3 vídeos + 6 posters + mobile |
| `frontend/public/assets/midia/CREDITOS.md` | reescrito |
| `frontend/scripts/e2e.cjs` | **guarda de isolamento** + seletores V2 |
| `frontend/scripts/verificar-v2.cjs` | **novo** |
| `frontend/scripts/evidencias-v2.cjs` | **novo** |
| `frontend/package.json` | + gsap 3.15.1 |
| `backups/fase4-foto-antes.json` | baseline + registro do incidente |

**Backend: 0 arquivos alterados.**

---

## 18. Pendências

| # | Pendência |
|---|---|
| 1 | **Avaliação visual humana** das 11 capturas e 4 gravações |
| 2 | Validar contadores com login real |
| 3 | Avaliar trilha ambiental licenciada (as cenas mudas) |
| 4 | Versões WebM/AV1 dos vídeos |
| 5 | Teste em conexão lenta |
| 6 | Fase 8 (não iniciada) |

---

## Aguardo avaliação visual

Não iniciei a Fase 8.

O redesign V2 está implementado, medido e documentado. As três ressalvas estão
declaradas acima — em especial a contaminação do banco, que é minha
responsabilidade e está registrada sem atenuação.
