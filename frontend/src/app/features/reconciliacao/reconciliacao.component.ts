import { Component, inject, signal, ChangeDetectionStrategy, OnInit, DestroyRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Subject, switchMap, catchError, of, tap, startWith } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { ReconciliacaoService, FiltroReconciliacao } from '../../data-access/servicos';
import { AnaliseGeminiComponent } from './analise-gemini.component';
import { ReconciliacaoResumo, ReconciliacaoDetalhe, Page, Evidencia } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { TabsComponent } from '../../design-system/tabs/tabs.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { ModalComponent } from '../../design-system/modal/modal.component';
import {
  formatarDataHora,
  formatarEnergia,
  ROTULOS,
  tomVeredito,
} from '../../shared/format';

@Component({
  selector: 'fc-reconciliacao',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    DataTableComponent,
    TabsComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    BadgeComponent,
    ModalComponent,
    AnaliseGeminiComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Reconciliacao</h1>
          <p class="pagina__sub">
            Associacao entre eventos e precos, com as cinco evidencias obrigatorias.
          </p>
        </div>
        @if (total() > 0) {
          <p class="pagina__total fc-mono">{{ total() }} associacoes</p>
        }
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar reconciliacoes">{{ erro() }}</fc-alert>
      }

      <fc-card padding="none">
        <div class="tabs-wrap">
          <fc-tabs
            [abas]="abas()"
            [ativa]="vereditoAtivo()"
            rotulo="Filtrar por veredito"
            [aoTrocar]="trocarVeredito"
          />
        </div>

        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="8" rotulo="Carregando associacoes" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            <fc-empty-state
              variant="no-data"
              title="Nenhuma associacao neste veredito"
              description="Execute uma reconciliacao para gerar associacoes."
            />
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              [clicavel]="true"
              caption="Associacoes evento e preco"
              chaveIdentificacao="associacao_id"
              (linhaClicada)="abrirDetalhe($any($event).associacao_id)"
            />
            <fc-pagination
              [page]="p.page"
              [pageSize]="p.pageSize"
              [total]="p.total"
              [totalPages]="p.totalPages"
              [hasNext]="p.hasNext"
              (mudouPagina)="aoPaginar($event)"
            />
          }
        }
      </fc-card>

      <p class="nota-rodape">
        Um evento so e "associado" quando as cinco evidencias estao presentes,
        marcadas como obrigatorias e em estado conforme. Nao existe sexto veredito.
      </p>
    </div>

    <fc-modal
      [aberto]="detalheAberto()"
      titulo="Detalhe da associacao"
      [comoDrawer]="true"
      (fechado)="fecharDetalhe()"
    >
      @if (carregandoDetalhe()) {
        <fc-skeleton [linhas]="8" />
      } @else if (detalhe(); as d) {
        <div class="det-head">
          <fc-badge
            [label]="ROTULOS.veredito[d.associacao.veredito]"
            [tone]="tomVeredito(d.associacao.veredito)"
            size="md"
          />
          <span class="det-conf">
            Confianca: {{ ROTULOS.confianca[d.associacao.confianca] }}
          </span>
        </div>

        <p class="det-just">{{ d.associacao.justificativa }}</p>

        <dl class="detalhe">
          <div><dt>Associacao</dt><dd class="fc-mono">{{ d.associacao.associacao_id }}</dd></div>
          <div><dt>Evento</dt><dd class="fc-mono">{{ d.associacao.evento_id }}</dd></div>
          <div><dt>ONS ID</dt><dd class="fc-mono">{{ d.associacao.ons_id }}</dd></div>
          <div><dt>Subsistema</dt><dd>{{ d.associacao.subsistema ?? '—' }}</dd></div>
          <div><dt>Inicio</dt><dd class="fc-mono">{{ formatarDataHora(d.associacao.evento_inicio) }}</dd></div>
          <div><dt>Energia</dt><dd class="fc-mono">{{ formatarEnergia(d.associacao.energia_mwh) }}</dd></div>
          <div><dt>Regra</dt><dd class="fc-mono">{{ d.associacao.regra }} v{{ d.associacao.regra_versao }}</dd></div>
          <div>
            <dt>Origem</dt>
            <dd>
              <fc-badge
                [label]="ROTULOS.origem[d.associacao.origem]"
                [tone]="d.associacao.origem === 'REAL' ? 'success' : 'synthetic'"
              />
            </dd>
          </div>
        </dl>

        <h3 class="evid__titulo">Evidencias ({{ d.evidencias.length }}/5)</h3>
        <ul class="evid">
          @for (e of d.evidencias; track e.tipo) {
            <li class="evid__item" [class.is-falha]="e.resultado !== 'PASS'">
              <div class="evid__head">
                <span class="evid__tipo">{{ ROTULOS.evidencia[e.tipo] }}</span>
                <fc-badge
                  [label]="ROTULOS.resultado[e.resultado]"
                  [tone]="e.resultado === 'PASS' ? 'success' : e.resultado === 'WARN' ? 'warning' : 'danger'"
                />
                @if (e.obrigatoria) {
                  <span class="evid__obrig">obrigatoria</span>
                }
              </div>
              <p class="evid__msg">{{ e.mensagem }}</p>
              @if (e.campo_evento || e.campo_preco) {
                <p class="evid__campos fc-mono">
                  @if (e.campo_evento) { evento.{{ e.campo_evento }} = {{ e.valor_evento }} }
                  @if (e.campo_preco) { · preco.{{ e.campo_preco }} = {{ e.valor_preco }} }
                </p>
              }
            </li>
          }
        </ul>

        @if (d.evidencias.length < 5) {
          <fc-alert tone="warning" titulo="Evidencias incompletas">
            Registros gerados antes da Fase 0.3 nao persistiam evidencias
            individuais. A associacao permanece valida como dado historico.
          </fc-alert>
        }

        <!--
          Analise assistida. Complementar: o painel so aparece quando o usuario
          pede, e a ausencia de IA nao impede ler nada acima.
        -->
        <fc-analise-gemini [associacaoId]="d.associacao.associacao_id" />
      }
    </fc-modal>
  `,
  styleUrl: './reconciliacao.component.scss',
})
export class ReconciliacaoComponent implements OnInit {
  private readonly srv = inject(ReconciliacaoService);
  private readonly destroyRef = inject(DestroyRef);

  readonly ROTULOS = ROTULOS;
  readonly formatarDataHora = formatarDataHora;
  readonly formatarEnergia = formatarEnergia;
  readonly tomVeredito = tomVeredito;

  readonly pagina = signal<Page<ReconciliacaoResumo> | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');
  readonly total = signal(0);
  readonly vereditoAtivo = signal('');

  readonly detalhe = signal<ReconciliacaoDetalhe | null>(null);
  readonly detalheAberto = signal(false);
  readonly carregandoDetalhe = signal(false);

  private filtro: FiltroReconciliacao = { page: 1, pageSize: 25 };
  private readonly recarregar$ = new Subject<void>();

  readonly colunas: ColunaTabela[] = [
    { chave: 'inicioFmt', titulo: 'Inicio', largura: '150px', fixa: true },
    { chave: 'usina', titulo: 'Usina' },
    { chave: 'vereditoFmt', titulo: 'Veredito', largura: '180px' },
    { chave: 'conf', titulo: 'Confianca', largura: '100px' },
    { chave: 'energiaFmt', titulo: 'Energia', numerica: true, largura: '130px' },
    { chave: 'origemFmt', titulo: 'Origem', largura: '100px' },
  ];

  readonly abas = signal([
    { id: '', rotulo: 'Todas' },
    { id: 'ASSOCIATED', rotulo: 'Associados' },
    { id: 'NO_MATCH', rotulo: 'Sem correspondencia' },
    { id: 'INCOMPATIBLE', rotulo: 'Incompativeis' },
    { id: 'INSUFFICIENT_INFORMATION', rotulo: 'Insuficiente' },
    { id: 'SYNTHETIC', rotulo: 'Sinteticos' },
  ]);

  readonly trocarVeredito = (id: string): void => {
    this.vereditoAtivo.set(id);
    this.filtro.veredito = id || undefined;
    this.filtro.page = 1;
    this.recarregar$.next();
  };

  ngOnInit(): void {
    this.recarregar$
      .pipe(
        startWith(void 0),
        tap(() => {
          this.carregando.set(true);
          this.erro.set('');
        }),
        switchMap(() =>
          this.srv.listar(this.filtro).pipe(
            catchError((e: unknown) => {
              this.erro.set(
                e instanceof ErroHttp ? e.message : 'Erro ao consultar reconciliacoes.',
              );
              return of(null);
            }),
          ),
        ),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((p) => {
        this.carregando.set(false);
        if (p === null) return;
        this.pagina.set(p);
        this.total.set(p.total);
        this.linhas.set(
          p.items.map((r) => ({
            associacao_id: r.associacao_id,
            inicioFmt: formatarDataHora(r.evento_inicio),
            usina: r.usina ?? r.ons_id,
            vereditoFmt: ROTULOS.veredito[r.veredito] ?? r.veredito,
            conf: ROTULOS.confianca[r.confianca] ?? r.confianca,
            energiaFmt: formatarEnergia(r.energia_mwh),
            origemFmt: ROTULOS.origem[r.origem] ?? r.origem,
          })),
        );
      });
  }

  aoPaginar(page: number): void {
    this.filtro.page = page;
    this.recarregar$.next();
  }

  abrirDetalhe(id: string): void {
    this.detalheAberto.set(true);
    this.carregandoDetalhe.set(true);
    this.detalhe.set(null);
    this.srv.obter(id).subscribe({
      next: (d) => {
        this.detalhe.set(d);
        this.carregandoDetalhe.set(false);
      },
      error: () => this.carregandoDetalhe.set(false),
    });
  }

  fecharDetalhe(): void {
    this.detalheAberto.set(false);
  }
}
