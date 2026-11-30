import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  inject,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';

import { BadgeComponent } from '../../design-system/badge/badge.component';
import { MidiaCenaComponent } from '../../shared/midia-cena.component';
import { DigitalGridComponent } from './digital-grid.component';
import { FlipCardComponent } from '../../shared/flip-card.component';
import { FluxoEnergiaComponent } from './fluxo-energia.component';
import { InnerEnergyComponent } from './inner-energy.component';
import { CAPITULOS, FATOS, MIDIA_TURBINA } from './capitulos';

@Component({
  selector: 'fc-landing',
  standalone: true,
  imports: [
    CommonModule,
    RouterLink,
    BadgeComponent,
    MidiaCenaComponent,
    DigitalGridComponent,
    InnerEnergyComponent,
    FlipCardComponent,
    FluxoEnergiaComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <a class="fc-skip-link" href="#conteudo-principal">Pular para o conteudo</a>

    <!-- ============================================================ NAV -->
    <header class="nav">
      <div class="nav__inner">
        <a routerLink="/" class="nav__brand" aria-label="FlexCurtail, inicio">
          <span class="nav__mark" aria-hidden="true"></span>
          <span class="nav__brand-text">FlexCurtail</span>
        </a>
        <nav class="nav__links" aria-label="Navegacao principal">
          <a href="#problema">Problema</a>
          <a href="#plataforma">Plataforma</a>
          <a href="#pipeline">Pipeline</a>
          <a href="#metodologia">Metodologia</a>
          <a href="#fontes">Fontes</a>
        </nav>
        <a routerLink="/entrar" class="nav__cta">Acessar</a>
      </div>
    </header>

<main id="conteudo-principal">
      <!-- ======================================================== 1. HERO -->
      <section
        id="hero"
        data-secao="hero"
        class="hero"
        aria-labelledby="hero-titulo"
      >
        <!--
          O vídeo da turbina é o mesmo do capítulo Wind Energy — um único
          arquivo. Aqui o tratamento é de abertura: recorte amplo, parallax
          forte, texto entrando em sequência.
        -->
        <div class="hero__midia">
          <fc-midia-cena
            cenaId="hero"
            [video]="midiaHero.video"
            [videoMobile]="midiaHero.videoMobile"
            [poster]="midiaHero.poster"
            [posterMobile]="midiaHero.posterMobile"
            [alt]="midiaHero.alt"
            [temAudio]="midiaHero.temAudio"
            prioridade="alta"
            [parallax]="true"
          />
        </div>

        <div class="hero__conteudo">
          <p class="hero__marca anim-entrada">
            FlexCurtail · Energy Intelligence
          </p>

          <h1 id="hero-titulo" class="hero__titulo">
            <span class="hero__linha anim-entrada">Reconciliar restrição</span>
            <span class="hero__linha hero__linha--destaque anim-entrada">
              de geração com preço
            </span>
            <span class="hero__linha anim-entrada">— e provar cada decisão</span>
          </h1>

          <p class="hero__lead anim-entrada">
            O FlexCurtail cruza eventos de constrained-off com observações de
            preço usando cinco evidências obrigatórias. Cada associação carrega
            memória de cálculo verificável e entra numa trilha de auditoria
            encadeada por hash.
          </p>

          <div class="hero__acoes anim-entrada">
            <a routerLink="/entrar" class="btn-hero btn-hero--primario">
              Acessar a plataforma
            </a>
            <a href="#metodologia" class="btn-hero btn-hero--secundario">
              Explorar a metodologia
            </a>
          </div>

          <dl class="hero__fatos anim-entrada">
            @for (f of fatos; track f.rotulo) {
              <div class="hero__fato">
                <dt class="hero__fato-valor fc-mono">{{ f.valor }}</dt>
                <dd class="hero__fato-rotulo">{{ f.rotulo }}</dd>
              </div>
            }
          </dl>
        </div>

        <a
          href="#capitulos"
          class="hero__rolar"
          aria-label="Ir para os capítulos audiovisuais"
        >
          <span class="hero__rolar-texto">Explorar</span>
          <span class="hero__rolar-linha" aria-hidden="true"></span>
        </a>
      </section>

      <!-- ========================================= 1a. DIGITAL GRID -->
      <fc-digital-grid />

      <!-- ========================================== 1b. INNER ENERGY -->
      <fc-inner-energy />

      <!-- =============================================== 1c. CAPÍTULOS -->
      <!--
        Narrativa audiovisual. Cada capítulo é uma cena que ocupa a tela; a
        rolagem conduz a passagem de uma para a outra. Título e texto entram e
        saem sincronizados com a mídia via ScrollTrigger.
      -->
      <section
        id="capitulos"
        data-secao="capitulos"
        class="capitulos"
        aria-labelledby="capitulos-titulo"
      >
        <header class="capitulos__cabecalho">
          <p class="capitulos__eyebrow anim-revelar">Três capítulos</p>
          <h2 id="capitulos-titulo" class="capitulos__titulo anim-revelar">
            Do vento à decisão
          </h2>
          <p class="capitulos__lead anim-revelar">
            A energia eólica é gerada, restringida, transmitida e então
            valorada. Cada capítulo mostra uma etapa — e o que o FlexCurtail
            faz nela.
          </p>
        </header>

        <nav class="capitulos__nav" aria-label="Capítulos">
          @for (c of capitulos; track c.id; let i = $index) {
            <button
              type="button"
              class="capitulos__nav-item"
              [class.is-ativo]="capituloAtivo() === i"
              [attr.aria-current]="capituloAtivo() === i ? 'true' : null"
              (click)="irParaCapitulo(i)"
            >
              <span class="capitulos__nav-num fc-mono">{{ c.numero }}</span>
              <span class="capitulos__nav-rotulo">{{ c.rotulo }}</span>
            </button>
          }
        </nav>

        <div class="cenas">
          @for (c of capitulos; track c.id; let i = $index) {
            <article
              class="cena-capitulo"
              [attr.id]="'capitulo-' + c.id"
              [attr.data-cena]="c.id"
              [attr.aria-labelledby]="'capitulo-titulo-' + c.id"
            >
              <div class="cena-capitulo__midia">
                <fc-midia-cena
                  [cenaId]="'capitulo-' + c.id"
                  [video]="c.midia.video"
                  [videoMobile]="c.midia.videoMobile"
                  [poster]="c.midia.poster"
                  [posterMobile]="c.midia.posterMobile"
                  [alt]="c.midia.alt"
                  [temAudio]="c.midia.temAudio"
                  [parallax]="true"
                />
                <span class="cena-capitulo__numero fc-mono" aria-hidden="true">
                  {{ c.numero }}
                </span>
              </div>

              <div class="cena-capitulo__texto">
                <p class="cena-capitulo__rotulo">{{ c.rotulo }}</p>
                <h3
                  [attr.id]="'capitulo-titulo-' + c.id"
                  class="cena-capitulo__titulo"
                >
                  {{ c.titulo }}
                </h3>
                <p class="cena-capitulo__descricao">{{ c.descricao }}</p>

                <ul class="cena-capitulo__topicos">
                  @for (top of c.topicos; track top) {
                    <li>{{ top }}</li>
                  }
                </ul>

                @if (c.id === 'wind') {
                  <fc-fluxo-energia />
                }

                @if (c.acao) {
                  <a class="cena-capitulo__acao" [href]="c.acao.href">
                    {{ c.acao.rotulo }}
                    <span aria-hidden="true">→</span>
                  </a>
                }
              </div>

              <span class="cena-capitulo__indice fc-mono" aria-hidden="true">
                {{ c.numero }} / 03
              </span>
            </article>
          }
        </div>
      </section>

            <!-- ==================================================== 2. PROBLEMA -->
      <section id="problema" data-secao="problema" class="secao" aria-labelledby="problema-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">O problema</p>
          <h2 id="problema-titulo" class="secao__titulo">
            O dado existe. A correspondencia, nao.
          </h2>
          <p class="secao__lead">
            Uma restricao de geracao registrada as 14h30 em um conjunto eolico do
            Nordeste precisa encontrar a observacao de preco do mesmo subsistema e
            do mesmo intervalo. Sem isso, o numero nao significa nada.
          </p>

          <div class="cards-3">
            <article class="card">
              <h3>Fontes com granularidades diferentes</h3>
              <p>
                Eventos chegam em intervalos semi-horarios; precos seguem
                publicacao propria. Casar por proximidade temporal produz
                falsos positivos.
              </p>
            </article>
            <article class="card">
              <h3>Republicacao silenciosa</h3>
              <p>
                A fonte corrige um arquivo e o numero muda. Sem hash do artefato e
                versionamento, o historico se perde.
              </p>
            </article>
            <article class="card">
              <h3>Ausencia de trilha</h3>
              <p>
                Uma planilha nao prova de onde veio o valor. Sem memoria de
                calculo, a conclusao nao e auditavel.
              </p>
            </article>
          </div>
        </div>
      </section>

      <!-- ================================================== 3. CURTAILMENT -->
      <section id="curtailment" data-secao="curtailment" class="secao secao--alt" aria-labelledby="curtail-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Contexto tecnico</p>
          <h2 id="curtail-titulo" class="secao__titulo">O que e curtailment</h2>
          <div class="duas">
            <div>
              <p>
                <strong>Constrained-off</strong> e a reducao da geracao de uma
                usina por restricao operativa do sistema — nao por falta de
                recurso, mas por limite de transmissao, confiabilidade ou
                seguranca eletrica.
              </p>
              <p>
                O ONS publica, para cada intervalo semi-horario e cada conjunto:
                geracao verificada, geracao de referencia, geracao limitada,
                disponibilidade e a energia nao realizada apurada (GNRa).
              </p>
              <p>
                A GNRa da fonte e o valor <strong>autoritativo</strong>. Qualquer
                valor calculado por nos e diagnostico — e a divergencia entre os
                dois e registrada, nunca escondida.
              </p>
            </div>
            <aside class="formula-box">
              <p class="formula-box__rotulo">Energia restringida</p>
              <pre class="formula-box__cod">energia_mwh =
  Σ (potencia_mwmed_i × duracao_horas_i)</pre>
              <p class="formula-box__rotulo">GNRa calculada (diagnostico)</p>
              <pre class="formula-box__cod">max(referencia − geracao, 0)</pre>
              <p class="formula-box__nota">
                A duracao vem do intervalo real. Nunca assumimos 30 minutos por
                conveniencia.
              </p>
            </aside>
          </div>
        </div>
      </section>

      <!-- =================================================== 4. PLATAFORMA -->
      <section id="plataforma" data-secao="plataforma" class="secao" aria-labelledby="plataforma-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">A plataforma</p>
          <h2 id="plataforma-titulo" class="secao__titulo">
            Um motor de reconciliacao, nao um dashboard
          </h2>
          <p class="secao__lead">
            O FlexCurtail nao soma energia e multiplica por preco. Ele decide se
            dois registros podem ser associados, registra por que, e guarda a prova.
          </p>

          <div class="cards-4 cards-4--flip">
            <fc-flip-card
              rotulo="01 · Verificação"
              titulo="Evidência antes de conclusão"
              resumo="Cinco verificações obrigatórias. Sem todas, não há associação."
              detalhe="Identificador, período, unidade, semântica e dado. Cada evidência é avaliada como passa, alerta ou falha. Uma falha obrigatória impede o veredito ASSOCIATED — o registro fica como insuficiente, nunca como associado por aproximação."
            />
            <fc-flip-card
              rotulo="02 · Congelamento"
              titulo="Snapshot imutável"
              resumo="Cada cenário congela evento, preço e energia no momento da criação."
              detalhe="O cenário guarda cópia dos valores usados, não referências vivas. Se a fonte republicar o dado depois, o cálculo antigo continua reproduzível com o que existia na hora — e a diferença fica registrada como nova versão."
            />
            <fc-flip-card
              rotulo="03 · Cálculo"
              titulo="Memória com hash"
              resumo="A fórmula, as entradas e os intermediários geram um SHA-256."
              detalhe="A memória registra fórmula, entradas, intermediários, unidades, fontes e limitações. O hash é calculado sobre essa estrutura serializada: qualquer alteração em qualquer campo muda o hash e é detectável."
            />
            <fc-flip-card
              rotulo="04 · Auditoria"
              titulo="Cadeia auditável"
              resumo="Cada evento de auditoria referencia o hash do anterior."
              detalhe="Criação de cenário, execução de cálculo e mudanças de estado entram na mesma cadeia. O encadeamento é o que torna a adulteração detectável: um elo alterado invalida todos os seguintes."
            />
          </div>
        </div>
      </section>

      <!-- ================================================== 5. COMO FUNCIONA -->
      <section id="como-funciona" data-secao="como-funciona" class="secao secao--alt" aria-labelledby="como-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Como funciona</p>
          <h2 id="como-titulo" class="secao__titulo">
            Da restricao ao valor de referencia
          </h2>

          <ol class="passos">
            <li class="passos__item">
              <span class="passos__num fc-mono">1</span>
              <div>
                <h3>Coleta e preservacao</h3>
                <p>
                  O arquivo da ONS e baixado e o SHA-256 e calculado durante a
                  leitura. O artefato e preservado com proveniencia.
                </p>
              </div>
            </li>
            <li class="passos__item">
              <span class="passos__num fc-mono">2</span>
              <div>
                <h3>Normalizacao e validacao</h3>
                <p>
                  CSV vira registro tipado. Linha invalida gera diagnostico com
                  numero de linha — nunca e descartada em silencio.
                </p>
              </div>
            </li>
            <li class="passos__item">
              <span class="passos__num fc-mono">3</span>
              <div>
                <h3>Aplicacao das cinco evidencias</h3>
                <p>
                  Identificador, periodo, unidade, semantica e dado sao verificados
                  contra o candidato de preco.
                </p>
              </div>
            </li>
            <li class="passos__item">
              <span class="passos__num fc-mono">4</span>
              <div>
                <h3>Veredito e cenario</h3>
                <p>
                  A associacao recebe um dos cinco vereditos. Sobre as associadas,
                  um cenario aplica a premissa percentual.
                </p>
              </div>
            </li>
            <li class="passos__item">
              <span class="passos__num fc-mono">5</span>
              <div>
                <h3>Calculo e memoria</h3>
                <p>
                  Aritmetica decimal, quantum 0,01, ROUND_HALF_UP. O resultado
                  carrega a memoria que o reproduz.
                </p>
              </div>
            </li>
          </ol>
        </div>
      </section>

      <!-- ===================================================== 6. PIPELINE -->
      <section id="pipeline" data-secao="pipeline" class="secao" aria-labelledby="pipeline-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Pipeline de dados</p>
          <h2 id="pipeline-titulo" class="secao__titulo">Oito etapas, sem atalho</h2>

          <!--
            Pipeline sequencial. Cada etapa entra em ordem (stagger por
            ScrollTrigger) e o trilho à esquerda avança conforme as etapas
            aparecem. Nada é preso na tela: a rolagem continua nativa.
          -->
          <div class="pipeline-wrap">
            <div class="pipeline-trilho" aria-hidden="true">
              <span class="pipeline-trilho__progresso"></span>
            </div>

            <ol class="pipeline">
              @for (e of pipeline; track e.n; let i = $index) {
                <li class="pipeline__etapa" [attr.data-etapa]="i">
                  <span class="pipeline__n fc-mono">{{ e.n }}</span>
                  <span class="pipeline__corpo">
                    <span class="pipeline__nome">{{ e.nome }}</span>
                    <span class="pipeline__desc">{{ e.desc }}</span>
                  </span>
                </li>
              }
            </ol>
          </div>
        </div>
      </section>

      <!-- =================================================== 7. INTELIGENCIA -->
      <section id="inteligencia" data-secao="inteligencia" class="secao secao--alt" aria-labelledby="intel-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Inteligencia e analise</p>
          <h2 id="intel-titulo" class="secao__titulo">Cenarios parametricos</h2>
          <p class="secao__lead">
            O percentual de alocacao e uma premissa que voce declara — nao uma
            elegibilidade regulatoria. Comparar cenarios e comparar premissas.
          </p>

          <div class="cenario-demo">
            <div class="cenario-demo__linha">
              <span class="cenario-demo__rotulo">Energia restringida</span>
              <span class="cenario-demo__valor fc-mono">4,160 MWh</span>
            </div>
            <div class="cenario-demo__linha">
              <span class="cenario-demo__rotulo">Preco de referencia (CMO)</span>
              <span class="cenario-demo__valor fc-mono">R$ 244,00 / MWh</span>
            </div>
            <div class="cenario-demo__linha">
              <span class="cenario-demo__rotulo">Valor de referencia</span>
              <span class="cenario-demo__valor fc-mono">R$ 1.015,04</span>
            </div>
            <div class="cenario-demo__divisor" aria-hidden="true"></div>
            <div class="cenario-demo__linha cenario-demo__linha--destaque">
              <span class="cenario-demo__rotulo">Cenario a 25%</span>
              <span class="cenario-demo__valor fc-mono">R$ 253,76</span>
            </div>
            <div class="cenario-demo__linha">
              <span class="cenario-demo__rotulo">Cenario a 50%</span>
              <span class="cenario-demo__valor fc-mono">R$ 507,52</span>
            </div>
            <p class="cenario-demo__nota">
              Exemplo aritmetico da formula. Nao representa caso real nem
              indenizacao.
            </p>
          </div>
        </div>
      </section>

      <!-- ================================================ 8. RASTREABILIDADE -->
      <section id="rastreabilidade" data-secao="rastreabilidade" class="secao" aria-labelledby="rastro-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Rastreabilidade</p>
          <h2 id="rastro-titulo" class="secao__titulo">A prova acompanha o numero</h2>

          <div class="duas">
            <div class="cards-2">
              <fc-flip-card
                rotulo="Integridade"
                titulo="Integridade dos dados"
                resumo="O artefato bruto é preservado com hash SHA-256 e proveniência registrada."
                detalhe="Cada download gera um registro com URL de origem, instante da coleta e hash do conteúdo. O artefato bruto é guardado sem transformação — a normalização acontece em etapa separada. É por isso que se pode voltar ao arquivo original e conferir qualquer linha depois."
              />
              <fc-flip-card
                rotulo="Memória de cálculo"
                titulo="Memória de cálculo"
                resumo="Fórmula, entradas, intermediários, unidades, fontes e limitações — serializados e hasheados."
                detalhe="A memória não guarda só o resultado: guarda o caminho. Quantum 0,01, arredondamento ROUND_HALF_UP, versão das regras e os valores exatos que entraram. O SHA-256 fecha o conjunto, então qualquer alteração em qualquer campo muda o hash."
              />
              <fc-flip-card
                rotulo="Versionamento"
                titulo="Versionamento de fonte"
                resumo="Republicação atualiza o registro e incrementa a versão. O histórico não é apagado."
                detalhe="Quando a fonte publica um arquivo com hash diferente, o sistema cria uma nova versão em vez de sobrescrever. O vínculo entre versão e resultado é preservado: um cálculo antigo continua apontando para a versão que o originou."
              />
              <fc-flip-card
                rotulo="Reprocessamento"
                titulo="Reprocessamento e auditoria"
                resumo="Reingestão é idempotente; toda escrita entra na cadeia encadeada por hash."
                detalhe="Reprocessar o mesmo artefato não duplica registros — o hash identifica a versão exata. Cada evento de auditoria referencia o hash do anterior, e a verificação recalcula a cadeia inteira para apontar o primeiro elo inconsistente."
              />
            </div>

            <aside class="memoria-demo">
              <p class="memoria-demo__rotulo">Memoria de calculo (exemplo)</p>
              <dl class="memoria-demo__lista">
                <div><dt>formula</dt><dd class="fc-mono">valor × percentual / 100</dd></div>
                <div><dt>entradas</dt><dd class="fc-mono">energia, preco</dd></div>
                <div><dt>quantum</dt><dd class="fc-mono">0.01</dd></div>
                <div><dt>arredondamento</dt><dd class="fc-mono">ROUND_HALF_UP</dd></div>
                <div><dt>versao_regras</dt><dd class="fc-mono">2026.1</dd></div>
                <div>
                  <dt>hash</dt>
                  <dd class="fc-mono memoria-demo__hash">1a9f0776…</dd>
                </div>
              </dl>
            </aside>
          </div>
        </div>
      </section>

      <!-- ================================================== 9. METODOLOGIA -->
      <section id="metodologia" data-secao="metodologia" class="secao secao--alt" aria-labelledby="metodo-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Metodologia</p>
          <h2 id="metodo-titulo" class="secao__titulo">Formulas, unidades e limites</h2>

          <div class="metodo">
            <div class="metodo__bloco">
              <h3>Formulas</h3>
              <pre class="metodo__cod">duracao_horas = (fim - inicio) em horas

energia_mwh =
  Σ (potencia_mwmed_i × duracao_horas_i)

gnra_calculada_mwh =
  max(referencia - geracao, 0)

valor_referencia =
  quantize(energia × preco, 0.01, ROUND_HALF_UP)

valor_alocado =
  quantize(valor_referencia × percentual / 100,
           0.01, ROUND_HALF_UP)</pre>
            </div>

            <div class="metodo__bloco">
              <h3>Unidades e precisao</h3>
              <ul class="metodo__lista">
                <li>Energia em <strong>MWh</strong></li>
                <li>Preco em <strong>BRL/MWh</strong></li>
                <li>Duracao em <strong>horas decimais</strong></li>
                <li>Aritmetica <strong>decimal</strong> (precisao 28)</li>
                <li>Quantum monetario <strong>0,01</strong></li>
                <li>Preco negativo <strong>e valido</strong> quando a fonte publica</li>
              </ul>
            </div>

            <div class="metodo__bloco metodo__bloco--limite">
              <h3>Limites de interpretacao</h3>
              <ul class="metodo__lista">
                <li>Nao representa prejuizo financeiro comprovado</li>
                <li>Nao representa indenizacao ou compensacao</li>
                <li>Nao representa credito reconhecido</li>
                <li>Nao representa liquidacao oficial</li>
                <li>Nao representa elegibilidade regulatoria</li>
                <li>Valor de referencia e exercicio parametrico</li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      <!-- ====================================================== 10. FONTES -->
      <section id="fontes" data-secao="fontes" class="secao" aria-labelledby="fontes-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Fontes de dados</p>
          <h2 id="fontes-titulo" class="secao__titulo">Origem declarada, sempre</h2>

          <div class="fontes-tabela">
            <table class="tabela-fontes">
              <caption class="fc-visually-hidden">
                Fontes de dados e seu estado de validacao
              </caption>
              <thead>
                <tr>
                  <th scope="col">Fonte</th>
                  <th scope="col">Conteudo</th>
                  <th scope="col">Estado</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>ONS — Dados Abertos</td>
                  <td>Restricao de geracao e CMO semi-horario</td>
                  <td><fc-badge label="Validada" tone="validada" /></td>
                </tr>
                <tr>
                  <td>CCEE</td>
                  <td>PLD e liquidacao</td>
                  <td><fc-badge label="Operacional" tone="operacional" /></td>
                </tr>
                <tr>
                  <td>Gerador interno</td>
                  <td>Dados sinteticos para demonstracao</td>
                  <td><fc-badge label="Sintetico" tone="synthetic" /></td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="cards-3 cards-3--espaco">
            <article class="card card--real">
              <h3>REAL</h3>
              <p>Baixado de fonte publica, com hash e data de coleta registrados.</p>
            </article>
            <article class="card card--sintetico">
              <h3>SINTETICO</h3>
              <p>
                Gerado internamente para demonstracao. Nunca e associado a dado
                real e sempre aparece marcado.
              </p>
            </article>
            <article class="card card--nao-validado">
              <h3>NAO VALIDADO</h3>
              <p>
                Fonte identificada mas sem validacao de disponibilidade. Nao
                alimenta a demonstracao.
              </p>
            </article>
          </div>
        </div>
      </section>

      <!-- =============================================== 11. SEGURANCA -->
      <section id="seguranca" data-secao="seguranca" class="secao secao--alt" aria-labelledby="seguranca-titulo">
        <div class="secao__inner">
          <p class="secao__eyebrow">Seguranca e confiabilidade</p>
          <h2 id="seguranca-titulo" class="secao__titulo">Integridade verificavel</h2>

          <div class="cards-4">
            <article class="card">
              <h3>Sessao em cookie HttpOnly</h3>
              <p>Token assinado com HMAC-SHA256. Nada em localStorage.</p>
            </article>
            <article class="card">
              <h3>RBAC no servidor</h3>
              <p>Quatro papeis verificados em cada requisicao, nao so na interface.</p>
            </article>
            <fc-flip-card
              rotulo="Integridade"
              titulo="Hash chain"
              resumo="Auditoria encadeada. Verificação recalculando cada hash."
              detalhe="Além de encadear, a verificação é executável sob demanda: o sistema recalcula SHA-256 de cada evento na ordem da sequência e compara com o valor gravado. O relatório informa quantos elos foram conferidos e quantos falharam."
            />
            <fc-flip-card
              rotulo="Reprocessamento"
              titulo="Idempotência"
              resumo="Reingestão do mesmo artefato é detectada pelo hash SHA-256."
              detalhe="O hash do artefato identifica a versão exata do arquivo publicado. Reprocessar o mesmo arquivo não duplica registros: a execução reconhece o hash e trata como a mesma versão. Uma republicação com conteúdo diferente gera hash novo e incrementa a versão."
            />
          </div>

          <div class="aviso-limite">
            <p class="aviso-limite__titulo">Limitacoes declaradas</p>
            <ul>
              <li>A CCEE nao esta validada — nenhum dado de PLD e exibido.</li>
              <li>Concorrencia demonstrada com conexoes independentes, nao multi-host.</li>
              <li>Particionamento mensal das tabelas maiores esta previsto, nao aplicado.</li>
              <li>Protecao de imutabilidade nao resiste a <code>object.__setattr__</code> deliberado.</li>
            </ul>
          </div>
        </div>
      </section>

      <!-- ========================================================= 12. CTA -->
      <section id="cta" data-secao="cta" class="cta" aria-labelledby="cta-titulo">
        <div class="cta__inner">
          <h2 id="cta-titulo" class="cta__titulo">
            Veja a reconciliacao acontecer sobre dados reais
          </h2>
          <p class="cta__texto">
            A demonstracao usa dados publicos da ONS. Dados sinteticos aparecem
            sempre identificados.
          </p>
          <div class="cta__acoes">
            <a routerLink="/entrar" class="btn-hero btn-hero--primary">
              Acessar a plataforma
            </a>
            <a href="#metodologia" class="btn-hero btn-hero--ghost">
              Revisar metodologia
            </a>
          </div>
        </div>
      </section>
    </main>

    <!-- ========================================================== 13. FOOTER -->
    <footer id="footer" data-secao="footer" class="footer">
      <div class="footer__inner">
        <div class="footer__marca">
          <span class="nav__mark" aria-hidden="true"></span>
          <span class="footer__nome">FlexCurtail Reconciliation</span>
          <p class="footer__desc">
            Reconciliacao entre restricao de geracao e preco de referencia, com
            memoria de calculo auditavel.
          </p>
        </div>

        <nav class="footer__nav" aria-label="Rodape">
          <div>
            <h3>Produto</h3>
            <a href="#plataforma">Plataforma</a>
            <a href="#pipeline">Pipeline</a>
            <a routerLink="/entrar">Acessar</a>
          </div>
          <div>
            <h3>Metodologia</h3>
            <a href="#metodologia">Formulas</a>
            <a href="#fontes">Fontes</a>
            <a href="#metodologia">Limites</a>
          </div>
          <div>
            <h3>Tecnico</h3>
            <a routerLink="/design-system">Design system</a>
            <a href="#seguranca-titulo">Seguranca</a>
          </div>
        </nav>
      </div>

      <div class="footer__base">
        <p>
          FlexCurtail · Energy Intelligence. Os valores apresentados são
          estimativas de referência, não liquidação oficial, e não determinam
          direito legal a indenização.
        </p>
        <p class="footer__nota">
          Dados de restrição e preço vêm de fontes públicas oficiais (ONS e
          CCEE). Os cálculos são exercícios paramétricos sobre premissas
          declaradas e não substituem apuração regulatória.
        </p>
      </div>
    </footer>
  `,
  styleUrl: './landing.component.scss',
})
export class LandingComponent implements OnInit, OnDestroy {
  private readonly host = inject(ElementRef<HTMLElement>);

  /** Os três capítulos audiovisuais. */
  readonly capitulos = CAPITULOS;

  /** Números medidos do produto. */
  readonly fatos = FATOS;

  /** Mídia do hero: a mesma do capítulo Wind Energy. */
  readonly midiaHero = MIDIA_TURBINA;

  /** Índice do capítulo em foco. */
  readonly capituloAtivo = signal(0);

  readonly pipeline = [
    { n: '01', nome: 'Coleta', desc: 'Download do artefato publico' },
    { n: '02', nome: 'Preservacao', desc: 'Hash SHA-256 e proveniencia' },
    { n: '03', nome: 'Normalizacao', desc: 'CSV para registro tipado' },
    { n: '04', nome: 'Validacao', desc: 'Diagnostico por linha' },
    { n: '05', nome: 'Reconciliacao', desc: 'Cinco evidencias obrigatorias' },
    { n: '06', nome: 'Calculo', desc: 'Decimal, quantum 0,01' },
    { n: '07', nome: 'Auditoria', desc: 'Cadeia encadeada por hash' },
    { n: '08', nome: 'Apresentacao', desc: 'Interface com origem visivel' },
  ];

  private ctxGsap?: { revert: () => void };
  private observador?: IntersectionObserver;
  private temporizadores: ReturnType<typeof setTimeout>[] = [];

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    const semMovimento = window.matchMedia(
      '(prefers-reduced-motion: reduce)',
    ).matches;

    // Sem movimento: o conteúdo aparece imediatamente, sem animação.
    if (semMovimento) {
      document.documentElement.setAttribute('data-landing-pausada', 'true');
      this.inicializarCapituloAtivo();
      return;
    }

    void this.inicializarAnimacoes();
    this.inicializarCapituloAtivo();
  }

  ngOnDestroy(): void {
    this.ctxGsap?.revert();
    this.ctxGsap = undefined;
    this.observador?.disconnect();
    this.observador = undefined;
    for (const t of this.temporizadores) clearTimeout(t);
    this.temporizadores = [];
    document.documentElement.removeAttribute('data-landing-pausada');
  }

  /** Rola até um capítulo. Scroll nativo, sem hijacking. */
  irParaCapitulo(i: number): void {
    this.capituloAtivo.set(i);
    const alvo = this.host.nativeElement.querySelector(
      '#capitulo-' + CAPITULOS[i].id,
    ) as HTMLElement | null;
    if (!alvo) return;

    const suave = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const destino = alvo.getBoundingClientRect().top + window.scrollY;

    window.scrollTo({ top: destino, behavior: suave ? 'smooth' : 'auto' });

    const titulo = alvo.querySelector('h3') as HTMLElement | null;
    titulo?.setAttribute('tabindex', '-1');
    this.temporizadores.push(
      setTimeout(() => titulo?.focus({ preventScroll: true }), suave ? 620 : 0),
    );
  }

  // ------------------------------------------------------------------ interno

  /**
   * Entrada do hero e narrativa das cenas.
   *
   * GSAP é importado dinamicamente: não entra no bundle inicial. Se a
   * importação falhar (offline, CSP), o atributo de pausa não é setado e o
   * CSS já deixa todo o conteúdo visível — a página continua legível.
   */
  private async inicializarAnimacoes(): Promise<void> {
    try {
      const [{ gsap }, { ScrollTrigger }] = await Promise.all([
        import('gsap'),
        import('gsap/ScrollTrigger'),
      ]);
      gsap.registerPlugin(ScrollTrigger);

      if (!this.host) return;
      const raiz = this.host.nativeElement as HTMLElement;

      this.ctxGsap = gsap.context(() => {
        // --- 1. Entrada do hero, em sequência
        const entradas = raiz.querySelectorAll('.hero .anim-entrada');
        if (entradas.length) {
          gsap.fromTo(
            entradas,
            { y: 26, opacity: 0, filter: 'blur(6px)' },
            {
              y: 0,
              opacity: 1,
              filter: 'blur(0px)',
              duration: 1.05,
              ease: 'power3.out',
              stagger: 0.11,
              delay: 0.18,
            },
          );
        }

        // --- 2. Revelações genéricas por seção
        raiz.querySelectorAll('.anim-revelar').forEach((el) => {
          gsap.fromTo(
            el,
            { y: 44, opacity: 0 },
            {
              y: 0,
              opacity: 1,
              duration: 0.9,
              ease: 'power3.out',
              scrollTrigger: { trigger: el, start: 'top 86%', once: true },
            },
          );
        });

        // --- 3. Narrativa das cenas
        this.animarCenas(gsap, raiz);

        // --- 4. Pipeline sequencial das oito etapas
        this.animarPipeline(gsap, ScrollTrigger, raiz);

        // --- 4. Hero: o texto se afasta ao rolar (profundidade)
        const conteudoHero = raiz.querySelector('.hero__conteudo');
        const secaoHero = raiz.querySelector('#hero');
        if (conteudoHero && secaoHero) {
          gsap.to(conteudoHero, {
            y: -60,
            opacity: 0.25,
            ease: 'none',
            scrollTrigger: {
              trigger: secaoHero,
              start: 'top top',
              end: 'bottom top',
              scrub: 0.6,
            },
          });
        }
      }, raiz);

      this.temporizadores.push(setTimeout(() => ScrollTrigger.refresh(), 400));
    } catch {
      document.documentElement.removeAttribute('data-landing-pausada');
    }
  }

  /**
   * Passagem entre cenas.
   *
   * Cada cena ocupa uma viewport. Ao entrar, a mídia faz uma passagem de
   * escala/opacidade; o texto sobe e entra. Ao sair, o texto se afasta e perde
   * opacidade. É crossfade conduzido pela rolagem, não aparição de borda.
   */
  private animarCenas(
    gsap: typeof import('gsap').gsap,
    raiz: HTMLElement,
  ): void {
    const cenas = raiz.querySelectorAll<HTMLElement>('.cena-capitulo');

    cenas.forEach((cena) => {
      const midia = cena.querySelector('.cena-capitulo__midia');
      const texto = cena.querySelector('.cena-capitulo__texto');

      if (midia) {
        gsap.fromTo(
          midia,
          { scale: 1.14, opacity: 0.35 },
          {
            scale: 1,
            opacity: 1,
            ease: 'none',
            scrollTrigger: {
              trigger: cena,
              start: 'top bottom',
              end: 'top 35%',
              scrub: 0.7,
            },
          },
        );
        gsap.to(midia, {
          scale: 1.06,
          opacity: 0.4,
          ease: 'none',
          scrollTrigger: {
            trigger: cena,
            start: 'bottom 72%',
            end: 'bottom top',
            scrub: 0.7,
          },
        });
      }

      if (texto) {
        gsap.fromTo(
          texto,
          { y: 56, opacity: 0 },
          {
            y: 0,
            opacity: 1,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: cena,
              start: 'top 68%',
              end: 'top 22%',
              scrub: 0.5,
            },
          },
        );
        gsap.to(texto, {
          y: -46,
          opacity: 0,
          ease: 'power2.in',
          scrollTrigger: {
            trigger: cena,
            start: 'bottom 88%',
            end: 'bottom 34%',
            scrub: 0.5,
          },
        });
      }
    });
  }

  /**
   * Pipeline sequencial: 1 → 2 → 3 … → 8.
   *
   * Cada etapa entra em ordem conforme a seção sobe pela viewport. O trilho
   * vertical avança em paralelo, e a etapa "atual" recebe destaque. A rolagem
   * nunca é presa: o efeito é `scrub`, ou seja, a posição é função da rolagem.
   */
  /**
   * Pipeline sequencial e REVERSÍVEL.
   *
   * ## Defeito corrigido (V2.2)
   *
   * A versão anterior usava `once: true` no ScrollTrigger. As oito etapas
   * entravam em stagger e a animação **nunca revertia**: ao rolar de volta, os
   * cards ficavam todos visíveis e a etapa 8 permanecia destacada — o usuário
   * relatou exatamente isso ("fica preso na etapa 8").
   *
   * ## Como funciona agora
   *
   * Um único ScrollTrigger com `scrub` controla um progresso de 0 a 1 ao longo
   * da seção. Esse progresso é usado para duas coisas:
   *
   * 1. **Trilho** — altura cresce linearmente.
   * 2. **Etapas** — cada uma tem uma janela própria dentro do progresso. Ao
   *    descer, elas aparecem em ordem; ao subir, desaparecem na ordem inversa,
   *    porque a posição é derivada do scroll, não de um timer.
   *
   * A etapa "ativa" é a última que já cruzou seu limiar — e recua ao subir.
   *
   * Sem `once`, sem `setTimeout`, sem estado acumulado.
   */
  private animarPipeline(
    gsap: typeof import('gsap').gsap,
    ScrollTrigger: typeof import('gsap/ScrollTrigger').ScrollTrigger,
    raiz: HTMLElement,
  ): void {
    const etapas = Array.from(
      raiz.querySelectorAll<HTMLElement>('.pipeline__etapa'),
    );
    const progresso = raiz.querySelector<HTMLElement>(
      '.pipeline-trilho__progresso',
    );
    const wrap = raiz.querySelector<HTMLElement>('.pipeline-wrap');
    if (!etapas.length || !wrap) return;

    const total = etapas.length;

    // Estado inicial: todas recolhidas. O trigger traz cada uma conforme o
    // progresso avança — e as devolve ao recolhido ao subir.
    gsap.set(etapas, { y: 22, opacity: 0, scale: 0.985 });

    const aplicar = (p: number): void => {
      // Trilho: 0 → 100% conforme o progresso.
      if (progresso) progresso.style.height = `${Math.round(p * 100)}%`;

      // Cada etapa ocupa uma janela de 1/total do progresso, com sobreposição
      // de 40% para a entrada parecer contínua e não um "pulo" por card.
      const janela = 1 / total;
      let ativa = -1;

      etapas.forEach((el, i) => {
        const inicio = i * janela * 0.82;
        const fim = inicio + janela * 1.15;
        const local = Math.min(1, Math.max(0, (p - inicio) / (fim - inicio)));

        el.style.opacity = String(local);
        el.style.transform =
          `translateY(${(1 - local) * 22}px) scale(${0.985 + local * 0.015})`;
        el.style.transition = 'none';

        el.classList.toggle('is-concluida', local >= 0.999 && i < ativa);
        el.classList.toggle('is-atual', local > 0.2 && local < 1);
        if (local > 0.2) ativa = Math.max(ativa, i);
      });

      // Recalcula os estados depois de saber qual é a última ativa.
      etapas.forEach((el, i) => {
        const atual = i === ativa;
        el.classList.toggle('is-atual', atual);
        el.classList.toggle('is-concluida', i < ativa);
      });
    };

    aplicar(0);

    // Um único ScrollTrigger com `scrub` converte a posição de rolagem em
    // progresso 0..1. Como a etapa visual é FUNÇÃO do progresso, descer e
    // subir produzem estados simétricos — nada fica preso no fim.
    ScrollTrigger.create({
      trigger: wrap,
      start: 'top 82%',
      end: 'bottom 55%',
      scrub: true,
      onUpdate: (self) => aplicar(self.progress),
      // Garante estado correto ao entrar/sair da seção em navegação rápida.
      onRefresh: (self) => aplicar(self.progress),
    });
  }

  /** Mantém o indicador do capítulo ativo em sincronia com a rolagem. */
  private inicializarCapituloAtivo(): void {
    if (typeof IntersectionObserver === 'undefined') return;

    this.observador = new IntersectionObserver(
      (entradas) => {
        let melhor = -1;
        let melhorRatio = 0;
        for (const e of entradas) {
          if (e.isIntersecting && e.intersectionRatio > melhorRatio) {
            melhorRatio = e.intersectionRatio;
            const alvo = e.target as HTMLElement;
            melhor = CAPITULOS.findIndex((c) => alvo.id === 'capitulo-' + c.id);
          }
        }
        if (melhor >= 0) this.capituloAtivo.set(melhor);
      },
      { threshold: [0.2, 0.5, 0.8], rootMargin: '-24% 0px -24% 0px' },
    );

    requestAnimationFrame(() => {
      for (const c of CAPITULOS) {
        const el = this.host.nativeElement.querySelector(
          '#capitulo-' + c.id,
        ) as HTMLElement | null;
        if (el) this.observador?.observe(el);
      }
    });
  }
}

