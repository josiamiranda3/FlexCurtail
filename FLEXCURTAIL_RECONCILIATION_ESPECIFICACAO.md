# FLEXCURTAIL RECONCILIATION
## Especificação Mestra de Produto, Arquitetura, Design System e Implementação
### Hack Brasil 2026 — Documento único e integrado (v1.0)

---

**Status do documento:** especificação normativa. Não contém código de aplicação.
**Destinatário:** a IA ou equipe que implementará o produto.
**Regra de leitura:** onde este documento diz *Decisão*, não há liberdade de interpretação. Onde diz *CONFIRMADO*, o dado foi verificado nesta sessão. Onde diz *HIPÓTESE*, precisa de validação antes de virar código.

---

## 0 SUMÁRIO EXECUTIVO

### 0.1 O que o produto é

O FlexCurtail Reconciliation transforma dois conjuntos de dados públicos e independentes — **eventos de restrição de geração (constrained-off)** publicados pelo ONS e **observações de preço de referência (CMO)** — em **associações rastreáveis, cálculos determinísticos e cenários paramétricos reproduzíveis**, com memória de cálculo auditável.

Não é um dashboard. É um **instrumento de reconciliação com prova**. A pergunta que ele responde não é "quanto eu perdi", e sim:

> *"Para este intervalo semi-horário, nesta usina, neste subsistema, existe uma observação de preço compatível — e sob quais evidências? Se sim, qual é o valor de referência e qual seria o valor alocado sob a premissa percentual que EU declarei?"*

### 0.2 O veredito sobre a fundação existente

Encontrei a fundação em `C:\Users\Josia Mirande\Desktop\estrutura` (não estava no workspace). Ela **não é descartável, mas também não está executável**. Diagnóstico factual:

| Constatação | Evidência | Marcador |
|---|---|---|
| Os 16 testes existem de fato | `test_calculation.py` (8) + `test_models.py` (6) + `test_repository.py` (2) = **16** | CONFIRMADO |
| Os testes **não executam** no pacote entregue | Importam `app.domain.*` e `app.persistence.*`; os arquivos estão achatados na raiz (`models.py`, `repository.py`) e `repository.py:3` faz `from ..domain.models import` | BLOQUEADOR |
| Não há interpretador Python na máquina | `python`/`py` ausentes; só há `.pyc` órfãos de layout antigo | BLOQUEADOR |
| O motor de cálculo está correto na aritmética | `Decimal`, `ROUND_HALF_UP`, quantum `0.01`, `prec=28`, guarda de negativos | CONFIRMADO |
| **O modelo proíbe preço negativo — o que é falso para o domínio** | `models.py:53` e `schema.sql:34` impõem `preco >= 0`; a série CMO 2025 tem **271 intervalos negativos, mínimo −39,24 R$/MWh** | BLOQUEADOR de domínio |
| A associação não guarda evidência | `AssociacaoEventoPreco` tem apenas `regra: str` (`models.py:61`) | BLOQUEADOR de requisito |
| O cenário não é reproduzível | `PremissaCenario` guarda só `nome` + `percentual_alocado`; sem evento, preço, energia, autor ou data | BLOQUEADOR de requisito |

**Decisão:** evoluir a fundação, não reescrevê-la. As quatro entidades centrais, os enums e o motor de cálculo sobrevivem. O que muda é: (a) o invariante de preço, (b) a associação ganha evidência estruturada, (c) o cenário ganha snapshot imutável, (d) o pacote é reorganizado para importar de fato.

### 0.3 O que foi verificado contra fontes reais nesta sessão

| Verificação | Resultado |
|---|---|
| Dataset de constrained-off eólico | `restricao_coff_eolica_usi` — 30 min, desde 2021-10-01, atualização diária (P1D) |
| Dataset de constrained-off fotovoltaico | `restricao_coff_fotovoltaica` — 30 min, confirmado com 6.240 registros em 2 dias |
| Dataset de preço CMO semi-horário | `cmo-semi-horario` — 30 min, `val_cmo` em **VARCHAR**, exige `TRY_CAST` |
| **Reconciliação real executada** | 2025-09-01: NE 5.071 intervalos, 112.645,8065 MWh, CMO médio 194,82, valor de referência R$ 14.949.961,99 |
| **Fórmula da energia validada** | `GNRa == GREATEST(ref − ger, 0)` em **31.905 de 31.905 linhas** |
| Servidor MCP oficial do ONS | `https://mcp.dados.tiago.ons.org.br/` — Streamable HTTP, sem autenticação, expõe `executar_sql` (DuckDB read-only sobre S3) |
| **CCEE** | `www.ccee.org.br`, `dadosabertos.ccee.org.br` e `pld.ccee.org.br` retornam **403 / DNS inexistente** neste ambiente |
| Angular | CLI **21.2.10**, Node 24.22.0, npm 11.19.1 instalados; `ng new` já é standalone + strict + Vitest por padrão |
| Contraste da paleta | **Muted reprova em `Elevated` (4,29); Border reprova 3:1 (1,45); Synthetic reprova como texto (4,09)** |

### 0.4 As quinze correções ao briefing

O briefing é sólido na direção e frágil em pontos específicos. Estas são as correções que a implementação **deve** adotar, sob pena de produzir um produto incorreto:

| # | Correção | Gravidade |
|---|---|---|
| C1 | **Preço pode ser negativo.** Remover `CHECK (preco >= 0)` e o invariante em `__post_init__`. CMO negativo é fenômeno real e relevante (excesso de renovável). | BLOQUEADOR |
| C2 | **A fundação não importa.** Reorganizar para `app/domain`, `app/persistence`, `tests/` e provar `pytest` verde antes de qualquer feature. | BLOQUEADOR |
| C3 | **As referências não são Angular.** AUREON é HTML/CSS/JS puro; VERZEL e MONOLITH são **React 19**. Nenhuma doa código Angular — doam padrões. | CONFIRMADO |
| C4 | **CCEE está inacessível.** PLD não pode ser dependência da demonstração. ONS/CMO é a espinha. | BLOQUEADOR de demo |
| C5 | **CMO ≠ PLD.** São preços distintos, de fontes e semânticas distintas. O modelo precisa de `tipo_preco` explícito e a UI não pode chamar CMO de "PLD". | BLOQUEADOR conceitual |
| C6 | **Energia é integral ponderada pela duração**, não "campo × 0,5". O fator 0,5 só vale porque o intervalo é de 30 min. | Correção de cálculo |
| C7 | **GNRa já vem apurada pela ONS.** Não recalcular em silêncio: usar o campo autoritativo e reconciliar contra a diferença, registrando divergência. | Correção de cálculo |
| C8 | **Join por `id_subsistema`, nunca por nome.** A ONS grava `Sudeste/Centro-Oeste` no constrained-off e `SUDESTE` no CMO. | Correção de integração |
| C9 | **`Border #22303F` reprova 3:1.** Precisa de token derivado para borda interativa (`#506A80` → 3,06 em Graphite). | Acessibilidade |
| C10 | **`Synthetic #8B5CF6` reprova 4,5:1 como texto** (4,09 em Graphite). Texto usa `#A78BFA` (6,36); `#8B5CF6` fica só como preenchimento. | Acessibilidade |
| C11 | **Texto `Ice` sobre `Energy Teal` dá 1,80:1.** Botão primário teal usa texto `Midnight` (9,16:1). | Acessibilidade |
| C12 | **`AssociacaoEventoPreco` não sustenta "explicar por quê".** Exige `EvidenciaAssociacao` estruturada e versionada. | BLOQUEADOR de requisito |
| C13 | **Cenário não é reproduzível.** `PremissaCenario` sem snapshot de evento/preço/energia não permite recálculo histórico. | BLOQUEADOR de requisito |
| C14 | **Vídeo de terceiros não pode ser requisito.** AUREON embute YouTube por iframe, sem fallback local. O herói do FlexCurtail usa mídia local com poster e orçamento de banda. | Performance |
| C15 | **O escopo em uma etapa é irreal.** 14 seções de landing + 11 páginas operacionais + backend completo + pipeline + auditoria. Precisa de fases com "espinha de demonstração". | Risco de execução |

### 0.5 O que deliberadamente NÃO faremos

- Não simularemos monitoramento em tempo real. Os dados têm latência de publicação (P1D) e a UI dirá isso.
- Não chamaremos o valor calculado de "prejuízo", "perda comprovada", "indenização" ou "elegibilidade".
- Não associaremos eventos a preços por proximidade temporal. Sem evidência de identificador + período + subsistema, o resultado é `SEM_CORRESPONDENCIA` ou `INFORMACAO_INSUFICIENTE`.
- Não inventaremos estatísticas de mercado, volumes ou economias.
- Não integraremos Firecrawl, Resend ou Devin para "cumprir patrocinador" sem fluxo real. Ver §21.6 (Ferramentas do Hack Brasil).

---

## 1 VISÃO EXECUTIVA

### 1.1 Problema

No SIN, usinas eólicas e solares são restringidas (*constrained-off*) por razões elétricas, de confiabilidade ou energéticas. A ONS publica, a cada intervalo de 30 minutos, quanto cada usina/conjunto poderia gerar (`val_geracaoreferencia`), quanto gerou (`val_geracao`), o limite imposto (`val_geracaolimitada`) e a geração não realizada apurada (`val_geracaonaorealizadaapurada`). Separadamente, publica o Custo Marginal de Operação (`val_cmo`) por subsistema no mesmo grão de 30 minutos.

O problema não é a falta de dados. É que **os dois conjuntos vivem em portais, formatos, codificações e semânticas diferentes**, e a ligação entre eles é feita hoje em planilhas sem memória, sem versionamento e sem prova. Qualquer número produzido assim é indefensável em auditoria.

### 1.2 Proposta de valor

| Capacidade | O que significa concretamente |
|---|---|
| Ingestão com preservação | Cada arquivo baixado é guardado com hash SHA-256 e URL de origem; o dado bruto nunca é sobrescrito |
| Normalização explícita | `MWmed` × duração → `MWh`; `VARCHAR` → `NUMERIC`; nomes de subsistema mapeados por código |
| Reconciliação com evidência | Cinco regras determinísticas produzem um veredito e uma lista de evidências a favor e contra |
| Cálculo determinístico | `Decimal`, arredondamento documentado, versão de regras gravada em cada execução |
| Cenário paramétrico | O usuário declara um percentual; o sistema nunca o infere |
| Memória de cálculo | Toda execução carrega entradas, fórmula, unidades, fontes, versões e limitações |
| Auditoria | Trilha imutável de quem fez o quê, sobre qual entidade, com estado anterior e posterior |

### 1.3 Por que ganha um hackathon — e por que é defensável depois

Ganha porque a demonstração é **um número real, de uma data real, com uma trilha de prova clicável até o CSV original da ONS**. E é defensável depois porque a arquitetura separa o que é *observado* (`OBSERVED`), o que é *normalizado* (`NORMALIZED`), o que é *calculado* (`CALCULATED`), o que é *hipotético* (`HYPOTHETICAL`) e o que é *insuficiente* (`INSUFFICIENT_DATA`) — enums que **já existem na fundação** e serão preservados.

### 1.4 Métrica de sucesso da demonstração

Ao final de 5 minutos, um avaliador cético deve conseguir, sozinho:

1. Escolher um mês e um subsistema.
2. Ver quantos intervalos têm restrição e preço compatível.
3. Abrir um intervalo e ver **por que** foi associado (identificador, instante, subsistema, unidade, razão).
4. Ver o valor de referência com a memória de cálculo aberta.
5. Criar um cenário com percentual próprio e ver o valor alocado.
6. Voltar à ingestão que originou aquele dado e baixar o artefato bruto.

Se qualquer um dos seis passos falhar, a demonstração falhou — independentemente da beleza da landing page.

---

## 2 IDENTIDADE E POSICIONAMENTO

### 2.1 Nome e descrição

**FlexCurtail** — *Reconciliation*. O nome carrega a tensão do produto: flexibilidade (renovável, variável) + curtailment (o corte) + reconciliation (a prova).

**Tagline principal:** *Turning energy constraints into traceable intelligence.*

**Tagline operacional (usada dentro do app):** *Evidence first. Numbers second.*

A tagline em inglês é a da marca; a interface operacional é **em português**. Esta separação é intencional e precisa ser respeitada: marketing em inglês, produto no idioma do operador brasileiro.

### 2.2 Posicionamento

| Dimensão | Posição |
|---|---|
| Categoria | Plataforma de inteligência energética para reconciliação de dados |
| Comprador | Geradoras renováveis, comercializadoras, consultorias regulatórias, áreas de risco |
| Alternativa atual | Planilhas + scripts ad hoc + consultoria manual |
| Diferença central | Rastreabilidade de origem e memória de cálculo reproduzível |
| O que **não** somos | Não somos calculadora de indenização, não somos plataforma de trading, não somos portal de notícias do setor |

### 2.3 Personalidade visual

Quatro tensões que governam todas as decisões de design:

1. **Precisão sobre espetáculo, exceto na entrada.** A landing é cinematográfica; o app é instrumento. Essa diferença é uma decisão, não uma inconsistência.
2. **Escuro por função, não por moda.** O produto é usado por horas em salas de operação. `Midnight` reduz fadiga; superfícies em `Graphite` criam hierarquia sem sombras pesadas.
3. **Números são cidadãos de primeira classe.** `DM Mono` para todo valor, unidade, timestamp e identificador. Nunca números em fonte proporcional em tabela.
4. **Cor nunca é a única portadora de significado.** Todo status tem ícone, rótulo textual e cor. Ver §13.5.

**Marcador: RECOMENDAÇÃO.** Evitar glassmorphism, gradientes multicoloridos e ilustrações 3D genéricas. O vocabulário visual é: linhas de grade sutis, nós e conexões, tipografia técnica, espaço negativo generoso, um único acento quente (teal) e um único acento de confirmação (lime).

---

## 3 ANÁLISE DAS REFERÊNCIAS

Esta seção é uma leitura crítica, não um resumo elogioso. Cada referência entra pelo que **funciona**, e é explicitamente rejeitada no que **não funciona**.

### 3.1 AUREON — HTML/CSS/JS estático, 11 páginas

**O que funciona e será absorvido:**

- **Composição de herói em camadas com `isolation: isolate`.** Vídeo em `z-index: 0`, véu em `1`, conteúdo em `4`. A lição real não é o z-index: é que o herói tem altura `min(790px, 100vh)` e `min-height: 650px`, com `object-position` deslocado de `55%` para `58%` no mobile para preservar o sujeito do enquadramento.
- **Véu em quatro paradas + vinheta inferior.** `linear-gradient(90deg, rgba(3,4,6,.86) 0%, rgba(3,4,6,.62) 29%, rgba(3,4,6,.12) 69%, rgba(3,4,6,.18) 100%)` sobreposto a `linear-gradient(0deg, rgba(0,0,0,.58), transparent 38%)`. É isso que garante legibilidade de texto sobre imagem imprevisível.
- **Tipografia display em peso 300 com tracking negativo.** `clamp(42px, 5.3vw, 78px)/1.05` com `letter-spacing: -.055em`. Copiaremos o gesto, não o valor.
- **Micro-rótulos.** `font-size: 10px; letter-spacing: .32em; font-weight: 600`. Excelente para *eyebrow* de seção.
- **Flip cards de `perspective: 1200px`** com `cubic-bezier(.2,.75,.2,1)` em `.85s`. Usaremos em exatamente um lugar: os três painéis audiovisuais da landing.
- **Reduced motion global** com `animation-duration: .01ms`.

**O que é rejeitado categoricamente:**

| Defeito AUREON | Por que não copiamos |
|---|---|
| Herói é **iframe do YouTube** com `autoplay=1&mute=1`, sem `<video>`, sem poster local, sem fallback | Dependência externa obrigatória, sem legendas, sem controle real de áudio. Viola §5.2 do briefing |
| O botão "mudo" **não controla o vídeo** — sintetiza um pad de 5 osciladores Web Audio | Affordance falsa. O usuário acha que silenciou o vídeo e não silenciou |
| A barra de progresso é **decorativa** (`transition: width .2s` sem vínculo com o vídeo) | Affordance falsa |
| `.reveal` é **inert**: `.reveal{opacity:1;transform:none}` e `.reveal.visible{opacity:1;transform:translateY(0)}` | Scroll-reveal que não revela nada. Dead code que finge ser feature |
| **Zero `max-width` de container** — seções full-bleed com gutters percentuais | Em telas ultrawide o texto se estica a 90+ caracteres por linha. Inaceitável em produto operacional |
| `outline: none` em inputs e no viewport do carrossel, **sem substituto** | Violação direta de WCAG 2.2 AA (2.4.7 e 2.4.11) |
| `1.8 MB` de PNG não referenciado; GSAP carregado e nunca chamado | Peso morto |
| `alert()` como feedback de sucesso | Inaceitável em produto |

**Veredito:** absorver a *gramática de composição cinematográfica*; rejeitar integralmente a *implementação de mídia e acessibilidade*.

### 3.2 VERZEL — React 19 + Vite, FastAPI + Postgres

**O que funciona e será absorvido:**

- **Separação `features/` por domínio** com barrel `index.ts` como API pública da feature.
- **Backend em camadas com Alembic real** (5 revisões), SQLAlchemy 2.0 declarativo com `Mapped[...]`, Pydantic v2 com `model_validator`, JWT + Argon2 via `pwdlib`.
- **Padrão de auditoria com hash-chain** (`audit_service.py`): SHA-256 encadeado + `pg_advisory_xact_lock`. É a melhor ideia técnica do projeto e será adaptada.
- **Anti-sniping e lock `FOR UPDATE` em ordem determinística de user-id** para evitar deadlock. O padrão de ordenação de locks é reaproveitável.
- **Tabela como `border-collapse: separate` + `border-spacing: 0`** com wrapper `overflow-x: auto` e colapso para `display:block` abaixo de 768px.

**O que é rejeitado:**

| Defeito VERZEL | Por que não copiamos |
|---|---|
| **Não existe roteador.** `resolvePage(pathname)` é um `switch` de strings, executado **uma vez** em `main.tsx` | Toda navegação por `<a href>` recarrega o documento. Inaceitável no operacional |
| **Zero lazy loading, zero guard, zero 404** — URL desconhecida renderiza a landing | Viola §6.4 do briefing |
| **Zero paginação em qualquer endpoint.** `GET /lots/` retorna todas as linhas | Com dados semi-horários da ONS (milhões de linhas) isso é inviável |
| `GET /lots/` **escreve** (sincroniza status e pode liquidar) | GET não pode ter efeito colateral |
| **Três paletas concorrentes**, 611 `!important`, 14 breakpoints sem sistema | O oposto do que o MONOLITH tenta ensinar |
| **JWT em `localStorage`** | Exposto a XSS. Usaremos cookie `HttpOnly` + `SameSite` |
| **Zero testes de frontend** | Não replicável |
| `AnyRecord = Record<string, unknown>` + `String()` nas páginas do portal | Apaga a tipagem exatamente onde ela importa |

**Veredito:** absorver organização de domínio, o padrão de auditoria e a disciplina de migrations; rejeitar roteamento, paginação, theming e segurança.

### 3.3 MONOLITH — React 19 + Vite + SCSS

**O que funciona e será absorvido:**

- **A disciplina de documentação é o ativo real.** Cada release tem um documento com: objetivo → implementado → *deliberadamente não feito* → validação executada (N/N) → limitações → próximo. E, crucialmente, uma cláusula de honestidade: *"Structural checks do not establish visual equivalence or runtime correctness."* Este documento adota essa cláusula em §30.3.
- **`QUALITY_GATES.md` em dois níveis**: `npm run check` sem dependências (rápido, sempre roda) e depois typecheck/test/build. Vamos replicar com `npm run check` e `npm run verify`.
- **`useReducedMotion` como hook de primeira classe** consultado por JS, não só por CSS. Lenis nunca instancia; vídeo não dá autoplay; `useAutoAdvance` retorna cedo.
- **`AppErrorBoundary` + `RouteFallback`** como estados de aplicação explícitos.
- **A curva da casa**: `cubic-bezier(.2,.7,.2,1)` usada 9 vezes.

**O que é rejeitado:**

| Defeito MONOLITH | Por que não copiamos |
|---|---|
| **"Design tokens" é aspiração.** 159 hexes únicos para uma marca de 6 cores; `--line` redefinido silenciosamente; `--panel` e `--ink` declarados e nunca usados | Zero token de tipografia, espaçamento, raio, sombra, z-index ou movimento |
| **O ciclo 105 parciais → 1 arquivo → 105 parciais → 1 arquivo** consumiu 3 releases e 3 documentos | Over-engineering documentado. `V10.1_SCSS_SOURCE_ORDER.txt` descreve 105 arquivos que não existem |
| **Os gates não gateiam.** "Router usa API pública das features" passa enquanto `AppRouter.tsx:7` importa caminho privado; "oito rotas" asserta `=== 9`; "parciais contêm código" inspeciona 1 arquivo | Regex sobre texto-fonte não é verificação |
| **~30% do CSS é órfão** e **15 classes são usadas mas não definidas** | `reading-progress`, `studio-slideshow`, `contact-page` etc. |
| **Nada nunca foi executado.** Todos os docs desde V9.2 dizem que build/typecheck/test não rodaram | "Production ready" sem compilador é alegação vazia |

**Veredito:** absorver a **cultura de evidência** e os estados de aplicação; rejeitar a arquitetura SCSS e os gates cosméticos.

### 3.4 Síntese: o que o FlexCurtail pega de cada um

| Fonte | Contribuição | Onde aparece |
|---|---|---|
| AUREON | Composição de herói, véu em camadas, tipografia display, flip cards, micro-rótulos | Landing §7 |
| VERZEL | Domínios, camadas de backend, migrations, auditoria hash-chain, tabelas responsivas | App §8–§10, Backend §18 |
| MONOLITH | Disciplina de evidência, reduced-motion em JS, error boundary, curva de movimento | Qualidade §25, §30 |
| **Nenhum** | Design tokens reais, reconciliação com evidência, memória de cálculo, acessibilidade | Criado aqui, §5–§6, §16 |

--- 

## 4 DIREÇÃO CRIATIVA

### 4.1 O conceito: "Grid Pulse"

A linguagem visual nasce de um objeto físico: **a malha de transmissão vista de cima à noite**. Nós (subestações), arestas (linhas), fluxo (energia), e a possibilidade de um nó ser cortado (o curtailment).

O sistema se chama **Grid Pulse** e tem três expressões, em ordem crescente de intensidade:

| Expressão | Onde | Intensidade |
|---|---|---|
| **Grid estático** | App operacional — fundo, divisores, estados | Quase imperceptível. Linhas de 1px em `Border`, grade de 32px a 3% de opacidade em áreas vazias |
| **Grid ativo** | App — carregamento, processamento | Nós acendem em sequência, arestas pulsam. Nunca indica porcentagem |
| **Grid cinematográfico** | Landing — herói e transições | Malha em perspectiva, parallax sutil, nós que reagem ao ponteiro |

**Decisão:** a malha nunca é decoração sobre conteúdo. Ela vive no fundo e nos estados vazios/carregamento. Conteúdo nunca é colocado sobre malha densa.

### 4.2 Regras de composição

| Regra | Especificação |
|---|---|
| Container máximo | `1320px` para operacional; `1120px` para texto editorial; `760px` para coluna de leitura |
| Gutters | `clamp(20px, 4vw, 48px)` — nunca percentual puro (correção ao AUREON) |
| Grade | 12 colunas, `gap: 24px` desktop / `16px` mobile |
| Ritmo vertical | Escala de 4: `4, 8, 12, 16, 24, 32, 48, 64, 96, 128` |
| Densidade operacional | Linha de tabela `48px` (confortável) / `40px` (compacta, preferência do usuário) |
| Alinhamento numérico | Sempre à direita, `font-variant-numeric: tabular-nums` |
| Espaço negativo | Mínimo `96px` entre seções da landing, `32px` entre blocos do app |

### 4.3 A separação público × operacional

Esta é a decisão de design mais importante do documento.

| Dimensão | Landing (público) | App (operacional) |
|---|---|---|
| Fundo | `Midnight` com mídia e malha | `Midnight` puro |
| Superfícies | Vídeo, gradientes, sobreposições | `Graphite` chapado, borda 1px |
| Tipografia display | `clamp()` até 72px, peso 300 | Título de página fixo 28px, peso 600 |
| Movimento | 600–900ms, expressivo, com parallax | 120–200ms, funcional, sem parallax |
| Cor de acento | Teal em CTAs grandes | Teal em foco e ação primária pontual |
| Densidade | Baixa, respirada | Alta, informativa |
| Erros | Inline no formulário de contato | Toast + estado de campo + log |

**O que é compartilhado obrigatoriamente:** tokens, tipografia, botões, badges, inputs, ícones, sistema de notificação, foco visível, redução de movimento. A landing **não** é um projeto separado — é o módulo `features/public` da mesma aplicação Angular.

---

## 5 PALETA E TIPOGRAFIA

### 5.1 Cores — base do briefing, com correções verificadas

Todas as razões de contraste abaixo foram **calculadas** (fórmula WCAG 2.x relativa), não estimadas.

| Token | Hex | Uso normativo | Contraste medido |
|---|---|---|---|
| `--fc-color-midnight` | `#090D14` | Fundo da aplicação | — |
| `--fc-color-graphite` | `#111B29` | Cards, superfícies operacionais | — |
| `--fc-color-elevated` | `#162231` | Modais, drawers, menus, popovers | — |
| `--fc-color-teal` | `#16C7B7` | Ação primária, foco, links | 9,16 em Midnight · 8,15 em Graphite |
| `--fc-color-lime` | `#B7F36B` | Confirmação positiva pontual | 14,87 em Midnight |
| `--fc-color-ice` | `#E8EDF2` | Texto principal | 16,52 em Midnight |
| `--fc-color-muted` | `#8794A5` | Texto secundário | 6,31 Midnight · 5,62 Graphite · **4,29 Elevated** |
| `--fc-color-border` | `#22303F` | Divisores **decorativos** | **1,45** — nunca sozinho para delimitar controle |
| `--fc-color-border-strong` | `#506A80` | Borda de input/controle interativo | 3,44 Midnight · **3,06 Graphite** ✓ |
| `--fc-color-warning` | `#F2B45B` | Atenção, pendência | 10,61 Midnight |
| `--fc-color-danger` | `#F06D78` | Erro, incompatibilidade | 6,64 Midnight · 5,91 Graphite |
| `--fc-color-info` | `#5AA9E6` | Informação neutra | 7,65 Midnight |
| `--fc-color-synthetic` | `#8B5CF6` | **Preenchimento** de dado sintético | 4,09 Graphite (reprova texto) |
| `--fc-color-synthetic-text` | `#A78BFA` | **Texto** de dado sintético | **6,36 Graphite** ✓ |

### 5.2 Correções obrigatórias de acessibilidade

Estas três correções são a razão pela qual a paleta do briefing não pode ser usada literalmente.

**C1 — `Muted` sobre `Elevated` reprova.**
`#8794A5` sobre `#162231` = **4,29:1**, abaixo de 4,5:1 exigido para texto normal.

- *Decisão:* texto secundário dentro de modais e drawers usa `--fc-color-muted-on-elevated: #97A3B3`, que mede **5,21:1**. Alternativa aceita: `Muted` é permitido em `Elevated` apenas em `font-size >= 18.66px` ou `>= 14px` bold (limiar de texto grande, 3:1) — mas a UI **não** deve depender dessa exceção.

**C2 — `Border` reprova 3:1 para limites de controle.**
`#22303F` sobre `#111B29` = **1,29:1**. WCAG 2.2 SC 1.4.11 exige 3:1 para o limite de componentes de interface.

- *Decisão:* `Border` permanece **apenas como divisor decorativo** entre blocos (onde não há exigência de contraste). Todo input, select, checkbox, radio, tab e card clicável usa `--fc-color-border-strong: #506A80` (**3,06:1** em Graphite). Em estado `:hover` do controle, sobe para `#5B7791`.

**C3 — `Ice` sobre `Teal` reprova (1,80:1).**
- *Decisão:* o botão primário tem fundo `Teal` e texto **`Midnight`** (**9,16:1**). Nunca `Ice` sobre `Teal`. Em `:hover`, fundo `#1FD9C8`; em `:active`, `#12A99C`.
- `Lime` como preenchimento também usa texto `Midnight` (14,87:1).
- `Synthetic #8B5CF6` como preenchimento de badge usa texto `Ice`? **Não** (3,59:1). Badge sintético usa fundo `rgba(139,92,246,.18)` com borda `#8B5CF6` e texto `#A78BFA`.

### 5.3 Regras de uso de cor

1. `Teal` é o **único** acento interativo. Não existe segundo azul de ação.
2. `Lime` aparece no máximo **duas vezes por tela** e apenas para confirmação positiva (cálculo concluído, ingestão validada).
3. `Warning`, `Danger` e `Info` são **semânticos**. Nunca decorativos, nunca em gráficos como "série 3".
4. `Synthetic` é **exclusivo** para marcar dado não-real. Um registro sintético é visualmente inconfundível: badge tracejado + rótulo "SINTÉTICO" + fundo `rgba(139,92,246,.08)`.
5. Proibido usar `Danger` para "0 resultados" ou "nenhum dado" — isso é `Info`/neutro.
6. Nenhum status depende só de cor. Ver §13.5.

### 5.4 Séries de gráfico

Paleta categórica ordenada, validada para daltonismo (deuteranopia simulada) e contraste mínimo 3:1 contra `Graphite`:

| # | Token | Hex | Uso |
|---|---|---|---|
| 1 | `--fc-chart-1` | `#16C7B7` | Série primária (preço) |
| 2 | `--fc-chart-2` | `#5AA9E6` | Série secundária (energia) |
| 3 | `--fc-chart-3` | `#A78BFA` | Terceira série |
| 4 | `--fc-chart-4` | `#F2B45B` | Quarta série |
| 5 | `--fc-chart-5` | `#94A3B8` | Série neutra / comparação |

Regra: máximo **4 séries** por gráfico. Acima disso, small multiples. Nunca dois tons do mesmo matiz na mesma série.

### 5.5 Tipografia

