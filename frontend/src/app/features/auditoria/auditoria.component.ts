import { Component, inject, signal, ChangeDetectionStrategy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';

import { AuditoriaService } from '../../data-access/servicos';
import { Auditoria, VerificacaoCadeia } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { formatarDataHora, abreviarHash } from '../../shared/format';

@Component({
  selector: 'fc-auditoria',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    DataTableComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    ButtonComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Auditoria</h1>
          <p class="pagina__sub">
            Trilha encadeada por hash SHA-256. Cada evento referencia o anterior.
          </p>
        </div>
        <fc-button variant="secondary" [loading]="verificando()" (clicked)="verificar()">
          Verificar integridade
        </fc-button>
      </header>

      @if (verificacao(); as v) {
        @if (v.valida) {
          <fc-alert tone="success" titulo="Cadeia integra">
            {{ v.totalEventos }} eventos verificados. Nenhuma quebra de encadeamento
            detectada.
          </fc-alert>
        } @else {
          <fc-alert tone="danger" titulo="Cadeia invalida">
            Motivo: {{ v.motivo ?? 'nao informado' }}
            @if (v.eventoFalha) { · evento: {{ v.eventoFalha }} }
          </fc-alert>
        }
      }

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar auditoria">{{ erro() }}</fc-alert>
      }

      <fc-card padding="none">
        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="10" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            <fc-empty-state
              variant="no-data"
              title="Nenhum evento de auditoria"
              description="Operacoes mutaveis geram eventos na cadeia."
            />
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              caption="Eventos de auditoria"
              chaveIdentificacao="evento_id"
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
        A verificacao recalcula o hash de cada evento a partir do payload canonico
        e compara com o hash armazenado. Uma alteracao em qualquer campo quebra a
        cadeia nos eventos seguintes.
      </p>
    </div>
  `,
  styleUrl: './auditoria.component.scss',
})
export class AuditoriaComponent implements OnInit {
  private readonly srv = inject(AuditoriaService);

  readonly pagina = signal<{ items: Auditoria[]; page: number; pageSize: number; total: number; totalPages: number; hasNext: boolean } | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');
  readonly verificacao = signal<VerificacaoCadeia | null>(null);
  readonly verificando = signal(false);

  private page = 1;

  readonly colunas: ColunaTabela[] = [
    { chave: 'seqFmt', titulo: 'Seq.', numerica: true, largura: '80px', fixa: true },
    { chave: 'ocorridoFmt', titulo: 'Quando', largura: '150px' },
    { chave: 'acao', titulo: 'Acao', largura: '150px' },
    { chave: 'entidade', titulo: 'Entidade' },
    { chave: 'hashFmt', titulo: 'Hash', largura: '150px' },
  ];

  ngOnInit(): void {
    this.carregar(1);
    this.verificar();
  }

  private carregar(page: number): void {
    this.page = page;
    this.carregando.set(true);
    this.srv.listar(page, 50).subscribe({
      next: (p) => {
        this.pagina.set(p);
        this.linhas.set(
          p.items.map((a) => ({
            evento_id: a.evento_id,
            seqFmt: String(a.sequencia),
            ocorridoFmt: formatarDataHora(a.ocorrido_em),
            acao: a.acao,
            entidade: `${a.entidade_tipo} · ${a.entidade_id}`,
            hashFmt: abreviarHash(a.hash_atual, 16),
          })),
        );
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(e instanceof ErroHttp ? e.message : 'Erro ao consultar auditoria.');
        this.carregando.set(false);
      },
    });
  }

  aoPaginar(page: number): void {
    this.carregar(page);
  }

  verificar(): void {
    this.verificando.set(true);
    this.srv.verificar().subscribe({
      next: (v) => {
        this.verificacao.set(v);
        this.verificando.set(false);
      },
      error: () => this.verificando.set(false),
    });
  }
}
