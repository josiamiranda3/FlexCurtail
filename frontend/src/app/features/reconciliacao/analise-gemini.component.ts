import {
  ChangeDetectionStrategy,
  Component,
  OnDestroy,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { Subscription } from 'rxjs';

import { AnaliseGeminiService } from '../../data-access/analise.service';
import {
  AnaliseGemini,
  EstadoAnaliseGemini,
  ROTULOS_ESTADO_ANALISE,
} from '../../data-access/analise.model';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';

/**
 * Painel do Gemini Analyst.
 *
 * ## Decisão de interface
 *
 * O painel separa visualmente **fato** de **interpretação**. O topo mostra o
 * status oficial com o selo "motor determinístico"; abaixo, um bloco com borda
 * distinta reúne o que a IA produziu. Não é decoração: se o usuário confundir
 * os dois, a análise perde o valor — e o produto perde a credibilidade.
 *
 * ## Estados
 *
 * Cada estado de falha tem mensagem própria, porque a ação do usuário é
 * diferente em cada um: cota excedida pede espera; configuração ausente pede
 * contato com o operador; resposta inválida pede nova tentativa.
 *
 * ## O que não faz
 *
 * Não é um chat. É análise contextual sobre um registro específico. Não há
 * campo de texto livre — não existe "pergunte qualquer coisa" aqui.
 */
@Component({
  selector: 'fc-analise-gemini',
  standalone: true,
  imports: [CommonModule, BadgeComponent, ButtonComponent, SkeletonComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="analise" aria-labelledby="analise-titulo">
      <header class="analise__head">
        <div class="analise__head-texto">
          <h3 id="analise-titulo" class="analise__titulo">
            <span class="analise__icone" aria-hidden="true">◆</span>
            Análise assistida
          </h3>
          <p class="analise__sub">
            Interpretação gerada por IA sobre os dados deste registro. O status
            oficial continua sendo o do motor determinístico.
          </p>
        </div>

        @if (!resultado() && !carregando()) {
          <fc-button variant="primary" (clicked)="analisar()">
            Analisar com Gemini
          </fc-button>
        }
        @if (resultado() && !carregando()) {
          <fc-button variant="ghost" (clicked)="analisar(true)">
            Analisar novamente
          </fc-button>
        }
      </header>

      @if (carregando()) {
        <div class="analise__carregando">
          <fc-skeleton [linhas]="6" />
          <p class="analise__aguarde">Consultando o analista…</p>
        </div>
      }

      @if (erroRede(); as erro) {
        <div class="analise__aviso analise__aviso--erro" role="alert">
          <strong>Não foi possível concluir a chamada.</strong>
          <p>{{ erro }}</p>
          <p class="analise__dica">
            O motor de reconciliação não depende desta análise. Os dados do
            registro continuam disponíveis normalmente.
          </p>
        </div>
      }

      @if (resultado(); as a) {
        <!-- -------------------------------------------------- BLOCO OFICIAL -->
        <div class="bloco bloco--oficial">
          <div class="bloco__rotulo">
            <span class="bloco__marca" aria-hidden="true">●</span>
            Motor determinístico
            <span class="bloco__nota">— não gerado por IA</span>
          </div>

          <div class="oficial">
            <div class="oficial__linha">
              <fc-badge
                [label]="a.status_oficial"
                [tone]="tomStatus(a.status_oficial)"
                size="md"
              />
              <span class="oficial__conf">
                Confiança: <strong>{{ a.confianca_oficial }}</strong>
              </span>
            </div>
            <p class="oficial__just">{{ a.justificativa_oficial }}</p>

            <ul class="fatos">
              @for (f of a.fatos; track f.campo) {
                <li class="fato">
                  <span class="fato__campo">{{ f.campo }}</span>
                  <span class="fato__valor fc-mono">{{ f.valor }}</span>
                  <span class="fato__fonte fc-mono">{{ f.fonte }}</span>
                </li>
              }
            </ul>
          </div>
        </div>

        <!-- --------------------------------------------- BLOCO INTERPRETATIVO -->
        @if (temConteudoIa()) {
          <div class="bloco bloco--ia">
            <div class="bloco__rotulo bloco__rotulo--ia">
              <span class="bloco__marca" aria-hidden="true">◆</span>
              Interpretação da IA
              <span class="bloco__nota">— sujeita a erro</span>
            </div>

            @if (a.resumo) {
              <div class="secao">
                <h4 class="secao__t">Resumo</h4>
                <p class="secao__p">{{ a.resumo }}</p>
              </div>
            }

            @if (a.interpretacao) {
              <div class="secao">
                <h4 class="secao__t">Interpretação</h4>
                <p class="secao__p">{{ a.interpretacao }}</p>
              </div>
            }

            @if (a.inconsistencias.length) {
              <div class="secao">
                <h4 class="secao__t secao__t--atencao">Inconsistências</h4>
                <ul class="lista lista--atencao">
                  @for (i of a.inconsistencias; track $index) {
                    <li>{{ i }}</li>
                  }
                </ul>
              </div>
            }

            @if (a.hipoteses.length) {
              <div class="secao">
                <h4 class="secao__t">
                  Hipóteses de investigação
                  <span class="secao__tag">não confirmadas</span>
                </h4>
                <ul class="lista">
                  @for (h of a.hipoteses; track $index) {
                    <li>{{ h }}</li>
                  }
                </ul>
              </div>
            }

            @if (a.recomendacoes.length) {
              <div class="secao">
                <h4 class="secao__t">Recomendações</h4>
                <ul class="lista">
                  @for (r of a.recomendacoes; track $index) {
                    <li>{{ r }}</li>
                  }
                </ul>
              </div>
            }

            @if (a.informacoes_adicionais.length) {
              <div class="secao">
                <h4 class="secao__t">Informações adicionais necessárias</h4>
                <ul class="lista">
                  @for (i of a.informacoes_adicionais; track $index) {
                    <li>{{ i }}</li>
                  }
                </ul>
              </div>
            }

            @if (a.nao_verificado.length) {
              <div class="secao secao--discreta">
                <h4 class="secao__t">Não verificado</h4>
                <ul class="lista lista--discreta">
                  @for (n of a.nao_verificado; track $index) {
                    <li>{{ n }}</li>
                  }
                </ul>
              </div>
            }
          </div>
        } @else {
          <div class="analise__aviso" [class.analise__aviso--erro]="a.estado.estado !== 'CONCLUIDA'">
            <strong>{{ rotuloEstado(a.estado.estado) }}</strong>
            @if (a.estado.detalhe) {
              <p>{{ a.estado.detalhe }}</p>
            }
            @if (a.estado.estado === 'CONFIGURACAO_AUSENTE') {
              <p class="analise__dica">
                O analista precisa de uma chave de API configurada no servidor.
                Nenhum dado foi enviado a provedores externos.
              </p>
            }
            @if (a.estado.estado === 'QUOTA_EXCEDIDA') {
              <p class="analise__dica">
                A cota do provedor foi atingida. Tente novamente mais tarde.
              </p>
            }
          </div>
        }

        <!-- ------------------------------------------------------- METADADOS -->
        <footer class="meta">
          <span>Modelo: <span class="fc-mono">{{ a.uso.modelo || '—' }}</span></span>
          <span>
            Tokens:
            <span class="fc-mono">{{ a.uso.entrada }}+{{ a.uso.saida }}</span>
          </span>
          @if (a.uso.latencia_ms) {
            <span>Latência: <span class="fc-mono">{{ a.uso.latencia_ms }} ms</span></span>
          }
          @if (a.uso.cache_hit) {
            <span class="meta__cache">do cache</span>
          }
          <span>Prompt: <span class="fc-mono">{{ a.estado.versao_prompt }}</span></span>
          <span>
            Evidências consultadas:
            <span class="fc-mono">{{ a.referencia.evidencias_consultadas }}</span>
          </span>
        </footer>
      }
    </section>
  `,
  styleUrl: './analise-gemini.component.scss',
})
export class AnaliseGeminiComponent implements OnDestroy {
  /** Id da associação a analisar. */
  readonly associacaoId = input.required<string>();

  private readonly servico = inject(AnaliseGeminiService);

  private readonly _carregando = signal(false);
  private readonly _resultado = signal<AnaliseGemini | null>(null);
  private readonly _erroRede = signal<string | null>(null);
  private sub?: Subscription;

  readonly carregando = this._carregando.asReadonly();
  readonly resultado = this._resultado.asReadonly();
  readonly erroRede = this._erroRede.asReadonly();

  /** Há conteúdo interpretativo para mostrar? */
  temConteudoIa(): boolean {
    const a = this._resultado();
    if (!a) return false;
    if (a.estado.estado !== 'CONCLUIDA') return false;
    return Boolean(
      a.resumo ||
        a.interpretacao ||
        a.inconsistencias.length ||
        a.hipoteses.length ||
        a.recomendacoes.length ||
        a.informacoes_adicionais.length ||
        a.nao_verificado.length,
    );
  }

  rotuloEstado(e: EstadoAnaliseGemini): string {
    return ROTULOS_ESTADO_ANALISE[e] ?? e;
  }

  tomStatus(veredito: string): 'success' | 'validada' | 'operacional' | 'warning' | 'danger' | 'neutral' {
    switch (veredito) {
      case 'ASSOCIATED':
        return 'validada';
      case 'NO_MATCH':
        return 'neutral';
      case 'INCOMPATIBLE':
        return 'danger';
      case 'INSUFFICIENT_INFORMATION':
        return 'warning';
      case 'SYNTHETIC':
        return 'synthetic' as 'neutral';
      default:
        return 'neutral';
    }
  }

  analisar(forcar = false): void {
    const id = this.associacaoId();
    if (!id) return;

    this.sub?.unsubscribe();
    this._carregando.set(true);
    this._erroRede.set(null);

    this.sub = this.servico.analisar(id, forcar).subscribe({
      next: (a) => {
        this._resultado.set(a);
        this._carregando.set(false);
      },
      error: (e: { error?: { mensagem?: string }; message?: string }) => {
        this._erroRede.set(
          e?.error?.mensagem ??
            e?.message ??
            'Falha ao consultar o serviço de análise.',
        );
        this._carregando.set(false);
      },
    });
  }

  ngOnDestroy(): void {
    this.sub?.unsubscribe();
  }
}