| Família | Uso | Pesos carregados | Subsets |
|---|---|---|---|
| **Manrope** | Interface, títulos, navegação, corpo | 400, 500, 600, 700 | latin, latin-ext |
| **DM Mono** | Identificadores, unidades, números, timestamps, valores financeiros | 400, 500 | latin |
| **Playfair Display** | **Somente** epígrafe editorial na landing (1 uso) | 400 italic | latin |

**Decisão sobre Playfair:** o briefing a chama de "opcional, caso haja justificativa". A justificativa é: uma única epígrafe no bloco "O problema do curtailment" cria contraste editorial com a frieza técnica do resto. Se o orçamento de fontes apertar, **Playfair é a primeira a ser cortada**. Não é usada em nenhum outro lugar.

**Carregamento:** `woff2` auto-hospedado em `assets/fonts/`, `font-display: swap`, `preload` apenas dos 2 arquivos críticos (Manrope 600 e DM Mono 400). Proibido `@import` de Google Fonts (defeito do VERZEL, que faz 3 requisições bloqueantes).

### 5.6 Escala tipográfica

Escala modular com razão 1.25 no operacional e `clamp()` no público.

| Token | Tamanho | Peso | Line-height | Tracking | Uso |
|---|---|---|---|---|---|
| `--fc-text-hero` | `clamp(38px, 6vw, 72px)` | 300 | 1.04 | `-0.045em` | H1 da landing |
| `--fc-text-section` | `clamp(28px, 3.4vw, 40px)` | 600 | 1.12 | `-0.02em` | H2 de seção |
| `--fc-text-page` | `28px` | 600 | 1.2 | `-0.01em` | Título de página do app |
| `--fc-text-panel` | `22px` | 600 | 1.25 | `-0.01em` | Título de painel/modal |
| `--fc-text-subtitle` | `18px` | 500 | 1.4 | `0` | Subtítulo de card |
| `--fc-text-body` | `16px` | 400 | 1.6 | `0` | Corpo |
| `--fc-text-ui` | `14px` | 400/500 | 1.5 | `0` | Interface, tabelas |
| `--fc-text-meta` | `12px` | 500 | 1.4 | `0.01em` | Metadados, badges |
| `--fc-text-micro` | `11px` | 600 | 1.3 | `0.08em` | Eyebrow, cabeçalho de tabela (uppercase) |
| `--fc-text-mono` | `13px` | 400 | 1.45 | `0` | Dados técnicos em tabela |
| `--fc-text-mono-lg` | `20px` | 500 | 1.3 | `-0.01em` | KPI numérico |

**Regras:**
- `DM Mono` sempre com `font-variant-numeric: tabular-nums`.
- Valores monetários: 2 casas, separador de milhar `.`, decimal `,` (pt-BR). Ex.: `R$ 14.949.961,99`.
- Energia: até 3 casas em MWh; potência em MWmed com 2 casas.
- Nunca abreviar unidade de forma ambígua: `MWh`, `MWmed`, `R$/MWh` — sempre com o `med` quando for média.
- Comprimento de linha: 60–75 caracteres no corpo. `max-width: 70ch`.

---

## 6 DESIGN SYSTEM

### 6.1 Princípios

1. **Um token, um significado.** Nenhum componente usa hex literal. O lint falha o build se encontrar.
2. **Nenhuma feature inventa estilo.** Toda página operacional consome apenas `shared/ui`. Um componente novo só existe se for reutilizado 2+ vezes ou se for genuinamente específico do domínio.
3. **Três camadas de token:** primitivo → semântico → componente. Componente nunca referencia primitivo.
4. **Acessibilidade é propriedade do componente**, não da página. Um `Button` já sai com foco visível, contraste correto e `aria` adequado.

### 6.2 Arquitetura de tokens em três camadas

**Camada 1 — Primitivos** (`design-system/tokens/_primitive.scss`): valores brutos, sem semântica.

```scss
// Nomenclatura: --fc-<categoria>-<escala>
--fc-palette-midnight: #090D14;
--fc-palette-graphite: #111B29;
--fc-palette-elevated: #162231;
--fc-palette-teal-500: #16C7B7;
--fc-palette-teal-400: #1FD9C8;
--fc-palette-teal-600: #12A99C;
--fc-palette-lime-400: #B7F36B;
--fc-palette-slate-100: #E8EDF2;
--fc-palette-slate-400: #8794A5;
--fc-palette-slate-450: #97A3B3;   // corrige Muted sobre Elevated
--fc-palette-slate-600: #506A80;   // corrige Border 3:1
--fc-palette-slate-700: #22303F;
--fc-palette-amber-400: #F2B45B;
--fc-palette-rose-400: #F06D78;
--fc-palette-sky-400: #5AA9E6;
--fc-palette-violet-500: #8B5CF6;
--fc-palette-violet-300: #A78BFA;
--fc-space-1: 4px;  --fc-space-2: 8px;  --fc-space-3: 12px;
--fc-space-4: 16px; --fc-space-6: 24px; --fc-space-8: 32px;
--fc-space-12: 48px; --fc-space-16: 64px; --fc-space-24: 96px;
--fc-radius-sm: 6px; --fc-radius-md: 10px; --fc-radius-lg: 16px;
--fc-radius-pill: 999px;
--fc-font-sans: 'Manrope', system-ui, sans-serif;
--fc-font-mono: 'DM Mono', ui-monospace, monospace;
```

**Camada 2 — Semânticos** (`design-system/tokens/_semantic.scss`): a única camada que componentes podem ler.

```scss
// Superfícies
--fc-surface-canvas: var(--fc-palette-midnight);
--fc-surface-default: var(--fc-palette-graphite);
--fc-surface-raised: var(--fc-palette-elevated);
--fc-surface-sunken: #0C1219;
--fc-surface-hover: #16222F;
--fc-surface-selected: rgba(22,199,183,0.10);
--fc-surface-synthetic: rgba(139,92,246,0.08);

// Texto
--fc-text-primary: var(--fc-palette-slate-100);
--fc-text-secondary: var(--fc-palette-slate-400);
--fc-text-secondary-on-raised: var(--fc-palette-slate-450);
--fc-text-disabled: #5A6577;
--fc-text-inverse: var(--fc-palette-midnight);
--fc-text-synthetic: var(--fc-palette-violet-300);
--fc-text-link: var(--fc-palette-teal-500);

// Bordas  (divisor ≠ controle)
--fc-border-subtle: var(--fc-palette-slate-700);   // decorativo
--fc-border-control: var(--fc-palette-slate-600); // 3,06:1 ✓
--fc-border-control-hover: #5B7791;
--fc-border-focus: var(--fc-palette-teal-400);

// Estados
--fc-status-success-fg: var(--fc-palette-lime-400);
--fc-status-success-bg: rgba(183,243,107,0.10);
--fc-status-warning-fg: var(--fc-palette-amber-400);
--fc-status-warning-bg: rgba(242,180,91,0.10);
--fc-status-danger-fg: var(--fc-palette-rose-400);
--fc-status-danger-bg: rgba(240,109,120,0.10);
--fc-status-info-fg: var(--fc-palette-sky-400);
--fc-status-info-bg: rgba(90,169,230,0.10);
--fc-status-synthetic-fg: var(--fc-palette-violet-300);
--fc-status-synthetic-bg: rgba(139,92,246,0.10);

// Elevação (sombras em fundo escuro = brilho sutil + escurecimento)
--fc-shadow-1: 0 1px 2px rgba(0,0,0,0.40);
--fc-shadow-2: 0 4px 12px rgba(0,0,0,0.45);
--fc-shadow-3: 0 12px 32px rgba(0,0,0,0.55);
--fc-shadow-overlay: 0 24px 64px rgba(0,0,0,0.65);
--fc-glow-focus: 0 0 0 3px rgba(22,199,183,0.30);

// Movimento
--fc-ease-standard: cubic-bezier(0.2, 0.7, 0.2, 1); // curva da casa
--fc-ease-enter: cubic-bezier(0.16, 1, 0.3, 1);
--fc-ease-exit: cubic-bezier(0.4, 0, 1, 1);
--fc-dur-instant: 80ms;
--fc-dur-fast: 120ms;
--fc-dur-base: 180ms;
--fc-dur-slow: 280ms;
--fc-dur-cinematic: 640ms;

// Z-index (escala fechada — proibido valor arbitrário)
--fc-z-base: 0;      --fc-z-sticky: 10;   --fc-z-dropdown: 100;
--fc-z-overlay: 200; --fc-z-modal: 300;   --fc-z-toast: 400;
--fc-z-tooltip: 500;
```

**Camada 3 — Componente** (`_components.scss`), exemplo:

```scss
--fc-button-primary-bg: var(--fc-palette-teal-500);
--fc-button-primary-bg-hover: var(--fc-palette-teal-400);
--fc-button-primary-fg: var(--fc-text-inverse);   // Midnight sobre Teal = 9,16:1
--fc-button-height-sm: 32px;
--fc-button-height-md: 40px;
--fc-button-height-lg: 48px;
```

### 6.3 Breakpoints

| Token | Valor | Alvo | Mudanças principais |
|---|---|---|---|
| `--fc-bp-xs` | `576px` | Smartphone retrato | 1 coluna, sidebar em drawer, tabbar inferior, tabela → cards |
| `--fc-bp-sm` | `768px` | Smartphone paisagem / tablet retrato | 2 colunas, filtros em sheet |
| `--fc-bp-md` | `1024px` | Tablet paisagem / notebook pequeno | Sidebar colapsada em rail de ícones |
| `--fc-bp-lg` | `1280px` | Notebook | Sidebar completa, 3 colunas |
| `--fc-bp-xl` | `1440px` | Desktop | Container 1320px centralizado |

**Decisão:** exatamente 5 breakpoints. O VERZEL usa 14 e o MONOLITH 6 sem sistema — ambos produzem drift. O lint proíbe `@media` com valor literal fora desta lista.

### 6.4 Espaçamento, raios e densidade

- Escala de espaço: `4, 8, 12, 16, 24, 32, 48, 64, 96, 128`. Proibido `margin: 13px`.
- Raios: `6px` (controles pequenos, badges), `10px` (cards, inputs), `16px` (modais, drawers), `999px` (pills, avatares). **Proibido** raio `0` em card e raio > 16px em superfície operacional.
- Densidade: dois modos persistidos em `localStorage`. `comfortable` (linha 48px) e `compact` (linha 40px). Afeta tabelas, listas e altura de input. Não afeta tipografia.


## 7 LANDING PAGE — EXPERIÊNCIA CINEMATOGRÁFICA

### 7.0 Regras globais da landing

| Regra | Especificação |
|---|---|
| Rota | `/` — módulo `features/public`, lazy-loaded |
| Container | `1120px` para texto, `1320px` para composições, gutters `clamp(20px,4vw,48px)` |
| Idioma | Conteúdo em português; tagline da marca em inglês |
| Números | **Proibida qualquer estatística de mercado não verificável.** Só são permitidos números estruturais verificados (ex.: "intervalos de 30 minutos", "atualização diária") |
| Mídia | **Toda local.** Nenhum iframe de terceiro. Nenhum YouTube |
| Fontes de mídia | `/assets/media/` — `webm` (VP9) + `mp4` (H.264 fallback) + `poster` em AVIF/WebP |
| Orçamento | LCP < 2,5s em 4G; peso inicial da landing < 400KB sem vídeo |
| Movimento | Todo efeito respeita `prefers-reduced-motion: reduce` — e nesse modo o conteúdo aparece **no estado final**, nunca oculto |
| Navegação | Âncoras com `scroll-behavior: smooth`, `scroll-padding-top: 88px`, `history.replaceState` |
| Skip link | `<a href="#conteudo" class="fc-skip-link">` primeiro elemento focável |

### 7.1 Seção 1 — Herói cinematográfico

**Objetivo:** estabelecer em 3 segundos que este é um produto de engenharia energética de precisão, não um dashboard genérico.

**Layout — composição híbrida (decisão).**

Avaliei as quatro opções do briefing:

| Opção | Veredito |
|---|---|
| Painéis interativos | Rejeitada sozinha: divide a atenção e enfraquece o herói |
| Carrossel cinematográfico | Rejeitada sozinha: o usuário não sabe que existem três conteúdos |
| Seletor de experiências | Rejeitada sozinha: transforma o herói em menu |
| **Composição híbrida** | **ADOTADA** |

**Especificação da composição híbrida:** o herói é **um palco único** (não um carrossel) com **três painéis laterais que funcionam como seletor e como indicador**. Desktop: painel ativo ocupa `62%` da largura à esquerda; os dois inativos aparecem como faixas verticais de `19%` cada à direita, com poster, rótulo rotacionado 90° e overlay escuro. Ao focar/hover um painel inativo, ele expande para `28%` e o ativo recua para `44%` (transição `420ms`, `--fc-ease-standard`). Ao clicar, ele vira o ativo.

Isso resolve as três exigências simultâneas: um único foco visual, descoberta imediata dos três conteúdos, e navegação sem sair do herói.

```
┌─────────────────────────────────────────────────────────┐
│  [FC]  FlexCurtail      Plataforma  Metodologia  Fontes  │  header 72px, fixo, blur
├──────────────────────────────────┬───────┬──────────────┤
│                                  │       │              │
│  ── ENERGIA · RECONCILIAÇÃO ──   │ Wind  │   Energy     │
│                                  │Energy │   Infra      │  62 / 19 / 19
│  Turning energy constraints      │ ▐     │    ▐         │
│  into traceable intelligence.    │       │              │
│                                  │  ●○○  │              │
│  Plataforma de inteligência ...  │       │              │
│                                  │       │              │
│  [ Acessar plataforma ]  [ Metodologia ]                  │
│                                  │       │              │
│  ┌────────────────────────────┐  │       │              │
│  │ ▶  ⏸   ▁▂▃▅▆▇  🔊  CC  ●○○ │  │       │              │
│  └────────────────────────────┘  │       │              │
├──────────────────────────────────┴───────┴──────────────┤
│  ↓  Role para entender a reconciliação                   │
└─────────────────────────────────────────────────────────┘
```

**Altura:** `min(820px, 100svh)`, `min-height: 680px`. Em mobile: `100svh`, `min-height: 620px`, `align-items: flex-end`, `padding-bottom: 120px`.

**Conteúdo textual:**

- Eyebrow (`--fc-text-micro`, tracking `.28em`, `--fc-color-teal`): `ENERGIA · DADOS · RECONCILIAÇÃO`
- H1 (`--fc-text-hero`, peso 300, `-0.045em`): **Turning energy constraints into traceable intelligence.**
- Subtítulo (`--fc-text-body`, `--fc-color-muted-on-elevated`, `max-width: 52ch`): *Reconciliação rastreável entre eventos de restrição de geração e preços de referência, com memória de cálculo reproduzível. Nenhum número sem origem.*
- CTA primário (`fc-button primary lg`): **Acessar plataforma** → `/app/overview`
- CTA secundário (`fc-button ghost lg`): **Conhecer a metodologia** → `#metodologia`
- Nota de rodapé do herói (`--fc-text-meta`, `--fc-color-muted`): *Dados públicos da ONS. Valores de referência não representam prejuízo, ressarcimento ou elegibilidade regulatória.*

**Tratamento visual:** vídeo em `object-fit: cover`, `object-position: center 55%` (desktop) → `58%` (mobile). Véu em duas camadas sobrepostas:

```
linear-gradient(90deg, rgba(9,13,20,.94) 0%, rgba(9,13,20,.72) 34%, rgba(9,13,20,.18) 72%, rgba(9,13,20,.42) 100%),
linear-gradient(0deg, rgba(9,13,20,.88) 0%, rgba(9,13,20,0) 44%)
```

O primeiro gradiente garante contraste do texto à esquerda (mínimo 7:1 medido sobre o pior caso de luminância do vídeo); o segundo ancora a base e esconde o corte do vídeo. `isolation: isolate` no `<section>`; vídeo `z-index: 0`, véu `1`, conteúdo `4`, controles `5`.

**Sistema audiovisual — especificação completa.**

Três experiências, cada uma com `id`, vídeo, poster, legendas e descrição textual:

| Experiência | Conteúdo visual | Arquivos | Duração |
|---|---|---|---|
| `wind` — **Wind Energy** | Turbinas em operação, paisagem ampla, movimento de pás | `wind-{1080,720}.{webm,mp4}`, `wind.avif`, `wind.vtt` | 12–18s, loop |
| `grid` — **Energy Infrastructure** | Linhas de transmissão, subestação, isoladores | `grid-{1080,720}.{webm,mp4}`, `grid.avif`, `grid.vtt` | 12–18s, loop |
| `intel` — **Energy Intelligence** | Sala de operação, telas de rede, fluxo de dados | `intel-{1080,720}.{webm,mp4}`, `intel.avif`, `intel.vtt` | 12–18s, loop |

**Máquina de estados de mídia (normativa):**

| Estado | Gatilho | Comportamento |
|---|---|---|
| `poster` | Inicial. Herói entra no viewport | **Nenhum byte de vídeo baixado.** Mostra `poster` + botão play |
| `loading` | Play explícito **ou** autoplay elegível | `preload="metadata"`, mostra `fc-skeleton` sobreposto 12% de opacidade |
| `playing` | `playing` event | Vídeo visível, controles ativos |
| `paused` | Pausa do usuário ou `IntersectionObserver` < 0.25 | Poster congelado = frame atual via canvas; play visível |
| `muted` | Padrão **sempre** | `muted=true`, `volume=0.6`, ícone `volume-x` |
| `audio-on` | Clique em "Ativar áudio" | `muted=false`; anuncia via `aria-live="polite"`: "Áudio ativado" |
| `fallback` | `error` event **ou** timeout de 8s **ou** `saveData` | Mostra poster + gradiente estático + texto "Vídeo indisponível. Conteúdo ilustrativo." Nunca um player quebrado |
| `reduced` | `prefers-reduced-motion: reduce` | **Nunca autoplay.** Poster estático + play explícito. Ao dar play, vídeo roda sem transições de escala |

**Autoplay — decisão:** autoplay **mudo** é permitido apenas se `matchMedia('(prefers-reduced-motion: reduce)')` for falso **e** `navigator.connection?.saveData !== true`. Fora disso, poster até interação. Justificativa: o AUREON embute autoplay incondicional de YouTube e paga LCP e banda por isso; aqui o poster é o LCP.

**Controles (todos presentes no DOM, não só no hover):**

| Controle | Especificação | Acessibilidade |
|---|---|---|
| Play/Pause | Botão 40px, alterna ícone | `aria-label` dinâmico, `aria-pressed` |
| Mudo / Ativar áudio | Botão 40px; **o primeiro clique desmuta** (nunca o contrário) | `aria-pressed`, `aria-live` ao mudar |
| Volume | Slider `0–100`, 80px, só habilitado com áudio ativo | `role="slider"`, `aria-valuetext="60 por cento"` |
| Legendas CC | Toggle; desabilitado com tooltip "Sem legendas para este conteúdo" se não houver `.vtt` | `aria-pressed` |
| Indicador | `●○○` — 3 pontos, ativo teal 24px, inativo 8px | `role="tablist"` + `aria-selected` |
| Navegação | Anterior/Próximo 40px circulares, com `backdrop-filter: blur(8px)` | `aria-label` |
| Timeline | Barra 2px que reflete progresso real do `timeupdate`, **não decorativa** | `role="progressbar"`, `aria-valuenow` |
| Descrição | Texto `meta` sob os controles descrevendo a cena (não é legenda) | Visível sempre |

**Correção explícita ao AUREON:** o botão de mudo do AUREON sintetiza áudio ambiente e não controla o vídeo; a timeline é `transition: width .2s` sem vínculo. Aqui ambos são ligados ao elemento `<video>` real, e há teste E2E que asserta `video.muted === false` após o clique.

**Semântica:** `<section aria-labelledby="hero-title">`, `<h1 id="hero-title">`, o palco é `role="region" aria-roledescription="carrossel" aria-label="Experiências audiovisuais"`, cada painel é `role="tabpanel"` com `aria-labelledby`. Teclas `←` `→` navegam **apenas quando o foco está dentro do palco** (correção ao AUREON, que sequestra setas globalmente e quebra o scroll).

**Responsividade:**

| Breakpoint | Mudança |
|---|---|
| `>= 1280px` | 62/19/19, três painéis visíveis |
| `1024–1279px` | 68/32, apenas painel ativo + 1 faixa |
| `768–1023px` | Palco único `100%`, seletor vira 3 pills abaixo dos controles |
| `< 768px` | Palco `100%`, altura `100svh`/`620px` mín., texto ancorado embaixo, controles em barra compacta de 44px, timeline oculta, pontos de navegação viram 3 traços de 28px |

**Carregamento:** poster com `fetchpriority="high"` e `preload`; vídeo `preload="none"`; `poster` em AVIF com fallback WebP; nenhuma fonte bloqueante.

### 7.2 Seção 2 — O problema do curtailment

**Objetivo:** explicar o fenômeno em linguagem de engenharia, sem catastrofismo e sem números inventados.

**Layout:** duas colunas `5/7` em `>= 1024px`; empilhado abaixo. Coluna esquerda: epígrafe editorial em **Playfair Display italic 28px** (único uso da fonte) + título `--fc-text-section`. Coluna direita: três parágrafos curtos + um diagrama de malha.

**Conteúdo (texto normativo):**

> Epígrafe: *"A energia que a rede não aceita não desaparece — ela se torna uma pergunta sobre dados."*
>
> **Título:** O que é curtailment, tecnicamente
>
> O Operador Nacional do Sistema pode limitar a geração de usinas eólicas e solares por razões elétricas, de confiabilidade ou energéticas. Esse limite é o *constrained-off*.
>
> A ONS publica, a cada intervalo de 30 minutos, a geração verificada, a geração de referência, o limite imposto e a geração não realizada apurada para cada usina ou conjunto de usinas.
>
> Separadamente, publica o Custo Marginal de Operação por subsistema, no mesmo grão temporal. **Os dois conjuntos nunca foramfeitos para conversar entre si.** Uni-los exige identificadores, período, subsistema, unidade e semântica — não proximidade de datas.

**Componentes:** `fc-card` com o diagrama "antes/depois" (SVG inline da malha com um nó cortado), `fc-badge` `warning` para "restrição ativa", `fc-badge` `info` para "geração de referência".

**Cores:** fundo `Midnight`; diagrama em `Border` com nós em `Graphite` e o nó cortado em `Danger`; rótulos em `Muted`.

**Animação:** o diagrama é **estático** por padrão. Em `prefers-reduced-motion: no-preference`, ao entrar no viewport (`IntersectionObserver`, `threshold: .3`, `once`) a aresta até o nó cortado traça em `600ms` e o nó pisca duas vezes em `Danger`. Sem loop infinito.

**Responsividade:** diagrama reduz para `240px` de altura; epígrafe cai para `22px`.

**Carregamento:** nenhum dado remoto. Conteúdo estático.

### 7.3 Seção 3 — Contextualização energética

**Objetivo:** situar o problema no Sistema Interligado Nacional e nos quatro subsistemas, sem inventar dados.

**Layout:** faixa escura `surface-sunken` com um "mapa de subsistemas" em SVG abstrato (não um mapa geográfico realista — evita imprecisão cartográfica) e quatro cartões: `Norte`, `Nordeste`, `Sudeste/Centro-Oeste`, `Sul`.

**Conteúdo de cada cartão:** nome do subsistema, o código usado pela ONS (`N`, `NE`, `SE`, `S`), e uma linha: *"Identificador `id_subsistema` usado para reconciliar eventos e preços."*

**Decisão:** **não** exibir volumes, capacidades instaladas ou percentuais da matriz. O briefing proíbe inventar e não temos fonte citável em tempo de build. O cartão é estrutural, não estatístico.

**Componentes:** `fc-card interactive` × 4, `fc-badge` neutro com o código.

**Animação:** cartões entram com `translateY(12px) → 0` e opacidade, `stagger: 60ms`, `480ms`, apenas uma vez.

**Responsividade:** 4 colunas → 2 → 1.

### 7.4 Seção 4 — Apresentação da plataforma

**Objetivo:** mostrar o produto real. Aqui entra a primeira captura de tela verdadeira da aplicação.

**Layout:** "moldura de produto": mockup da aplicação em `fc-card` com borda `border-control`, sombra `shadow-3`, leve perspectiva (`rotateX(2deg)`) em desktop. Ao lado, 3 bullets de capacidade.

**Conteúdo:**

- Título: **Uma plataforma, não uma planilha.**
- Bullets:
  1. *Ingestão com preservação* — cada arquivo é guardado com hash e URL de origem.
  2. *Reconciliação com evidência* — cinco regras determinísticas explicam cada associação aceita ou rejeitada.
  3. *Memória de cálculo* — toda execução guarda entradas, fórmula, unidades, fontes e limitações.
- CTA terciário (link teal): *Ver a arquitetura de dados →* (`#pipeline`)

**Correção:** a captura de tela deve ser **gerada a partir da aplicação real** em build de demonstração com dados sintéticos claramente marcados. Proibido mockup ilustrativo que não corresponda à UI.

**Animação:** a moldura entra com `scale(.98) → 1`, `opacity 0 → 1`, `520ms`. Em hover, `rotateX(0)` e `translateY(-4px)`.

**Responsividade:** perspectiva removida abaixo de `1024px`.

### 7.5 Seção 5 — Como funciona a reconciliação

**Objetivo:** expor o mecanismo. Esta é a seção que diferencia o produto de um dashboard.

**Layout:** timeline horizontal de 5 etapas em `>= 1024px`, vertical abaixo.

**As cinco etapas (conteúdo normativo):**

| # | Etapa | Texto na tela |
|---|---|---|
| 1 | **Compatibilidade de identificador** | O evento aponta uma usina ou conjunto (`id_ons`, `ceg`). O preço aponta um subsistema (`id_subsistema`). A ponte é o subsistema declarado no evento. |
| 2 | **Compatibilidade de período** | O intervalo semi-horário do evento precisa coincidir com o intervalo da observação de preço. Sobreposição parcial não é associação. |
| 3 | **Compatibilidade de unidade** | Energia em `MWh`, preço em `R$/MWh`. Unidades incompatíveis bloqueiam o cálculo. |
| 4 | **Compatibilidade semântica** | CMO não é PLD. Um preço de outra natureza não pode ser usado como referência sem declaração explícita. |
| 5 | **Veredito com evidência** | `ASSOCIADO`, `INCOMPATIVEL`, `SEM_CORRESPONDENCIA` ou `INFORMACAO_INSUFICIENTE` — sempre com a lista de evidências a favor e contra. |

**Componentes:** `fc-timeline` (novo, específico), `fc-badge` de veredito por etapa.

**Cores:** etapas neutras em `Graphite`; a etapa 5 usa as quatro cores de veredito (`lime`, `danger`, `info`, `warning`).

**Animação:** a linha conectora preenche progressivamente conforme o scroll (`IntersectionObserver` por etapa), `400ms` por etapa. Em `reduced-motion`, todas aparecem preenchidas.

**Interação:** clicar em uma etapa abre um `fc-drawer` com um exemplo real anonimizado (evento + observação + evidências).

### 7.6 Seção 6 — Pipeline de dados

**Objetivo:** mostrar a cadeia completa com as garantias de cada estágio.

**Layout:** diagrama de fluxo horizontal com 8 nós: `Coleta → Preservação → Normalização → Validação → Reconciliação → Cálculo → Auditoria → Apresentação`. Abaixo, tabela de garantias.

**Tabela de garantias (conteúdo normativo):**

| Estágio | Garantia | Mecanismo |
|---|---|---|
| Coleta | Idempotência | `hash SHA-256` do arquivo; reingestão do mesmo hash não duplica |
| Preservação | Imutabilidade | Artefato bruto gravado uma vez, nunca sobrescrito |
| Normalização | Unidade explícita | Valor original + valor normalizado coexistem |
| Validação | Diagnóstico | Cada registro rejeitado tem código e mensagem |
| Reconciliação | Evidência | Cinco regras, veredito e lista de evidências |
| Cálculo | Determinismo | `Decimal`, quantum `0.01`, `ROUND_HALF_UP`, versão de regras |
| Auditoria | Integridade | Trilha append-only com hash encadeado |
| Apresentação | Proveniência | Todo número exibe fonte, versão e período |

**Componentes:** SVG de fluxo com nós `fc-card` compactos; `fc-data-table` para a tabela de garantias (sim, uma tabela na landing — ela é informativa e acessível).

**Animação:** os nós acendem em sequência (`Grid Pulse`, §17) quando a seção entra no viewport, `120ms` entre nós. Sem loop.

### 7.7 Seção 7 — Inteligência e análise

**Objetivo:** mostrar o que o produto produz de insight.

**Layout:** dois gráficos lado a lado (`>= 1024px`) renderizados com dados **sintéticos explicitamente marcados**.

**Gráfico A — "Energia restringida por subsistema"**: barras horizontais, unidade `MWh`, período "últimos 7 dias", legenda por subsistema. Badge `SINTÉTICO` no header.
**Gráfico B — "Perfil intradiário do preço de referência"**: linha por subsistema, 48 pontos, unidade `R$/MWh`, eixo X em horas.

**Regra crítica:** os gráficos da landing **nunca** exibem dado real apresentado como ilustração — e **nunca** exibem dado sintético sem o selo. Cada gráfico tem, abaixo: *"Dados sintéticos para demonstração. Fonte: gerador interno · v1."* e um link "Ver dados reais na plataforma".

**Componentes:** `fc-chart-card` (título, unidade, período, fonte, legenda, limitações, estado dos dados), gráfico ECharts.

**Acessibilidade:** cada gráfico tem `<figcaption>` com resumo textual e um `<table>` alternativo oculto visualmente mas disponível para leitores de tela (toggle "Ver como tabela").

### 7.8 Seção 8 — Cenários econômicos

**Objetivo:** explicar o cálculo e deixar explícito que o percentual é premissa do usuário.

**Layout:** coluna esquerda com a fórmula em destaque, coluna direita com um "simulador de leitura" estático.

**Conteúdo:**

```
Valor de referência (R$) = Energia restringida (MWh) × Preço de referência (R$/MWh)

Valor alocado (R$) = Valor de referência × Percentual do cenário / 100
```

**Aviso obrigatório, em `fc-alert variant="warning"`:**

