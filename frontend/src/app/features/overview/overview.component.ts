import {
  Component,
  inject,
  signal,
  computed,
  ChangeDetectionStrategy,
  OnInit,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';

import { OverviewService, ReconciliacaoService, FontesService } from '../../data-access/servicos';
import { Overview, FonteStatus } from '../../data-access/api.model';
import { KpiCardComponent } from '../../design-system/kpi-card/kpi-card.component';
import { CardComponent } from '../../design-system/card/card.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { ErroHttp } from '../../data-access/api.service';
import {
  formatarInteiro,
  formatarDataHora,
  ROTULOS,
  tomVeredito,
  ROTULO_ESTADO_FONTE,
  tomEstadoFonte,
} from '../../shared/format';

@Component({
  selector: 'fc-overview',
  standalone: true,
  imports: [
    CommonModule,
    RouterLink,
    KpiCardComponent,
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
          <h1>Visao geral</h1>
          <p class="pagina__sub">
            Panorama da reconciliacao no periodo consultado.
          </p>
        </div>
        @if (dados(); as d) {
          <p class="pagina__periodo fc-mono">
            {{ formatarData(d.periodo.de) }} — {{ formatarData(d.periodo.ate) }}
          </p>
        }
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao carregar o panorama">
          {{ erro() }}
        </fc-alert>
      }

      @if (carregando()) {
        <div class="grade-kpi">
          @for (_ of [1, 2, 3, 4]; track $index) {
            <fc-skeleton tipo="kpi" />
          }
        </div>
      } @else if (dados(); as d) {
        <section class="grade-kpi" aria-label="Indicadores principais">
          <fc-kpi-card
            label="Eventos no periodo"
            [value]="formatarInteiro(d.eventos.total)"
            source="ONS — restricao_coff_eolica_tm"
          />
          <fc-kpi-card
            label="Associados"
            [value]="formatarInteiro(d.reconciliacao.associados)"
            badge="REAL"
            badgeTone="success"
            source="Reconciliacao — regra R1-R5"
          />
          <fc-kpi-card
            label="Informacao insuficiente"
            [value]="formatarInteiro(d.reconciliacao.insuficientes)"
            badge="PENDENTE"
            badgeTone="warning"
            source="Sem evidencia suficiente"
          />
          <fc-kpi-card
            label="Sinteticos"
            [value]="formatarInteiro(d.reconciliacao.sinteticos)"
            badge="SINTETICO"
            badgeTone="synthetic"
            source="Gerador interno — nunca cruzado com real"
          />
        </section>

        <div class="duas-colunas">
          <fc-card
            title="Distribuicao das reconciliacoes"
            subtitle="Classificacao das reconciliacoes processadas, distribuidas entre cinco vereditos possiveis."
          >
            <p class="vereditos__total">
              <span class="vereditos__total-rotulo">Total de reconciliacoes</span>
              <span class="vereditos__total-valor fc-mono">
                {{ formatarInteiro(d.reconciliacao.total) }}
              </span>
            </p>
            <ul class="vereditos">
              @for (v of vereditos(); track v.chave) {
                <li class="vereditos__linha">
                  <span class="vereditos__rotulo">{{ v.rotulo }}</span>
                  <fc-badge [label]="v.valorTexto" [tone]="v.tone" />
                  <span class="vereditos__barra" aria-hidden="true">
                    <span
                      class="vereditos__fill"
                      [style.width.%]="v.percentual"
                    ></span>
                  </span>
                  <span class="vereditos__num fc-mono">{{ v.valor }}</span>
                </li>
              }
            </ul>
            <p class="vereditos__nota">
              O veredito deriva das cinco evidencias obrigatorias. Ausencia de
              evidencia nunca produz "associado".
            </p>
          </fc-card>

          <fc-card title="Estado das fontes" subtitle="Disponibilidade declarada">
            @if (fontes().length === 0) {
              <fc-empty-state
                variant="no-data"
                title="Nenhuma fonte cadastrada"
                description="As fontes sao definidas pelas migracoes do backend."
              />
            } @else {
              <ul class="fontes">
                @for (f of fontes(); track f.fonte) {
                  <li class="fontes__linha">
                    <div class="fontes__info">
                      <span class="fontes__nome">{{ f.nome }}</span>
                      <span class="fontes__meta fc-mono">
                        {{ f.ultimaColeta ? formatarDataHora(f.ultimaColeta) : 'sem coleta' }}
                      </span>
                    </div>
                    <fc-badge
                      [label]="rotuloFonte(f.estado)"
                      [tone]="tomFonte(f.estado)"
                    />
                  </li>
                }
              </ul>
            }
          </fc-card>
        </div>

        <fc-card title="Totais do sistema" subtitle="Contagens persistidas">
          <div class="totais">
            <a class="totais__item" routerLink="/app/calculos">
              <span class="totais__num fc-mono">{{ formatarInteiro(d.totais.calculos) }}</span>
              <span class="totais__rot">Calculos</span>
            </a>
            <a class="totais__item" routerLink="/app/cenarios">
              <span class="totais__num fc-mono">{{ formatarInteiro(d.totais.cenarios) }}</span>
              <span class="totais__rot">Cenarios</span>
            </a>
            <a class="totais__item" routerLink="/app/execucoes">
              <span class="totais__num fc-mono">{{ formatarInteiro(d.totais.execucoes) }}</span>
              <span class="totais__rot">Execucoes</span>
            </a>
          </div>
        </fc-card>

        <p class="rodape-nota">
          Valores de referencia nao representam prejuizo, ressarcimento ou
          elegibilidade regulatoria. Gerado em
          {{ formatarDataHora(d.geradoEm) }}.
        </p>
      } @else if (!erro()) {
        <fc-empty-state
          variant="no-data"
          title="Sem dados no periodo"
          description="Execute uma ingestao para popular o panorama."
        />
      }
    </div>
  `,
  styleUrl: './overview.component.scss',
})
export class OverviewComponent implements OnInit {
  private readonly overviewSrv = inject(OverviewService);
  private readonly fontesSrv = inject(FontesService);

  readonly dados = signal<Overview | null>(null);
  readonly fontes = signal<FonteStatus[]>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  readonly formatarInteiro = formatarInteiro;
  readonly formatarDataHora = formatarDataHora;
  readonly formatarData = (iso: string) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime())
      ? '—'
      : new Intl.DateTimeFormat('pt-BR', {
          day: '2-digit',
          month: '2-digit',
          year: 'numeric',
        }).format(d);
  };

  readonly vereditos = computed(() => {
    const d = this.dados();
    if (!d) return [];
    const itens = [
      { chave: 'ASSOCIATED', rotulo: ROTULOS.veredito['ASSOCIATED'], valor: d.reconciliacao.associados, tone: tomVeredito('ASSOCIATED') },
      { chave: 'NO_MATCH', rotulo: ROTULOS.veredito['NO_MATCH'], valor: d.reconciliacao.semCorrespondencia, tone: tomVeredito('NO_MATCH') },
      { chave: 'INCOMPATIBLE', rotulo: ROTULOS.veredito['INCOMPATIBLE'], valor: d.reconciliacao.incompativeis, tone: tomVeredito('INCOMPATIBLE') },
      { chave: 'INSUFFICIENT_INFORMATION', rotulo: ROTULOS.veredito['INSUFFICIENT_INFORMATION'], valor: d.reconciliacao.insuficientes, tone: tomVeredito('INSUFFICIENT_INFORMATION') },
      { chave: 'SYNTHETIC', rotulo: ROTULOS.veredito['SYNTHETIC'], valor: d.reconciliacao.sinteticos, tone: tomVeredito('SYNTHETIC') },
    ] as const;
    const total = itens.reduce((s, i) => s + i.valor, 0);
    return itens.map((i) => ({
      ...i,
      percentual: total > 0 ? (i.valor / total) * 100 : 0,
      valorTexto: String(i.valor),
    }));
  });

  ngOnInit(): void {
    this.overviewSrv.resumo().subscribe({
      next: (d) => {
        this.dados.set(d);
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(e instanceof ErroHttp ? e.message : 'Erro ao consultar.');
        this.carregando.set(false);
      },
    });

    this.fontesSrv.status().subscribe({
      next: (f) => this.fontes.set(f),
      error: () => this.fontes.set([]),
    });
  }

  rotuloFonte(estado: string): string {
    // O estado vem medido do backend (8 valores). Nao ha mais 'ATIVA' binario.
    return ROTULO_ESTADO_FONTE[estado] ?? estado;
  }

  tomFonte(estado: string): 'success' | 'warning' | 'danger' | 'info' | 'neutral' {
    return tomEstadoFonte(estado);
  }
}
