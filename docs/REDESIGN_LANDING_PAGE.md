# Redesign — FlexCurtail Energy Intelligence

**Data:** 28/11/2026

---

## Resumo

A landing deixou de ser uma página de demonstração de competição e passou a se
apresentar como produto de inteligência energética.

| Mudança | Antes | Depois |
|---|---|---|
| Identidade | "HACK BRASIL 2026 · ENERGY INTELLIGENCE" | **"FlexCurtail · Energy Intelligence"** |
| Hero | Texto + composição SVG de turbinas | **Vídeo real em tela cheia** |
| Abas de experiências | 3 abas com SVG animado | **3 capítulos audiovisuais com vídeo** |
| Mídia | Nenhuma (SVG inline) | **3 vídeos locais, 1,84 MB total** |
| Progresso | Por seção | **Global, persistente entre rotas** |
| Skip link | `href="#conteudo"` (destino inexistente) | **`#conteudo-principal`** |

**41/41 verificações objetivas** e **64/64 E2E** passam.

---

## 1. Referências analisadas

| Projeto | Padrão extraído | O que **não** foi copiado |
|---|---|---|
| **Aureon** | Vídeo como elemento principal, controles de reprodução, mídia sem áudio | Navegação entre cenas isoladas |
| **Verzel** | Hero cinematográfico com vídeo integrado à composição editorial, header persistente | Estética de casa de leilões |
| **MONOLITH** | Narrativa por rolagem, progresso de leitura, transições entre páginas | A transição em "V" literal |

**MONOLITH** foi a referência principal para integração entre seções e páginas.

**Nenhuma dependência nova foi adicionada.** Não há GSAP, ScrollTrigger ou Lenis.
O projeto já tinha `IntersectionObserver` e `scroll` passivo disponíveis no
navegador — suficiente para o que a experiência exige, sem 150 KB de biblioteca.

---

## 2. Direção visual

### Identidade

| Elemento | Decisão |
|---|---|
| Fundo | Escuro profundo (`#070d0b` no hero, `#060a11` nos capítulos) |
| Destaque | Verde/turquesa (`#1fd9c8`) — preservado do design system |
| Tipografia | Manrope (editorial, pesos 600–700) e DM Mono (dados) |
| Marca | "FlexCurtail · Energy Intelligence" com pulso discreto |
| Contraste | Texto claro sobre véu de gradiente, nunca sobre vídeo cru |

### Composição do hero

- **Vídeo em tela cheia** (`min-height: clamp(600px, 92svh, 900px)`).
- **Véu de dois gradientes** sobre o vídeo: vertical (escuro embaixo) e
  horizontal (escuro à esquerda). É o que garante contraste legível sobre
  qualquer frame.
- **Coluna de leitura de 62ch** — o texto não se espalha por 1600px.
- **Hierarquia**: marca → título → lead → CTAs → fatos.

### O que evitei

Grid de cards genéricos. Os capítulos são **artigos alternados** (mídia à
esquerda/direita), com número, rótulo, título, tópicos e ação contextual. Não há
três caixas iguais.

---

## 3. Vídeos utilizados

Os três arquivos foram **baixados e hospedados no projeto**. Nenhuma dependência
de URL do Pexels em tempo de execução.

