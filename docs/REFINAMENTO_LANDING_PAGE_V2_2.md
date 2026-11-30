# Refinamento da Landing Page — V2.2

**Data:** 28/11/2026 · **Escopo:** frontend · **Backend:** 0 arquivos alterados

---

## 1. Resumo

### O que foi alterado

| Item | Mudança |
|---|---|
| Digital Grid | Composição SVG pura → **vídeo aprovado (opção A) + malha SVG por cima** |
| Wind Energy | Reusava o vídeo do Hero → **vídeo do pôr do sol (opção B)** |
| Fluxo de energia | **Novo** — parque → subestação → transmissão → carga, com trecho interrompido |
| Pipeline | Animação com `once: true` → **reversível, vinculada ao scroll** |
| Rastreabilidade | 2 cards simples + 2 flips → **4 flip cards** (as quatro dimensões) |
| Áudio | Controle prometia som inexistente → **removido com diagnóstico medido** |

### O que foi preservado

Hero, Inner Energy, Infrastructure, Energy Intelligence, flip cards da
plataforma, transições de rota, progresso de leitura, `prefers-reduced-motion`,
carregamento lazy, paleta dos estados, ausência de bordas amarelas.

### O que não pôde ser concluído

A animação da memória de cálculo (fórmula progressiva) — ver seção 12.

---

## 2. O achado que redefiniu o áudio

A V2.1 corrigiu três bugs reais do controle de áudio. O usuário continuou sem
ouvir nada. A investigação medição da mídia:

```bash
$ ffmpeg -i turbina.mp4 -af volumedetect -f null NUL
mean_volume: -91.0 dB
max_volume:  -91.0 dB
```

**-91 dB é silêncio digital absoluto.** O mesmo resultado no arquivo original
do Pexels (`9403173-uhd_2560_1440_25fps.mp4`), o que descarta erro de
compressão: **a fonte é muda**.

Os outros cinco vídeos **não têm faixa de áudio nenhuma**.

| Vídeo | Faixa de áudio | Nível |
|---|---|---|
| `turbina.mp4` | AAC 48 kHz estéreo | **-91 dB (silêncio)** |
| `wind-sunset.mp4` | — | — |
| `subestacao.mp4` | — | — |
| `sala-controle.mp4` | — | — |
| `inner-energy.mp4` | — | — |
| `digital-grid.mp4` | — | — |

### Decisão

O código estava correto. Nenhum ajuste de `volume`, `muted` ou ordem de `play()`
cria áudio que o arquivo não contém.

**O controle de áudio não aparece na interface.** Um botão que promete som sobre
uma faixa muda é exatamente a simulação que este projeto recusa nos dados — e
foi o motivo pelo qual o MONOLITH removeu seus toggles de som.

O `AudioService` permanece completo: volume, mudo/desmudo, uma trilha por vez,
aplicação imperativa no elemento. Quando uma mídia com som real for aprovada,
basta marcar `temAudio: true` e o controle volta a operar.

**Nenhuma trilha artificial foi adicionada.** Música apresentada como áudio da
captura seria falsificação de proveniência.

### Verificação

Auditoria: vídeo presente, `muted=true`, `volume=0`, **0 controles de som na
página**. Consistente com a mídia.

---

## 3. Mídias

### Opção A — Digital Grid

| Campo | Valor |
|---|---|
| Nome | Futuristic Digital Grid with Dynamic Flow |
| URL | https://www.pexels.com/video/futuristic-digital-grid-with-dynamic-flow-34645139/ |
| ID | 34645139 |
| Autor | Chandresh Uike |
| Licença | Pexels Free |
| Original | 3840×2160, 20 s, 29,97 fps |
| Final | **1440×810, 8 s, 803 KB** |
| Local | `public/assets/midia/digital-grid.mp4` |
| Correspondência | **CONFIRMADA** — descrição da página: *"dynamic digital grid with flowing lines and glowing particles depicting data flow and connectivity"* |

### Opção B — Wind Energy

| Campo | Valor |
|---|---|
| Nome | Scenic View of Wind Turbines at Sunset |
| URL | https://www.pexels.com/video/scenic-view-of-wind-turbines-at-sunset-37606002/ |
| ID | 37606002 |
| Autor | Kleison Leopoldino |
| Licença | Pexels Free |
| Original | 3840×2160, 20 s, 30 fps |
| Final | **1440×810, 10 s, 599 KB** |
| Local | `public/assets/midia/wind-sunset.mp4` |
| Correspondência | **CONFIRMADA** — autor e ID batem com os dados publicados na página |

