import {
  Component,
  inject,
  signal,
  ChangeDetectionStrategy,
  OnInit,
} from '@angular/core';
import { CommonModule } from '@angular/common';

import { FontesService } from '../../data-access/servicos';
import { Fonte } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { formatarDataHora, ROTULOS } from '../../shared/format';

/**
 * Fontes de Dados.
 *
 * Escopo: cadastro da fonte, origem, versão e estado de validação. O histórico
 * de execuções de coleta pertence à página **Ingestões** — são objetos
 * diferentes (a fonte e o processo), e antes as duas rotas exibiam o mesmo
 * componente.
 */
@Component({
  selector: 'fc-fontes',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    BadgeComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Fontes de dados</h1>
          <p class="pagina__sub">
            Origem, versao e estado de validacao de cada fonte.
          </p>
        </div>
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar fontes">
          {{ erro() }}
          <button type="button" class="link-btn" (click)="recarregar()">
            Tentar novamente
          </button>
        </fc-alert>
      }

      @if (carregando()) {
        <fc-skeleton tipo="table" [linhas]="3" rotulo="Carregando fontes" />
      } @else if (fontes().length === 0) {
        <fc-empty-state
          variant="no-data"
          title="Nenhuma fonte cadastrada"
          description="As fontes sao criadas pelas migracoes do backend."
        />
      } @else {
        <div class="grade-fontes">
          @for (f of fontes(); track f.fonte_id) {
            <fc-card
              [title]="f.nome"
              [subtitle]="f.fonte_id"
              [synthetic]="f.origem === 'SYNTHETIC'"
            >
              <div class="fonte__estado">
                <fc-badge
                  [label]="rotuloEstado(f)"
                  [tone]="tomEstado(f)"
                  size="md"
                />
                @if (f.origem === 'SYNTHETIC') {
                  <fc-badge label="Sintetico" tone="synthetic" />
                }
              </div>

              <dl class="fonte">
                <div>
                  <dt>Tipo</dt>
                  <dd class="fc-mono">{{ f.tipo }}</dd>
                </div>
                <div>
                  <dt>Versao</dt>
                  <dd class="fc-mono">{{ f.versao }}</dd>
                </div>
                <div>
                  <dt>Origem</dt>
                  <dd>{{ ROTULOS.origem[f.origem] }}</dd>
                </div>
                <div>
                  <dt>Ultima coleta</dt>
                  <dd class="fc-mono">{{ formatarDataHora(f.ultima_coleta_em) }}</dd>
                </div>
                <div class="fonte__url">
                  <dt>URL de origem</dt>
                  <dd class="fc-mono fonte__link">{{ f.url }}</dd>
                </div>
              </dl>

              @if (!f.disponivel) {
                <p class="fonte__aviso">
                  @if (f.origem === 'SYNTHETIC') {
                    Gerador interno de dados sinteticos. Nunca e associado a dado real.
                  } @else {
                    Fonte indisponivel na ultima verificacao. O motivo e o endpoint
                    consultado aparecem no painel de estado das fontes.
                  }
                </p>
              }
            </fc-card>
          }
        </div>

        <fc-alert tone="info" titulo="Historico de coleta">
          As execucoes de ingestao — volume lido, rejeicoes e diagnosticos por linha —
          ficam em <strong>Ingestoes</strong>. Esta pagina descreve as fontes e seu
          estado de validacao.
        </fc-alert>
      }
    </div>
  `,
  styleUrl: './fontes.component.scss',
})
export class FontesComponent implements OnInit {
  private readonly srv = inject(FontesService);

  readonly ROTULOS = ROTULOS;
  readonly formatarDataHora = formatarDataHora;

  readonly fontes = signal<Fonte[]>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  ngOnInit(): void {
    this.carregar();
  }

  private carregar(): void {
    this.carregando.set(true);
    this.erro.set('');
    this.srv.listar().subscribe({
      next: (f) => {
        this.fontes.set(f);
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(
          e instanceof ErroHttp ? e.message : 'Erro ao consultar fontes.',
        );
        this.carregando.set(false);
      },
    });
  }

  recarregar(): void {
    this.carregar();
  }

  rotuloEstado(f: Fonte): string {
    if (f.disponivel) return 'Operacional';
    return f.estado ?? 'Nao verificada';
    if (f.origem === 'SYNTHETIC') return 'Sintetica';
    return 'Indisponivel';
  }

  tomEstado(f: Fonte): 'success' | 'warning' | 'danger' | 'synthetic' {
    if (f.disponivel) return 'success';
    if (f.fonte_id === 'CCEE') return 'warning';
    if (f.origem === 'SYNTHETIC') return 'synthetic';
    return 'danger';
  }
}