> O percentual do cenário é uma **premissa declarada por você**. O FlexCurtail não infere elegibilidade regulatória, não calcula ressarcimento e não representa posição oficial de nenhum agente.

**Componentes:** `fc-formula-block` (mono, fundo `surface-sunken`, borda esquerda teal 2px), `fc-alert`.

**Interação:** um slider de demonstração (`0–100%`) que atualiza o valor alocado de um exemplo sintético em tempo real, com o rótulo "Exemplo ilustrativo · dados sintéticos". Não persiste, não chama backend.

### 7.9 Seção 9 — Rastreabilidade

**Objetivo:** provar que cada número é rastreável até o arquivo original.

**Layout:** "trilha de prova" vertical com 5 níveis clicáveis, cada um mostrando um artefato real do sistema:

1. **Número na tela** — `R$ 14.949.961,99`
2. **Memória de cálculo** — fórmula, entradas, unidades, versão de regras
3. **Execução** — `execucao_id`, data, status, duração
4. **Associação** — `associacao_id` + 5 evidências + regra aplicada
5. **Artefato original** — nome do arquivo ONS, hash SHA-256, URL de origem, data de coleta

**Decisão:** o nível 1 exibe um valor **real e verificado** (calculado nesta especificação a partir dos dados de 2025-09-01) com a ressalva de que é um valor de referência, não prejuízo.

**Componentes:** `fc-trace-chain` (lista ordenada com conectores), `fc-code-block` para hashes e IDs.

### 7.10 Seção 10 — Metodologia de cálculo

**Objetivo:** documentar as decisões de cálculo de forma auditável.

**Layout:** três colunas de cartões técnicos + um bloco de código com a versão das regras.

**Conteúdo normativo:**

| Cartão | Conteúdo |
|---|---|
| **Precisão** | Aritmética `Decimal` com precisão 28. Quantum de resultado `0.01`. Arredondamento `ROUND_HALF_UP`. Nenhum `float` em caminho financeiro. |
| **Energia** | `MWmed × duração_horas = MWh`. Para intervalo de 30 min, fator `0.5`. O fator é derivado da duração, não constante mágica. |
| **Dados ausentes** | Ausência de energia ou preço produz `INSUFFICIENT_DATA`. O sistema nunca preenche lacuna com zero, média ou interpolação. |

**Bloco de versão:** `versao_regras: "2026.1"`, com nota de que alterações exigem nova versão e que execuções antigas permanecem reproduzíveis com a versão original.

### 7.11 Seção 11 — Fontes de dados

**Objetivo:** declarar as fontes com honestidade sobre disponibilidade.

**Layout:** tabela de fontes com estado verificado.

| Fonte | Conjunto | Granularidade | Estado | Observação |
|---|---|---|---|---|
| ONS | `restricao_coff_eolica_usi` | 30 min | `ATIVA` | Constrained-off eólico, desde 2021-10-01 |
| ONS | `restricao_coff_fotovoltaica` | 30 min | `ATIVA` | Constrained-off solar |
| ONS | `cmo-semi-horario` | 30 min | `ATIVA` | CMO por subsistema, `val_cmo` em texto |
| CCEE | PLD | — | `NAO_VALIDADA` | Portal bloqueia acesso automatizado neste ambiente; **não é dependência da demonstração** |

**Regra:** a linha da CCEE deve aparecer com badge `warning` "Não validada" e texto explicando que a fonte está prevista na arquitetura, mas indisponível na demonstração. **Ocultar isso seria violar a cláusula de honestidade do produto.**

**Componentes:** `fc-data-table`, `fc-badge`.

### 7.12 Seção 12 — Segurança e confiabilidade

**Objetivo:** responder à pergunta "posso confiar nesse número?".

**Conteúdo:** quatro cartões — *Autenticação e RBAC*, *Trilha de auditoria append-only*, *Isolamento real/sintético*, *Reprodutibilidade histórica*. Cada um com 2 linhas de texto técnico. Proibido usar selos, certificações ou alegações de compliance não obtidas.

### 7.13 Seção 13 — CTA final

**Layout:** faixa de largura total com fundo `Graphite`, malha sutil, título `--fc-text-section`, subtítulo, dois botões.

**Conteúdo:** **Comece pela prova, não pela promessa.** / *Abra a plataforma, escolha um período e veja de onde vem cada número.* / `[ Acessar plataforma ]` `[ Ler a metodologia ]`

**Animação:** malha pulsa uma vez ao entrar no viewport.

### 7.14 Seção 14 — Footer

**Layout:** 4 colunas (`Produto`, `Metodologia`, `Fontes`, `Legal`) + linha inferior.

**Conteúdo obrigatório na linha inferior:**

> FlexCurtail Reconciliation · Hack Brasil 2026. Dados públicos do ONS (licença CC-BY). Este produto não declara prejuízo financeiro, não promete indenização e não determina elegibilidade regulatória. Valores de referência são estimativas calculadas sobre dados publicados.

**Links:** âncoras internas; links externos com `rel="noopener noreferrer"` e ícone de externo.

### 7.15 Resumo de comportamento de carregamento da landing

| Elemento | Estratégia |
|---|---|
| Fontes | `preload` de Manrope 600 + DM Mono 400; demais `swap` |
| Poster do herói | `fetchpriority="high"`, AVIF |
| Vídeos | `preload="none"`, carregados sob demanda |
| Imagens de seção | `loading="lazy"`, `decoding="async"`, `width`/`height` explícitos (evita CLS) |
| Gráficos | ECharts `import()` dinâmico quando a seção se aproxima (`rootMargin: 200px`) |
| Seções abaixo da dobra | Hidratação/conteúdo é estático; nenhum fetch |
| Skeleton | Apenas para os gráficos (forma conhecida) |
| Falha de gráfico | `fc-empty-state variant="error"` com retry |

--- 

## 8 APLICAÇÃO OPERACIONAL

### 8.1 Princípios do shell

1. O shell nunca rola. Só o `<main>` interno rola. Isso preserva topbar e sidebar e evita "sumiço de contexto" em tabelas longas.
2. O estado de navegação vive na URL. Filtros de página também (`?subsistema=NE&de=2025-09-01&ate=2025-09-30&page=2`). Refresh restaura a tela idêntica.
3. A página nunca "pisca" ao trocar filtros: o conteúdo anterior permanece com `opacity .5` até o novo chegar, ou mostra skeleton se for primeira carga.
4. Nenhuma página excede 3 níveis hierárquicos de título visível.

### 8.2 Sidebar

**Dimensões:** expandida `248px`; recolhida `64px` (rail). Colapsável por botão e por atalho `[`. Estado persistido em `localStorage` (`fc.sidebar.collapsed`).

**Estrutura:**

```
┌────────────────────────────┐
│ ◆ FlexCurtail       [«]    │  logo 40px de altura, área 64px
├────────────────────────────┤
│  ▣  Overview               │
│  ▤  Eventos                │
│  ◈  Fontes de dados        │
│  ⇩  Ingestões              │
│  ◧  Preços                 │
│  ⇄  Reconciliação     (3)  │  badge de pendências
│  ⌗  Cenários               │
│  ƒ  Cálculos               │
│  ▷  Execuções              │
│  ◉  Auditoria              │
├────────────────────────────┤
│  ⚙  Configurações          │  ancorado ao rodapé
│  ┌──────────────────────┐  │
│  │ Versão de regras     │  │  metadado técnico
│  │ 2026.1               │  │
│  └──────────────────────┘  │
└────────────────────────────┘
```

**Especificação de item:**

| Propriedade | Valor |
|---|---|
| Altura | `40px` |
| Padding | `0 12px` (expandida) / `0` centralizado (rail) |
| Gap ícone-texto | `12px` |
| Ícone | `18px`, `stroke-width: 1.75` |
| Texto | `--fc-text-ui` 14px, peso 500 |
| Raio | `6px` |
| Cor padrão | texto `--fc-text-secondary`, ícone `--fc-text-secondary` |
| Hover | fundo `--fc-surface-hover`, texto `--fc-text-primary`, ícone `--fc-color-teal` |
| Focus-visible | `outline: 2px solid var(--fc-border-focus); outline-offset: -2px` (interno) |
| **Ativo** | fundo `--fc-surface-selected`, **barra teal 3px à esquerda**, texto `--fc-text-primary` peso 600, ícone `--fc-color-teal` |
| Ativo + hover | fundo `rgba(22,199,183,.14)` |
| Badge | `fc-badge` 20px, teal para contagem neutra, `warning` para pendência |

**Regra de identificação do ativo:** a combinação **fundo + barra + peso do texto + cor do ícone** garante que o item ativo seja identificável sem cor (a barra e o peso sobrevivem à escala de cinza). Um teste automatizado verifica que o ativo tem `aria-current="page"`.

**Tooltip no rail:** todo item recolhido mostra `fc-tooltip` à direita em `400ms`. Ícone sem tooltip é proibido.

**Comportamento mobile (`< 1024px`):**
- `768–1023px`: rail de 64px sempre visível, sem expansão.
- `< 768px`: sidebar vira **drawer** acionado por botão hambúrguer na topbar, `280px`, overlay `rgba(9,13,20,.72)`, desliza `280ms`, foco preso, `Esc` fecha. Adicionalmente há uma **tabbar inferior** de 5 itens fixos (Overview, Eventos, Reconciliação, Cenários, Auditoria) com altura `56px` + `env(safe-area-inset-bottom)`.

### 8.3 Topbar

**Altura:** `64px`, fixa, fundo `--fc-surface-canvas` com `border-bottom: 1px solid var(--fc-border-subtle)`, `backdrop-filter: blur(12px)` quando há scroll.

**Conteúdo, da esquerda para a direita:**

| Zona | Elemento | Especificação |
|---|---|---|
| 1 | Botão colapsar sidebar | `fc-icon-button`, 32px, `aria-label="Recolher menu"` |
| 2 | Breadcrumb | `Início / Eventos / EVT-2025-0001842`. Truncado com `…` no meio a partir de 3 níveis. `aria-label="Trilha de navegação"` |
| 3 | Busca global | `320px`, placeholder "Buscar evento, usina, ingestão…", atalho `⌘K`/`Ctrl K`, abre `fc-command-palette` |
| 4 | Status das fontes | 3 pontos: `ONS` verde, `CCEE` âmbar, `CMO` verde. Tooltip com última coleta. **Nunca** animação de "ao vivo" |
| 5 | Notificações | `fc-icon-button` com badge de contagem; abre `fc-popover` com as 5 últimas |
| 6 | Menu rápido | `fc-icon-button` engrenagem → rotas de configuração |
| 7 | Perfil | Avatar 32px + nome (oculto < 1280px); menu com Perfil, Preferências, Sair |

**Busca global — decisão de escopo.** Só é implementada se houver índice. Especificação: busca unificada em `eventos` (por `id_ons`, `nom_usina`, `ceg`), `ingestões` (por `id`), `execuções` (por `id`) e `preços` (por subsistema/período). Endpoint `GET /api/v1/search?q=&limit=8`. Se o índice não estiver pronto na fase corrente, **o campo não é renderizado** — um campo de busca que não busca é pior que nenhum.

**Mobile:** zona 2 (breadcrumb) some; busca vira ícone que abre overlay full-screen; status das fontes colapsa em um único ponto agregado.

### 8.4 Área principal

**Estrutura obrigatória de toda página:**

```html
<main id="conteudo" class="fc-page">
  <fc-page-header
    [title]="'Eventos'"
    [description]="'Registros de restrição de geração normalizados a partir das fontes públicas.'"
    [breadcrumb]="[{label:'Início',url:'/app/overview'},{label:'Eventos'}]">
    <fc-button variant="secondary">Exportar</fc-button>
    <fc-button variant="primary">Nova ingestão</fc-button>
  </fc-page-header>
  <fc-toolbar>…filtros…</fc-toolbar>
  <section aria-labelledby="resultados">…conteúdo…</section>
  <fc-pagination />
</main>
```

**Padding:** `24px` (`>= 1280px`), `20px` (`768–1279px`), `16px` (`< 768px`). `max-width: 1320px; margin-inline: auto`.

**Estados de página (todo módulo implementa os quatro):**

| Estado | Render |
|---|---|
| Primeira carga | `fc-skeleton` com a forma real do conteúdo (8 linhas de tabela, 4 KPI cards) |
| Recarga por filtro | Conteúdo anterior com `opacity: .5; pointer-events: none` + barra de progresso indeterminada de 2px no topo (`Grid Pulse` compacto) |
| Vazio | `fc-empty-state` com variante correta (`no-data` vs `no-results` — distinção obrigatória) |
| Erro | `fc-error-state` com `correlationId`, mensagem legível e "Tentar novamente" |

**Distinção `no-data` vs `no-results`:** se não há filtros aplicados e o conjunto está vazio → `no-data` ("Nenhum registro ingerido ainda. Comece por uma ingestão."). Se há filtros → `no-results` ("Nenhum registro para estes filtros.") com botão "Limpar filtros". Confundir os dois é o erro mais comum e o VERZEL o comete (`MyWinsPage` mostra "Nenhum arremate" antes da requisição resolver — falso vazio).


## 9 ARQUITETURA DE NAVEGAÇÃO

### 9.1 Regras de navegação e rotas

**Árvore de rotas:**

```
/                          → PublicLandingComponent (lazy)
/app                       → AppShellComponent (guard: authGuard)
  /app/overview            → OverviewComponent
  /app/events              → EventListComponent
  /app/events/:id          → EventDetailComponent
  /app/sources             → SourceListComponent
  /app/sources/:id         → SourceDetailComponent
  /app/ingestions          → IngestionListComponent
  /app/ingestions/new      → IngestionCreateComponent
  /app/ingestions/:id      → IngestionDetailComponent
  /app/prices              → PriceListComponent
  /app/prices/:id          → PriceDetailComponent
  /app/reconciliation      → ReconciliationListComponent
  /app/reconciliation/:id  → ReconciliationDetailComponent
  /app/scenarios           → ScenarioListComponent
  /app/scenarios/new       → ScenarioCreateComponent
  /app/scenarios/:id       → ScenarioDetailComponent
  /app/calculations        → CalculationListComponent
  /app/calculations/:id    → CalculationDetailComponent
  /app/executions          → ExecutionListComponent
  /app/executions/:id      → ExecutionDetailComponent
  /app/audit               → AuditListComponent
  /app/audit/:id           → AuditDetailComponent
  /app/settings            → SettingsComponent (child routes: profile/preferences/security/notifications)
/login                     → LoginComponent (lazy, sem shell)
/**                        → NotFoundComponent
```

**Regras:**
- Todas as rotas de feature são `loadComponent` (lazy) com `preloadingStrategy: PreloadAllModules` desativado — usamos `QuicklinkStrategy` customizado que prefetcha apenas rotas visitadas com frequência.
- `authGuard` (`CanActivateFn`) em `/app`. Sem sessão → redireciona a `/login?redirect=<url>`.
- `roleGuard(roles: Role[])` para rotas que exigem `ADMIN`, `ANALYST` ou `AUDITOR`.
- `unsavedChangesGuard` em formulários com `dirty`.
- `titleStrategy` customizada: `"Eventos · FlexCurtail"`.
- Filtros em `queryParams` com `queryParamsHandling: 'preserve'` ao navegar para detalhe.
- Rota inexistente: `NotFoundComponent` com 3 ações (Voltar, Overview, Buscar) — **nunca** redirecionar silenciosamente para a home (defeito do VERZEL e do MONOLITH).
- Scroll: `withInMemoryScrolling({ scrollPositionRestoration: 'top' })`, exceto ao voltar de detalhe para lista, onde a posição é restaurada.

### 9.2 Sidebar × rotas — mapeamento de ícones

| Item | Rota | Ícone (Lucide) |
|---|---|---|
| Overview | `/app/overview` | `layout-dashboard` |
| Eventos | `/app/events` | `zap` |
| Fontes de dados | `/app/sources` | `database` |
| Ingestões | `/app/ingestions` | `download-cloud` |
| Preços | `/app/prices` | `trending-up` |
| Reconciliação | `/app/reconciliation` | `git-compare-arrows` |
| Cenários | `/app/scenarios` | `sliders-horizontal` |
| Cálculos | `/app/calculations` | `calculator` |
| Execuções | `/app/executions` | `play-circle` |
| Auditoria | `/app/audit` | `shield-check` |
| Configurações | `/app/settings` | `settings` |

**Decisão:** biblioteca de ícones única — **Lucide** (`lucide-angular`), `stroke-width: 1.75`, tamanhos `16/18/20/24` apenas. Proibido ícone de duas bibliotecas diferentes na mesma tela.

---


## 10 ESPECIFICAÇÃO DE CADA PÁGINA

Para cada página: **objetivo · elementos · ações · estados · APIs · regras**. Nenhuma página pode ser implementada apenas visualmente.

### 10.1 Overview

**Objetivo:** responder em 5 segundos "o sistema está saudável e o que merece minha atenção?".

**Layout:** 4 KPI cards em linha (`grid-template-columns: repeat(4, 1fr)`, colapsa 2×2 em `< 1280px`, 1 coluna em `< 576px`); abaixo, grid 2 colunas: gráfico temporal (8 cols) + status das fontes (4 cols); abaixo, duas tabelas: últimas ingestões e últimas execuções.

**KPI cards (todos com origem obrigatória):**

| # | KPI | Cálculo | Link |
|---|---|---|---|
| 1 | Intervalos com restrição | `count(registro_evento where energia_restringida > 0)` no período | `/app/events` |
| 2 | Associações válidas | `count(associacao where veredito='ASSOCIADO')` | `/app/reconciliation` |
| 3 | Sem correspondência | `count(associacao where veredito in ('SEM_CORRESPONDENCIA','INCOMPATIVEL'))` | `/app/reconciliation?veredito=SEM_CORRESPONDENCIA` |
| 4 | Execuções com falha | `count(execucao where status='FAILED')` nas últimas 24h | `/app/executions?status=FAILED` |

Cada KPI mostra: rótulo (`micro` uppercase), valor (`mono-lg`), variação vs período anterior **somente se houver base comparável** (senão omitir — nunca mostrar "0%"), rodapé `Fonte: ONS · restricao_coff_eolica_usi · 2025-09-01 → 2025-09-30`.

**Gráfico temporal:** "Intervalos com restrição por dia" — barras, eixo X em datas, eixo Y em contagem, unidade declarada, separação por subsistema (4 séries máx.).

**Status das fontes:** 3 linhas: ONS, CCEE, CMO. Cada uma com nome, conjunto, última coleta (data/hora em `DM Mono`), estado em `fc-badge`, e link para `/app/sources/:id`. CCEE aparece como `NÃO VALIDADA` em `warning`.

**Últimas ingestões (5):** id (mono, truncado), fonte, data, `válidos/rejeitados`, badge de estado, link.

**Últimas execuções (5):** id, tipo, data, duração, estado, link.

**Atividades recentes:** lista de 8 itens da auditoria (usuário, ação, entidade, tempo relativo).

**Ações:** `Atualizar dados` (secondary, `aria-label` claro, mostra `aria-live` "Atualizado às 14:32") · `Ver eventos` · `Ver ingestões` · `Abrir reconciliação` · `Consultar execuções`.

**Regra:** "Atualizar dados" **revalida** os agregados no backend; **não** dispara coleta. Disparar coleta é ação de `/app/ingestions/new`. Confundir as duas é o que faz usuários acharem que existe tempo real.

**APIs:** `GET /api/v1/overview/summary?de&ate&subsistema`, `GET /api/v1/ingestions?limit=5`, `GET /api/v1/executions?limit=5`, `GET /api/v1/audit?limit=8`, `GET /api/v1/sources/status`.

**Estados:** skeleton de 4 KPI + 2 gráficos na primeira carga; erro parcial não derruba a página (cada card tem seu próprio erro inline com retry); se `sources/status` falhar, o painel mostra erro sem afetar KPIs.

### 10.2 Eventos

**Objetivo:** consultar, filtrar e inspecionar registros de restrição.

**Elementos da tabela (colunas):**

| Coluna | Conteúdo | Largura | Ordenável |
|---|---|---|---|
| `evento_id` | mono, truncado 14ch, `title` completo | 160px | sim |
| Ativo | `nom_usina` + `id_ons` em `meta` abaixo | 220px | sim |
| Período | `dd/MM HH:mm` → `HH:mm`, mono | 180px | sim |
| Energia restringida | `1.234,567 MWh`, direita | 140px | sim |
| Subsistema | badge com código (`NE`) + nome no tooltip | 120px | sim |
| Razão | badge (`REL`/`CNF`/`ENE`/`PAR`) com cor semântica | 100px | sim |
| Fonte | nome curto (`ONS`) | 90px | não |
| Status | `fc-badge` de validação (`VÁLIDO`, `PENDENTE`, `REJEITADO`) | 120px | sim |
| Origem | ponto + rótulo `REAL`/`SINTÉTICO` | 110px | sim |
| Ações | ícones: detalhe, evidências, histórico | 120px | — |

**Filtros (toolbar):** período (`fc-date-range` com presets), subsistema (multi-select), razão (multi-select), origem (real/sintético/todos), status de validação, busca textual (usina/id_ons/ceg). Filtros ativos aparecem como `fc-chip` removíveis + "Limpar tudo". Contador: `1–50 de 12.480 registros`.

**Ações:**
- `Visualizar detalhes` → drawer `lg` (não navega; preserva contexto da tabela). Botão "Abrir página completa" dentro do drawer → `/app/events/:id`.
- `Consultar evidências` → aba do drawer
- `Consultar histórico` → aba do drawer
- `Exportar` (secondary) → `GET /api/v1/events/export?format=csv` com os filtros ativos. **Decisão:** exportação limitada a 50.000 linhas; acima disso retorna `202` com job e link quando pronto. Nunca exportação silenciosa de milhões de linhas.

**Detalhe do evento (drawer/página) — 4 abas:**

| Aba | Conteúdo |
|---|---|
| **Original** | Todos os campos como vieram da fonte, incluindo `val_geracao`, `val_geracaolimitada`, `val_disponibilidade`, `val_geracaoreferencia`, `val_geracaoreferenciafinal`, `val_geracaonaorealizadaapurada`, `num_minutos_*`. Valores brutos em `DM Mono`, com a unidade original (`MWmed`) |
| **Normalizado** | Valores convertidos (`MWh`), nomes de campo canônicos, mapeamentos aplicados, regra de conversão documentada |
| **Fonte** | `fonte_id`, conjunto, versão, URL do recurso, hash SHA-256 do arquivo, data de coleta, ingestão de origem |
| **Diagnósticos** | Lista de `diagnostico_validacao` com severidade, código, campo, mensagem. Vazio → "Nenhum diagnóstico. Registro válido." |

**Rodapé do detalhe:** `Ativo: Conj. Paulino Neves · id_ons CJU_MAPLN · CEG — · Ponto de conexão MAMR--500-A · Agente: SIMM`.

**APIs:** `GET /api/v1/events?de&ate&subsistema&razao&origem&status&q&page&pageSize&sort`, `GET /api/v1/events/:id`, `GET /api/v1/events/:id/evidence`, `GET /api/v1/events/:id/history`, `GET /api/v1/events/export`.

**Regras:**
- Energia é **calculada e armazenada** na normalização como `MWh`; a UI mostra `MWh` e o detalhe mostra o original `MWmed`.
- Se `energia_restringida` for `null`, a coluna mostra `—` com tooltip "Energia não apurada pela fonte", e a linha não é elegível para cálculo.
- `SINTETICO` nunca aparece misturado sem filtro explícito: por padrão o filtro de origem é `REAL`. Um contador discreto informa "Exibindo apenas dados reais".

### 10.3 Fontes de dados

**Objetivo:** declarar e inspecionar as fontes, com honestidade sobre disponibilidade.

**Lista:** `fc-data-table` com: nome, tipo (API/CSV/Parquet), origem URL, disponibilidade (badge), última coleta, versão do conector, estado, ações (`Consultar`, `Ver versões`, `Testar conexão`, `Histórico`, `Diagnósticos`).

**Cartão de fonte (`/app/sources/:id`):** cabeçalho com nome e badge; 4 KPIs (registros totais, última coleta, taxa de rejeição, versão); abas: *Versões*, *Conjuntos*, *Histórico de coletas*, *Diagnósticos*.

**Ação "Testar conexão":** `POST /api/v1/sources/:id/test` → retorna `{ok, latencyMs, httpStatus, checkedAt, detail}`. **Regra:** o botão só existe para fontes que têm conector implementado. Para CCEE, o botão fica desabilitado com tooltip "Conector não validado neste ambiente". Nunca simular um teste que passa.

**APIs:** `GET /api/v1/sources`, `GET /api/v1/sources/:id`, `GET /api/v1/sources/:id/versions`, `POST /api/v1/sources/:id/test`, `GET /api/v1/sources/status`.

### 10.4 Ingestões

**Objetivo:** acompanhar coleta e importação com idempotência comprovada.

**Lista:** id (mono), fonte, conjunto, data de início, duração, registros lidos, válidos, rejeitados, duplicidades ignoradas, estado (`QUEUED`, `RUNNING`, `COMPLETED`, `COMPLETED_WITH_ERRORS`, `FAILED`, `CANCELLED`), hash do artefato (truncado).

**Nova ingestão (`/app/ingestions/new`):** formulário com fonte (select), conjunto (select dependente), período (date-range), modo (`idempotente` padrão / `forçar reprocessamento`), e upload opcional de arquivo. Botão `Iniciar ingestão` (primary).

**Regra crítica:** o botão muda para `loading` e a UI navega para o detalhe da ingestão em estado `QUEUED`. **A ingestão nunca é exibida como concluída antes da confirmação do backend.** O detalhe faz polling controlado: `2s` nos primeiros `30s`, depois `5s` até `5min`, depois `15s`, com backoff e `AbortController` no `destroy`. Após `COMPLETED`, o polling para.

**Detalhe da ingestão — seções:**
1. Cabeçalho: id, fonte, conjunto, período, estado, hash, duração.
2. Barra de progresso: **determinada somente se o backend enviar `progresso` numérico**; caso contrário, `Grid Pulse` indeterminado com mensagem contextual ("Validando integridade dos registros…").
3. Contadores: lidos / válidos / rejeitados / duplicidades.
4. Aba `Logs`: stream de eventos com timestamp mono, nível, mensagem. Virtualizado.
5. Aba `Erros`: tabela de rejeições com linha do CSV, campo, código, mensagem, valor bruto.
6. Aba `Artefato`: nome do arquivo, tamanho, hash, URL de origem, botão `Baixar original` (streaming), data de coleta.

**Ações:** `Reprocessar` (danger-outline, exige confirmação; cria **nova** ingestão vinculada, não sobrescreve), `Cancelar` (só em `QUEUED`/`RUNNING`), `Baixar logs`, `Baixar artefato`.

**APIs:** `GET/POST /api/v1/ingestions`, `GET /api/v1/ingestions/:id`, `GET /api/v1/ingestions/:id/logs?after=`, `GET /api/v1/ingestions/:id/errors`, `POST /api/v1/ingestions/:id/retry`, `POST /api/v1/ingestions/:id/cancel`, `GET /api/v1/ingestions/:id/artifact`.

### 10.5 Preços

**Objetivo:** consultar observações de preço de referência com proveniência.

**Lista:** período (início/fim), subsistema, preço (`R$/MWh`, 2 casas, direita), tipo de preço (`CMO`), fonte, versão, estado de validação, origem.

**Detalhe:** valor bruto (`val_cmo` como veio, VARCHAR), valor normalizado (`Decimal`), unidade, subsistema (código + nome), instante, fonte, conjunto, hash, ingestão. **Nota obrigatória** quando o valor é negativo: *"CMO negativo é um valor válido e ocorre em situações de excesso de geração ou restrição de transmissão."*

**Gráfico:** "Perfil intradiário" — linha, 48 pontos por dia, eixo Y em `R$/MWh` com linha de zero destacada. Unidade, período, fonte e limitações no rodapé do card.

**Comparação de períodos:** até 4 séries sobrepostas, com legenda e tabela alternativa.

**APIs:** `GET /api/v1/prices?de&ate&subsistema&tipo&page`, `GET /api/v1/prices/:id`, `GET /api/v1/prices/series?de&ate&subsistema&bucket=auto`.

**Regra:** a UI **nunca** rotula CMO como "PLD". O rótulo é "CMO — Custo Marginal de Operação". Se PLD for adicionado, será uma série distinta com badge próprio.

### 10.6 Reconciliação

**Objetivo:** o coração do produto. Relacionar eventos e preços com evidência e explicar cada veredito.

**Lista (tabela):** evento (id curto), observação de preço (id curto), intervalo (`dd/MM HH:mm`), subsistema, unidade, veredito (badge com 5 variantes), confiança (barra de 3 níveis), regra aplicada, ações.

**Estados de veredito e mapeamento semântico:**

| Veredito UI | Enum de domínio | Cor + ícone | Significado |
|---|---|---|---|
| `ASSOCIADO` | `ASSOCIATED` | lime + `check-circle` | Todas as evidências obrigatórias presentes e consistentes |
| `SEM_CORRESPONDENCIA` | `NO_MATCH` | info + `minus-circle` | Não existe observação de preço para o intervalo/subsistema |
| `INCOMPATIVEL` | `INCOMPATIBLE` | danger + `x-circle` | Existe candidato, mas unidade/semântica/período conflita |
| `INFORMACAO_INSUFICIENTE` | `INSUFFICIENT_INFORMATION` | warning + `help-circle` | Falta dado obrigatório (energia nula, subsistema ausente) |
| `SINTETICO` | `SYNTHETIC` | violet + `flask` | Registro sintético; nunca é associado a dado real |

**Regra de mapeamento:** o briefing lista `ASSOCIADO/SEM_CORRESPONDENCIA/INCOMPATIVEL/INFORMACAO_INSUFICIENTE/SINTETICO`. A fundação existente **não possui** enum de associação (só `regra: str`). Decisão: criar enum `AssociationVerdict` com os valores de domínio em inglês e mapear para os rótulos acima na UI. **Nunca** inventar um sexto estado.

**Detalhe da associação — layout de duas colunas com veredito no topo:**