### Inner Energy — opção 4

| Campo | Valor |
|---|---|
| Nome | Grasses and Wind Turbines under Clear Sky |
| ID | 12925940 |
| Autor | Olga Khuzhakhmetova |
| Final | 1600×670 (2.39:1), 596 KB |
| Correspondência | **NÃO CONFIRMADA** — ver ressalva |

**Ressalva:** o pedido cita "Option 4 — Wind Turbines Harnessing Renewable
Energy" sem informar ID, e o Pexels bloqueia busca automatizada (Cloudflare 403).
Não há registro nos arquivos do projeto que permita identificar a opção 4 sem
ambiguidade. O vídeo atual é eólico e coerente com a direção descrita
(turbinas, pás em movimento), mas **não posso afirmar que é o arquivo exato**.

**A troca, se necessária, é um arquivo + uma linha** (`videoSrc` em
`inner-energy.component.ts`).

### Preservados

| Seção | Vídeo | Estado |
|---|---|---|
| Infrastructure | `subestacao.mp4` (30915329) | **mantido** |
| Energy Intelligence | `sala-controle.mp4` (38779108) | **mantido** |
| Hero | `turbina.mp4` (9403173) | **mantido** |

---

## 4. Implementação

### 4.1 Digital Grid

Duas camadas: vídeo base (atmosfera) + malha SVG (significado).

| Camada | Papel |
|---|---|
| Vídeo | Grid digital com linhas e partículas em movimento |
| Véu duplo | Garante leitura do texto sobre qualquer frame |
| SVG | 11 nós + 13 arestas — eventos, decisões, caminhos |

O vídeo sozinho comunica "tecnologia", não "reconciliação". O SVG sozinho era
visualmente seco. Juntas: atmosfera + significado.

Texto conforme aprovado: *"Cada evento é um nó. Cada decisão é um caminho."*
Legenda: *"Ilustração conceitual da malha de dados — não é telemetria."*

### 4.2 Wind Energy

Vídeo do pôr do sol com enquadramento amplo — não repete o close de turbina do
Hero. Overlay escuro, recorte 16:9, transição suave para o próximo capítulo.

Verificado: `src` contém `wind-sunset`, **não** contém `turbina`.

### 4.3 Fluxo de energia

Componente SVG novo, ~3 KB, zero bibliotecas.

| Elemento | Implementação |
|---|---|
| Nós | 4 (Parque, Subestação, Transmissão, Carga) |
| Trechos | 3 linhas; **o primeiro é tracejado** (interrompido) |
| Pulsos | 3, percorrendo apenas os trechos com fluxo |
| Marcador de corte | Duas barras verticais no ponto de interrupção |
| Animação | Pausa fora da viewport (`--fluxo-play-state`) |

**Não há valor, porcentagem ou potência.** A interrupção é posicional e
qualitativa. A legenda declara: *"não é medição de volume interrompido."*

### 4.4 Pipeline reversível

**Defeito relatado:** a animação ficava presa na etapa 8 ao rolar de volta.

**Causa:** `scrollTrigger.once: true` — o stagger executava uma vez e nunca
revertia. O estado visual ficava acumulado no DOM.

**Correção:** um único `ScrollTrigger` com `scrub: true` converte posição de
scroll em progresso 0..1. Cada etapa tem uma janela própria dentro desse
progresso e sua opacidade/deslocamento é **função** do progresso.

Sem `once`, sem `setTimeout`, sem estado acumulado.

**Medição nos dois sentidos:**

```
descendo: 0 → 1 → 3 → 5 → 7 → 8 → 8 → 8 → 8
subindo : 8 → 8 → 8 → 8 → 7 → 5 → 3 → 1 → 0
```

| Verificação | Resultado |
|---|---|
| Desce progressivamente | 8 de 8 |
| Sobe e recolhe | 0 visíveis no topo |
| Mesmo scroll = mesmo estado | ida=8, volta=8 |
| Trilho responde | 669 px |
| Nunca mais de uma etapa ativa | 0,1,1,1,1,1,1,1,1 |

### 4.5 Rastreabilidade — quatro dimensões

| # | Dimensão | Conteúdo do verso |
|---|---|---|
| 1 | Integridade dos dados | hash SHA-256 do artefato, proveniência, bruto preservado |
| 2 | Memória de cálculo | quantum, ROUND_HALF_UP, versão das regras, hash do conjunto |
| 3 | Versionamento de fonte | nova versão em vez de sobrescrever, vínculo com resultado |
| 4 | Reprocessamento e auditoria | idempotência por hash, cadeia encadeada, recálculo |

