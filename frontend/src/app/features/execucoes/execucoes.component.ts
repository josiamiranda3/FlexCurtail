import { Component, inject, signal, ChangeDetectionStrategy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';

import { ExecucoesService } from '../../data-access/servicos';
import { Execucao } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { SelectComponent, OpcaoSelect } from '../../design-system/select/select.component';
import { formatarDataHora, formatarDuracao } from '../../shared/format';

@Component({
  selector: 'fc-execucoes',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    DataTableComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    SelectComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Execucoes</h1>
          <p class="pagina__sub">
            Historico de processamentos: reconciliacoes, ingestões e calculos.
          </p>
        </div>
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar execucoes">{{ erro() }}</fc-alert>
      }

      <fc-card padding="none">
        <div class="filtros">
          <fc-select
            id="exec-tipo"
            label="Tipo"
            placeholder="Todos"
            [opcoes]="opcoesTipo"
            (valorAlterado)="aoFiltrar('tipo', $event)"
          />
          <fc-select
            id="exec-estado"
            label="Estado"
            placeholder="Todos"
            [opcoes]="opcoesEstado"
            (valorAlterado)="aoFiltrar('estado', $event)"
          />
        </div>

        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="8" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            <fc-empty-state
              variant="no-data"
              title="Nenhuma execucao registrada"
              description="Execucoes de reconciliacao e calculo aparecem aqui."
            />
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              caption="Historico de execucoes"
              chaveIdentificacao="id"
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
        Cada execucao carrega um correlation ID que permite rastrear a operacao
        nos logs do backend.
      </p>
    </div>
  `,
  styleUrl: './execucoes.component.scss',
})
export class ExecucoesComponent implements OnInit {
  private readonly srv = inject(ExecucoesService);

  readonly pagina = signal<{ items: Execucao[]; page: number; pageSize: number; total: number; totalPages: number; hasNext: boolean } | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  private page = 1;
  private tipo?: string;
  private estado?: string;

  readonly colunas: ColunaTabela[] = [
    { chave: 'idFmt', titulo: 'Execucao', largura: '180px', fixa: true },
    { chave: 'tipo', titulo: 'Tipo', largura: '130px' },
    { chave: 'estado', titulo: 'Estado', largura: '110px' },
    { chave: 'inicioFmt', titulo: 'Inicio', largura: '150px' },
    { chave: 'duracaoFmt', titulo: 'Duracao', numerica: true, largura: '110px' },
    { chave: 'correlation', titulo: 'Correlation ID', largura: '160px' },
  ];

  readonly opcoesTipo: OpcaoSelect[] = [
    { valor: 'RECONCILIATION', rotulo: 'Reconciliacao' },
    { valor: 'INGESTION', rotulo: 'Ingestao' },
    { valor: 'CALCULATION', rotulo: 'Calculo' },
  ];

  readonly opcoesEstado: OpcaoSelect[] = [
    { valor: 'COMPLETED', rotulo: 'Concluida' },
    { valor: 'RUNNING', rotulo: 'Em execucao' },
    { valor: 'FAILED', rotulo: 'Falhou' },
  ];

  ngOnInit(): void {
    this.carregar();
  }

  private carregar(): void {
    this.carregando.set(true);
    this.srv.listar(this.page, 25, this.tipo, this.estado).subscribe({
      next: (p) => {
        this.pagina.set(p);
        this.linhas.set(
          p.items.map((e) => ({
            id: e.id,
            idFmt: e.id.length > 22 ? `${e.id.slice(0, 22)}…` : e.id,
            tipo: e.tipo,
            estado: e.estado,
            inicioFmt: formatarDataHora(e.iniciado_em),
            duracaoFmt: formatarDuracao(e.duracao_ms),
            correlation: e.correlation_id ?? '—',
          })),
        );
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(e instanceof ErroHttp ? e.message : 'Erro ao consultar execucoes.');
        this.carregando.set(false);
      },
    });
  }

  aoFiltrar(campo: 'tipo' | 'estado', valor: string): void {
    if (campo === 'tipo') this.tipo = valor || undefined;
    else this.estado = valor || undefined;
    this.page = 1;
    this.carregar();
  }

  aoPaginar(page: number): void {
    this.page = page;
    this.carregar();
  }
}