```
┌──────────────────────────────────────────────────────────────┐
│  ASSOCIADO ✓            Confiança: ALTA     Regra: R3        │
├───────────────────────────────┬──────────────────────────────┤
│  EVENTO                       │  OBSERVAÇÃO DE PREÇO         │
│  id_ons      CJU_MAPLN        │  subsistema   NE             │
│  usina       Conj. Paulino…   │  instante     01:30          │
│  instante    2025-09-01 01:30 │  preço        194,82 R$/MWh  │
│  subsistema  NE               │  tipo         CMO            │
│  energia     43,2 MWh         │  fonte        ONS            │
│  razão       CNF              │  versão       v2025-09       │
├───────────────────────────────┴──────────────────────────────┤
│  EVIDÊNCIAS                                                  │
│  ✓ Subsistema idêntico (NE = NE)                             │
│  ✓ Instante idêntico (2025-09-01T01:30:00-03:00)             │
│  ✓ Unidade compatível (MWh × R$/MWh = R$)                    │
│  ✓ Tipo de preço declarado como CMO                          │
│  ✓ Energia > 0 e preço presente                              │
│  ⚠ Preço negativo (−12,40) — válido, requer atenção          │
├──────────────────────────────────────────────────────────────┤
│  CÁLCULO (quando ASSOCIADO)                                  │
│  43,2 MWh × 194,82 R$/MWh = R$ 8.416,22                      │
│  [ Ver memória completa ]                                    │
└──────────────────────────────────────────────────────────────┘
```

**Cada evidência tem:** tipo (`IDENTIFICADOR`, `PERIODO`, `UNIDADE`, `SEMANTICA`, `DADOS`), resultado (`PASS`, `FAIL`, `WARN`), rótulo humano, valores comparados. Uma evidência `FAIL` em item obrigatório **impede** `ASSOCIADO` — a UI precisa mostrar essa causalidade explicitamente ("Associação rejeitada porque: instante não coincide (evento 01:30, preço 02:00)").

**Ações:**
- `Executar reconciliação` (primary) → abre modal com escopo (período, subsistema, fonte, regra), depois `POST /api/v1/reconciliations/run` → `202` com `executionId` → navega a `/app/executions/:id`.
- `Consultar evidências` → aba do detalhe.
- `Visualizar incompatibilidades` → filtro `veredito=INCOMPATIVEL`.
- `Reprocessar` → só se `permitido` vier do backend (`pode_reprocessar: boolean`); senão desabilitado com tooltip explicando.

**Regra absoluta:** o backend **não** cria associação por proximidade temporal. Se não houver `id_subsistema` no evento, o veredito é `INFORMACAO_INSUFICIENTE`, nunca `ASSOCIADO`. A UI não oferece "associar manualmente" na v1 — associação manual exigiria trilha de justificativa humana e fica fora do escopo.

**APIs:** `GET /api/v1/reconciliations?veredito&de&ate&subsistema&page`, `GET /api/v1/reconciliations/:id`, `GET /api/v1/reconciliations/:id/evidence`, `POST /api/v1/reconciliations/run`, `GET /api/v1/reconciliations/summary`.

### 10.7 Cenários

**Objetivo:** simulação com premissas explícitas e snapshot reprodutível.

**Lista:** nome, evento de referência, energia, preço, percentual, valor alocado, data de criação, responsável, origem.

**Criar cenário (`/app/scenarios/new`):**

| Campo | Tipo | Regra |
|---|---|---|
| Nome | texto | 3–80 chars, obrigatório |
| Associação de referência | select | **Só lista associações com veredito `ASSOCIADO`.** Se não houver, mostra `fc-empty-state not-configured` com link para reconciliação |
| Percentual | number 0–100, 2 casas | Obrigatório. Default **vazio**, nunca 100 |
| Descrição / justificativa | textarea | 0–500 chars, opcional |
| Origem | herdada da associação | Read-only, exibida |

**Aviso permanente no formulário (`fc-alert warning`):** *"O percentual é uma premissa sua. Este valor não representa elegibilidade regulatória, ressarcimento ou posição oficial."*

**Ao salvar:** o backend grava um **snapshot imutável** do evento e do preço na premissa (energia, preço, IDs, versões). Se o evento for reprocessado depois, o cenário **não muda** — e a UI mostra badge "Snapshot de 2025-09-01" com aviso se a fonte foi republicada.

**Comparação de cenários:** até 4 cenários, tabela + gráfico de barras do valor alocado. Cada barra rotulada com o percentual.

**APIs:** `GET/POST /api/v1/scenarios`, `GET/PATCH /api/v1/scenarios/:id`, `POST /api/v1/scenarios/:id/simulate`, `GET /api/v1/scenarios/compare?ids=`.

### 10.8 Cálculos

**Objetivo:** exibir o resultado do motor determinístico **com a memória em primeiro plano**.

**Lista:** `execucao_id`, evento, energia, preço, valor de referência, percentual, valor alocado, versão de regras, origem, criado em.

**Detalhe — a memória de cálculo é o conteúdo principal, não um anexo:**

```
┌──────────────────────────────────────────────────────────┐
│  MEMÓRIA DE CÁLCULO                     versão 2026.1    │
├──────────────────────────────────────────────────────────┤
│  Fórmula                                                 │
│  valor_referencia = energia_mwh × preco_brl_mwh          │
│                                                          │
│  Entradas                                                │
│  energia_mwh      43,200000    ← EVT-2025-0001842         │
│  preco_brl_mwh    194,820000   ← OBS-2025-09-000443       │
│                                                          │
│  Intermediários                                          │
│  produto_bruto    8416,224                                    │
│  quantum          0,01                                        │
│  arredondamento   ROUND_HALF_UP                               │
│                                                          │
│  Resultado                                               │
│  valor_referencia R$ 8.416,22                             │
│                                                          │
│  Fontes                                                  │
│  evento  ONS · restricao_coff_eolica_usi · hash 3f9a…    │
│  preço   ONS · cmo-semi-horario · hash 8c21…             │
│                                                          │
│  Limitações                                              │
│  • Valor de referência não representa prejuízo,          │
│    ressarcimento ou compensação oficial.                  │
└──────────────────────────────────────────────────────────┘
```

**Ações:** `Executar cálculo` (modal com associação + premissa opcional), `Consultar memória` (aba), `Comparar resultados` (até 4), `Exportar relatório` (PDF/CSV — se implementado; senão o botão não existe).

**Regras:**
- Se `valor_referencia` for `null`, o card mostra `INSUFFICIENT_DATA` com o motivo exato e **não** exibe zero.
- `valor_alocado` só existe quando há `premissa_id`; senão a coluna mostra `—`.
- A versão de regras é sempre visível. Reprocessamento de uma execução antiga cria uma **nova** execução com a versão corrente e mantém a antiga.

**APIs:** `GET /api/v1/calculations?page`, `GET /api/v1/calculations/:id`, `GET /api/v1/calculations/:id/memory`, `POST /api/v1/calculations/run`, `GET /api/v1/calculations/compare?ids=`.

### 10.9 Execuções

**Objetivo:** histórico de processamento com logs e reprocessamento controlado.

**Lista:** id, tipo (`INGESTION`, `RECONCILIATION`, `CALCULATION`, `EXPORT`), data, duração, estado, fonte, resultado resumido, erros (contagem).

**Detalhe:** cabeçalho (id, tipo, estado, duração, correlationId), timeline de etapas com timestamps, aba `Logs` virtualizada, aba `Memória` (quando aplicável), aba `Erros`, aba `Reprocessar`.

**Regra:** `Reprocessar` disponível apenas se `execucao.reprocessavel === true`. Caso contrário, o botão aparece desabilitado com o motivo real (ex.: "Ingestão de artefato removido por retenção").

**APIs:** `GET /api/v1/executions`, `GET /api/v1/executions/:id`, `GET /api/v1/executions/:id/logs`, `POST /api/v1/executions/:id/retry`.

### 10.10 Auditoria

**Objetivo:** trilha histórica imutável.

**Lista:** data, usuário, ação, entidade (tipo + id), estado anterior (resumo), estado posterior (resumo), origem (IP/user-agent truncado), `execucao_id`.

**Detalhe:** diff lado a lado dos JSONs anterior e posterior, com destaque de campos alterados; metadados completos; botão `Copiar hash` e link para a execução.

**Regras:**
- Auditoria é **append-only**. Não há ação de editar ou excluir na UI, e o backend rejeita.
- Filtros: período, usuário, ação, tipo de entidade, id de execução.
- `Exportar` limitado e auditado — a própria exportação gera registro de auditoria.
- Nenhum campo sensível (senha, token, segredo) aparece no diff; o backend os mascara antes de gravar.

**APIs:** `GET /api/v1/audit?de&ate&usuario&acao&entidade&page`, `GET /api/v1/audit/:id`, `GET /api/v1/audit/export`.

### 10.11 Configurações

**Objetivo:** preferências do usuário e do ambiente, sem expor nada sensível.

**Seções (rotas filhas):**

| Rota | Conteúdo |
|---|---|
| `/app/settings/profile` | Nome, e-mail, cargo, fuso (`America/Sao_Paulo` padrão), idioma (`pt-BR` fixo na v1) |
| `/app/settings/preferences` | Densidade (comfortable/compact), formato numérico (pt-BR), casas decimais de exibição, filtro padrão de origem, período padrão |
| `/app/settings/notifications` | E-mail para falhas de ingestão, para reconciliações com `INCOMPATIVEL`, para execuções `FAILED`. **Só renderiza se o backend tiver o canal configurado**; caso contrário, mostra "Não configurado neste ambiente" |
| `/app/settings/security` | Troca de senha, sessões ativas, encerrar outras sessões, MFA (se habilitado) |
| `/app/settings/environment` | Somente leitura: versão de regras, versão da API, hash do build, ambiente (`demo`/`prod`), timezone do servidor |

**Regras:**
- **Nenhum segredo é exibido.** Campos de credencial de fonte não existem no frontend; são variáveis de ambiente do backend.
- Seções de ambiente são read-only e marcadas com `fc-badge` neutro `SOMENTE LEITURA`.
- Permissões: apenas `ADMIN` vê `security` e `environment` completos; `ANALYST` e `AUDITOR` veem somente o próprio perfil.

**API:** `GET/PATCH /api/v1/me`, `GET /api/v1/me/preferences`, `PATCH /api/v1/me/preferences`, `POST /api/v1/me/password`, `GET/DELETE /api/v1/me/sessions`, `GET /api/v1/environment`.

--- 

## 11 CATÁLOGO DE BOTÕES E COMPONENTES

Cada componente abaixo é **standalone**, `OnPush`, e exporta uma API tipada. A coluna "Contrato" é normativa.

#### 11.1 Botões

| Variante | Fundo | Texto | Borda | Uso |
|---|---|---|---|---|
| `primary` | `teal-500` | `Midnight` | — | 1 por tela. A ação que o usuário veio fazer |
| `secondary` | `surface-hover` | `Ice` | `border-control` | Ações complementares |
| `outline` | transparente | `teal-500` | `teal-500` | Ação terciária com hierarquia |
| `ghost` | transparente | `Ice` | — | Ações discretas inline |
| `danger` | transparente | `danger-fg` | `danger-fg` | Destrutivo. Exige confirmação |
| `icon` | transparente | `Ice` | — | 32/40px quadrado, `aria-label` **obrigatório** |

**Dimensões:** `sm` 32px / padding `0 12px`; `md` 40px / `0 16px`; `lg` 48px / `0 24px`. Ícone+texto: `gap: 8px`. Ícone 16px (`sm`, `md`) ou 20px (`lg`).

**Estados (todos obrigatórios):**

| Estado | Especificação |
|---|---|
| Default | conforme variante |
| Hover | fundo/borda um passo acima; `translateY(-1px)`; `120ms` |
| Focus-visible | `outline: 2px solid var(--fc-border-focus); outline-offset: 2px` — **nunca** `outline: none` |
| Active | `translateY(0)`; fundo um passo abaixo |
| Disabled | `opacity: 0.45`; `cursor: not-allowed`; `pointer-events: none`; `aria-disabled="true"` |
| Loading | spinner 14px substitui o ícone; texto permanece; `aria-busy="true"`; `pointer-events: none`; **largura não muda** (evita layout shift) |
| Danger-confirm | dois cliques: primeiro muda o rótulo para "Confirmar?" por 4s |

**Contrato:** `<fc-button variant="primary" size="md" [loading]="saving()" [disabled]="!form.valid" (clicked)="save()">Salvar</fc-button>`. Nunca recebe cor por input. Nunca tem `<a>` sem `href` (usar `fc-link`).

#### 11.2 Cards

- `fc-card`: superfície `default`, borda `border-subtle`, raio `10px`, padding `24px`. Variantes: `interactive` (hover eleva para `surface-hover`, borda `border-control`), `synthetic` (fundo sintético + badge).
- `fc-kpi-card`: rótulo `micro` uppercase, valor `mono-lg`, delta opcional com ícone + cor semântica + texto, rodapé com origem e período. **Obrigatório:** todo KPI exibe a origem do dado (`Fonte: ONS · cmo-semi-horario · v2025-11`) e o período. KPI sem origem é proibido por especificação.
- `fc-panel`: card com header (título `panel`, ações à direita), body e footer opcional. Usado em todas as páginas operacionais.

#### 11.3 Formulários

| Componente | Altura | Borda | Notas |
|---|---|---|---|
| `fc-input` | 40px | `border-control` | Label acima, sempre visível (nunca placeholder como label) |
| `fc-select` | 40px | `border-control` | Usa `fc-dropdown` custom, com `role="listbox"`, navegação por setas, `Home`/`End` |
| `fc-date-range` | 40px | `border-control` | Dois campos + presets (`Últimos 7 dias`, `Mês atual`, `Personalizado`). Timezone exibido: `America/Sao_Paulo` |
| `fc-search` | 40px | `border-control` | Ícone à esquerda, atalho `/` para focar, `Esc` limpa, debounce 300ms |
| `fc-checkbox` / `fc-radio` | 16px | `border-control` | Área de toque 44×44 via label |
| `fc-toggle` | 20×36px | — | `role="switch"` |

**Estados de campo:** default, hover, focus (borda teal + glow), filled, disabled, readonly, error (borda `danger` + ícone + mensagem `aria-describedby`), success. Mensagem de erro **sempre** abaixo do campo, nunca só por cor, sempre ligada via `aria-describedby` e `aria-invalid`.

#### 11.4 Tabelas

`fc-data-table` — o componente mais importante do operacional.

- Header `sticky`, fundo `surface-sunken`, texto `micro` uppercase, ordenável (seta + `aria-sort`).
- Colunas numéricas: alinhadas à direita, `mono`, `tabular-nums`.
- Linha: 48px (comfortable) / 40px (compact); `hover` → `surface-hover`; `selected` → `surface-selected` + barra teal 2px à esquerda.
- Seleção: coluna de checkbox (área 44px), header com "selecionar página".
- Coluna fixa: identificador à esquerda (`sticky left`), ações à direita (`sticky right`).
- **Responsivo:** abaixo de `768px` a tabela **não** vira scroll horizontal. Vira lista de cards com label-valor empilhados. Decisão: scroll horizontal em tabela de 9 colunas é inutilizável em celular (defeito do VERZEL).
- **Acessibilidade:** `<table>` real com `<caption>` (visualmente oculto), `<th scope="col">`, `aria-sort`, `role="status"` para anunciar mudança de ordenação.
- Paginação: `fc-pagination` com tamanhos `25/50/100`, navegação `Primeira/Anterior/Próxima/Última`, input de página, contador "1–50 de 12.480". `aria-label` em cada controle.

#### 11.5 Overlays

| Componente | Especificação |
|---|---|
| `fc-modal` | Centralizado, `max-width: 560px` (`md`) / `800px` (`lg`), fundo `surface-raised`, raio `16px`, `shadow-overlay`. Foco preso, `Esc` fecha, clique no backdrop fecha (exceto se `dirty`), `aria-modal="true"`, `role="dialog"`, `aria-labelledby` |
| `fc-drawer` | Lateral direita, `420px` (`md`) / `560px` (`lg`), desliza `280ms` de `translateX(100%)`. Usado para detalhes de evento/preço/associação. Mesmo contrato de foco do modal |
| `fc-sheet` | Bottom sheet em mobile (< `768px`), `max-height: 85vh`, handle arrastável |
| `fc-tooltip` | `delay: 400ms`, fundo `surface-raised`, borda `border-subtle`, `max-width: 280px`. **Nunca** conteúdo essencial. `aria-describedby` |
| `fc-popover` | Ancorado, fundo `surface-raised`, `shadow-2`. Usado em menus de ação |

**Regra de foco:** ao abrir overlay, foco vai para o primeiro elemento focável **ou** para o título (`tabindex="-1"`); ao fechar, retorna ao elemento disparador. Obrigatório.

#### 11.6 Feedback

| Componente | Especificação |
|---|---|
| `fc-badge` | Altura 20px (`sm`) / 24px (`md`), raio `pill`, texto `meta` 12px 600. **Sempre** com ponto colorido + rótulo textual. Cores por variante semântica |
| `fc-alert` | Banner inline, ícone + título + corpo + ação opcional. Variantes `info/success/warning/danger/synthetic`. `role="alert"` só para `danger` |
| `fc-toast` | Canto inferior direito, `360px`, empilhável (máx 3), auto-dismiss `5s` (danger: manual), barra de progresso, `role="status"`, `aria-live="polite"` |
| `fc-skeleton` | Blocos com `shimmer` de `1.4s` em `ease-in-out`, cor `surface-hover` → `surface-raised`. **Nunca** spinner em conteúdo com forma conhecida |
| `fc-empty-state` | Ícone 40px, título, descrição, ação primária opcional. 5 variações semânticas: `no-data`, `no-results`, `not-configured`, `insufficient-data`, `error` |
| `fc-progress` | **Determinado apenas** quando o backend reporta progresso real. Indeterminado usa `Grid Pulse` (§17) |
| `fc-error-state` | Ícone `danger`, título, mensagem técnica colapsável, botão "Tentar novamente", `correlationId` visível e copiável |

#### 11.7 Navegação

`fc-breadcrumb` (`nav aria-label="Trilha"`, `aria-current="page"` no último), `fc-tabs` (`role="tablist"`, roving tabindex, `aria-controls`, setas), `fc-sidebar`, `fc-topbar`, `fc-page-header` (título, descrição, ações, breadcrumb).

### 11.8 Regras de consistência

1. Um componente por conceito. Não existe `EventTable`, `PriceTable` e `CalcTable` — existe `fc-data-table` configurado por `columns`.
2. Toda tabela tem os mesmos 4 estados: `loading` (skeleton de 8 linhas), `empty`, `error`, `ready`.
3. Toda ação assíncrona tem os 3 estados: idle, pending, settled.
4. Todo número exibido tem unidade e precisão declaradas.
5. Todos os textos de UI em português; identificadores de código e campos de API em inglês.

--- 

## 12 INTERAÇÕES E COMPORTAMENTOS

### 12.1 Contrato de feedback de ação

Toda ação do usuário pertence a uma das cinco classes abaixo. Nenhuma ação pode ficar sem classe.

| Classe | Duração esperada | Feedback | Exemplo |
|---|---|---|---|
| **Instantânea** | < 100ms | Nenhum indicador de carregamento. Efeito visual direto (hover, seleção) | Trocar aba, ordenar coluna local |
| **Rápida** | 100ms–1s | Botão em `loading` com largura preservada. Sem toast | Salvar preferência |
| **Média** | 1s–10s | Botão em `loading` + mensagem contextual em `aria-live` + possibilidade de continuar lendo | Carregar página, aplicar filtro |
| **Longa** | > 10s | Navegação para tela de execução com `Grid Pulse` e mensagem de etapa. **Nunca** bloquear a UI | Ingestão, reconciliação em lote |
| **Falha** | qualquer | `fc-toast` (danger) + estado de erro persistente no contexto + `correlationId` copiável | Ingestão falhou |

**Regra de ouro:** *nunca exibir sucesso antes da confirmação real do backend.* O padrão correto é:

```
usuário clica → estado pending → await response → 
  sucesso: toast success + atualizar dados
  falha:   toast danger + reverter estado otimista + manter dados na tela
```

Estado otimista é permitido **apenas** em toggles de preferência e seleção local. **Nunca** em criação de cenário, execução de cálculo, ingestão ou reconciliação.

### 12.2 Catálogo de mensagens

Mensagens são conteúdo de produto, não strings soltas. Cada uma tem código, severidade e texto fixo.

| Código | Severidade | Texto | Quando |
|---|---|---|---|
| `MSG_SAVE_OK` | success | "Alterações salvas." | PATCH 200 |
| `MSG_DATA_REFRESHED` | success | "Dados atualizados às {hora}." | Refresh concluído |
| `MSG_INGESTION_STARTED` | info | "Ingestão iniciada. Acompanhe em Execuções." | POST 202 |
| `MSG_INGESTION_DONE` | success | "Ingestão concluída: {validos} válidos, {rejeitados} rejeitados." | Polling detecta COMPLETED |
| `MSG_INGESTION_PARTIAL` | warning | "Ingestão concluída com {n} registros rejeitados." | COMPLETED_WITH_ERRORS |
| `MSG_RECON_NO_MATCH` | info | "Reconciliação concluída sem correspondência para {n} intervalos." | Veredito NO_MATCH |
| `MSG_RECON_DONE` | success | "Reconciliação concluída: {associados} associações válidas." | run 200 |
| `MSG_CALC_DONE` | success | "Cálculo concluído. Memória disponível." | run 200 |
| `MSG_CALC_INSUFFICIENT` | warning | "Cálculo não realizado: dados insuficientes. Veja o motivo." | INSUFFICIENT_DATA |
| `MSG_VALIDATION_FAIL` | danger | "Verifique os campos destacados." | 422 |
| `MSG_FORBIDDEN` | danger | "Você não tem permissão para esta ação." | 403 |
| `MSG_SESSION_EXPIRED` | warning | "Sua sessão expirou. Entre novamente." | 401 |
| `MSG_NETWORK` | danger | "Não foi possível conectar. Tente novamente." | network error |
| `MSG_SERVER` | danger | "Erro no servidor. Informe o código {correlationId}." | 5xx |
| `MSG_CONFIRM_DELETE` | warning | "Esta ação não pode ser desfeita." | modal de exclusão |

**Regra de tom:** frases curtas, voz ativa, sem jargão, sem exclamação dupla, sem culpar o usuário. "Verifique os campos destacados", não "Você preencheu errado".

### 12.3 Comportamentos transversais

| Comportamento | Especificação |
|---|---|
| **Preservação de filtros** | Filtros vivem em `queryParams`. Ao abrir detalhe e voltar, filtros e página são restaurados |
| **URL compartilhável** | Toda combinação de filtros é reproduzível por URL. Colar o link restaura a tela |
| **Debounce de busca** | 300ms; `Enter` força busca imediata; `Esc` limpa |
| **Cancelamento** | Toda requisição de lista/carregamento usa `AbortController` e cancela no `destroy` ou na mudança de filtro |
| **Polling** | Apenas em ingestão/execução em andamento. Backoff `2s → 5s → 15s`. Para ao concluir, ao sair da tela ou após 10min |
| **Concorrência** | Duas abas abertas: a segunda detecta versão de `updatedAt` divergente e mostra `fc-alert warning` "Este registro foi alterado em outra sessão" com opção de recarregar |
| **Confirmação destrutiva** | `fc-modal` com título, consequência explícita, ação `danger` e foco inicial em "Cancelar" (nunca em "Excluir") |
| **Navegação com alterações pendentes** | `unsavedChangesGuard` intercepta e pergunta |
| **Atalhos** | `/` busca, `Esc` fecha overlay, `g`+`e` vai a Eventos, `?` abre ajuda de atalhos. Todos documentados em `fc-modal` de atalhos |
| **Copiar** | Identificadores, hashes e `correlationId` têm botão de copiar com feedback "Copiado" inline por 2s |

### 12.4 Interações específicas da landing

| Elemento | Comportamento |
|---|---|
| Painéis do herói | Hover expande (`420ms`); clique ativa e reseta timeline; teclas `←/→` só com foco dentro do palco |
| Áudio | Primeiro clique **ativa** o áudio (nunca desativa). Segundo clique silencia. Estado anunciado |
| Âncoras | Scroll suave com `scroll-padding-top: 88px`; `history.replaceState` sem criar entrada no histórico |
| Diagrama de malha | Anima uma vez ao entrar no viewport; sem loop |
| Flipe cards (metodologia) | Hover em desktop, primeiro toque em mobile, `Enter`/`Espaço` em teclado |
| Gráficos | Tooltip ao hover, mas **valor também acessível por tabela** |
| CTA final | Nenhuma animação que atrase o clique |

---

## 13 HTML E ACESSIBILIDADE

### 13.1 Estrutura semântica

**Regra:** HTML nativo antes de ARIA. Um `<button>` real não precisa de `role="button"`.

**Esqueleto do documento:**

```html
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="color-scheme" content="dark">
  <meta name="theme-color" content="#090D14">
  <title>Eventos · FlexCurtail</title>
  <meta name="description" content="…">
</head>
<body>
  <a class="fc-skip-link" href="#conteudo">Pular para o conteúdo</a>
  <fc-root></fc-root>
  <noscript>Este produto requer JavaScript habilitado.</noscript>
</body>
</html>
```

**Landmarks obrigatórios no app:**

```html
<header role="banner">…topbar…</header>
<aside role="navigation" aria-label="Navegação principal">…sidebar…</aside>
<main id="conteudo" role="main">…</main>
```

**Landmarks na landing:**

```html
<header>…</header>
<main id="conteudo">
  <section aria-labelledby="hero-title">…</section>
  <section aria-labelledby="problema-title">…</section>
  …
</main>
<footer>…</footer>
```

### 13.2 Hierarquia de títulos

| Regra | Especificação |
|---|---|
| H1 | Exatamente um por página. Landing: título do herói. App: título da página |
| H2 | Seções principais. Nunca pular níveis |
| H3 | Subseções dentro de H2 |
| Título visual ≠ nível semântico | Se um card pequeno precisa parecer menor mas está sob um H2, usa `<h3 class="fc-text-body">` — não `<div>` estilizado como título |
| Título de modal | `<h2>` dentro do `role="dialog"` com `aria-labelledby` |
| Títulos de coluna de tabela | `<th scope="col">`, nunca `<td><strong>` |

### 13.3 Formulários

- Todo input tem `<label for>` visível. **Placeholder nunca substitui label.**
- `aria-describedby` aponta para texto de ajuda **e** mensagem de erro.
- `aria-invalid="true"` no campo com erro.
- Erro anunciado em `aria-live="polite"` no grupo do campo.
- Campos obrigatórios: `required` + `aria-required="true"` + indicador visível "*" com legenda "Campos marcados com * são obrigatórios".
- Agrupamento: `<fieldset>` + `<legend>` para grupos de radio/checkbox.
- Autocomplete com valores corretos (`email`, `current-password`, `name`).
- Nunca desabilitar o botão de submit como única validação: permitir clique e mostrar erros é mais acessível que um botão morto sem explicação. **Decisão:** botão habilitado; validação ao submeter e ao sair do campo.

### 13.4 Tabelas

- `<caption>` sempre presente (pode ser `.fc-visually-hidden`).
- `<thead>`, `<tbody>`, `<tfoot>` explícitos.
- `scope="col"` / `scope="row"`.
- `aria-sort="ascending|descending|none"` no `th` ordenável.
- Ordenação anunciada em região `role="status"`.
- Ações por linha: botão com `aria-label="Ações para o evento EVT-2025-0001842"` — nunca só um ícone sem rótulo.
- Tabela vazia: não renderizar `<table>` vazia; renderizar `fc-empty-state`.

### 13.5 Estados que não dependem de cor

Esta é a regra mais violada em dashboards. Especificação:

| Status | Cor | Ícone | Texto | Padrão extra |
|---|---|---|---|---|
| Associado | lime | `check-circle` | "Associado" | fundo `success-bg` + borda esquerda 2px |
| Sem correspondência | info | `minus-circle` | "Sem correspondência" | fundo `info-bg` |
| Incompatível | danger | `x-circle` | "Incompatível" | fundo `danger-bg` + **hachura diagonal** sutil |
| Informação insuficiente | warning | `help-circle` | "Informação insuficiente" | fundo `warning-bg` + **borda tracejada** |
| Sintético | violet | `flask` | "Sintético" | fundo `synthetic-bg` + **borda tracejada** + rótulo sempre visível |

**Teste obrigatório:** capturar a tela em escala de cinza; todos os cinco estados devem permanecer distinguíveis por ícone, texto e padrão de borda.

### 13.6 Foco e teclado

- `:focus-visible` obrigatório em **todos** os elementos interativos: `outline: 2px solid var(--fc-border-focus); outline-offset: 2px`.
- **Proibido** `outline: none` sem substituto equivalente (defeito do AUREON).
- Ordem de tabulação segue a ordem visual. Sem `tabindex` positivo.
- Skip link visível ao receber foco.
- Overlays prendem o foco; ao fechar, devolvem ao disparador.
- Componentes customizados (select, menu, tabs) implementam padrão ARIA APG com roving tabindex.

### 13.7 Contraste e tamanho

- Texto normal: mínimo **4,5:1**.
- Texto grande (`>= 18.66px` regular ou `>= 14px` bold): mínimo **3:1**.
- Componentes de interface e limites: mínimo **3:1**.
- Texto mínimo: `12px` para metadados, `11px` apenas para rótulos uppercase com tracking (nunca para conteúdo).
- Alvo de toque: mínimo **44×44px** em mobile (padding pode compor a área).
- Zoom 200% sem perda de conteúdo; `rem` para tipografia, `px` para bordas.

### 13.8 Movimento e preferências do usuário

| Preferência | Resposta |
|---|---|
| `prefers-reduced-motion: reduce` | Sem parallax, sem autoplay, sem transições de duração > 100ms, sem animações ambientes. Estados finais sempre visíveis |
| `prefers-contrast: more` | Bordas de `border-control` passam a `#7C93A8`; texto `muted` passa a `#B4BFCC`; remove gradientes decorativos |
| `forced-colors: active` | Componentes usam `CanvasText`, `Canvas`, `Highlight`; ícones preservados com `forced-color-adjust: auto` |
| `prefers-color-scheme: light` | **Ignorado.** O produto é dark-only por decisão. `color-scheme: dark` declarado |