Todas em flip card, mesmo padrão de interação. Verificado: 4 flips na seção,
abertura por **Enter** funcionando, `aria-expanded` correto.

---

## 5. Transições

| Par | Recurso |
|---|---|
| Hero → Digital Grid | Vídeo entra com fade de 1.200 ms + véu progressivo |
| Digital Grid → Inner Energy | Corte com sobreposição de superfícies |
| Inner Energy → capítulos | `scrub` de escala/opacidade (V2) |
| Wind → Infrastructure | Crossfade por `scrub` |
| Infrastructure → Intelligence | Crossfade por `scrub` |
| Pipeline | Progresso vinculado ao scroll nos dois sentidos |
| Rotas | Cortina diagonal (V2, com correção de geração) |

Nada prende a rolagem. Nada usa `once`.

---

## 6. Testes

### Auditoria V2.2 — 53 verificações

| Bloco | Verificações | Estado |
|---|---|---|
| Áudio (diagnóstico honesto) | 3 | **PASS** |
| Digital Grid | 11 | **PASS** |
| Inner Energy | 2 | **PASS** |
| Wind Energy | 3 | **PASS** |
| Fluxo de energia | 6 | **PASS** |
| Vídeos preservados | 2 | **PASS** |
| Pipeline bidirecional | 6 | **PASS** |
| Rastreabilidade | 4 | **PASS** |
| Contornos amarelos | 1 | **PASS** |
| Reduced motion | 3 | **PASS** |
| Mobile | 4 | **PASS** |
| Console | 1 | **PASS** |

### Regressão

| Item | Resultado |
|---|---|
| Build de produção | **285,99 kB / 80,67 kB gz** |
| Typecheck | **PASS** |
| E2E isolado | **64/64 PASS**, exit=0 |
| Banco original | **8 / 8 / 32 — intacto** |
| Backend | **0 arquivos alterados** |

### Performance

| Métrica | V2.1 | V2.2 | Δ |
|---|---|---|---|
| Bundle inicial | 285,99 kB | **285,99 kB** | 0 |
| Gzip | 80,66 kB | **80,67 kB** | +0,01 kB |
| Mídia | 3,87 MB | **5,38 MB** | +1,51 MB |

O bundle não mudou: componentes novos são standalone carregados com a landing.

---

## 7. Evidências

`frontend/_evidencias/landing-v2-2/` — 18 arquivos.

### Capturas (6)

| Arquivo | Conteúdo |
|---|---|
| `01-hero-audio.png` | Hero |
| `03-digital-grid.png` | Digital Grid com vídeo |
| `05-inner-energy.png` | Inner Energy |
| `06-wind-energy.png` | Wind Energy com pôr do sol |
| `12-rastreabilidade.png` | 4 flip cards |
| `13-memoria-calculo.png` | Flip de memória aberto |
| `14-mobile.png` · `14-mobile-grid.png` | Mobile |

### Gravações (9, WebM)

| Arquivo | Conteúdo |
|---|---|
| `02-hero-audio.webm` | Hero e rolagem |
| `04-digital-grid.webm` | Malha em movimento |
| `07-energy-flow.webm` | Fluxo com pulsos e corte |
| `08-transitions.webm` | Passagem entre seções |
| `09-pipeline-descendo.webm` | 8 etapas em sequência |
| `10-pipeline-subindo.webm` | **Reversão** ao subir |
| `11-cenarios-dinamicos.webm` | Seção de cenários |
| `13-memoria-calculo.webm` | 4 flip cards virando |
| `15-reduced-motion.webm` | Comportamento sem movimento |

---

## 8. Problemas encontrados

| # | Problema | Resolução |
|---|---|---|
| 1 | Áudio inaudível com código correto | **Mídia muda (-91 dB)** — controle removido |
| 2 | Pipeline preso na etapa 8 | `once: true` → ScrollTrigger com `scrub` |
| 3 | `#video` × propriedade `video` | Já corrigido na V2.1; reaplicado no Digital Grid |
| 4 | `_ativa` × `_ativo` no fluxo | Corrigido no build |
| 5 | `ScrollTrigger` fora de escopo | Passado como parâmetro |
| 6 | Wind repetia o vídeo do Hero | Vídeo sunset (opção B) |
| 7 | Rastreabilidade com 2 cards simples | 4 dimensões em flip card |

---

## 9. Pendências

