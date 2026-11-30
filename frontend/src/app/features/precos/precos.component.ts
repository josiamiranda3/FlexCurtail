import { Component, inject, signal, ChangeDetectionStrategy, OnInit, DestroyRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Subject, switchMap, catchError, of, tap, startWith } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { PrecosService, FiltroPrecos } from '../../data-access/servicos';
import { PrecoResumo, Page } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { SelectComponent, OpcaoSelect } from '../../design-system/select/select.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import {
  formatarDataHora,
  formatarPreco,
  ROTULOS,
} from '../../shared/format';

@Component({
  selector: 'fc-precos',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    DataTableComponent,
    SelectComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Precos</h1>
          <p class="pagina__sub">
            Observacoes de preco por subsistema. O tipo de preco e sempre explicito.
          </p>
        </div>
      </header>

      <fc-alert tone="info" titulo="CMO nao e PLD">
        O CMO (Custo Marginal de Operacao) e um preco de referencia operacional.
        Nao e o PLD e nao representa liquidacao financeira. O tipo acompanha cada
        registro e nunca e renomeado.
      </fc-alert>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar precos">{{ erro() }}</fc-alert>
      }

      <fc-card padding="none">
        <div class="filtros">
          <fc-select
            id="preco-subsistema"
            label="Subsistema"
            placeholder="Todos"
            [opcoes]="opcoesSubsistema"
            (valorAlterado)="aoFiltrar('subsistema', $event)"
          />
          <fc-select
            id="preco-tipo"
            label="Tipo de preco"
            placeholder="Todos"
            [opcoes]="opcoesTipo"
            (valorAlterado)="aoFiltrar('tipo_preco', $event)"
          />
        </div>

        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="8" rotulo="Carregando precos" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            <fc-empty-state
              variant="no-data"
              title="Nenhuma observacao de preco"
              description="Ingira um arquivo de CMO para popular a serie."
            />
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              caption="Observacoes de preco"
              chaveIdentificacao="observacao_id"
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
        Precos negativos sao validos quando a fonte os publica e sao preservados
        como vieram — nunca convertidos para zero.
      </p>
    </div>
  `,
  styleUrl: './precos.component.scss',
})
export class PrecosComponent implements OnInit {
  private readonly srv = inject(PrecosService);
  private readonly destroyRef = inject(DestroyRef);

  readonly pagina = signal<Page<PrecoResumo> | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  private filtro: FiltroPrecos = { page: 1, pageSize: 25 };
  private readonly recarregar$ = new Subject<void>();

  readonly colunas: ColunaTabela[] = [
    { chave: 'inicioFmt', titulo: 'Inicio', largura: '160px', fixa: true },
    { chave: 'sub', titulo: 'Sub.', largura: '70px' },
    { chave: 'tipoFmt', titulo: 'Tipo', largura: '90px' },
    { chave: 'precoFmt', titulo: 'Preco', numerica: true, largura: '150px' },
    { chave: 'origemFmt', titulo: 'Origem', largura: '100px' },
    { chave: 'versaoFmt', titulo: 'Versao', numerica: true, largura: '80px' },
  ];

  readonly opcoesSubsistema: OpcaoSelect[] = [
    { valor: 'NE', rotulo: 'Nordeste' },
    { valor: 'S', rotulo: 'Sul' },
    { valor: 'SE', rotulo: 'Sudeste' },
    { valor: 'N', rotulo: 'Norte' },
  ];

  readonly opcoesTipo: OpcaoSelect[] = [
    { valor: 'CMO', rotulo: 'CMO' },
    { valor: 'PLD', rotulo: 'PLD' },
    { valor: 'OTHER', rotulo: 'Outro' },
  ];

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
              this.erro.set(e instanceof ErroHttp ? e.message : 'Erro ao consultar precos.');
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
          p.items.map((x) => ({
            observacao_id: x.observacao_id,
            inicioFmt: formatarDataHora(x.inicio),
            sub: x.subsistema_codigo ?? '—',
            tipoFmt: ROTULOS.tipoPreco[x.tipo_preco] ?? x.tipo_preco,
            precoFmt: formatarPreco(x.preco),
            origemFmt: ROTULOS.origem[x.origem] ?? x.origem,
            versaoFmt: String(x.versao_registro),
          })),
        );
      });
  }

  aoFiltrar(campo: 'subsistema' | 'tipo_preco', valor: string): void {
    this.filtro[campo] = valor || undefined;
    this.filtro.page = 1;
    this.recarregar$.next();
  }

  aoPaginar(page: number): void {
    this.filtro.page = page;
    this.recarregar$.next();
  }
}