### 13.9 Conteúdo dinâmico

- Resultados de busca/filtro anunciados em `role="status" aria-live="polite"`: "48 registros encontrados".
- Erros em `role="alert"` apenas quando bloqueiam a tarefa.
- Toasts em `role="status"`; `danger` em `role="alert"`.
- Nunca mover o foco automaticamente em atualização de lista (exceto quando o usuário navegou explicitamente).

### 13.10 Checklist WCAG 2.2 AA — critérios de aceite

| SC | Critério | Como é atendido |
|---|---|---|
| 1.4.3 | Contraste mínimo | Tokens verificados; `border-strong` e `synthetic-text` corrigidos |
| 1.4.11 | Contraste não-textual | `border-control` 3,06:1; ícones ≥ 3:1 |
| 2.1.1 | Teclado | Tudo operável; nenhum `div` clicável sem role+keydown |
| 2.4.7 | Foco visível | `:focus-visible` global |
| 2.4.11 | Aparência do foco não obscurecida | `outline-offset: 2px`; overlays não cobrem o foco |
| 2.5.8 | Tamanho do alvo | 44×44px mobile |
| 3.2.6 | Ajuda consistente | `?` sempre no mesmo lugar |
| 3.3.1 | Identificação de erro | Texto + ícone + `aria-describedby` |
| 3.3.8 | Autenticação acessível | Sem captcha; colar senha permitido; sem bloqueio por memorização |
| 4.1.2 | Nome, função, valor | Componentes ARIA APG |
| 4.1.3 | Mensagens de status | `aria-live` em todos os resultados assíncronos |

---

## 14 CSS E SCSS

### 14.1 Estrutura de arquivos

```
src/
  styles/
    _index.scss                 // único ponto de entrada, na ordem abaixo
    abstracts/
      _tokens-primitive.scss
      _tokens-semantic.scss
      _tokens-component.scss
      _breakpoints.scss         // mapas + mixin respond-to()
      _mixins.scss
      _functions.scss
    base/
      _reset.scss
      _typography.scss
      _globals.scss
      _utilities.scss
      _focus.scss
    layout/
      _shell.scss
      _sidebar.scss
      _topbar.scss
      _page.scss
      _grid.scss
    components/
      _button.scss  _input.scss  _select.scss  _table.scss
      _card.scss    _kpi.scss    _badge.scss   _alert.scss
      _toast.scss   _modal.scss   _drawer.scss  _tabs.scss
      _pagination.scss _skeleton.scss _empty.scss _chart.scss
      _tooltip.scss _timeline.scss _trace.scss   _formula.scss
    themes/
      _dark.scss                // valores resolvidos do tema único
      _high-contrast.scss       // @media (prefers-contrast: more)
    animations/
      _grid-pulse.scss
      _reveal.scss
      _reduced-motion.scss      // último, sempre
```

**Ordem de `_index.scss` (normativa):**

```scss
@use 'abstracts/tokens-primitive';
@use 'abstracts/tokens-semantic';
@use 'abstracts/tokens-component';
@use 'base/reset';
@use 'base/typography';
@use 'base/globals';
@use 'layout/grid';
@use 'layout/shell';
@use 'layout/sidebar';
@use 'layout/topbar';
@use 'layout/page';
@use 'components/button';
// … demais componentes em ordem alfabética
@use 'themes/dark';
@use 'themes/high-contrast';
@use 'animations/grid-pulse';
@use 'animations/reveal';
@use 'animations/reduced-motion';   // SEMPRE por último
```

### 14.2 Regras de SCSS

| Regra | Especificação |
|---|---|
| `@use` / `@forward` | Obrigatório. **Proibido `@import`** |
| Tokens | Componentes consomem **apenas** `--fc-*` semânticos. Hex literal em componente falha o lint |
| Aninhamento | Máximo **3 níveis**. Acima disso, extrair classe |
| `!important` | **Proibido**, exceto em `.fc-visually-hidden` e em `reduced-motion` |
| `@media` | Sempre via `@include respond-to(md)`, nunca valor literal |
| Profundidade de seletor | Máximo 3. Sem `div > div > span` |
| Estado | Classes explícitas (`.is-active`, `.is-loading`), nunca `[class*="..."]` |
| Tema | Um tema (`dark`). `themes/light` **não existe** |
| Comentários | Bloco `// ---` para seções; sem comentário óbvio |
| Unidades | `rem` para tipografia e espaçamento; `px` para borda; `%`/`fr` para layout |
| Z-index | Somente `var(--fc-z-*)`. Valor literal falha o lint |

### 14.3 Encapsulamento e componentes

- Componentes Angular usam `encapsulation: ViewEncapsulation.Emulated` (padrão).
- Estilos específicos de componente ficam no `.scss` do componente e usam tokens.
- Estilos globais apenas para: reset, tipografia base, utilitários, shell.
- **Proibido** `::ng-deep`. Se necessário, a API do componente está errada.
- Toda classe pública de componente começa com `fc-` (design system) ou `p-<feature>-` (página).

### 14.4 Utilitários permitidos (lista fechada)

Apenas estes utilitários existem. Qualquer outro é proibido, para evitar "mini-Tailwind" (defeito comum):

```
.fc-visually-hidden   .fc-truncate        .fc-stack       .fc-cluster
.fc-grid              .fc-sr-only         .fc-mono        .fc-tabular
```

### 14.5 Theme e tokens em runtime

- Tokens são CSS custom properties definidas em `:root` por `themes/_dark.scss`.
- O app não troca de tema. `prefers-color-scheme` é ignorado.
- `prefers-contrast: more` sobrescreve um subconjunto de tokens.
- Densidade: `[data-density="compact"]` no `<html>` ajusta `--fc-row-height` e `--fc-control-height`.

### 14.6 Qualidade de CSS

| Verificação | Ferramenta | Falha o build? |
|---|---|---|
| Hex literal em componente | stylelint `color-no-hex` com allowlist de tokens | sim |
| `!important` | stylelint `declaration-no-important` | sim (exceto 2 arquivos) |
| `@import` | stylelint `at-rule-disallowed-list` | sim |
| `::ng-deep` | stylelint | sim |
| `z-index` literal | stylelint `declaration-property-value-disallowed-list` | sim |
| Ordem de propriedades | stylelint `order/properties-order` | warning |
| Seletores não usados | purgeCSS em relatório | relatório no CI |

---

## 15 ARQUITETURA ANGULAR

### 15.1 Stack e versões

Verificado neste ambiente: **Angular CLI 21.2.10**, Node 24.22.0, npm 11.19.1. O `ng new` atual já entrega `standalone: true`, `strict: true`, `test-runner: vitest` e suporte a `--zoneless`.

| Item | Decisão | Justificativa |
|---|---|---|
| Versão | Angular **21.x** | Versão instalada; suporte a signals, `@if`/`@for`, zoneless |
| Componentes | **Standalone**, sem NgModules | Padrão atual; menos cerimônia |
| Estado | **Signals** para estado local e de feature; `computed` para derivados | Reatividade granular, menos `async pipe` |
| Assíncrono | **RxJS** apenas em HTTP, `debounce`, `switchMap`, `retry` | Signals não substituem operadores de stream |
| Change detection | **Zoneless** (`provideZonelessChangeDetection`) | Remover zone.js; performance e previsibilidade |
| Formulários | **Reactive Forms** tipados (`FormGroup<{...}>`) | Validação síncrona e assíncrona |
| HTTP | `provideHttpClient(withFetch(), withInterceptors([...]))` | Fetch + interceptors funcionais |
| Build | `@angular/build` (esbuild/Vite) | Rápido; suporte a budgets |
| Teste unitário | **Vitest** (padrão no CLI 21) | Já configurado pelo `ng new` |
| Teste E2E | **Playwright** | Necessário para fluxos de ingestão |

**Marcador: RECOMENDAÇÃO com ressalva.** Zoneless é estável no Angular 21 e é a escolha certa, mas exige que **todo** estado assíncrono passe por signals ou `markForCheck`. Se a equipe não dominar isso, o fallback seguro é manter zone.js e documentar. **A decisão precisa ser tomada na Fase 0 e não pode mudar depois.**

### 15.2 Estrutura de diretórios

```
src/
  app/
    core/
      auth/                 // AuthService, guards, token handling
      http/                 // interceptors, error mapper, correlation-id
      config/               // APP_CONFIG injection token, env
      i18n/                 // formatadores pt-BR (não um sistema de i18n)
      telemetry/            // logger, error handler global
      util/
    shared/
      ui/                   // design system: fc-* components
      directives/
      pipes/                // currency-brl, decimal, energy, datetime
      models/               // tipos compartilhados de UI
    layout/
      shell/                // AppShellComponent
      sidebar/
      topbar/
      command-palette/
    features/
      public/               // landing
      overview/
      events/
      sources/
      ingestions/
      prices/
      reconciliation/
      scenarios/
      calculations/
      executions/
      audit/
      settings/
      auth/
    data-access/
      api/                  // clients por domínio (EventsApi, PricesApi…)
      dto/                  // DTOs espelhando a API (snake_case)
      mappers/              // DTO → modelo de domínio (camelCase)
      state/                // stores por feature (signal-based)
    app.routes.ts
    app.config.ts
    app.ts
  styles/
  assets/
  environments/
```

**Responsabilidade de cada pasta (normativa):**

| Pasta | Contém | **Não** contém |
|---|---|---|
| `core/` | Serviços singleton, guards, interceptors, config, error handling | Componentes visuais |
| `shared/ui/` | Componentes do design system, sem dependência de feature | Chamadas HTTP, regra de negócio |
| `shared/pipes/` | Formatação e transformação pura | Estado |
| `layout/` | Estrutura visual do shell | Lógica de domínio |
| `features/*/` | Páginas, componentes de feature, store da feature | Componentes genéricos |
| `data-access/api/` | Um client por domínio, com métodos tipados | Estado de UI |
| `data-access/dto/` | Contratos da API (`interface`, nunca classe) | Lógica |
| `data-access/mappers/` | Conversão DTO↔modelo | Chamadas HTTP |
| `data-access/state/` | Stores com signals por feature | Regra de negócio de cálculo |

**Regra de dependência (verificada por lint arquitetural):**

```
features → data-access → shared → core
features → shared → core
core → (nada de feature)
shared → core
```

Proibido: `shared → features`, `core → features`, `data-access → features`, feature importando outra feature.

### 15.3 Rotas

```ts
// app.routes.ts (esqueleto normativo)
export const routes: Routes = [
  { path: '', loadComponent: () => import('./features/public/public.routes').then(m => m.PUBLIC_ROUTES) },
  { path: 'login', loadComponent: () => import('./features/auth/login').then(m => m.LoginComponent) },
  {
    path: 'app',
    canActivate: [authGuard],
    loadComponent: () => import('./layout/shell/app-shell').then(m => m.AppShellComponent),
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'overview' },
      { path: 'overview', loadChildren: () => import('./features/overview/overview.routes').then(m => m.OVERVIEW_ROUTES) },
      // … demais features
    ],
  },
  { path: '**', loadComponent: () => import('./features/not-found/not-found').then(m => m.NotFoundComponent) },
];
```

Regras: `loadChildren` por feature (nunca eager), `pathMatch: 'full'` nos redirects, títulos via `title` na rota, guards funcionais (`CanActivateFn`), nenhuma lógica em componente de shell.

### 15.4 Interceptors (ordem importa)

| Ordem | Interceptor | Função |
|---|---|---|
| 1 | `correlationIdInterceptor` | Adiciona `X-Correlation-Id` (UUID v4) a toda request; loga no `ErrorHandler` |
| 2 | `authInterceptor` | `withCredentials: true`; em 401 dispara refresh uma vez e re-tenta |
| 3 | `errorMapperInterceptor` | Converte `HttpErrorResponse` em `ApiError` tipado com `code`, `message`, `correlationId`, `status` |
| 4 | `timingInterceptor` | Mede duração; loga > 2s como warning |

**Regra:** nenhum componente trata `HttpErrorResponse` cru. Todos recebem `ApiError`.

### 15.5 Estado

Padrão de store por feature, baseado em signals:

```
estado = signal<ViewState<T>>({ status: 'loading' })
dados  = computed(() => …)
erro   = computed(() => …)
carregar(filtros) → define loading → chama api → define ready/error
```

- `computed` para derivados; nunca `effect` para derivar estado.
- `effect` apenas para sincronizar com `localStorage` e `document.title`.
- Stores são `providedIn: 'root'` **somente** se o estado for global (auth, preferências). Stores de feature são providos na rota para reset automático.
- Sem NgRx na v1. Justificativa: o estado é majoritariamente server-state com filtros; signals + clients resolvem sem a cerimônia do NgRx. **Alternativa considerada e rejeitada:** NgRx com effects para cada lista adicionaria ~40% de código sem benefício mensurável nesta escala.

### 15.6 HTTP e DTOs

- DTOs espelham a API em `snake_case` e vivem em `data-access/dto`.
- Mappers convertem para modelos `camelCase` de domínio.
- **Regra de contrato:** os DTOs são gerados a partir do OpenAPI do FastAPI (`openapi-typescript`) em `npm run gen:api`. Divergência entre DTO e schema quebra o build de types.
- Decimais chegam como **string** e são convertidos para um tipo `Decimal` (wrapper sobre `decimal.js` ou `big.js`) na borda — nunca `Number` para dinheiro.
- Datas: ISO 8601 com offset. A UI formata em `America/Sao_Paulo` sempre, exibindo o fuso no detalhe.

### 15.7 Tratamento de erros

| Camada | Responsabilidade |
|---|---|
| Interceptor | Converter para `ApiError`, anexar `correlationId` |
| Store | Definir estado `error` com `ApiError` |
| Página | Renderizar `fc-error-state` com mensagem por `code` |
| Global | `ErrorHandler` captura exceções não tratadas → `fc-toast` danger + log |
| Boundary | `@if` em `AppShell` com fallback de erro fatal (equivalente ao `AppErrorBoundary`) |

### 15.8 Testes de frontend

| Tipo | Ferramenta | Cobertura mínima |
|---|---|---|
| Unitário de pipe/mapper | Vitest | 100% dos mappers |
| Componente | Vitest + Angular TestBed | Componentes do design system: 1 teste por estado |
| Store | Vitest | Transições loading→ready→error |
| Integração de página | Vitest + `HttpTestingController` | Fluxo principal de cada página |
| E2E | Playwright | 6 fluxos críticos (§26) |
| Acessibilidade | `axe-core` no Playwright | 0 violações `serious`/`critical` nas 6 rotas principais |
| Visual | Playwright screenshot | Apenas landing e shell (não toda página) |

---

## 16 VISUALIZAÇÃO DE DADOS

### 16.1 Biblioteca

**Decisão: Apache ECharts** via `ngx-echarts`.

| Alternativa | Motivo da rejeição |
|---|---|
| Chart.js | Fraco em séries temporais densas e em zoom/brush |
| D3 puro | Custo de implementação alto para 7 tipos de gráfico |
| Highcharts | Licença comercial |
| **ECharts** | **Adotado**: performance em 48–10.000 pontos, `dataZoom`, canvas, acessibilidade via `aria` nativo, tree-shaking |

Importação: módulos ECharts **por tipo** (`LineChart`, `BarChart`, `HeatmapChart`) e `import()` dinâmico por rota. Nunca o bundle completo (economia de ~700KB).

### 16.2 Catálogo de gráficos

| # | Gráfico | Tipo | Eixos | Unidade | Onde |
|---|---|---|---|---|---|
| G1 | Intervalos com restrição por dia | Barras empilhadas | X data, Y contagem | `intervalos` | Overview |
| G2 | Energia restringida por subsistema | Barras horizontais | X subsistema, Y energia | `MWh` | Overview, Eventos |
| G3 | Perfil intradiário do preço | Linhas (48 pts/dia) | X hora, Y preço | `R$/MWh` | Preços, Reconciliação |
| G4 | Evolução do preço por período | Linhas com `dataZoom` | X data, Y preço | `R$/MWh` | Preços |
| G5 | Distribuição por subsistema | Barras agrupadas | X subsistema, Y valor | `MWh` / `R$` | Eventos, Reconciliação |
| G6 | Histórico de reconciliação | Barras empilhadas por veredito | X data, Y contagem | `contagem` | Reconciliação |
| G7 | Comparação de cenários | Barras + tabela | X cenário, Y valor | `R$` | Cenários |
| G8 | Memória de cálculo (waterfall) | Cascata | X etapa, Y valor | `R$` | Cálculos |
| G9 | Cobertura temporal (heatmap) | Heatmap dia×hora | X hora, Y dia | `intervalos` | Ingestões, Eventos |

### 16.3 Anatomia obrigatória de todo gráfico

`fc-chart-card` — nenhum gráfico é renderizado solto:

```
┌────────────────────────────────────────────────────┐
│  Título do gráfico                    [SINTÉTICO]  │  header
│  Unidade: R$/MWh · Período: 01–30/09/2025          │  metadados
├────────────────────────────────────────────────────┤
│                                                    │
│                   [ gráfico ]                      │
│                                                    │
├────────────────────────────────────────────────────┤
│  Fonte: ONS · cmo-semi-horario · v2025-09          │  proveniência
│  Limitação: CMO não é PLD. Média simples por ...   │  limitações
│  [ Ver como tabela ]                                │  alternativa a11y
└────────────────────────────────────────────────────┘
```

**Regra dura:** um gráfico sem unidade, período, fonte e limitação **não pode ser implementado**. Isso é verificado por teste de componente (o DOM deve conter os quatro).

### 16.4 Estados

| Estado | Render |
|---|---|
| `loading` | `fc-skeleton` com a altura exata do gráfico (evita CLS) |
| `empty` | `fc-empty-state no-data` dentro do card, mantendo header e metadados |
| `error` | `fc-empty-state error` + "Tentar novamente" |
| `synthetic` | Badge `SINTÉTICO` no header + fundo do plot `rgba(139,92,246,.04)` + borda tracejada |
| `real` | Badge discreto `REAL` no header |
| `partial` | Badge `PARCIAL` + nota "3 de 4 subsistemas com dados no período" |

### 16.5 Acessibilidade de gráficos

1. Toda série tem `<figcaption>` com resumo: "Energia restringida por subsistema, 1 a 30 de setembro de 2025. Nordeste concentra a maior parte."
2. Toggle "Ver como tabela" troca o canvas por `fc-data-table` com os mesmos dados.
3. ECharts `aria: { enabled: true, decal: { show: true } }` — decal garante distinção sem cor.
4. Navegação por teclado: `tabindex="0"` no canvas, setas percorrem pontos com `aria-live` anunciando valor.
5. Paleta categórica limitada a 4 séries + `decal` para séries 5+.

### 16.6 Regras de honestidade visual

| Proibição | Motivo |
|---|---|
| Eixo Y truncado sem indicação | Distorce magnitude |
| Escala logarítmica sem rótulo explícito | Engana |
| Interpolação de lacunas em série temporal | Inventa dado. **Lacuna é lacuna** — `connectNulls: false` |
| Agregação sem declarar o método | Média ≠ soma ≠ mediana |
| Comparar subsistemas com períodos diferentes no mesmo eixo | Inválido |
| Mostrar valores negativos em barras divergentes sem eixo zero destacado | CMO negativo existe; a UI precisa deixar isso óbvio |
| Meta/anotação sem fonte | Alucinação visual |

---

## 17 ANIMAÇÕES E CARREGAMENTOS — GRID PULSE

### 17.1 Conceito técnico

`Grid Pulse` é uma malha de nós e arestas que **pulsa de forma indeterminada** durante processamento. Ela nunca comunica porcentagem — apenas "algo está acontecendo".

Três variantes:

| Variante | Tamanho | Uso | Ciclo |
|---|---|---|---|
| `GridPulse.inline` | 16×16px | Botão em loading | 1.2s |
| `GridPulse.block` | 64×64px | Card, painel | 2.0s |
| `GridPulse.page` | 240×120px | Tela de execução longa | 2.8s |

**Implementação:** SVG inline com 7–19 nós e arestas; `stroke-dasharray` + `stroke-dashoffset` para o fluxo; opacidade dos nós em `animation-delay` escalonado. Sem canvas (custo), sem GIF (peso), sem Lottie (bundle).

### 17.2 Mensagens contextuais de carregamento

Nunca "Carregando…" genérico quando o contexto é conhecido.

| Contexto | Mensagem |
|---|---|
| Fontes | "Conectando às fontes de dados…" |
| Validação | "Validando integridade dos registros…" |
| Normalização | "Normalizando informações…" |
| Reconciliação | "Verificando compatibilidade entre eventos e preços…" |
| Cálculo | "Preparando a memória de cálculo…" |
| Execuções | "Consultando histórico de execuções…" |
| Auditoria | "Lendo trilha de auditoria…" |
| Exportação | "Gerando arquivo…" |

Estas mensagens são anunciadas em `aria-live="polite"` **uma vez** (não a cada ciclo de animação).

### 17.3 Escala de movimento

| Token | Duração | Uso |
|---|---|---|
| `--fc-dur-instant` | 80ms | Hover, foco |
| `--fc-dur-fast` | 120ms | Botões, chips |
| `--fc-dur-base` | 180ms | Acordeões, tabs |
| `--fc-dur-slow` | 280ms | Drawers, modais |
| `--fc-dur-cinematic` | 640ms | Landing, herói |

**Easings:** `--fc-ease-standard: cubic-bezier(.2,.7,.2,1)` (curva da casa, herdada do MONOLITH), `--fc-ease-enter: cubic-bezier(.16,1,.3,1)`, `--fc-ease-exit: cubic-bezier(.4,0,1,1)`.

### 17.4 Movimento na landing vs. operacional

| Dimensão | Landing | Operacional |
|---|---|---|
| Duração máxima | 640ms | 280ms |
| Parallax | Sim (≤ 8px) | Não |
| Autoplay de mídia | Sim, se permitido | Não aplicável |
| Loop ambiente | Não (exceto malha do herói, 1×) | Não |
| Reveal ao scroll | Sim | Não — conteúdo já visível |
| `GridPulse` | Não | Sim |

**Regra:** nenhuma animação no operacional pode durar mais que 280ms, exceto `GridPulse` (indeterminado por natureza) e skeletons.

### 17.5 Transições de rota

- Operacional: **sem** transição de cortina. Troca imediata com skeleton. Justificativa: usuários operacionais trocam de tela dezenas de vezes por hora; uma cortina de 600ms é hostil.
- Landing → app: fade de 200ms.
- O MONOLITH usa uma cortina em `polygon()` de 520/780ms — bonito, inaceitável aqui.

### 17.6 Reduced motion

```scss
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: .01ms !important;
    scroll-behavior: auto !important;
  }
  .fc-grid-pulse__node { animation: none; opacity: .6; }
  .fc-skeleton { animation: none; background: var(--fc-surface-hover); }
}
```

**Regra de estado final:** em reduced motion, todo elemento que entraria animado aparece **no estado final visível**. É proibido esconder conteúdo esperando animação (o AUREON tem `.reveal` com `opacity: 1` justamente como failsafe — aqui isso é requisito, não acidente).

### 17.7 Proibições

- Nunca animar `width`, `height`, `top`, `left`. Animar `transform` e `opacity`.
- Nunca `animation` infinita em elemento de conteúdo (só em indicador de loading).
- Nunca skeleton por mais de 8s sem mudar para estado de erro com retry.
- Nunca porcentagem de progresso inventada. Se o backend não reporta, é indeterminado.
- Nunca animação que atrase o primeiro clique (z-index de overlay sobreposta durante transição).

--- 

## 18 ARQUITETURA BACKEND

### 18.1 Decisão estrutural

**Monólito modular** em Python 3.12 / FastAPI. Justificativa contra microserviços: um único time, um único deploy, transações que atravessam ingestão → reconciliação → cálculo. Microserviços introduziriam consistência eventual exatamente onde o produto promete determinismo.

```
backend/
  pyproject.toml
  alembic.ini
  alembic/versions/
  app/
    main.py
    core/
      config.py            # Settings (pydantic-settings), 12-factor
      security.py          # hash de senha, JWT, RBAC
      db.py                # engine, session factory, Base
      errors.py            # AppError hierarchy + handlers
      logging.py           # structured JSON logs, correlation id
      pagination.py        # Page[T], cursor helpers
      decimal_utils.py     # DecimalContext, quantize helpers
    domain/                # REGRAS PURAS — sem FastAPI, sem SQLAlchemy
      enums.py
      models.py            # dataclasses frozen
      calculation.py       # motor determinístico
      reconciliation.py    # regras de evidência
      normalization.py     # MWmed → MWh, mapeamentos
      validation.py        # invariantes de domínio
      errors.py
    application/           # casos de uso
      ingestions/
      events/
      prices/
      reconciliations/
      scenarios/
      calculations/
      audit/
    api/
      deps.py
      v1/
        router.py
        sources.py events.py ingestions.py prices.py
        reconciliations.py scenarios.py calculations.py
        executions.py audit.py overview.py me.py search.py
      schemas/             # Pydantic v2 (request/response)
    infrastructure/
      db/
        models.py          # SQLAlchemy 2.0 ORM
        repositories/
      connectors/
        ons_ckan.py        # catálogo + download de recursos
        ons_mcp.py         # opcional: consulta via MCP (DuckDB)
        ccee.py            # STUB não validado
      storage/
        artifacts.py       # S3/MinIO ou filesystem local
      mail/
      cache/
    audit/
      service.py           # hash chain
      middleware.py
  tests/
    unit/ integration/ e2e/
    fixtures/              # CSVs reais pequenos da ONS
```

**Regra de dependência:** `api → application → domain`; `infrastructure` implementa portas definidas em `application`. **`domain` não importa nada de `fastapi`, `sqlalchemy` ou `pydantic`.** Um teste de arquitetura (`import-linter`) falha o build se violar.

### 18.2 Domínio — correções obrigatórias sobre a fundação

A fundação tem quatro defeitos que precisam ser corrigidos **antes** de qualquer feature.

**Correção 1 — preço pode ser negativo.**

```python
# ANTES (estrutura/models.py:52-54) — INCORRETO
def __post_init__(self):
    if self.preco is not None and self.preco < 0:
        raise ValueError("preco nao pode ser negativo")

# DEPOIS — CORRETO
def __post_init__(self):
    # CMO pode ser negativo (excesso de geração / restrição de transmissão).
    # Verificado: 271 de 69.696 intervalos em 2025, mínimo -39,24 R$/MWh.
    if self.preco is not None and not self.preco.is_finite():
        raise ValueError("preco deve ser finito")
```

E no schema SQL: **remover** `CHECK (preco IS NULL OR preco >= 0)`.

**Correção 2 — energia não pode ser negativa, mas o cálculo tolera zero.** `energia_restringida >= 0` permanece. Adicionar `CHECK (energia_restringida IS NULL OR energia_restringida <= 1e9)` como sanidade.

**Correção 3 — `EventoCalculo` precisa de invariante de status.**

```python
if self.status == CalculationStatus.CALCULATED and self.valor_referencia is None:
    raise ValueError("CALCULATED exige valor_referencia")
if self.status == CalculationStatus.INSUFFICIENT_DATA and self.valor_referencia is not None:
    raise ValueError("INSUFFICIENT_DATA nao pode ter valor")
```

**Correção 4 — associação ganha evidência.** `AssociacaoEventoPreco` recebe `veredito: AssociationVerdict`, `confianca: Confidence`, `regra_versao: str` e uma coleção de `EvidenciaAssociacao`.

**Novos enums de domínio:**

```python
class AssociationVerdict(str, Enum):
    ASSOCIATED = "ASSOCIATED"
    NO_MATCH = "NO_MATCH"
    INCOMPATIBLE = "INCOMPATIBLE"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
    SYNTHETIC = "SYNTHETIC"

class Confidence(str, Enum):
    HIGH = "HIGH"       # todas as evidências obrigatórias PASS
    MEDIUM = "MEDIUM"   # todas PASS, mas com WARN
    LOW = "LOW"         # evidência opcional FAIL

class EvidenceType(str, Enum):
    IDENTIFIER = "IDENTIFIER"
    PERIOD = "PERIOD"
    UNIT = "UNIT"
    SEMANTICS = "SEMANTICS"
    DATA = "DATA"

class EvidenceResult(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"

class PriceKind(str, Enum):
    CMO = "CMO"        # Custo Marginal de Operação (ONS)
    PLD = "PLD"        # Preço de Liquidação das Diferenças (CCEE) — não validado
    OTHER = "OTHER"

class RestrictionReason(str, Enum):
    REL = "REL"   # indisponibilidade externa (elétrica)
    CNF = "CNF"   # requisito de confiabilidade
    ENE = "ENE"   # razão energética
    PAR = "PAR"   # parecer de acesso
    UNKNOWN = "UNKNOWN"
```

**Preservação:** os enums `DataOrigin`, `CalculationStatus`, `EnergyUnit`, `PriceUnit`, `CurrencyUnit` da fundação são mantidos **sem alteração**. `AssociationVerdict` é novo e não conflita.

### 18.3 Motor de cálculo — especificação determinística

**Contexto decimal:** `getcontext().prec = 28`; `QUANTUM_RESULTADO = Decimal("0.01")`; `ROUND_HALF_UP`.

**Fórmulas normativas:**

```
energia_mwh        = Σ_i (potencia_mwmed_i × duracao_horas_i)
valor_referencia   = quantize(energia_mwh × preco_brl_mwh, 0.01, HALF_UP)
valor_alocado      = quantize(valor_referencia × percentual / 100, 0.01, HALF_UP)
```

**Regra da energia (correção C6):** a energia **não** é `campo × 0,5` por decreto. É a soma de integrais retangulares onde `duracao_horas` vem do intervalo real (`fim - inicio` em horas, como `Decimal`). Para intervalo de 30 min, `duracao_horas = Decimal("0.5")`. Isso torna o motor correto se a ONS mudar a granularidade para 15 min ou horária.

**Regra do GNRa (correção C7):** existem duas grandezas distintas e o sistema não as confunde.