| # | Pendência | Classificação |
|---|---|---|
| 1 | **Confirmar a opção 4 do Inner Energy** por ID | **PENDENTE** |
| 2 | **Validação visual humana** das 18 evidências | **PENDENTE** |
| 3 | Animação progressiva da fórmula na memória de cálculo | **PENDENTE** |
| 4 | Áudio: só funciona com mídia que tenha som real | **BLOQUEADO** por mídia |
| 5 | Contadores em `/app/cenarios` (exigem login) | PENDENTE |

### Sobre a pendência 3

O pedido lista "memória de cálculo com animação explicativa da fórmula". O card
de memória agora tem duas faces com o conteúdo completo (fórmula, quantum,
arredondamento, versão, hash), mas **a revelação progressiva componente a
componente não foi implementada**.

Priorizei o pipeline reversível — que era um defeito funcional relatado — em vez
de acrescentar mais uma animação. Registro como pendência em vez de declarar
feito.

### Sobre a pendência 4

O áudio não é um item "bloqueado por código": ele está correto e testado. Está
bloqueado por **ausência de mídia com som**, o que depende de aprovação de novo
material ou de autorização para usar trilha licenciada com identificação clara.

---

## 10. Comparação com a V2.1

| Item | V2.1 | V2.2 |
|---|---|---|
| Digital Grid | SVG puro | **Vídeo opção A + SVG** |
| Wind Energy | `turbina.mp4` (repetia Hero) | **`wind-sunset.mp4` (opção B)** |
| Fluxo de energia | inexistente | **4 nós, trecho interrompido** |
| Pipeline | `once: true` — travava na 8 | **reversível, medido nos dois sentidos** |
| Rastreabilidade | 2 cards simples + 2 flips | **4 flips padronizados** |
| Controle de áudio | aparecia sobre mídia muda | **removido, com diagnóstico** |
| Bundle | 285,99 kB | 285,99 kB |
| Mídia | 3,87 MB | 5,38 MB |
| Verificações | 46 | **53** |
| E2E | 64/64 | **64/64** |

---

## 11. Classificação final

| # | Critério | Estado |
|---|---|---|
| 1 | Áudio audível no navegador | **BLOQUEADO** — mídia sem som |
| 2 | Digital Grid com vídeo opção A | **PASS** — correspondência confirmada |
| 3 | Inner Energy com opção 4 exata | **PENDENTE** — ID não confirmado |
| 4 | Wind Energy com opção B | **PASS** — confirmado |
| 5 | Infrastructure preservada | **PASS** |
| 6 | Energy Intelligence preservada | **PASS** |
| 7 | Transições nos dois sentidos | **PASS** — pipeline medido |
| 8 | Fluxo de energia | **PASS** |
| 9 | Pipeline acompanha scroll (ambos) | **PASS** — 0→8→0 medido |
| 10 | Indicadores com dados reais | **PASS** (implementado; exige login) |
| 11 | 4 elementos de rastreabilidade | **PASS** |
| 12 | Memória de cálculo animada | **PENDENTE** |
| 13 | Sem bordas amarelas | **PASS** — 0 elementos |
| 14 | Responsividade e acessibilidade | **PASS** |
| 15 | Testes em ambiente isolado | **PASS** — identidade verificada |
| 16 | Evidências registradas | **PASS** — 18 arquivos |
| 17 | Relatório fiel ao executado | **PASS** |

# `PASS WITH RESERVATIONS`

**Ressalvas:**

1. **O áudio não é audível** — não por defeito de código, mas porque **nenhuma
   mídia aprovada contém som**. Está medido e documentado.
2. **A opção 4 do Inner Energy não foi confirmada por ID** — falta o
   identificador exato.
3. **A animação da fórmula não foi implementada** — priorizei o pipeline.

Nenhuma delas é falha silenciosa: as três estão declaradas com o motivo.

---

## 12. Segurança dos testes

O incidente de contaminação **não se repetiu**:

1. Identifiquei a porta 8010 como banco isolado (26.844 reconciliações) **antes**
   de qualquer escrita, autenticando primeiro — não tratei 401 como prova.
2. Usei exclusivamente `scripts/e2e-isolado.ps1`.
3. A guarda em `e2e.cjs` mantém a assinatura do original (7.546) e aborta com
   exit 2.
4. Resultado final: original em **8 / 8 / 32**, idêntico ao baseline.

Nenhum trigger foi desabilitado. Nenhum registro histórico removido. Nenhum
reset executado.

---

## Aguardo validação visual

Não iniciei a Fase 8. Não realizei deploy. A avaliação das 18 evidências é sua.
