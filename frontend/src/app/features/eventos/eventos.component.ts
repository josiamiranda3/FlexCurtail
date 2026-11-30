import {
  Component,
  inject,
  signal,
  ChangeDetectionStrategy,
  OnInit,
  DestroyRef,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { Subject, switchMap, catchError, of, tap, startWith } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { EventosService, FiltroEventos } from '../../data-access/servicos';
import { EventoResumo, EventoDetalhe, Page } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { DataTableComponent, ColunaTabela, OrdenacaoTabela } from '../../design-system/data-table/data-table.component';
import { SearchBarComponent } from '../../design-system/search-bar/search-bar.component';
import { SelectComponent, OpcaoSelect } from '../../design-system/select/select.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { CardComponent } from '../../design-system/card/card.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { ModalComponent } from '../../design-system/modal/modal.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import {
  formatarEnergia,
  formatarDataHora,
  formatarDecimal,
  ROTULOS,
} from '../../shared/format';

@Component({
  selector: 'fc-eventos',
  standalone: true,
  imports: [
    CommonModule,
    DataTableComponent,
    SearchBarComponent,
    SelectComponent,
    PaginationComponent,
    CardComponent,
    BadgeComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    ModalComponent,
    ButtonComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Eventos</h1>
          <p class="pagina__sub">
            Restricoes de geracao (constrained-off) registradas por fonte.
          </p>
        </div>
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar eventos">
          {{ erro() }}
          <button type="button" class="link-btn" (click)="recarregar()">Tentar novamente</button>
        </fc-alert>
      }

      <fc-card padding="none">
        <div class="filtros">
          <fc-search-bar
            placeholder="Buscar por usina, ONS ID ou CEG…"
            rotuloAcessivel="Buscar eventos"
            (buscou)="aoBuscar($event)"
          />
          <fc-select
            id="filtro-subsistema"
            label="Subsistema"
            placeholder="Todos"
            [opcoes]="opcoesSubsistema"
            (valorAlterado)="aoFiltrar('subsistema', $event)"
          />
          <fc-select
            id="filtro-motivo"
            label="Razao"
            placeholder="Todas"
            [opcoes]="opcoesMotivo"
            (valorAlterado)="aoFiltrar('motivo', $event)"
          />
          <fc-select
            id="filtro-origem"
            label="Origem"
            placeholder="Todas"
            [opcoes]="opcoesOrigem"
            (valorAlterado)="aoFiltrar('origem', $event)"
          />
        </div>

        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="8" rotulo="Carregando eventos" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            @if (temFiltroAtivo()) {
              <fc-empty-state
                variant="no-results"
                title="Nenhum evento corresponde aos filtros"
                description="Ajuste a busca ou remova filtros para ampliar o resultado."
              >
                <fc-button variant="secondary" (clicked)="limparFiltros()">
                  Limpar filtros
                </fc-button>
              </fc-empty-state>
            } @else {
              <fc-empty-state
                variant="no-data"
                title="Nenhum evento ingerido"
                description="Execute uma ingestao de dados da ONS para popular a base."
              />
            }
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              [ordenacao]="ordenacao()"
              [aoOrdenar]="aoOrdenar"
              [clicavel]="true"
              (linhaClicada)="abrirDetalhe($any($event).evento_id)"
              caption="Eventos de restricao de geracao"
              chaveIdentificacao="evento_id"
            />
            <fc-pagination
              [page]="p.page"
              [pageSize]="p.pageSize"
              [total]="p.total"
              [totalPages]="p.totalPages"
              [hasNext]="p.hasNext"
              [carregando]="carregando()"
              (mudouPagina)="aoPaginar($event)"
            />
          }
        }
      </fc-card>

      <p class="nota-rodape">
        Clique em uma linha para ver o detalhe completo e a origem do registro.
      </p>
    </div>

    <!-- Drawer de detalhe -->
    <fc-modal
      [aberto]="detalheAberto()"
      [titulo]="detalhe()?.usina_nome ?? 'Detalhe do evento'"
      [comoDrawer]="true"
      (fechado)="fecharDetalhe()"
    >
      @if (carregandoDetalhe()) {
        <fc-skeleton [linhas]="6" />
      } @else if (detalhe(); as d) {
        <dl class="detalhe">
          <div class="detalhe__par">
            <dt>ONS ID</dt>
            <dd class="fc-mono">{{ d.ons_id }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Evento</dt>
            <dd class="fc-mono">{{ d.evento_id }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Subsistema</dt>
            <dd>{{ d.subsistema_nome ?? d.subsistema_codigo ?? '—' }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Inicio</dt>
            <dd class="fc-mono">{{ formatarDataHora(d.inicio) }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Fim</dt>
            <dd class="fc-mono">{{ formatarDataHora(d.fim) }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Duracao</dt>
            <dd class="fc-mono">{{ d.duracao_horas }} h</dd>
          </div>
          <div class="detalhe__par">
            <dt>Energia restringida</dt>
            <dd class="fc-mono">{{ formatarEnergia(d.energia_restringida_mwh) }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>GNRa fonte (autoritativa)</dt>
            <dd class="fc-mono">{{ formatarEnergia(d.gnra_fonte_mwh) }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>GNRa calculada (diagnostico)</dt>
            <dd class="fc-mono">{{ formatarEnergia(d.gnra_calculada_mwh) }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Razao</dt>
            <dd>{{ rotuloMotivo(d.motivo) }}</dd>
          </div>
          <div class="detalhe__par">
            <dt>Origem</dt>
            <dd>
              <fc-badge
                [label]="rotuloOrigem(d.origem)"
                [tone]="d.origem === 'REAL' ? 'success' : 'synthetic'"
              />
            </dd>
          </div>
          <div class="detalhe__par">
            <dt>Versao do registro</dt>
            <dd class="fc-mono">{{ d.versao_registro }}</dd>
          </div>
          <div class="detalhe__par detalhe__par--full">
            <dt>Hash do artefato</dt>
            <dd class="fc-mono detalhe__hash">{{ d.hash_artefato ?? '—' }}</dd>
          </div>
        </dl>

        @if (d.gnra_divergente) {
          <fc-alert tone="warning" titulo="Divergencia de GNRa">
            O valor calculado difere do valor publicado pela fonte. O valor da
            fonte e o autoritativo; o calculado e diagnostico.
          </fc-alert>
        }
      }
    </fc-modal>
  `,
  styleUrl: './eventos.component.scss',
})
export class EventosComponent implements OnInit {
  private readonly srv = inject(EventosService);
  private readonly destroyRef = inject(DestroyRef);

  readonly pagina = signal<Page<EventoResumo> | null>(null);
  readonly carregando = signal(true);
  readonly erro = signal('');
  readonly ordenacao = signal<OrdenacaoTabela>({ coluna: 'inicio', direcao: 'desc' });
  readonly detalhe = signal<EventoDetalhe | null>(null);
  readonly detalheAberto = signal(false);
  readonly carregandoDetalhe = signal(false);

  readonly formatarEnergia = formatarEnergia;
  readonly formatarDataHora = formatarDataHora;

  private filtro: FiltroEventos = { page: 1, pageSize: 25, ordenar: 'inicio', desc: true };
  private readonly recarregar$ = new Subject<void>();

  readonly colunas: ColunaTabela[] = [
    { chave: 'inicioFmt', titulo: 'Inicio', largura: '150px', ordenavel: true, fixa: true },
    { chave: 'usina', titulo: 'Usina', ordenavel: true },
    { chave: 'sub', titulo: 'Sub.', largura: '70px' },
    { chave: 'energiaFmt', titulo: 'Energia', numerica: true, largura: '130px' },
    { chave: 'motivoFmt', titulo: 'Razao', largura: '150px' },
    { chave: 'origemFmt', titulo: 'Origem', largura: '100px' },
  ];

  readonly opcoesSubsistema: OpcaoSelect[] = [
    { valor: 'NE', rotulo: 'Nordeste' },
    { valor: 'S', rotulo: 'Sul' },
    { valor: 'SE', rotulo: 'Sudeste' },
    { valor: 'N', rotulo: 'Norte' },
  ];

  readonly opcoesMotivo: OpcaoSelect[] = [
    { valor: 'CNF', rotulo: 'Confiabilidade' },
    { valor: 'REL', rotulo: 'Transmissao' },
    { valor: 'ENE', rotulo: 'Energia' },
    { valor: 'PAR', rotulo: 'Parada' },
  ];

  readonly opcoesOrigem: OpcaoSelect[] = [
    { valor: 'REAL', rotulo: 'Real' },
    { valor: 'SYNTHETIC', rotulo: 'Sintetico' },
  ];

  readonly aoOrdenar = (o: OrdenacaoTabela): void => {
    this.ordenacao.set(o);
    this.filtro.ordenar = o.coluna === 'energiaFmt' ? 'energia' : o.coluna === 'usina' ? 'usina' : 'inicio';
    this.filtro.desc = o.direcao === 'desc';
    this.filtro.page = 1;
    this.recarregar$.next();
  };

  readonly linhas = signal<Array<Record<string, unknown>>>([]);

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
                e instanceof ErroHttp ? e.message : 'Erro ao consultar eventos.',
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
        this.linhas.set(
          p.items.map((e) => ({
            evento_id: e.evento_id,
            inicioFmt: formatarDataHora(e.inicio),
            usina: e.usina_nome ?? e.ons_id,
            sub: e.subsistema_codigo ?? '—',
            energiaFmt: formatarEnergia(e.energia_restringida_mwh),
            motivoFmt: ROTULOS.motivo[e.motivo] ?? e.motivo,
            origemFmt: ROTULOS.origem[e.origem] ?? e.origem,
          })),
        );
      });
  }

  temFiltroAtivo(): boolean {
    return Boolean(
      this.filtro.q ||
        this.filtro.subsistema ||
        this.filtro.motivo ||
        this.filtro.origem,
    );
  }

  aoBuscar(termo: string): void {
    this.filtro.q = termo || undefined;
    this.filtro.page = 1;
    this.recarregar$.next();
  }

  aoFiltrar(campo: 'subsistema' | 'motivo' | 'origem', valor: string): void {
    this.filtro[campo] = valor || undefined;
    this.filtro.page = 1;
    this.recarregar$.next();
  }

  limparFiltros(): void {
    this.filtro = {
      page: 1,
      pageSize: 25,
      ordenar: 'inicio',
      desc: true,
    };
    this.recarregar$.next();
  }

  aoPaginar(page: number): void {
    this.filtro.page = page;
    this.recarregar$.next();
  }

  recarregar(): void {
    this.recarregar$.next();
  }

  abrirDetalhe(eventoId: string): void {
    this.detalheAberto.set(true);
    this.carregandoDetalhe.set(true);
    this.detalhe.set(null);
    this.srv.obter(eventoId).subscribe({
      next: (d) => {
        this.detalhe.set(d);
        this.carregandoDetalhe.set(false);
      },
      error: () => {
        this.carregandoDetalhe.set(false);
      },
    });
  }

  fecharDetalhe(): void {
    this.detalheAberto.set(false);
  }

  rotuloMotivo(m: string): string {
    return ROTULOS.motivo[m] ?? m;
  }

  rotuloOrigem(o: string): string {
    return ROTULOS.origem[o] ?? o;
  }
}