| Grandeza | Definição | Uso |
|---|---|---|
| `gnra_fonte` | `val_geracaonaorealizadaapurada` publicado pela ONS | **Valor autoritativo** para relatório |
| `gnra_calculada` | `max(val_geracaoreferencia − val_geracao, 0)` | Usada **apenas** para reconstrução e diagnóstico de divergência |

Verificado: `gnra_fonte == gnra_calculada` em 31.905 de 31.905 linhas (2025-09-01 a 07). Ainda assim, o sistema grava as duas e registra `divergencia_gnra` quando diferem por mais de `0.01` MWh. Se divergirem, o dado **não** é descartado; é marcado com diagnóstico `GNR_DIVERGENTE`.

**Versão de regras:** constante `RULES_VERSION = "2026.1"`. Toda execução grava a versão. Alterar fórmula exige nova versão e um teste de regressão que reproduz um resultado histórico conhecido.

**Testes obrigatórios do motor (herdados + ampliados):**

| Teste | Entrada | Esperado |
|---|---|---|
| Precisão | `10.5 × 120.25` | `1262.63` (existente, preservar) |
| Arredondamento | `0.333 × 3.333 = 1.109889` | `1.11` (existente) |
| Alocação | `1000.00 × 25%` | `250.00` (existente) |
| Percentual inválido | `101` | `ValueError` (existente) |
| Dados ausentes | `None` | `ValueError` / `INSUFFICIENT_DATA` (existente) |
| **Preço negativo aceito** | `10 × -39.24` | `-392.40` — **novo, corrige a fundação** |
| **Energia por duração** | 2 intervalos de 30min `100 MWmed` | `100.0 MWh` (não `100 × 0.5 × 2` cego) |
| **Zero energia** | `0 × 100` | `0.00` com status `CALCULATED` (não erro) |
| **Quantum exato** | `0.005` | `0.01` (HALF_UP) |
| **Negativo HALF_UP** | `-0.005` | `-0.01` (documentar comportamento) |
| **Reprodutibilidade** | mesma entrada 2× | resultados idênticos (existente) |
| **Insuficiente** | sem preço | `INSUFFICIENT_DATA` (existente) |

### 18.4 Motor de reconciliação — cinco regras

Determinístico, sem heurística probabilística.

| Regra | Verifica | Obrigatória | Produz |
|---|---|---|---|
| **R1 — Identificador** | `evento.id_subsistema == preco.id_subsistema` (comparação por **código**, `N`/`NE`/`S`/`SE`) | Sim | `EvidenceType.IDENTIFIER` |
| **R2 — Período** | `evento.inicio == preco.inicio AND evento.fim == preco.fim` (igualdade exata do intervalo semi-horário) | Sim | `EvidenceType.PERIOD` |
| **R3 — Unidade** | `evento.unidade_energia == MWH AND preco.unidade_preco == BRL_PER_MWH` | Sim | `EvidenceType.UNIT` |
| **R4 — Semântica** | `preco.tipo == CMO` (ou o tipo declarado na configuração da reconciliação) | Sim | `EvidenceType.SEMANTICS` |
| **R5 — Dados** | `energia_restringida IS NOT NULL AND preco IS NOT NULL AND energia > 0` | Sim | `EvidenceType.DATA` |

**Algoritmo de veredito:**

```
para cada evento:
    candidatos = preços onde mesmo id_subsistema e mesmo intervalo
    se evento.origem == SYNTHETIC ou algum candidato é SYNTHETIC:
        veredito = SYNTHETIC
    senão se energia IS NULL ou preço IS NULL:
        veredito = INSUFFICIENT_INFORMATION
    senão se não existe candidato:
        veredito = NO_MATCH
    senão se algum candidato falha R3/R4:
        veredito = INCOMPATIBLE
    senão:
        veredito = ASSOCIATED, confiança = HIGH
        se existe preço negativo: confiança = MEDIUM + evidência WARN
```

**Proibições explícitas (testadas):**
- Nunca associar eventos do mesmo subsistema com intervalos apenas sobrepostos.
- Nunca associar quando o subsistema só coincide por **nome** (a ONS grava `Sudeste/Centro-Oeste` no constrained-off e `SUDESTE` no CMO). A comparação é sempre por `id_subsistema`.
- Nunca escolher "o preço mais próximo no tempo". Não existe essa regra.
- Nunca produzir `ASSOCIATED` com qualquer evidência obrigatória em `FAIL`.

**Testes obrigatórios da reconciliação:** um por veredito, mais um teste de que um evento de `Sudeste/Centro-Oeste` casa com `SE`, mais um teste de que dois preços no mesmo intervalo resultam em `INCOMPATIBLE` (ambiguidade) e não em escolha arbitrária.

### 18.5 Conectores de dados

**ONS — conector primário (CONFIRMADO e funcional).**

| Item | Valor verificado |
|---|---|
| Catálogo | `https://dados.ons.org.br/api/3/action/package_show?id=<dataset>` (CKAN) |
| Arquivos | `https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/<prefixo>/<ARQUIVO>_<AAAA>_<MM>.{csv,parquet,xlsx}` |
| Eólico | prefixo `restricao_coff_eolica_tm`, arquivo `RESTRICAO_COFF_EOLICA_YYYY_MM` |
| Detalhe por usina | prefixo `restricao_coff_eolica_detail_tm`, `RESTRICAO_COFF_EOLICA_DETAIL_YYYY_MM` |
| Fotovoltaico | prefixo `restricao_coff_fotovoltaica_tm` |
| CMO | prefixo `cmo_tm`, dataset lógico `cmo-semi-horario` |
| Formato CSV | **separador `;`**, UTF-8, cabeçalho na primeira linha |
| Tipos | `val_cmo` é **VARCHAR** — exige cast; `din_instante` é `TIMESTAMP` |
| Volume | ~49 MB por mês (CSV eólico) — **Parquet é preferível** |

**Campos do evento (verificados no dicionário e no CSV real):**

```
id_subsistema, nom_subsistema, id_estado, nom_estado, nom_usina, id_ons, ceg,
din_instante, val_geracao, val_geracaolimitada, val_disponibilidade,
val_geracaoreferencia, val_geracaoreferenciafinal, cod_razaorestricao,
cod_origemrestricao, dsc_restricao, id_pontoconexao, nom_pontoconexao,
nom_agenteoperador, val_geracaonaorealizadaapurada,
num_minutos_rel, num_minutos_cnf, num_minutos_ene, num_minutos_restricao
```

**Campos do preço:** `id_subsistema, nom_subsistema, din_instante, val_cmo`.

**Mapeamento de tipos (normativo):**

| Origem | Destino | Regra |
|---|---|---|
| `val_geracao` (MWmed) | `potencia_geracao_mwmed` `NUMERIC(20,6)` | direto |
| `val_geracaoreferencia` | `potencia_referencia_mwmed` | direto |
| `val_geracaolimitada` | `potencia_limitada_mwmed` | direto; `NULL` = sem limitação |
| `val_geracaonaorealizadaapurada` | `gnra_fonte_mwh` | direto (já é MWmed → MWh pelo intervalo) |
| `din_instante` | `inicio`; `fim = inicio + 30min` | **o CSV não traz fim**; é derivado da granularidade declarada |
| `cod_razaorestricao` | `motivo` enum | `REL/CNF/ENE/PAR`, desconhecido → `UNKNOWN` + diagnóstico |
| `id_subsistema` | `subsistema_codigo` | `N/NE/S/SE` |
| `ceg` | `ceg` | `"-"` → `NULL` (conjuntos não têm CEG) |
| `val_cmo` (VARCHAR) | `preco` `NUMERIC(20,6)` | `TRY_CAST`; falha → diagnóstico `PRICE_PARSE_ERROR` |

**CCEE — conector STUB (NÃO VALIDADO).** Tentativas registradas: `www.ccee.org.br` → **403**; `dadosabertos.ccee.org.br` → **403**; `pld.ccee.org.br` → **DNS inexistente**. Decisão: `CCEEConnector` existe como interface com `disponivel = False`, retorna `SourceNotValidated`. **Não** é dependência de nenhuma página nem da demonstração. A UI mostra "Não validada".

**MCP do ONS — conector opcional.** `https://mcp.dados.tiago.ons.org.br/` (Streamable HTTP, sem auth) expõe `listar_datasets`, `buscar_dataset`, `descrever_dataset`, `executar_sql` (DuckDB read-only sobre S3). **Uso recomendado:** prospecção e validação de esquema em desenvolvimento, e um modo "consulta federada" opcional. **Não** usar como caminho de ingestão de produção: (a) não há SLA, (b) a paginação limita resultados, (c) a ingestão precisa do artefato bruto preservado para auditoria — o MCP não entrega o arquivo. A ingestão de produção baixa o Parquet/CSV diretamente.

### 18.6 Pipeline de ingestão

```
1. RESOLVER    → descobre recursos do mês no catálogo CKAN
2. BAIXAR      → streaming para storage; calcula SHA-256 durante o download
3. DEDUPLICAR  → se hash já existe e modo=idempotente: encerra com DUPLICATE (sucesso, 0 registros)
4. PRESERVAR   → grava artefato bruto imutável + metadados (url, tamanho, etag, hash, coletado_em)
5. LER         → Parquet via pyarrow (ou CSV com sep=';')
6. VALIDAR     → schema, tipos, intervalos, valores; gera DiagnosticoValidacao
7. NORMALIZAR  → MWmed→MWh, códigos, enums, fim derivado
8. UPSERT      → grava RegistroEvento/ObservacaoPreco com chave natural
9. AUDITAR     → registra a execução e o artefato
```

**Chave natural (idempotência de linha):** `(fonte_id, dataset, id_ons|subsistema, din_instante)`. Um `UNIQUE INDEX` garante que reingestão do mesmo mês não duplica. Republicações **atualizam** a linha e incrementam `versao_registro`, preservando `versao_anterior` e `hash_anterior`.

**Modos de ingestão:**

| Modo | Comportamento |
|---|---|
| `idempotent` (padrão) | Se o hash do artefato já foi ingerido, retorna `DUPLICATE` sem reprocessar |
| `reprocess` | Processa mesmo com hash idêntico; cria nova execução vinculada |
| `force` (admin) | Ignora hash e chave natural; usado apenas em correção de dados, sempre auditado |

**Retry e backoff:** 3 tentativas com backoff exponencial (`2s, 8s, 30s`) em erros `5xx`/timeout. Erros `4xx` não são retentados. Timeout de download: 15 min para Parquet mensal.

**Isolamento real/sintético:** `origem` é coluna obrigatória em todas as tabelas de dados. O gerador sintético usa `fonte_id = 'SYNTH-DEMO'` e `origem = SYNTHETIC`. Consultas padrão filtram `origem = 'REAL'`. Nenhum veredito `ASSOCIATED` cruza origens.

### 18.7 Observabilidade

| Item | Especificação |
|---|---|
| Logs | JSON estruturado (`timestamp`, `level`, `correlation_id`, `execution_id`, `module`, `message`, `duration_ms`) |
| Correlation ID | Gerado no frontend por request, propagado por header, gravado em log e resposta de erro |
| Health | `GET /health` (liveness) e `GET /health/ready` (DB + storage + conectores com timeout de 2s) |
| Métricas | `/metrics` Prometheus: contadores de ingestão, histograma de duração de execução, gauge de registros pendentes |
| Erros | `Sentry` opcional via DSN; sem DSN, log estruturado apenas |
| Tracing | OpenTelemetry opcional; span por caso de uso, não por função |

---

## 19 MODELAGEM DO BANCO DE DADOS

### 19.1 Decisões gerais

| Decisão | Escolha | Justificativa |
|---|---|---|
| SGBD | **PostgreSQL 16** | `NUMERIC` exato, JSONB, índices parciais, `BRIN` para séries temporais |
| ORM | SQLAlchemy 2.0 declarativo (`Mapped[...]`) | Tipagem, já usado no VERZEL com sucesso |
| Migrations | **Alembic**, uma revisão por mudança lógica | Rastreabilidade |
| Chaves | `UUID v7` para PKs de execução/ingestão (ordenável); `VARCHAR` natural para entidades de referência | v7 mantém localidade de índice |
| Dinheiro | `NUMERIC(20,6)` para preço e energia; `NUMERIC(20,2)` para resultado monetário | Precisão explícita |
| Timestamps | `TIMESTAMPTZ` sempre; conversão para `America/Sao_Paulo` na apresentação | Nunca `TIMESTAMP` sem fuso |
| Particionamento | `registro_evento` e `observacao_preco` particionadas por `RANGE (inicio)` mensal | Volume semi-horário |
| Retenção | Dados: 5 anos. Logs de execução: 90 dias. Auditoria: permanente | Regra explícita |

**Decisão sobre reconstrução:** o `schema.sql` da fundação tem 6 tabelas corretas. **Não reconstruir do zero** — evoluir com migration. As 6 tabelas são renomeadas para o padrão final e recebem colunas novas.

### 19.2 Entidades preservadas (evolução da fundação)

**`fonte_base`** → `source`

| Coluna | Tipo | Notas |
|---|---|---|
| `id` | `VARCHAR(64)` PK | era `fonte_id` |
| `nome` | `VARCHAR(120)` | |
| `tipo` | `VARCHAR(20)` | `CKAN`, `API`, `FILE`, `MCP` (novo) |
| `url` | `TEXT` | |
| `versao` | `VARCHAR(32)` | versão do conector |
| `data_coleta` | `TIMESTAMPTZ` | |
| `origem` | `VARCHAR(12)` | `REAL`/`SYNTHETIC` |
| `disponivel` | `BOOLEAN` | novo — `false` para CCEE |
| `ultima_coleta_em` | `TIMESTAMPTZ` | novo |

**`registro_evento`** → `event`

| Coluna | Tipo | Notas |
|---|---|---|
| `id` | `UUID` PK | interno |
| `evento_id` | `VARCHAR(64)` | chave natural exposta: `ONS:<id_ons>:<din_instante>` |
| `source_id` | `VARCHAR(64)` FK | |
| `subsistema_codigo` | `CHAR(2)` | `N/NE/S/SE` — **coluna de join** |
| `subsistema_nome` | `VARCHAR(40)` | preservado como veio |
| `estado_sigla` | `CHAR(2)` | |
| `usina_nome` | `VARCHAR(160)` | `nom_usina` |
| `ons_id` | `VARCHAR(32)` | `id_ons` |
| `ceg` | `VARCHAR(32)` NULL | `"-"` vira `NULL` |
| `ponto_conexao_id` | `VARCHAR(64)` | |
| `agente_operador` | `VARCHAR(120)` | |
| `inicio` | `TIMESTAMPTZ` | `din_instante` |
| `fim` | `TIMESTAMPTZ` | derivado `+30min` |
| `duracao_horas` | `NUMERIC(6,4)` | **explícito**, base do cálculo |
| `potencia_geracao_mwmed` | `NUMERIC(20,6)` | |
| `potencia_limitada_mwmed` | `NUMERIC(20,6)` NULL | |
| `potencia_disponibilidade_mwmed` | `NUMERIC(20,6)` | |
| `potencia_referencia_mwmed` | `NUMERIC(20,6)` | |
| `potencia_referencia_final_mwmed` | `NUMERIC(20,6)` NULL | |
| `energia_restringida_mwh` | `NUMERIC(20,6)` NULL | **normalizado**; `CHECK >= 0` |
| `gnra_fonte_mwh` | `NUMERIC(20,6)` NULL | valor autoritativo da ONS |
| `gnra_calculada_mwh` | `NUMERIC(20,6)` NULL | reconstrução para diagnóstico |
| `motivo` | `VARCHAR(8)` | `REL/CNF/ENE/PAR/UNKNOWN` |
| `origem_restricao` | `VARCHAR(8)` | `LOC`/`SIS` |
| `descricao_restricao` | `TEXT` | |
| `minutos_rel` / `_cnf` / `_ene` / `_total` | `SMALLINT` | |
| `origem` | `VARCHAR(12)` | `REAL`/`SYNTHETIC` |
| `versao_registro` | `INTEGER` | inicia em 1, incrementa em republicação |
| `hash_artefato` | `CHAR(64)` | SHA-256 do arquivo de origem |
| `ingestion_id` | `UUID` FK | |
| `criado_em`, `atualizado_em` | `TIMESTAMPTZ` | |

**Constraints:**
```sql
CHECK (fim > inicio)
CHECK (duracao_horas > 0)
CHECK (energia_restringida_mwh IS NULL OR energia_restringida_mwh >= 0)
CHECK (subsistema_codigo IN ('N','NE','S','SE'))
CHECK (motivo IN ('REL','CNF','ENE','PAR','UNKNOWN'))
UNIQUE (source_id, ons_id, inicio)
```

**`observacao_preco`** → `price_observation`

| Coluna | Tipo | Notas |
|---|---|---|
| `id` | `UUID` PK | |
| `observacao_id` | `VARCHAR(64)` | `ONS:CMO:<subsistema>:<din_instante>` |
| `source_id` | `VARCHAR(64)` FK | |
| `subsistema_codigo` | `CHAR(2)` | |
| `tipo_preco` | `VARCHAR(8)` | **`CMO`/`PLD`/`OTHER`** (novo) |
| `inicio` / `fim` | `TIMESTAMPTZ` | |
| `duracao_horas` | `NUMERIC(6,4)` | |
| `preco` | `NUMERIC(20,6)` NULL | **sem `CHECK >= 0`** |
| `valor_bruto` | `TEXT` | `val_cmo` como veio (VARCHAR) |
| `unidade_preco` | `VARCHAR(16)` | `BRL/MWh` |
| `origem` | `VARCHAR(12)` | |
| `versao_registro` | `INTEGER` | |
| `hash_artefato` | `CHAR(64)` | |
| `ingestion_id` | `UUID` FK | |

**Constraints:** `UNIQUE (source_id, subsistema_codigo, tipo_preco, inicio)`; `CHECK (fim > inicio)`; **nenhum check de sinal**.

**`associacao_evento_preco`** → `reconciliation`

| Coluna | Tipo | Notas |
|---|---|---|
| `id` | `UUID` PK | |
| `associacao_id` | `VARCHAR(64)` | `REC:<evento_id>:<observacao_id>` |
| `event_id` | `UUID` FK | |
| `price_observation_id` | `UUID` FK | |
| `veredito` | `VARCHAR(28)` | enum `AssociationVerdict` |
| `confianca` | `VARCHAR(8)` | `HIGH/MEDIUM/LOW` |
| `regra_aplicada` | `VARCHAR(8)` | `R1..R5` ou `R1-R5` |
| `regra_versao` | `VARCHAR(16)` | |
| `origem` | `VARCHAR(12)` | |
| `execution_id` | `UUID` FK | |
| `justificativa` | `TEXT` | frase gerada pelo motor |
| `criado_em` | `TIMESTAMPTZ` | |

**Constraint:** `UNIQUE (event_id, price_observation_id, regra_versao)`.

**`evidencia_associacao`** (NOVA — obrigatória para "explicar por quê")

| Coluna | Tipo |
|---|---|
| `id` | `UUID` PK |
| `reconciliation_id` | `UUID` FK, `ON DELETE CASCADE` |
| `tipo` | `VARCHAR(16)` — `IDENTIFIER/PERIOD/UNIT/SEMANTICS/DATA` |
| `resultado` | `VARCHAR(8)` — `PASS/FAIL/WARN` |
| `obrigatoria` | `BOOLEAN` |
| `campo_evento` | `VARCHAR(64)` |
| `valor_evento` | `TEXT` |
| `campo_preco` | `VARCHAR(64)` |
| `valor_preco` | `TEXT` |
| `mensagem` | `TEXT` |
| `ordem` | `SMALLINT` |

**`premissa_cenario`** → `scenario` (com snapshot imutável)

| Coluna | Tipo | Notas |
|---|---|---|
| `id` | `UUID` PK | |
| `nome` | `VARCHAR(80)` | |
| `descricao` | `TEXT` NULL | |
| `reconciliation_id` | `UUID` FK | associação de referência |
| `percentual_alocado` | `NUMERIC(7,4)` | `CHECK BETWEEN 0 AND 100` |
| **`snapshot_energia_mwh`** | `NUMERIC(20,6)` | **novo — imutável** |
| **`snapshot_preco`** | `NUMERIC(20,6)` | **novo — imutável** |
| **`snapshot_valor_referencia`** | `NUMERIC(20,2)` | **novo** |
| **`snapshot_evento_versao`** | `INTEGER` | |
| **`snapshot_preco_versao`** | `INTEGER` | |
| **`snapshot_em`** | `TIMESTAMPTZ` | |
| `origem` | `VARCHAR(12)` | |
| `criado_por` | `UUID` FK `user` | **novo** |
| `criado_em` | `TIMESTAMPTZ` | |

**Regra:** o snapshot é gravado na criação e **nunca atualizado**. `PATCH` só altera `nome`, `descricao`. Alterar o percentual cria uma **nova versão** do cenário (`scenario_version`).

**`execucao_calculo`** → `calculation` (mantém nome e adiciona `execution_id`) e `calculation_memory`.

**`calculation`:**

| Coluna | Tipo |
|---|---|
| `id` | `UUID` PK |
| `execucao_id` | `VARCHAR(64)` |
| `event_id` | `UUID` FK |
| `reconciliation_id` | `UUID` FK NULL |
| `scenario_id` | `UUID` FK NULL |
| `status` | `VARCHAR(28)` — `CalculationStatus` |
| `valor_referencia` | `NUMERIC(20,2)` NULL |
| `valor_alocado` | `NUMERIC(20,2)` NULL |
| `unidade_resultado` | `VARCHAR(8)` |
| `origem` | `VARCHAR(12)` |
| `versao_regras` | `VARCHAR(16)` |
| `criado_em` | `TIMESTAMPTZ` |

**`calculation_memory`** (JSONB + colunas consultáveis):

| Coluna | Tipo |
|---|---|
| `id` | `UUID` PK |
| `calculation_id` | `UUID` FK unique |
| `formula` | `TEXT` |
| `entradas` | `JSONB` |
| `intermediarios` | `JSONB` |
| `unidades` | `JSONB` |
| `fontes` | `JSONB` |
| `limitacoes` | `JSONB` |
| `versao_regras` | `VARCHAR(16)` |
| `hash_memoria` | `CHAR(64)` — hash do JSON canônico |

**`hash_memoria` permite provar que a memória não foi alterada.**

### 19.3 Entidades novas

**`user`** — `id UUID`, `email CITEXT UNIQUE`, `nome`, `senha_hash` (Argon2), `role` (`ADMIN/ANALYST/AUDITOR/VIEWER`), `ativo`, `criado_em`, `ultimo_login_em`.

**`source_version`** — `id`, `source_id`, `versao`, `schema_hash`, `campos` (JSONB), `criado_em`. Detecta mudança de esquema da ONS.

**`ingestion`** — `id UUID v7`, `source_id`, `dataset`, `periodo_inicio`, `periodo_fim`, `modo` (`idempotent/reprocess/force`), `estado`, `artefato_id`, `execution_id`, `registros_lidos`, `validos`, `rejeitados`, `duplicados`, `iniciado_em`, `concluido_em`, `duracao_ms`, `mensagem`, `criado_por`.

**`raw_artifact`** — `id`, `ingestion_id`, `nome_arquivo`, `url_origem`, `tamanho_bytes`, `hash_sha256 CHAR(64) UNIQUE`, `content_type`, `storage_key`, `coletado_em`, `etag`, `last_modified_origem`. **Imutável** (sem `UPDATE`, sem `DELETE` enquanto houver referência).

**`validation_diagnostic`** — `id`, `ingestion_id`, `entidade` (`EVENT/PRICE`), `linha` (int), `campo`, `codigo` (`PRICE_PARSE_ERROR`, `MISSING_REQUIRED`, `INVALID_UNIT`, `GNR_DIVERGENTE`, `UNKNOWN_REASON`…), `severidade` (`ERROR/WARNING/INFO`), `mensagem`, `valor_bruto`.

**`execution`** — `id UUID v7`, `tipo` (`INGESTION/RECONCILIATION/CALCULATION/EXPORT`), `estado` (`QUEUED/RUNNING/COMPLETED/FAILED/CANCELLED`), `iniciado_em`, `concluido_em`, `duracao_ms`, `correlation_id`, `criado_por`, `parametros JSONB`, `resultado JSONB`, `erro TEXT`, `reprocessavel BOOLEAN`.

**`audit_event`** — `id UUID v7`, `ocorrido_em`, `user_id` NULL, `acao` (`CREATE/UPDATE/DELETE/RUN/LOGIN/EXPORT`), `entidade_tipo`, `entidade_id`, `antes JSONB`, `depois JSONB`, `execution_id`, `ip` `INET`, `user_agent`, `hash_anterior CHAR(64)`, `hash_atual CHAR(64)`. **Append-only** via trigger que rejeita `UPDATE`/`DELETE`.

**`reconciliation_run`** — `id`, `execution_id`, `escopo` JSONB (período, subsistema, fonte), `regra_versao`, `eventos_avaliados`, `associados`, `sem_correspondencia`, `incompativeis`, `insuficientes`, `sinteticos`, `duracao_ms`.

### 19.4 Índices

```sql
-- Séries temporais (consultas por período + subsistema são o caso dominante)
CREATE INDEX ix_event_inicio_brin ON event USING BRIN (inicio);
CREATE INDEX ix_event_subsistema_inicio ON event (subsistema_codigo, inicio DESC);
CREATE INDEX ix_event_ons_inicio ON event (ons_id, inicio DESC);
CREATE INDEX ix_event_motivo ON event (motivo) WHERE energia_restringida_mwh > 0;

CREATE INDEX ix_price_subsistema_inicio ON price_observation (subsistema_codigo, tipo_preco, inicio DESC);
CREATE INDEX ix_price_inicio_brin ON price_observation USING BRIN (inicio);

-- Reconciliação
CREATE INDEX ix_recon_veredito ON reconciliation (veredito);
CREATE INDEX ix_recon_execution ON reconciliation (execution_id);
CREATE INDEX ix_evidence_recon ON evidence_association (reconciliation_id, ordem);

-- Auditoria (consulta por período e por entidade)
CREATE INDEX ix_audit_ocorrido ON audit_event (ocorrido_em DESC);
CREATE INDEX ix_audit_entidade ON audit_event (entidade_tipo, entidade_id);

-- Paginação por cursor (keyset) — evita OFFSET profundo
CREATE INDEX ix_event_keyset ON event (inicio DESC, id);
```

**Regra de paginação:** listas usam **keyset** (`WHERE (inicio, id) < (:cursor_inicio, :cursor_id)`) em vez de `OFFSET`, porque com 10⁷ de linhas `OFFSET 500000` é inaceitável. `page`/`pageSize` são aceitos na API por compatibilidade, mas o backend traduz para keyset quando possível.

### 19.5 Migrations e seed

Ordem de migrations:

1. `0001_initial_foundation` — as 6 tabelas da fundação com nomes originais
2. `0002_rename_and_extend` — renomeia, adiciona colunas do §19.2
3. `0003_remove_negative_price_check` — **corrige C1**
4. `0004_evidence_and_snapshot` — `evidence_association`, colunas de snapshot
5. `0005_identity_and_audit` — `user`, `audit_event`, hash chain
6. `0006_ingestion_and_artifact` — `ingestion`, `raw_artifact`, `validation_diagnostic`, `execution`
7. `0007_partitioning` — particiona `event` e `price_observation` por mês
8. `0008_indexes` — índices do §19.4
9. `0009_seed_reference_data` — fontes ONS/CCEE/SYNTH-DEMO

**Seed de demonstração:** script `python -m app.cli seed-demo` cria:
- 30 dias de eventos sintéticos (NE e S), ~2.000 linhas, `origem=SYNTHETIC`, `fonte_id=SYNTH-DEMO`
- 30 dias de CMO sintético nos 4 subsistemas
- 1 associação sintética + 1 cenário + 1 cálculo
- **Nunca** marca sintético como real; a UI mostra o selo.

---

## 20 API

### 20.1 Convenções

| Item | Decisão |
|---|---|
| Base | `/api/v1` |
| Formato | JSON; `Content-Type: application/json; charset=utf-8` |
| Decimais | **strings** (`"194.820000"`), nunca float. Campo `*_decimal` é string |
| Datas | ISO 8601 com offset (`"2025-09-01T01:30:00-03:00"`) |
| IDs | strings opacas |
| Paginação | `Page<T>`: `{ items, page, pageSize, total, totalPages, hasNext, nextCursor }` |
| Erros | envelope único (§20.3) |
| Idempotência | `Idempotency-Key` em `POST` de execução; TTL 24h |
| Versionamento | Prefixo de path; breaking change exige `/v2` |
| Rate limit | 100 req/min por usuário; 10 execuções/min |
| CORS | Origem explícita do frontend; `credentials: true` |
| Auth | Cookie `HttpOnly` `fc_session` + `SameSite=Lax`; `Authorization: Bearer` para clientes de API |

### 20.2 Endpoints

**Sources**

| Método | Path | Objetivo | Auth |
|---|---|---|---|
| GET | `/sources` | lista fontes com estado | VIEWER |
| GET | `/sources/{id}` | detalhe + contadores | VIEWER |
| GET | `/sources/{id}/versions` | histórico de esquema | VIEWER |
| GET | `/sources/status` | estado agregado para topbar | VIEWER |
| POST | `/sources/{id}/test` | testa conectividade real | ADMIN |

**Ingestions**

| Método | Path | Objetivo | Notas |
|---|---|---|---|
| GET | `/ingestions` | lista | filtros `source_id, estado, de, ate` |
| POST | `/ingestions` | cria execução | `202` + `executionId`; `Idempotency-Key` |
| GET | `/ingestions/{id}` | detalhe + progresso | `progresso` só se determinado |
| GET | `/ingestions/{id}/logs` | logs incrementais | `?after=<seq>` long-poll 25s |
| GET | `/ingestions/{id}/errors` | rejeições | paginado |
| GET | `/ingestions/{id}/artifact` | metadados do artefato | — |
| GET | `/ingestions/{id}/artifact/download` | stream do original | `application/octet-stream` |
| POST | `/ingestions/{id}/retry` | cria nova ingestão vinculada | `202` |
| POST | `/ingestions/{id}/cancel` | cancela | `409` se já concluída |

**Events**