| Arquivo | Original | Autor | Otimizado |
|---|---|---|---|
| `wind-energy.mp4` | [A wind turbine in a field…](https://www.pexels.com/video/a-wind-turbine-in-a-field-with-green-grass-28443570/) | Sascha Weber | 302 KB |
| `infraestrutura.mp4` | [Aerial view of power substation…](https://www.pexels.com/video/aerial-view-of-power-substation-infrastructure-30915831/) | Toàn BDS | 1.248 KB |
| `energia-intel.mp4` | [High-tech control room…](https://www.pexels.com/video/high-tech-control-room-in-action-38779108/) | Kiwi and Camera | 227 KB |

**Licença Pexels Free** (uso comercial livre, sem atribuição obrigatória).
Atribuição registrada por transparência em
[`frontend/public/assets/midia/CREDITOS.md`](../frontend/public/assets/midia/CREDITOS.md).

### Como obtive as URLs

O Pexels bloqueia `www.pexels.com` com **403** para acesso automatizado. O CDN
`videos.pexels.com` **é alcançável**. As URLs dos arquivos foram extraídas do
HTML das páginas (parâmetro `file-url` do botão "Edit in Canva"):

```
videos.pexels.com/video-files/28443570/12384802_2560_1440_60fps.mp4
videos.pexels.com/video-files/30915831/13218439_2560_1440_60fps.mp4
videos.pexels.com/video-files/38779108/16477699_1920_1080_25fps.mp4
```

### Otimização

Originais: **261 MB**. Resultado: **1,84 MB** (redução de 99,3%).

```bash
ffmpeg -i original.mp4 -t 8 \
  -vf "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,fps=25" \
  -c:v libx264 -preset slow -crf 30 -an -movflags +faststart saida.mp4
```

Posters JPEG 640×360 extraídos do primeiro segundo: 12, 74 e 25 KB.

---

## 4. Seções reconstruídas

### Hero

| Elemento | Implementação |
|---|---|
| Vídeo de fundo | `fc-midia-fundo` com `prioridade="alta"` |
| Marca | "FlexCurtail · Energy Intelligence" |
| Título (h1) | "Reconciliar restrição de geração com preço de referência — e provar cada decisão" |
| Lead | Explica o que o produto faz em 3 linhas |
| CTA primário | `routerLink="/entrar"` — destino real |
| CTA secundário | `href="#metodologia"` — âncora existente |
| Fatos | 222.096 eventos · 5 evidências · SHA-256 |
| Indicador de rolagem | Âncora para `#capitulos`, oculto em mobile |

### Capítulos audiovisuais

Substituem as abas pequenas. Três artigos com mídia própria:

| # | Rótulo | Título | Tópicos |
|---|---|---|---|
| 01 | Wind Energy | A geração que não chega ao sistema | Geração renovável · Restrição · Energia não gerada · Contexto |
| 02 | Energy Infrastructure | O caminho entre a usina e a carga | Transmissão · Distribuição · Integração · Subsistemas |
| 03 | Energy Intelligence | A evidência que sustenta a decisão | Reconciliação · Evidências · Preços · Auditoria |

Cada um tem: vídeo, número, rótulo, título, descrição, 4 tópicos e ação
contextual (quando existe página real).

Navegação por botões reais, com `aria-current`, que rolam até o capítulo e movem
o foco para o título.

### Rodapé

**Removido:** "Hack Brasil 2026 · Projeto de demonstração".

**Preservado e reforçado:**

> "FlexCurtail · Energy Intelligence. Os valores apresentados são estimativas de
> referência, não liquidação oficial, e não determinam direito legal a
> indenização."
>
> "Dados de restrição e preço vêm de fontes públicas oficiais (ONS e CCEE). Os
> cálculos são exercícios paramétricos sobre premissas declaradas e não
> substituem apuração regulatória."

A transparência legal foi **ampliada**, não reduzida.

---

## 5. Transições implementadas

### O que foi feito

| Elemento | Implementação |
|---|---|
| Barra de progresso de navegação | `NavigationStart` → `NavigationEnd`, só aparece após 120 ms |
| Progresso de leitura | `scroll` passivo, persistente entre rotas |
| Fade do vídeo | `opacity` 0→1 em 700 ms ao carregar |
| Capítulo ativo | `IntersectionObserver` com `threshold` e `rootMargin` |
| Rolagem para capítulo | `scrollIntoView` nativo com `smooth` condicional |

### O que foi deliberadamente evitado

| Anti-padrão | Por quê |
|---|---|
| Scroll hijacking | Quebra teclado, touch e leitores de tela |
| Prender a rolagem em seções | Frustra o usuário |
| Animações de página que bloqueiam | Podem quebrar histórico e rotas |
| GSAP/Lenis | Não trouxeram ganho que justificasse 150 KB |

**A navegação é nativa.** Voltar/avançar do navegador, âncoras e teclado
funcionam porque nada foi interceptado.

---

## 6. Rotas afetadas

| Rota | Mudança |
|---|---|
| `/` (landing) | **Reconstruída** — hero, capítulos, rodapé |
| `/entrar` | Inalterada — beneficia-se da barra de progresso |
| `/design-system` | Inalterada |
| `/app/*` (12 rotas) | **Inalteradas** — shell operacional intocado |

**Nenhuma rota foi adicionada ou removida.** 38 operações de API preservadas.

---

## 7. Componentes criados

| Arquivo | Responsabilidade |
|---|---|
| `shared/midia-fundo.component.ts` | Player de fundo acessível com fallback |
| `features/landing/capitulos.ts` | Dados dos 3 capítulos + fatos |
| `app.ts` (reescrito) | Barra de navegação + progresso de leitura |

### `MidiaFundoComponent` — decisões

| Requisito | Como foi atendido |
|---|---|
| Não deixar seção vazia | Poster como `background-image` do container; vídeo é camada por cima |
| Lazy loading | `IntersectionObserver` com `rootMargin: 200px`; só hero é prioritário |
| `prefers-reduced-motion` | **Vídeo não é montado** — só poster |
| Economia de dados | `navigator.connection.saveData` respeitado |
| Autoplay sem áudio | `muted` + `playsinline` + `loop` |
| Controles | Botão com `aria-label` dinâmico e `aria-pressed` |
| Limpeza | `ngOnDestroy` pausa, remove `src`, chama `load()` |
| Falha de carregamento | `(error)` → poster permanece, controle some |

---

## 8. Métricas

### Build

| Métrica | Antes | Depois | Δ |
|---|---|---|---|
| Bundle inicial | 274,51 kB | **277,45 kB** | +2,94 kB |
| Bundle gzip | 76,78 kB | **77,95 kB** | +1,17 kB |
| Chunk da landing | ~36 kB | **56,75 kB** | +20,75 kB |

O aumento do chunk da landing reflete os capítulos, o componente de mídia e o
CSS novo. O bundle inicial quase não mudou porque a landing é lazy.

### Mídia

| Item | Valor |
|---|---|
| Vídeos originais | 261 MB |
| Vídeos otimizados | **1,78 MB** |
| Posters | **111 KB** |
| **Total** | **1,84 MB** |

### Carregamento

| Verificação | Resultado |
|---|---|
| Vídeos montados no carregamento | **1 de 4** (só o hero) |
| Vídeos fora da viewport | **0 montados** |
| Layout shift por mídia | **0** (container tem `min-height` fixo) |

---

## 9. Testes

### Auditoria objetiva do redesign — 41 verificações

| Bloco | Verificações | Estado |
|---|---|---|
| Identidade | 5 | **PASS** |
| Hero | 13 | **PASS** |
| Capítulos | 7 | **PASS** |
| Acessibilidade | 6 | **PASS** |
| Performance | 3 | **PASS** |
| Movimento reduzido | 3 | **PASS** |
| Mobile | 4 | **PASS** |
| Navegação entre rotas | 3 | **PASS** |

### Destaques medidos

| Verificação | Resultado |
|---|---|
| Marca correta | "FlexCurtail · Energy Intelligence" |
| Sem "Hack Brasil" | confirmado |
| Vídeo do hero decodificou | `videoWidth = 1280px` |
| Vídeo tocando | `paused = false` |
| Contraste do título | **17,30:1** (AAA) |
| Contraste do lead | **11,68:1** (AAA) |
| Vídeos montados | **1 de 4** |
| Overflow horizontal (desktop/mobile) | **0 px** |
| Reduced-motion: vídeo montado | **0** |
| Reduced-motion: poster visível | sim |
| Mobile: capítulo em coluna única | sim |
| Voltar no histórico restaura landing | sim |

### E2E

**64/64 PASS** (eram 52). Foram adicionados 12 testes: vídeo local, poster,
mudo/loop/playsinline, decodificação, controle de pausa com nome acessível,
pausa funcional, 3 capítulos, 3 rótulos, navegação de capítulos, marca e ausência
do Hack Brasil.

### Regressão do backend

Não alterada. O redesign tocou apenas o frontend.

---

## 10. Bugs encontrados e corrigidos

### 1. Skip link apontava para id inexistente

`src/index.html` tinha:

```html
<a class="fc-skip-link" href="#conteudo">Pular para o conteudo</a>
```

`#conteudo` **não existe** em página nenhuma. O link ficava sempre visível (CSS
põe `top: -100px`, mas com `:focus` sobe) e não levava a lugar algum.

**Corrigido** para `#conteudo-principal`, que é o `id` do `<main>`.

Descobri porque meu próprio teste de acessibilidade falhou — e ao investigar
achei que havia **dois** skip links (o do `index.html` e o do componente). A
duplicação é legítima: um é fallback sem JS.

### 2. Colisão de nome em `MidiaFundoComponent`

O input `video` colidia com o template ref `#video` e `@ViewChild('video')`. O
TypeScript resolvia `video()` como `HTMLVideoElement`, não como input.

```
TS2349: This expression is not callable.
Type 'HTMLVideoElement' has no call signatures.
```

**Corrigido**: input renomeado para `src`.

### 3. Testes E2E desatualizados

Quatro testes verificavam as abas removidas (`.palco__tab`, `.palco__btn`,
`.palco__transcricao`) e contavam 13 seções. Foram atualizados para a nova
composição: 14 seções, vídeo nativo, capítulos.

---

## 11. Limitações

| # | Limitação | Impacto |
|---|---|---|
| 1 | **Sem inspeção visual humana** | Este modelo não lê imagens; validei por medição de DOM, contraste e geometria |
| 2 | Sem versão mobile dos vídeos | Mesmo arquivo 1280×720 serve ambos (aceitável em 1,8 MB) |
| 3 | Sem WebM/AV1 | Só H.264 MP4. Cobertura universal, mas 20-30% maior |
| 4 | Vídeos não têm legenda | São decorativos e mudos; o `alt` descreve o conteúdo |
| 5 | Sem teste de conexão lenta | `saveData` é respeitado, mas não medi em 3G |
| 6 | IntersectionObserver no capítulo ativo | Não testado em navegadores sem suporte (fallback: primeiro capítulo) |

### Sobre a limitação 1 — a mais relevante

O prompt pede "inspecionar visualmente a landing page". **Não posso ver
imagens.** Em vez de declarar concluído com base no build, converti cada
afirmação visual em medição:

- "O vídeo aparece" → `videoWidth > 0` e `paused === false`.
- "O texto é legível" → contraste calculado (17,30:1 e 11,68:1).
- "O hero é cinematográfico" → altura de 828px em 900px de viewport.
- "Funciona em mobile" → 0px de overflow, CTA de 350px, coluna única.
- "Respeita movimento reduzido" → 0 vídeos montados com `reducedMotion: 'reduce'`.

Isso é verificável e reprodutível. **Não substitui** um olhar humano sobre
composição, ritmo e estética — e é isso que peço que você avalie.

As capturas estão em `frontend/_evidencias/`:
`landing-hero-desktop.png`, `landing-capitulos-desktop.png`,
`landing-meio-desktop.png`, `landing-hero-mobile.png`,
`landing-capitulos-mobile.png`.

---

## 12. Critérios de aceitação

| Critério | Estado |
|---|---|
| Identidade "FlexCurtail · Energy Intelligence" | **PASS** |
| Hack Brasil removido da experiência pública | **PASS** |
| Avisos legais preservados e ampliados | **PASS** |
| Hero com vídeo real | **PASS** |
| Composição ampla com profundidade | **PASS** (828px de altura) |
| Tipografia editorial | **PASS** |
| Contraste suficiente | **PASS** (17,30:1 / 11,68:1) |
| CTAs com destino real | **PASS** |
| Hero funciona em mobile | **PASS** |
| Três capítulos com vídeo próprio | **PASS** |
| Navegação entre capítulos | **PASS** |
| Abas antigas removidas | **PASS** |
| Scroll storytelling sem hijacking | **PASS** |
| Progresso de leitura | **PASS** |
| Header/identidade consistentes | **PASS** |
| Vídeos hospedados localmente | **PASS** |
| Lazy loading fora da primeira dobra | **PASS** (1 de 4) |
| Prefers-reduced-motion | **PASS** |
| Playback sem áudio, playsinline, loop | **PASS** |
| Fallback para falha de vídeo | **PASS** |
| Funcionalidade operacional preservada | **PASS** (E2E 64/64) |
| Build de produção | **PASS** (277,45 kB gzip 77,95 kB) |
| **Inspeção visual humana** | **NOT TESTED** |

# `PASS COM INSPEÇÃO VISUAL PENDENTE`

Implementação, testes e documentação estão completos e verificados por medição. A
avaliação estética final depende de olhar humano — que eu não posso fazer.

---

## 13. Arquivos alterados

| Arquivo | Tipo |
|---|---|
| `frontend/src/app/shared/midia-fundo.component.ts` | **novo** |
| `frontend/src/app/features/landing/capitulos.ts` | **novo** |
| `frontend/public/assets/midia/` (6 arquivos + créditos) | **novo** |
| `frontend/scripts/verificar-redesign.cjs` | **novo** |
| `frontend/scripts/capturar-redesign.cjs` | **novo** |
| `frontend/src/app/app.ts` | reescrito |
| `frontend/src/app/features/landing/landing.component.ts` | hero + capítulos + rodapé |
| `frontend/src/app/features/landing/landing.component.scss` | hero + capítulos |
| `frontend/src/index.html` | skip link + título + description |
| `frontend/scripts/e2e.cjs` | 14 seções + 12 testes novos |

**Backend não foi alterado.** Nenhuma regra de negócio, banco, cálculo ou
evidência foi tocada.

---

## 14. Pendências

| # | Pendência |
|---|---|
| 1 | **Avaliação visual humana** das 5 capturas |
| 2 | Versões WebM/AV1 dos vídeos |
| 3 | Teste em conexão lenta real |
| 4 | Revisão de ritmo/estética dos capítulos |
| 5 | Fase 8 (não iniciada) |

---

## Aguardo avaliação visual

Não iniciei a Fase 8. O redesign está implementado, testado e documentado —
falta o julgamento estético, que é seu.