| Método | Path | Notas |
|---|---|---|
| GET | `/events` | filtros `de, ate, subsistema, motivo, origem, status_validacao, q`; sort `inicio\|energia` |
| GET | `/events/{evento_id}` | detalhe completo (original + normalizado) |
| GET | `/events/{evento_id}/evidence` | associações do evento com evidências |
| GET | `/events/{evento_id}/history` | versões do registro |
| GET | `/events/aggregate` | agregados por dia/subsistema para gráficos |
| POST | `/events/export` | `202` + job; limite 50.000 linhas |

**Prices**

| Método | Path | Notas |
|---|---|---|
| GET | `/prices` | filtros `de, ate, subsistema, tipo_preco` |
| GET | `/prices/{id}` | detalhe com valor bruto |
| GET | `/prices/series` | série para gráfico, `bucket=30m\|1h\|1d\|auto` |
| GET | `/prices/compare` | `?periodos=a,b,c` até 4 |

**Reconciliations**

| Método | Path | Notas |
|---|---|---|
| GET | `/reconciliations` | filtros `veredito, de, ate, subsistema, execution_id` |
| GET | `/reconciliations/{id}` | detalhe + evidências + cálculo vinculado |
| POST | `/reconciliations/run` | `202`; body `{de, ate, subsistema?, source_id?, regra_versao?}` |
| GET | `/reconciliations/summary` | contagem por veredito |

**Scenarios**

| Método | Path | Notas |
|---|---|---|
| GET | `/scenarios` | lista |
| POST | `/scenarios` | cria com snapshot imutável |
| GET | `/scenarios/{id}` | detalhe + snapshots |
| PATCH | `/scenarios/{id}` | **só** `nome`/`descricao` |
| POST | `/scenarios/{id}/simulate` | recalcula com percentual alternativo (não persiste) |
| GET | `/scenarios/compare?ids=` | até 4 |

**Calculations**

| Método | Path | Notas |
|---|---|---|
| GET | `/calculations` | lista |
| GET | `/calculations/{id}` | resultado |
| GET | `/calculations/{id}/memory` | memória completa + `hash_memoria` |
| POST | `/calculations/run` | body `{reconciliation_id, scenario_id?}` → `201` |
| GET | `/calculations/compare?ids=` | até 4 |

**Executions**

`GET /executions`, `GET /executions/{id}`, `GET /executions/{id}/logs`, `POST /executions/{id}/retry`.

**Audit**

`GET /audit`, `GET /audit/{id}`, `POST /audit/export`.

**Overview / Me / Search**

`GET /overview/summary?de&ate&subsistema`, `GET /me`, `PATCH /me`, `GET/PATCH /me/preferences`, `GET /search?q&limit`.

### 20.3 Envelope de erro

```json
{
  "error": {
    "code": "INSUFFICIENT_INFORMATION",
    "message": "Não há preço de referência para o subsistema NE em 2025-09-01T01:30:00-03:00.",
    "details": [
      { "field": "reconciliation_id", "issue": "price_observation_missing" }
    ],
    "correlationId": "0f5b1c2e-8a44-4d1c-9b7e-2f1d3c4a5b6e",
    "timestamp": "2026-11-25T14:32:10-03:00"
  }
}
```

**Códigos normativos:**

| HTTP | `code` | Quando |
|---|---|---|
| 400 | `VALIDATION_ERROR` | payload inválido |
| 401 | `UNAUTHENTICATED` | sem sessão |
| 403 | `FORBIDDEN` / `INSUFFICIENT_ROLE` | sem permissão |
| 404 | `NOT_FOUND` | recurso inexistente |
| 409 | `CONFLICT` / `ALREADY_COMPLETED` / `IMMUTABLE_RESOURCE` | estado inválido |
| 422 | `UNPROCESSABLE` / `INSUFFICIENT_INFORMATION` | regra de negócio |
| 429 | `RATE_LIMITED` | limite |
| 502 | `UPSTREAM_UNAVAILABLE` | ONS fora |
| 503 | `SOURCE_NOT_VALIDATED` | CCEE |
| 500 | `INTERNAL_ERROR` | inesperado |

### 20.4 Contrato compartilhado

- FastAPI gera OpenAPI 3.1 em `/openapi.json`.
- Frontend executa `npm run gen:api` (`openapi-typescript`) → `data-access/dto/api.d.ts`.
- Um teste de CI compara o hash do OpenAPI com o hash do arquivo gerado e falha se divergirem. **Isso impede divergência silenciosa entre DTO e modelo**, requisito explícito do briefing.
- Decimais declarados como `string` no schema Pydantic (`Decimal` com `json_encoders` → `str`) para que o OpenAPI reflita a realidade.

---

## 21 PIPELINE E INTEGRAÇÕES

### 21.1 Fluxo canônico

```
Coleta → Preservação → Normalização → Validação → Reconciliação → Cálculo → Auditoria → Apresentação
```

Cada estágio é idempotente e cada transição registra uma linha em `execution`.

### 21.2 Garantias por estágio

| Estágio | Garantia | Como é provada |
|---|---|---|
| Coleta | O artefato é o que estava publicado | `hash_sha256` + `etag` + `last_modified` gravados |
| Preservação | O original nunca muda | `raw_artifact` sem `UPDATE` (trigger); download sempre do storage |
| Normalização | Original e normalizado coexistem | colunas `*_mwmed` e `*_mwh` na mesma linha; `valor_bruto` no preço |
| Validação | Todo rejeitado tem motivo | `validation_diagnostic` com código e linha |
| Reconciliação | Todo veredito tem evidência | `evidence_association` com `PASS/FAIL/WARN` por regra |
| Cálculo | Reproduzível | `calculation_memory` + `hash_memoria` + `versao_regras` |
| Auditoria | Não repudiável | hash chain + append-only |

### 21.3 Ferramentas do Hack Brasil

| Ferramenta | Decisão | Justificativa |
|---|---|---|
| **Firecrawl** | **Não integrado na v1.** | A ONS oferece CKAN + S3 com arquivos estruturados. Raspar HTML seria pior que consumir a API oficial: mais frágil, mais lento e sem hash confiável. Só faria sentido para a CCEE, que bloqueia acesso automatizado — e nesse caso o uso seria contornar um bloqueio de segurança, o que **não faremos** |
| **Resend** | **Integração real, porém contida.** | Fluxo real existe: notificação de falha de ingestão e de reconciliação com `INCOMPATIVEL`. Usa `RESEND_API_KEY` no backend. Se a chave não existir, o canal é desabilitado e a UI mostra "Não configurado" — nunca finge enviar |
| **Devin** | **Não é componente do produto.** | É ferramenta de engenharia. Usá-la no desenvolvimento é legítimo; atribuir-lhe função no núcleo seria artificial |
| **MCP ONS** | **Adotado como acelerador de desenvolvimento e modo de consulta opcional.** | Verificado funcional. Não é caminho de ingestão de produção (§18.5) |

**Regra:** se o regulamento exigir integração de patrocinador, isso é requisito de competição, **separado** da arquitetura de domínio. Deve ser declarado como tal na submissão, não camuflado de funcionalidade. **NECESSITA VALIDAÇÃO:** confirmar no regulamento vigente do Hack Brasil 2026.

---

## 22 SEGURANÇA

### 22.1 Autenticação

| Item | Decisão |
|---|---|
| Senha | Argon2id via `argon2-cffi`; parâmetros `time_cost=3, memory_cost=65536, parallelism=4` |
| Sessão | Cookie `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, expiração 8h com renovação deslizante |
| Token de API | JWT HS256 com `exp` 15min + refresh rotativo; **apenas** para integrações servidor-servidor |
| **LocalStorage** | **Proibido** para token (defeito do VERZEL) |
| MFA | TOTP opcional para `ADMIN` |
| Bloqueio | 5 falhas em 15 min → atraso exponencial + log |
| Sessões ativas | Listadas em `/settings/security` com IP, user-agent, último uso; revogáveis |

### 22.2 Autorização (RBAC)

| Papel | Permissões |
|---|---|
| `VIEWER` | Leitura de overview, eventos, preços, reconciliações, cálculos |
| `ANALYST` | VIEWER + criar cenários, executar cálculos e reconciliações, exportar |
| `AUDITOR` | VIEWER + ler auditoria completa e memórias de cálculo; **não** executa nada |
| `ADMIN` | Tudo + fontes, ingestões, configurações de ambiente, usuários |

**Implementação:** `Depends(require_role([...]))` em cada rota. Teste automatizado percorre o OpenAPI e falha se um endpoint não declarar papel.

### 22.3 Proteções

| Vetor | Mitigação |
|---|---|
| SQL injection | SQLAlchemy parametrizado; nenhuma string concatenada em SQL |
| XSS | Angular escapa por padrão; `innerHTML` proibido; CSP `script-src 'self'` |
| CSRF | `SameSite=Lax` + verificação de `Origin` em métodos mutantes |
| SSRF | Conector só acessa allowlist de hosts (`dados.ons.org.br`, `ons-aws-prod-opendata.s3.amazonaws.com`) |
| Path traversal | `storage_key` gerado pelo servidor, nunca do usuário |
| Upload malicioso | Validação de MIME + tamanho + parsing em processo separado com timeout |
| Rate limit | `slowapi`: 100 req/min, 10 execuções/min, 5 login/min |
| Enumeração | Login retorna mensagem genérica; 404 e 403 não revelam existência |
| Segredos | `.env` fora do repositório; `pydantic-settings`; nunca em log; nunca no frontend |
| CORS | Origem exata; `*` proibido com credenciais |
| Headers | `HSTS`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, CSP |
| Dependências | `pip-audit` e `npm audit` no CI; falha em `high` |

### 22.4 Auditoria e dados

- Toda mutação gera `audit_event` na mesma transação.
- Hash chain: `hash_atual = SHA256(hash_anterior || payload_canônico)`; verificação em job diário.
- Campos sensíveis mascarados antes de gravar em `antes`/`depois` (`senha_hash`, tokens, chaves).
- Dados pessoais: apenas e-mail e nome. Sem CPF, sem dados de cliente final.
- LGPD: endpoint `GET /me/export` (portabilidade) e `DELETE /me` (anonimização, preservando auditoria com `user_id` substituído por hash).

---

## 23 PERFORMANCE

### 23.1 Orçamentos

| Métrica | Alvo (p75, 4G) |
|---|---|
| LCP landing | < 2,5s |
| LCP app | < 2,0s |
| INP | < 200ms |
| CLS | < 0,1 |
| Bundle inicial (app shell) | < 220KB gzip |
| Bundle da landing | < 180KB gzip (excl. vídeo) |
| Resposta de lista (50 itens) | < 400ms p95 |
| Agregação de overview | < 800ms p95 |
| Ingestão mensal (Parquet) | < 90s |
| Reconciliação de 30 dias | < 20s |

### 23.2 Frontend

- Lazy loading por rota e por feature; `PreloadAllModules` **desativado**.
- ECharts importado por tipo, dinamicamente.
- Fontes: 2 arquivos `preload`, demais `swap`; subset `latin`.
- Imagens: AVIF/WebP, `srcset`, `width`/`height`, `loading="lazy"` abaixo da dobra.
- Vídeos: `preload="none"`, poster como LCP, sem autoplay em `saveData`.
- `OnPush` em todos os componentes; `trackBy`/`@for track` em todas as listas.
- Virtual scroll para tabelas > 100 linhas (`@angular/cdk/scrolling`).
- Budgets no `angular.json`: `initial` 220KB warning / 260KB error; `anyComponentStyle` 8KB warning / 12KB error.

### 23.3 Backend

- Keyset pagination; nenhum `OFFSET` profundo.
- Índices do §19.4; `EXPLAIN ANALYZE` obrigatório em toda query nova de lista.
- Agregações de overview servidas de **materialized view** atualizada ao final de cada ingestão (`REFRESH MATERIALIZED VIEW CONCURRENTLY`).
- Pool de conexões `pool_size=10, max_overflow=20, pool_pre_ping=True`.
- Ingestão em streaming (nunca carregar 49MB em memória de uma vez); `pyarrow` para Parquet.
- Processamento pesado em worker (ARQ ou RQ) — não no processo da API. Justificativa: uma ingestão de 90s não pode ocupar um worker uvicorn.

### 23.4 Cache

| Camada | O que | TTL |
|---|---|---|
| HTTP | `GET` de listas imutáveis | `Cache-Control: private, max-age=60` |
| Aplicação | `sources/status` | 30s |
| Aplicação | agregações de overview | invalidado por ingestão |
| Frontend | store por feature | até nova requisição |

**Proibido:** cachear resultado de cálculo (violaria determinismo e auditoria).

---

## 24 RESPONSIVIDADE

### 24.1 Matriz de adaptação

| Elemento | `>= 1440` | `1280` | `1024` | `768` | `< 576` |
|---|---|---|---|---|---|
| Sidebar | 248px fixa | 248px | rail 64px | rail 64px | drawer + tabbar |
| Topbar | completa | completa | busca colapsa | breadcrumb oculto | só ícones |
| KPI cards | 4 colunas | 4 | 2×2 | 2×2 | 1 |
| Tabela | 10 colunas | 10 | 8 (oculta secundárias) | 6 | **cards** |
| Filtros | toolbar inline | inline | inline + "mais" | sheet | sheet |
| Detalhe | drawer 560px | drawer | drawer full | full-screen | full-screen |
| Gráfico | lado a lado | lado a lado | empilhado | empilhado | empilhado, altura 200px |
| Modal | 560px | 560px | 90vw | full-screen | full-screen |
| Herói landing | 62/19/19 | 62/19/19 | 68/32 | palco único | palco único |

### 24.2 Regras

- **Mobile first** no CSS: `min-width` media queries.
- Unidades: `rem` para tipografia, `%`/`fr`/`minmax` para layout, `clamp()` para display, `svh` para alturas de tela cheia.
- Tabela em mobile **não** usa scroll horizontal: vira lista de cards com `<dl>` semântico (label/valor). Cada card preserva as ações.
- Toda tela funciona em `320px` de largura sem scroll horizontal.
- Nenhum `position: fixed` que cubra conteúdo em mobile, exceto topbar e tabbar, com `padding-bottom` compensatório.
- `env(safe-area-inset-*)` respeitado em dispositivos com notch.

### 24.3 Testes de responsividade

Playwright captura 5 viewports (`320`, `375`, `768`, `1024`, `1440`) nas 6 rotas críticas e verifica:
- nenhum overflow horizontal (`scrollWidth <= clientWidth + 1`)
- nenhum elemento interativo menor que 44×44 em `320`
- texto não cortado (`text-overflow` não aplicado indevidamente)

--- 

## 25 TESTES E QUALIDADE

### 25.1 Pirâmide

```
        E2E (Playwright)          6 fluxos críticos
      ───────────────────
      Integração (API + DB)       ~40 testes
    ───────────────────────
    Unitário (domínio)            ~120 testes — núcleo da confiança
  ─────────────────────────────
  Contrato (OpenAPI ↔ DTO)        1 gate de CI
```

### 25.2 Backend

| Suíte | Cobertura alvo | Conteúdo obrigatório |
|---|---|---|
| Domínio — cálculo | **100% de branches** | Os 12 casos do §18.3, incluindo preço negativo e energia por duração |
| Domínio — reconciliação | **100% de branches** | Um teste por veredito + ambiguidade + comparação por código de subsistema |
| Domínio — normalização | 100% | `MWmed→MWh`, `-` → `NULL`, `VARCHAR→Decimal`, motivo desconhecido |
| Application | 85% | Casos de uso com repositórios em memória |
| API | 80% | Cada endpoint: sucesso, 400, 401, 403, 404, 422, paginação |
| Repositórios | 70% | Queries reais contra Postgres de teste (testcontainers) |
| Migrations | — | `alembic upgrade head` + `downgrade base` + `upgrade head` em CI |
| Idempotência | — | Ingestão do mesmo arquivo 2× não duplica; `Idempotency-Key` repetida retorna a mesma execução |
| Integração ONS | — | Fixture com CSV real de 100 linhas, gravado no repo |

**Teste de determinismo obrigatório:** executar o mesmo cálculo 100× e verificar `hash_memoria` idêntico.

**Teste de regressão histórica:** um cálculo com `versao_regras="2026.1"` deve produzir exatamente `R$ 8.416,22` para `43,2 MWh × 194,82 R$/MWh`. Se a fórmula mudar, este teste quebra — e é isso que se quer.

### 25.3 Frontend

| Suíte | Cobertura alvo | Conteúdo |
|---|---|---|
| Pipes/mappers | 100% | `Decimal` → string pt-BR, datas com fuso, energia |
| Design system | 1 teste por estado | `fc-button` (7 estados), `fc-input` (8), `fc-badge` (5), `fc-data-table` (4) |
| Stores | 90% | loading → ready; loading → error; cancelamento |
| Páginas | 70% | Fluxo principal + estados vazio/erro |
| Acessibilidade | — | `axe-core`: 0 violações `serious`/`critical` |

### 25.4 E2E — os seis fluxos

| # | Fluxo | Assertiva final |
|---|---|---|
| E2E-1 | Landing → app | Herói carrega poster, controles funcionam com `video.muted` alternando de verdade, CTA navega |
| E2E-2 | Ingestão | Upload de fixture → estado `RUNNING` → `COMPLETED` → contadores corretos → artefato baixável com hash |
| E2E-3 | Reconciliação | Rodar em 1 dia → veredito por linha → abrir detalhe → 5 evidências visíveis → uma `FAIL` explica rejeição |
| E2E-4 | Cálculo | Associação válida → executar → memória aberta → valor confere com `Decimal` esperado |
| E2E-5 | Cenário | Criar com 25% → valor alocado = referência × 0,25 → recarregar → snapshot inalterado |
| E2E-6 | Auditoria | Cada ação anterior aparece na trilha com antes/depois e `execution_id` |

### 25.5 Gates de qualidade

```jsonc
// package.json (frontend)
"check":        "npm run lint && npm run lint:styles && npm run typecheck",
"verify":       "npm run check && npm run test:ci && npm run build",
"lint":         "eslint . --max-warnings 0",
"lint:styles":  "stylelint \"src/**/*.scss\"",
"typecheck":    "tsc -b --pretty",
"test:ci":      "vitest run --coverage",
"gen:api":      "openapi-typescript http://localhost:8000/openapi.json -o src/app/data-access/dto/api.d.ts",
"verify:api":   "node scripts/verify-api-contract.mjs"
```

```toml
# backend
[tool.ruff]        line-length = 100
[tool.mypy]        strict = true
[tool.pytest]      addopts = "--cov=app --cov-fail-under=85"
```

| Gate | Ferramenta | Bloqueia merge |
|---|---|---|
| Formatação | Prettier / Ruff format | sim |
| Lint | ESLint 0 warnings / Ruff | sim |
| Lint CSS | stylelint (tokens, `!important`, `@import`) | sim |
| Tipos | `tsc --noEmit` / mypy strict | sim |
| Aritmética de domínio | import-linter (domain não importa framework) | sim |
| Contrato de API | hash OpenAPI ↔ DTO | sim |
| Unidade | cobertura mínima | sim |
| Segurança | `npm audit --audit-level=high`, `pip-audit` | sim |
| Acessibilidade | axe no E2E | sim |
| Performance | Lighthouse CI budgets | warning |

### 25.6 O que estes gates NÃO provam

Reafirmando a cláusula de honestidade do MONOLITH, que este documento adota:

> Verificações estruturais não estabelecem equivalência visual nem correção em runtime. Um grep que passa não prova que a tela funciona. Todo gate precisa ser acompanhado de execução real e de evidência (screenshot, log, resposta de API).

--- 

## 26 FLUXOS COMPLETOS DO USUÁRIO

### 26.1 Fluxo A — Entrada

| Passo | Página | Ação do usuário | Resposta do sistema | Falha |
|---|---|---|---|---|
| A1 | `/` | Chega à landing | Poster do herói, sem autoplay se `saveData` | Vídeo indisponível → fallback estático |
| A2 | `/` | Rola até "Como funciona" | Timeline anima uma vez | Sem JS → conteúdo estático visível |
| A3 | `/` | Clica "Acessar plataforma" | Vai a `/app/overview` | Sem sessão → `/login?redirect=` |
| A4 | `/login` | Autentica | Cookie `HttpOnly` + redireciona | Credencial inválida → mensagem genérica |
| A5 | `/app/overview` | Vê KPIs | Cada KPI com origem e período | Falha parcial → erro no card, resto funciona |

### 26.2 Fluxo B — Ingestão

| Passo | Página | Ação | Resposta | Falha |
|---|---|---|---|---|
| B1 | `/app/sources` | Verifica ONS `ATIVA` | Última coleta, versão do conector | Fonte indisponível → badge `warning` |
| B2 | `/app/ingestions/new` | Escolhe dataset + mês | Valida período contra disponibilidade | Mês futuro → erro de validação |
| B3 | — | Clica "Iniciar ingestão" | `202` + `executionId` → navega a `/app/executions/:id` | `429` → toast com retry |
| B4 | `/app/executions/:id` | Acompanha | `Grid Pulse` + etapa atual; nunca porcentagem inventada | Timeout → estado `FAILED` com erro legível |
| B5 | `/app/ingestions/:id` | Verifica resultado | Válidos / rejeitados / duplicados | Rejeições → aba `Erros` com linha e campo |
| B6 | `/app/ingestions/:id` | Baixa artefato | Stream com hash exibido | Artefato expirado → 404 explicativo |

**Reprocessamento:** disponível em `COMPLETED_WITH_ERRORS` e `FAILED`. Cria **nova** ingestão com `parent_ingestion_id`; a original permanece para auditoria.

### 26.3 Fluxo C — Reconciliação

| Passo | Página | Ação | Resposta | Falha |
|---|---|---|---|---|
| C1 | `/app/events` | Filtra NE, setembro | Lista com energia e motivo | Submercado sem dado → `no-results` |
| C2 | `/app/prices` | Confirma CMO para NE | Série com unidade e fonte | Sem preço → aviso ao reconciliar |
| C3 | `/app/reconciliation` | "Executar reconciliação" | Modal de escopo → `202` | Nenhum evento no escopo → `422` explicativo |
| C4 | `/app/executions/:id` | Acompanha | Etapa "Verificando compatibilidade…" | — |
| C5 | `/app/reconciliation` | Vê lista com vereditos | Badge + ícone + texto por linha | — |
| C6 | `/app/reconciliation/:id` | Abre uma associação | 5 evidências + veredito + justificativa | Evidência `FAIL` → rejeição com causa explícita |

**Caso de rejeição demonstrável:** um evento cujo preço no mesmo instante tem `tipo_preco = PLD` (não CMO) resulta em `INCOMPATIVEL` com evidência `SEMANTICS / FAIL`. A UI diz exatamente isso.

### 26.4 Fluxo D — Análise

| Passo | Página | Ação | Resposta | Falha |
|---|---|---|---|---|
| D1 | `/app/reconciliation/:id` | "Ver memória" | Valor de referência com fórmula | `INSUFFICIENT_DATA` → sem valor, com motivo |
| D2 | `/app/scenarios/new` | Cria cenário 25% | Snapshot imutável gravado | Associação não-`ASSOCIADO` → bloqueado |
| D3 | `/app/calculations` | Executa cálculo | `201` com resultado | Percentual fora de 0–100 → 422 |
| D4 | `/app/calculations/:id` | Abre memória | Fórmula, entradas, intermediários, fontes, limitações, hash | Divergência de hash → alerta de integridade |
| D5 | `/app/scenarios/:id` | Altera percentual | Cria nova versão, não sobrescreve | — |

### 26.5 Fluxo E — Auditoria

| Passo | Página | Ação | Resposta |
|---|---|---|---|
| E1 | `/app/executions/:id` | Abre execução | Logs, etapas, duração, `correlationId` |
| E2 | `/app/audit` | Filtra por `execution_id` | Ações relacionadas |
| E3 | `/app/audit/:id` | Abre evento | Diff antes/depois, IP, user-agent |
| E4 | `/app/audit` | Exporta | CSV com as próprias ações registradas |
| E5 | — | Job diário | Verifica hash chain; falha → alerta `danger` no overview |

---

## 27 ESTADO ATUAL E EVOLUÇÃO DA FUNDAÇÃO

### 27.1 Inventário verificado

| Arquivo | Linhas | Estado | Veredito |
|---|---|---|---|
| `models.py` | 88 | Contém 6 dataclasses + `IntervaloTemporal` | **Preservar com 2 correções** |
| `calculation.py` | 68 | Motor com `Decimal`, quantum, HALF_UP, memória | **Preservar integralmente** |
| `enums.py` | 22 | 5 enums corretos | **Preservar** |
| `repository.py` | 36 | `InMemoryRepository` com 6 coleções | **Preservar como adaptador de teste** |
| `schema.sql` | 66 | 6 tabelas com constraints | **Evoluir via migration, não recriar** |
| `test_calculation.py` | 39 | 8 testes | **Preservar; adicionar 4** |
| `test_models.py` | 26 | 6 testes | **Corrigir 1 (preço negativo)** |
| `test_repository.py` | 24 | 2 testes | **Preservar** |
| `pyproject.toml` | 8 | Sem dependências; `testpaths=["tests"]` | **Reescrever** |

### 27.2 Os três bloqueadores da fundação

**B1 — Os testes não executam.**

`test_calculation.py:3` importa `app.domain.calculation`, mas os arquivos estão na raiz como `calculation.py`. Além disso `repository.py:3` faz `from ..domain.models import` — um import relativo que exige um pacote pai que não existe no pacote entregue. Portanto, os "16 testes aprovados" relatados **não podem ser reproduzidos com o artefato atual**. Isso não significa que sejam falsos: os `.pyc` mostram um layout anterior (`app/domain/`, `app/persistence/`) onde eles rodavam. Significa que **o pacote entregue perdeu a estrutura**.

*Correção obrigatória na Fase 0:* recriar a estrutura `app/domain/`, `app/persistence/`, `tests/`, ajustar imports, instalar Python, e **provar `pytest -q` verde**. Nenhuma feature avança antes disso.

**B2 — O invariante de preço está errado.**

`models.py:53` e `schema.sql:34` rejeitam preço negativo. Verificado contra dados reais: **271 de 69.696 intervalos de CMO em 2025 são negativos**, com mínimo **−39,24 R$/MWh**. Manter o invariante significa rejeitar 0,39% dos dados reais — e justamente os mais informativos (excesso de renovável, restrição de transmissão).

**B3 — `test_models.py:23` codifica o erro.**

`test_preco_negativo` asserta que preço negativo levanta `ValueError`. Esse teste precisa ser **invertido**: preço negativo deve ser aceito, e um preço não-finito deve ser rejeitado.

### 27.3 O que falta na fundação

| Requisito do briefing | Estado | Ação |
|---|---|---|
| `EvidenciaAssociacao` | **ausente** | criar entidade + tabela |
| Snapshot de cenário | **ausente** | adicionar 6 colunas |
| `RegistroIngestao` | ausente | criar |
| `ExecucaoColeta` | ausente | unificar em `execution` |
| `ArtefatoBruto` | ausente | criar |
| `VersaoFonte` | ausente | criar |
| `DiagnosticoValidacao` | ausente | criar |
| `EventoAuditoria` | ausente | criar com hash chain |
| `Usuario`/`Papel`/`Permissao` | ausente | criar `user` + enum de role |
| `tipo_preco` (CMO vs PLD) | **ausente** | adicionar |
| `subsistema_codigo` no evento | ausente (só `identificador_ativo`) | adicionar |
| `duracao_horas` explícita | ausente | adicionar |

### 27.4 Plano de evolução

| Etapa | Ação | Critério de conclusão |
|---|---|---|
| **F0.1** | Reestruturar pacote; instalar Python 3.12 | `pytest -q` executa |
| **F0.2** | Corrigir invariante de preço (código + schema + teste) | 16 testes verdes + 2 novos |
| **F0.3** | Adicionar enums de associação/evidência | Testes de enum |
| **F0.4** | Ampliar o motor com `duracao_horas` e GNRa duplo | 12 testes de cálculo verdes |
| **F0.5** | Escrever o motor de reconciliação com 5 regras | 6 testes de veredito verdes |
| **F0.6** | Migrations 0001–0009 aplicadas e revertidas em CI | `alembic upgrade/downgrade` verde |

**Marcador: CONFIRMADO.** A fundação é uma base válida e deve ser evoluída. **Não** deve ser reescrita: o motor de cálculo está correto e testado, e reescrevê-lo introduziria risco sem benefício.

---

## 28 ESTRATÉGIA DE IMPLEMENTAÇÃO

### 28.1 Princípio: a espinha da demonstração primeiro

O escopo completo (14 seções de landing + 11 páginas + backend + pipeline + auditoria) **não é executável em uma etapa com qualidade**. A estratégia é construir primeiro a **espinha que prova o produto**, e só depois a amplitude.

```
ESPINHA (inegociável):
  ingestão de 1 mês de CMO + 1 mês de constrained-off
    → normalização
      → reconciliação com evidência
        → cálculo com memória
          → uma tela que mostra tudo isso
```

Se o tempo acabar, o produto ainda demonstra valor. Se começarmos pela landing, teremos uma landing bonita e nada atrás dela.

### 28.2 Fases

**Fase 0 — Fundação executável (2–3 dias)**
- Reestruturar pacote, instalar Python, `pytest` verde.
- Corrigir invariante de preço.
- Adicionar enums e `duracao_horas`.
- Migrations iniciais.
- **Gate:** `pytest -q` verde; `alembic upgrade head` em banco limpo.

**Fase 1 — Design System mínimo (3–4 dias)**
- Tokens (3 camadas), reset, tipografia.
- `fc-button`, `fc-input`, `fc-select`, `fc-card`, `fc-badge`, `fc-data-table`, `fc-empty-state`, `fc-skeleton`, `fc-toast`, `fc-modal`, `fc-drawer`.
- Storybook ou página `/dev/ds` interna com todos os estados.
- **Gate:** stylelint passa; axe 0 violações na página de DS; screenshot em 5 viewports.

**Fase 2 — Backend de dados (4–5 dias)**
- Conector ONS (CKAN + download + hash).
- Normalização e validação.
- Repositórios e endpoints de `sources`, `ingestions`, `events`, `prices`.
- **Gate:** ingestão real de 1 mês concluída; contadores corretos; idempotência provada por teste.

**Fase 3 — Reconciliação e cálculo (4–5 dias)**
- Motor de reconciliação com 5 regras.
- `evidence_association`.
- Cenários com snapshot; cálculo com memória e hash.
- Endpoints de `reconciliations`, `scenarios`, `calculations`, `executions`.
- **Gate:** os 6 testes de veredito verdes; E2E-3 e E2E-4 passando.

**Fase 4 — Shell operacional + páginas núcleo (5–6 dias)**
- Shell, sidebar, topbar, rotas, guards.
- Overview, Eventos, Reconciliação, Cálculos.
- **Gate:** as 4 páginas com os 4 estados cada; E2E-2/3/4/5 verdes.

**Fase 5 — Páginas restantes + auditoria (4–5 dias)**
- Fontes, Ingestões, Preços, Cenários, Execuções, Auditoria, Configurações.
- **Gate:** todas as rotas navegáveis, 0 link morto, 0 `TODO` visível.

**Fase 6 — Landing cinematográfica (4–5 dias)**
- 14 seções, mídia local, controles reais, gráficos sintéticos marcados.
- **Gate:** LCP < 2,5s; contraste AA em todos os textos; vídeo com fallback testado desligando a rede.

**Fase 7 — Endurecimento (3–4 dias)**
- Segurança, rate limit, headers, auditoria hash chain.
- Responsividade nos 5 viewports.
- Performance e budgets.
- **Gate:** checklist do §30.

### 28.3 Ordem proibida

Não fazer, nesta ordem:
1. Landing antes da espinha — cria a ilusão de produto pronto.
2. Design System completo antes de uma tela real — produz componentes que ninguém usa.
3. Todas as 11 páginas antes de 1 fluxo ponta a ponta — produz 11 telas vazias.
4. Integração de patrocinador antes do núcleo — desvia tempo do que é avaliado.

### 28.4 Critérios de conclusão por artefato

| Artefato | Concluído quando |
|---|---|
| Design System | Todos os componentes têm os 7 estados + teste + uso real em ≥ 1 página |
| Landing | Todas as 14 seções, mídia com fallback, AA verificado, LCP no budget |
| Shell | Sidebar, topbar, rotas, guards, 404, breadcrumb, 5 viewports |
| Página | 4 estados (loading/empty/error/ready) + ação principal funcionando + API real |
| Backend | Endpoint com OpenAPI, validação, autorização, paginação, teste |
| Banco | Migration reversível + índices + constraints + seed |
| Pipeline | Ingestão idempotente provada + artefato preservado + diagnóstico |
| Reconciliação | 5 evidências persistidas + veredito correto em 6 casos |
| Cálculo | Memória com hash + determinismo em 100 execuções |
| Auditoria | Hash chain verificada por job + append-only provado |
| Integração | Testada contra fonte real, com fixture gravada |
| Testes | Cobertura mínima + E2E verdes |
| Deploy | Health check + migrations automáticas + rollback documentado |
| Demo | Os 6 passos do §1.4 executáveis em 5 minutos |

### 28.5 Estratégia de demonstração

A demo tem **dois modos**, e o usuário sempre sabe em qual está:

| Modo | Dados | Badge |
|---|---|---|
| `demo-real` | Ingestão real de 1 mês da ONS | `REAL` |
| `demo-synthetic` | Seed sintético | `SINTÉTICO` em todo registro |

O roteiro de 5 minutos segue o §1.4. Nenhum número é dito sem que a tela mostre a origem. Se a ONS estiver fora do ar durante a demo, o modo real usa o **artefato preservado** — é exatamente para isso que a preservação existe, e isso vira um argumento de venda, não uma desculpa.

--- 

## 29 RISCOS

Escala: **P** probabilidade, **I** impacto, ambos 1–5. **Exposição = P × I**.

| # | Risco | P | I | Exp. | Mitigação | Residual |
|---|---|---|---|---|---|---|
| R1 | **Escopo irreal para o tempo do hackathon.** 14 seções + 11 páginas + backend completo + pipeline | 5 | 5 | **25** | Fases com espinha primeiro (§28); demo com escopo mínimo de 6 passos | 9 — viável se as fases 0–4 forem respeitadas |
| R2 | **Fundação não executa** (imports quebrados, sem Python) | 5 | 4 | **20** | Fase 0 é bloqueante e tem gate explícito | 4 |
| R3 | **Invariante de preço errado corrompe dados** | 5 | 4 | **20** | Correção C1 antes de qualquer ingestão | 2 |
| R4 | **CCEE inacessível** (403 confirmado) | 5 | 3 | **15** | CCEE fora do caminho crítico; UI declara "não validada" | 3 |
| R5 | **ONS muda esquema ou remove recurso** | 3 | 4 | **12** | `source_version` com `schema_hash`; validação falha alto; artefato preservado permite reprocessar | 6 |
| R6 | **Volume de dados** (49MB/mês × 60 meses) | 3 | 3 | **9** | Parquet, particionamento, keyset, ingestão por mês | 3 |
| R7 | **Ambiguidade de associação gera conclusão indevida** | 3 | 5 | **15** | Regras determinísticas; ambiguidade → `INCOMPATIVEL`; proibida proximidade temporal; testes | 4 |
| R8 | **Usuário interpreta valor de referência como prejuízo** | 4 | 4 | **16** | Aviso em toda tela de cálculo; limitações na memória; linguagem proibida no copy | 6 |
| R9 | **Acessibilidade negligenciada sob pressão de prazo** | 4 | 3 | **12** | axe no CI bloqueia merge; tokens já corrigidos; checklist §13.10 | 4 |
| R10 | **Landing pesada prejudica LCP** | 4 | 2 | **8** | Poster como LCP; `preload="none"`; budgets no CI | 3 |
| R11 | **Zoneless mal implementado** causa UI não atualizar | 3 | 4 | **12** | Decisão travada na Fase 0; fallback documentado para zone.js; testes de store | 5 |
| R12 | **Divergência DTO ↔ API** | 3 | 3 | **9** | `gen:api` + gate de hash do OpenAPI | 2 |
| R13 | **Perda de determinismo** por uso acidental de float | 3 | 5 | **15** | `Decimal` só; lint proíbe `float()` em domínio; teste de hash de memória | 3 |
| R14 | **Vazamento de segredo** no frontend | 2 | 5 | **10** | Sem credenciais no cliente; `.env` fora do repo; revisão no gate | 3 |
| R15 | **Demonstração falha por rede** | 3 | 4 | **12** | Modo offline com artefato preservado; seed sintético de reserva | 2 |
| R16 | **Documentação diverge da implementação** (doença do MONOLITH) | 4 | 3 | **12** | Documento é normativo; gates verificam o que afirmam; status com evidência datada | 5 |
| R17 | **Escopo de "elegibilidade regulatória" vaza** para o produto | 2 | 5 | **10** | Enum `CalculationStatus` já separa `HYPOTHETICAL`; copy revisado; nenhum campo de elegibilidade no schema | 3 |
| R18 | **Concorrência** de duas ingestões do mesmo mês | 3 | 3 | **9** | Advisory lock por `(source_id, dataset, periodo)`; `UNIQUE` natural | 2 |

**Riscos aceitos explicitamente:**
- Sem MFA obrigatório na v1 (apenas ADMIN opcional).
- Sem auditoria externa de segurança.
- Sem SLA de disponibilidade.
- Sem suporte a múltiplos idiomas.

---

## 30 CRITÉRIOS FINAIS DE APROVAÇÃO

Nenhum item pode ser declarado concluído sem evidência anexada (screenshot, log, saída de comando, resposta de API). A frase "está implementado" sem evidência não conta.

### . Produto

| # | Critério | Evidência exigida |
|---|---|---|
| A1 | Identidade visual consistente entre landing e app | Screenshots das duas áreas com os mesmos tokens |
| A2 | Design System reutilizável, sem estilo local | `grep` por hex literal em componentes retorna 0; stylelint verde |
| A3 | Landing com 14 seções funcionais | Screenshot full-page em 1440 e 375 |
| A4 | Experiência audiovisual resiliente | Teste com rede desligada mostra fallback; `video.muted` alterna de fato |
| A5 | Navegação operacional completa | As 22 rotas respondem; 404 próprio; 0 link morto |
| A6 | Componentes com todos os estados | Página `/dev/ds` com 7 estados de botão e 8 de input |
| A7 | Frontend modular | import-linter verde; nenhuma feature importa outra |
| A8 | Backend modular | domínio sem FastAPI/SQLAlchemy; import-linter verde |
| A9 | Banco consistente | `alembic upgrade` + `downgrade` verdes; constraints presentes |
| A10 | API documentada | `/openapi.json` válido; 100% dos endpoints com papel declarado |
| A11 | Pipeline rastreável | Log de ingestão → `raw_artifact` com hash → download do mesmo hash |
| A12 | Reconciliação fundamentada | 5 evidências por associação; 6 testes de veredito verdes |
| A13 | Cálculos determinísticos | 100 execuções com `hash_memoria` idêntico |
| A14 | Memória de cálculo | Tela com fórmula, entradas, intermediários, fontes, limitações, versão |
| A15 | Separação real/sintético | Todo registro sintético com badge; filtro padrão `REAL`; nenhuma associação cruzada |
| A16 | Auditoria | Hash chain verificada; `UPDATE` em `audit_event` rejeitado pelo banco |
| A17 | Segurança | Token em cookie `HttpOnly`; rate limit ativo; headers presentes; `npm audit` limpo |
| A18 | Responsividade | 5 viewports sem overflow horizontal |
| A19 | Acessibilidade | axe 0 `serious`/`critical`; contraste verificado; foco visível |
| A20 | Testes | Cobertura mínima atingida; 6 E2E verdes |
| A21 | Build de produção | `npm run build` e `docker build` sem erro; budgets respeitados |
| A22 | Demonstração funcional | Os 6 passos do §1.4 executados por alguém que nunca viu o produto |

### . Critérios de recusa

O produto é **reprovado** se qualquer um ocorrer:

| # | Reprovação |
|---|---|
| X1 | Qualquer tela exibir dado sintético sem o selo `SINTÉTICO` |
| X2 | Uma associação for criada sem que todas as 5 evidências obrigatórias estejam `PASS` |
| X3 | Um valor de referência aparecer sem memória de cálculo acessível |
| X4 | A palavra "prejuízo", "indenização", "ressarcimento" ou "elegibilidade" aparecer como conclusão do produto |
| X5 | Uma ingestão for exibida como concluída antes da confirmação do backend |
| X6 | Um gráfico aparecer sem unidade, período, fonte ou limitação |
| X7 | Um status depender exclusivamente de cor |
| X8 | `outline: none` sem substituto em qualquer elemento interativo |
| X9 | CCEE for apresentada como fonte validada |
| X10 | Existir qualquer `TODO`, `FIXME` ou texto de placeholder visível na UI |
| X11 | O build de produção falhar ou exceder budgets |
| X12 | Houver divergência entre o OpenAPI e os DTOs do frontend |

### . Declaração de honestidade

> Este documento foi escrito a partir de verificação direta: os três projetos de referência foram lidos em código, a fundação existente foi inspecionada linha a linha, os esquemas da ONS foram obtidos dos dicionários oficiais, uma reconciliação real foi executada sobre 5.071 intervalos de 2025-09-01, a fórmula da energia foi validada em 31.905 de 31.905 linhas, e as razões de contraste da paleta foram calculadas.
>
> O que **não** foi verificado: a disponibilidade da CCEE (bloqueada), a existência do repositório FlexCurtail no workspace (ausente — a fundação estava em outra pasta), a execução dos 16 testes (impossível sem Python e sem a estrutura de pacote original), e o comportamento em navegadores reais (nenhuma linha de UI foi executada).
>
> Toda afirmação marcada como CONFIRMADO tem evidência nesta sessão. Toda afirmação marcada como HIPÓTESE ou NECESSITA VALIDAÇÃO não deve ser tratada como fato pela implementação.

---


## ANEXO A — REFERÊNCIA TÉCNICA

### A.1 Fórmulas normativas

```
duracao_horas       = (fim − inicio) em horas, Decimal
energia_mwh         = Σ (potencia_mwmed_i × duracao_horas_i)
gnra_fonte_mwh      = val_geracaonaorealizadaapurada  (autoritativo)
gnra_calculada_mwh  = max(val_geracaoreferencia − val_geracao, 0)  (diagnóstico)
valor_referencia    = quantize(energia_mwh × preco_brl_mwh, 0.01, ROUND_HALF_UP)
valor_alocado       = quantize(valor_referencia × percentual / 100, 0.01, ROUND_HALF_UP)
```

### A.2 Mapa de campos ONS → modelo

| Campo ONS | Campo interno | Tipo | Transformação |
|---|---|---|---|
| `id_subsistema` | `subsistema_codigo` | `CHAR(2)` | direto; chave de join |
| `nom_subsistema` | `subsistema_nome` | `VARCHAR(40)` | preservado como veio |
| `id_estado` | `estado_sigla` | `CHAR(2)` | direto |
| `nom_usina` | `usina_nome` | `VARCHAR(160)` | direto |
| `id_ons` | `ons_id` | `VARCHAR(32)` | direto |
| `ceg` | `ceg` | `VARCHAR(32)` | `"-"` → `NULL` |
| `din_instante` | `inicio` | `TIMESTAMPTZ` | assume `America/Sao_Paulo` |
| — | `fim` | `TIMESTAMPTZ` | `inicio + 30min` |
| `val_geracao` | `potencia_geracao_mwmed` | `NUMERIC(20,6)` | direto |
| `val_geracaolimitada` | `potencia_limitada_mwmed` | `NUMERIC(20,6)` | `NULL` = sem limitação |
| `val_disponibilidade` | `potencia_disponibilidade_mwmed` | `NUMERIC(20,6)` | direto |
| `val_geracaoreferencia` | `potencia_referencia_mwmed` | `NUMERIC(20,6)` | direto |
| `val_geracaoreferenciafinal` | `potencia_referencia_final_mwmed` | `NUMERIC(20,6)` | direto |
| `val_geracaonaorealizadaapurada` | `gnra_fonte_mwh` | `NUMERIC(20,6)` | direto |
| `cod_razaorestricao` | `motivo` | `VARCHAR(8)` | `REL/CNF/ENE/PAR`; senão `UNKNOWN` + diagnóstico |
| `cod_origemrestricao` | `origem_restricao` | `VARCHAR(8)` | `LOC/SIS` |
| `dsc_restricao` | `descricao_restricao` | `TEXT` | direto |
| `num_minutos_*` | `minutos_*` | `SMALLINT` | direto |
| `val_cmo` | `preco` | `NUMERIC(20,6)` | `TRY_CAST`; falha → diagnóstico |

### A.3 Resultado real verificado (2025-09-01)

| Subsistema | Intervalos | Energia restringida (MWh) | CMO médio (R$/MWh) | Valor de referência (R$) |
|---|---|---|---|---|
| N | 14 | 22,0635 | 180,71 | 2.785,60 |
| NE | 5.071 | 112.645,8065 | 194,82 | 14.949.961,99 |
| S | 435 | 7.231,9965 | 230,16 | 1.633.382,82 |

Consulta executada via MCP oficial da ONS sobre `restricao_coff_eolica_usi` e `cmo-semi-horario`, com join por `id_subsistema` e `din_instante`, energia em MWh (×0,5) e valor de referência em R$.

**Este número é o número da demonstração.** Ele é reproduzível, tem origem rastreável e a memória de cálculo que o acompanha está especificada em §10.8.

### A.4 Verificação de contraste (calculada)

| Combinação | Razão | AA normal (4,5) | AA grande (3,0) | Não-texto (3,0) |
|---|---|---|---|---|
| Ice `#E8EDF2` / Midnight | 16,52 | ✓ | ✓ | — |
| Ice / Graphite | 14,70 | ✓ | ✓ | — |
| Muted `#8794A5` / Midnight | 6,31 | ✓ | ✓ | — |
| Muted / Graphite | 5,62 | ✓ | ✓ | — |
| **Muted / Elevated** | **4,29** | **✗** | ✓ | — |
| Muted-on-raised `#97A3B3` / Elevated | 5,21 | ✓ | ✓ | — |
| Teal `#16C7B7` / Midnight | 9,16 | ✓ | ✓ | ✓ |
| Teal / Graphite | 8,15 | ✓ | ✓ | ✓ |
| **Ice / Teal** | **1,80** | **✗** | **✗** | **✗** |
| Midnight / Teal | 9,16 | ✓ | ✓ | ✓ |
| Lime `#B7F36B` / Midnight | 14,87 | ✓ | ✓ | ✓ |
| Warning `#F2B45B` / Midnight | 10,61 | ✓ | ✓ | ✓ |
| Danger `#F06D78` / Midnight | 6,64 | ✓ | ✓ | ✓ |
| Info `#5AA9E6` / Midnight | 7,65 | ✓ | ✓ | ✓ |
| **Synthetic `#8B5CF6` / Graphite** | **4,09** | **✗** | ✓ | ✓ |
| Synthetic-text `#A78BFA` / Graphite | 6,36 | ✓ | ✓ | ✓ |
| **Border `#22303F` / Graphite** | **1,29** | — | — | **✗** |
| Border-strong `#506A80` / Graphite | 3,06 | — | — | ✓ |

### A.5 Endereços verificados

| Recurso | URL | Estado |
|---|---|---|
| Portal ONS | `https://dados.ons.org.br/` | 200 |
| Catálogo CKAN | `https://dados.ons.org.br/api/3/action/package_show?id=...` | 200 |
| Constrained-off eólico | `https://dados.ons.org.br/dataset/restricao_coff_eolica_usi` | 200 |
| Detalhe por usina | `https://dados.ons.org.br/dataset/restricao_coff_eolica_detail` | 200 |
| Constrained-off solar | `https://dados.ons.org.br/dataset/restricao_coff_fotovoltaica` | 200 |
| MCP ONS | `https://mcp.dados.tiago.ons.org.br/` | 200 — Streamable HTTP, sem auth |
| Arquivos ONS | `https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/...` | 200 |
| CCEE (site) | `https://www.ccee.org.br/` | **403** |
| CCEE (dados abertos) | `https://dadosabertos.ccee.org.br/` | **403** |
| PLD | `https://pld.ccee.org.br/` | **DNS inexistente** |

### A.6 Decisões com alternativas consideradas

| Decisão | Alternativa considerada | Por que foi rejeitada |
|---|---|---|
| Angular 21 | React 19 (stack das referências VERZEL e MONOLITH) | O briefing exige Angular; a stack é viável (CLI 21.2.10 instalado) |
| Monólito modular | Microserviços | Consistência transacional no pipeline; complexidade operacional sem benefício |
| Signals + RxJS | NgRx | Estado majoritariamente server-state; NgRx adicionaria ~40% de código |
| Postgres | SQLite / DuckDB | `NUMERIC` exato, `JSONB`, particionamento, concorrência |
| ECharts | Chart.js / D3 | Performance em séries densas + acessibilidade nativa |
| Estratégia híbrida de herói | Carrossel puro / painéis puros | Descoberta + foco único simultâneos (§7.1) |
| Cookie `HttpOnly` | JWT em `localStorage` | XSS; o VERZEL usa localStorage e é vulnerável |
| Keyset pagination | `OFFSET` | Com 10⁷ linhas o `OFFSET` é inviável |
| CCEE fora do caminho crítico | Ingestão CCEE obrigatória | Bloqueio 403 confirmado; demo não pode depender disso |
| Sem `@import` SCSS | `@import` (como VERZEL) | Depreciação e ordem implícita |

---

## ANEXO B — REGISTRO DE DECISÕES

O briefing exige, para cada decisão relevante: **Decisão · Justificativa · Benefício · Complexidade · Risco · Alternativa considerada**. As decisões abaixo são as que efetivamente restringem a implementação. Complexidade e risco usam escala 1–5.

### B.1 Produto e escopo

| # | Decisão | Justificativa | Benefício | Compl. | Risco | Alternativa considerada |
|---|---|---|---|---|---|---|
| D01 | Entregar **um** produto com dois módulos (público + operacional) na mesma aplicação | O briefing proíbe três aplicações; tokens e componentes precisam ser compartilhados | Consistência visual garantida por construção | 3 | 2 — acoplamento de build | Duas apps com pacote de design compartilhado (rejeitada: duplica deploy) |
| D02 | Demonstração usa **ONS/CMO** como espinha; CCEE fora do caminho crítico | CCEE retorna 403 e o PLD não resolve DNS neste ambiente | Demo não depende de fonte bloqueada | 2 | 2 — cobertura de preços reduzida | Ingestão CCEE obrigatória (rejeitada: inviável) |
| D03 | Construir a **espinha** (ingestão → reconciliação → cálculo → 1 tela) antes da landing | O valor do produto é o número rastreável, não a página | Se o tempo acabar, ainda há produto demonstrável | 3 | 2 | Landing primeiro (rejeitada: fachada sem lastro) |
| D04 | Associação **manual** fica fora da v1 | Associação humana exige trilha de justificativa própria e revisão | Reduz superfície de erro e de auditoria | 2 | 3 — usuário pode querer forçar | Override com justificativa obrigatória (adiada para v2) |

### B.2 Domínio e cálculo

| # | Decisão | Justificativa | Benefício | Compl. | Risco | Alternativa considerada |
|---|---|---|---|---|---|---|
| D05 | **Permitir preço negativo** | 271 de 69.696 intervalos de CMO em 2025 são negativos (mín. −39,24) | Não rejeita 0,39% dos dados reais, justamente os informativos | 1 | 2 — exige revisão de relatórios | Manter `preco >= 0` (rejeitada: corrompe o domínio) |
| D06 | Energia = Σ(potência × **duração real**), não `campo × 0,5` | O fator 0,5 é consequência do intervalo de 30 min, não constante do domínio | Motor correto se a granularidade mudar | 2 | 1 | Manter fator fixo (rejeitada: frágil e implícito) |
| D07 | **GNRa da fonte** é autoritativo; a calculada é só diagnóstico | A ONS já apura; recalcular em silêncio criaria divergência não declarada | Divergência fica visível e auditável | 2 | 1 | Recalcular sempre (rejeitada: sobrescreve dado oficial) |
| D08 | Join por **`id_subsistema`**, nunca por nome | ONS grava "Sudeste/Centro-Oeste" no constrained-off e "SUDESTE" no CMO | Elimina falha silenciosa de junção | 1 | 1 | Normalizar strings de nome (rejeitada: frágil) |
| D09 | `Decimal` com quantum `0.01` e `ROUND_HALF_UP` | Precisão monetária; `float` é inaceitável | Determinismo verificável por hash | 2 | 1 | `float` + arredondamento na exibição (rejeitada) |
| D10 | Veredito de reconciliação é **enum fechado de 5 valores** | O briefing lista 5 estados; a fundação não tem enum algum | UI e domínio falam a mesma língua | 1 | 1 | String livre (rejeitada) |

### B.3 Dados e persistência

| # | Decisão | Justificativa | Benefício | Compl. | Risco | Alternativa considerada |
|---|---|---|---|---|---|---|
| D11 | **Evoluir** o schema via migrations, não recriar | As 6 tabelas estão corretas; o motor está testado | Preserva trabalho validado | 3 | 2 — migrations encadeadas | Recriar do zero (rejeitada: descarte sem evidência) |
| D12 | PostgreSQL 16 com partição mensal e índices BRIN | Volume semi-horário cresce indefinidamente | Consulta por período permanece rápida | 4 | 3 — complexidade de partição | Tabela única (aceitável no início, ruim em 2 anos) |
| D13 | Paginação por **keyset** | `OFFSET` profundo é inviável com 10⁷ linhas | Latência estável em qualquer página | 3 | 2 | `OFFSET` (rejeitada) |
| D14 | Artefato bruto **imutável** com SHA-256 | Auditoria exige provar que o dado é o publicado | Permite reprocessar e demonstrar offline | 2 | 1 | Guardar só o normalizado (rejeitada: perde a prova) |
| D15 | Cenário guarda **snapshot imutável** | Premissa precisa ser reproduzível após republicação da fonte | Cálculo histórico continua válido | 2 | 1 | Referenciar o evento vivo (rejeitada: o passado mudaria) |

### B.4 Frontend

| # | Decisão | Justificativa | Benefício | Compl. | Risco | Alternativa considerada |
|---|---|---|---|---|---|---|
| D16 | Angular 21 standalone + **signals + zoneless** | CLI 21.2.10 instalado; signals são o modelo atual | Reatividade granular, menos change detection | 4 | 4 — exige disciplina total | Manter zone.js (fallback seguro, documentado) |
| D17 | Sem **NgRx** na v1 | Estado é majoritariamente server-state com filtros | Menos cerimônia e menos código | 3 | 2 — refatoração se crescer | NgRx com effects (rejeitada nesta escala) |
| D18 | Tabela em mobile vira **lista de cards**, não scroll horizontal | 9 colunas em 320px são inutilizáveis | Legibilidade real no celular | 3 | 2 | Scroll horizontal (rejeitada) |
| D19 | Herói da landing em **composição híbrida** (palco + 2 faixas) | Resolve foco único, descoberta dos 3 conteúdos e navegação | Melhor que carrossel ou painéis isolados | 4 | 3 — custo de implementação | Carrossel puro (rejeitada: esconde conteúdo) |
| D20 | **Mídia local** com poster e fallback; proibido iframe de terceiro | O AUREON embute YouTube com autoplay e sem fallback | LCP controlado, funciona offline, com legendas | 3 | 2 — peso de assets | Embed de terceiro (rejeitada) |
| D21 | `Border` decorativo e `Border-strong` para controles | `#22303F` mede 1,29:1 e reprova 3:1 | Conformidade WCAG 2.2 SC 1.4.11 | 1 | 1 | Usar `Border` em tudo (rejeitada) |
| D22 | Texto de dado sintético usa `#A78BFA` | `#8B5CF6` mede 4,09:1 e reprova 4,5:1 | Legibilidade do selo mais importante do produto | 1 | 1 | Manter `#8B5CF6` como texto (rejeitada) |

### B.5 Backend e operação

| # | Decisão | Justificativa | Benefício | Compl. | Risco | Alternativa considerada |
|---|---|---|---|---|---|---|
| D23 | **Monólito modular** | Transações atravessam ingestão → reconciliação → cálculo | Consistência onde o produto promete determinismo | 3 | 2 | Microserviços (rejeitada: consistência eventual) |
| D24 | Processamento pesado em **worker** (ARQ/RQ) | Ingestão de ~90s não pode ocupar worker da API | API permanece responsiva | 3 | 2 — mais um processo | Background tasks do FastAPI (aceitável até certo volume) |
| D25 | Ingestão de produção baixa **Parquet/CSV direto**, não via MCP | MCP não entrega o artefato bruto nem tem SLA | Garante hash e prova de origem | 2 | 1 | Ingestão via MCP (rejeitada como caminho principal) |
| D26 | Sessão em **cookie HttpOnly**, não `localStorage` | Token em `localStorage` é exposto a XSS (defeito do VERZEL) | Elimina a classe de ataque | 2 | 1 | JWT em localStorage (rejeitada) |
| D27 | DTOs **gerados** do OpenAPI com gate de hash | Impede divergência silenciosa DTO ↔ modelo | Contrato sempre sincronizado | 2 | 1 | DTOs escritos à mão (rejeitada) |
| D28 | Auditoria com **hash chain append-only** | Trilha precisa ser não repudiável | Integridade verificável por job | 3 | 2 — custo de escrita | Log simples (rejeitada) |

### B.6 Integrações de patrocinadores

| # | Decisão | Justificativa | Benefício | Compl. | Risco | Alternativa considerada |
|---|---|---|---|---|---|---|
| D29 | **Firecrawl não integrado** | ONS oferece CKAN + S3 estruturado; raspar HTML seria pior | Menos fragilidade e menos dependência | 1 | 2 — requisito de competição | Integrar para "cumprir tabela" (rejeitada) |
| D30 | **Resend integrado** apenas em notificação real de falha | Existe fluxo legítimo: falha de ingestão e reconciliação incompatível | Integração com função real | 2 | 2 | Integração decorativa (rejeitada) |
| D31 | **Devin fora do produto** | É ferramenta de engenharia, não componente de software | Honestidade arquitetural | 1 | 1 | Atribuir função artificial (rejeitada) |

**NECESSITA VALIDAÇÃO:** confirmar no regulamento vigente do Hack Brasil 2026 se há exigência formal de integração de patrocinador. Se houver, ela é requisito de competição declarado separadamente da arquitetura de domínio — nunca camuflada de funcionalidade do produto.

---

## FECHAMENTO

### O que este documento decide

1. **Um produto**, uma aplicação Angular com dois módulos (público e operacional) que compartilham Design System.
2. **Um backend** FastAPI modular com domínio puro, PostgreSQL e pipeline rastreável.
3. **Uma identidade** escura, técnica e precisa, com uma landing cinematográfica e um app funcional, unidos por tokens.
4. **Uma correção de rumo** em relação à fundação: o motor de cálculo é preservado; o invariante de preço é corrigido; a associação ganha evidência; o cenário ganha snapshot.
5. **Um compromisso** verificável: nenhum número sem origem, nenhuma associação sem evidência, nenhum cálculo sem memória, nenhum dado sintético sem selo.

### O que este documento recusa

- Recusa a landing antes da espinha.
- Recusa "dashboard genérico" como destino.
- Recusa proximidade temporal como associação.
- Recusa a palavra "prejuízo" como saída do produto.
- Recusa a CCEE como dependência de demonstração.
- Recusa integração de patrocinador sem função real.
- Recusa `!important`, `::ng-deep`, `@import`, hex literal em componente.
- Recusa status que dependem só de cor.
- Recusa progresso inventado.
- Recusa "está pronto" sem evidência de execução.

### A frase que resume o produto

> **O FlexCurtail não diz quanto você perdeu. Ele prova de onde veio cada número — e deixa você declarar, com seu próprio percentual, o que quer simular em cima disso.**

É essa distinção que separa uma plataforma de inteligência energética de uma calculadora com tema escuro.

---

**Fim da especificação.**
**Versão 1.0 · 25 de novembro de 2026**
**Documento normativo para implementação.**
