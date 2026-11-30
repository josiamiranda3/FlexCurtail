import { Component, inject, signal, ChangeDetectionStrategy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';

import { CalculosService } from '../../data-access/servicos';
import { Calculo, MemoriaCalculo } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { ModalComponent } from '../../design-system/modal/modal.component';
import { formatarDataHora, formatarMoeda } from '../../shared/format';

@Component({
  selector: 'fc-calculos',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    DataTableComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    ModalComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Calculos</h1>
          <p class="pagina__sub">
            Execucoes do motor deterministico com memoria reproduzivel.
          </p>
        </div>
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar calculos">{{ erro() }}</fc-alert>
      }

      <fc-card padding="none">
        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="6" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            <fc-empty-state
              variant="no-data"
              title="Nenhum calculo executado"
              description="Crie um cenario e execute o calculo para gerar a memoria."
            />
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              [clicavel]="true"
              caption="Calculos executados"
              chaveIdentificacao="calculo_id"
              (linhaClicada)="abrirMemoria($any($event).calculo_id)"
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
    </div>

    <fc-modal
      [aberto]="memoriaAberta()"
      titulo="Memoria de calculo"
      [comoDrawer]="true"
      [largo]="true"
      (fechado)="fecharMemoria()"
    >
      @if (carregandoMemoria()) {
        <fc-skeleton [linhas]="10" />
      } @else if (memoria(); as m) {
        <dl class="detalhe">
          <div><dt>Calculo</dt><dd class="fc-mono">{{ m.calculo_id }}</dd></div>
          <div><dt>Versao das regras</dt><dd class="fc-mono">{{ m.versao_regras }}</dd></div>
          <div class="detalhe__full">
            <dt>Hash da memoria (SHA-256)</dt>
            <dd class="fc-mono detalhe__hash">{{ m.hash_memoria }}</dd>
          </div>
        </dl>

        <h3 class="sec__titulo">Formula</h3>
        <pre class="formula">{{ m.formula }}</pre>

        <h3 class="sec__titulo">Entradas</h3>
        <dl class="pares">
          @for (par of pares(m.entradas); track par.chave) {
            <div class="pares__linha">
              <dt>{{ par.chave }}</dt>
              <dd class="fc-mono">{{ par.valor }}</dd>
            </div>
          }
        </dl>

        <h3 class="sec__titulo">Intermediarios</h3>
        <dl class="pares">
          @for (par of pares(m.intermediarios); track par.chave) {
            <div class="pares__linha">
              <dt>{{ par.chave }}</dt>
              <dd class="fc-mono">{{ par.valor }}</dd>
            </div>
          }
        </dl>

        <h3 class="sec__titulo">Unidades</h3>
        <dl class="pares">
          @for (par of pares(m.unidades); track par.chave) {
            <div class="pares__linha">
              <dt>{{ par.chave }}</dt>
              <dd class="fc-mono">{{ par.valor }}</dd>
            </div>
          }
        </dl>

        <h3 class="sec__titulo">Fontes</h3>
        <dl class="pares">
          @for (par of pares(m.fontes); track par.chave) {
            <div class="pares__linha">
              <dt>{{ par.chave }}</dt>
              <dd class="fc-mono">{{ par.valor }}</dd>
            </div>
          }
        </dl>

        <h3 class="sec__titulo">Limitacoes</h3>
        <ul class="limitacoes">
          @for (l of m.limitacoes; track $index) {
            <li>{{ l }}</li>
          }
        </ul>
      }
    </fc-modal>
  `,
  styleUrl: './calculos.component.scss',
})
export class CalculosComponent implements OnInit {
  private readonly srv = inject(CalculosService);

  readonly pagina = signal<{ items: Calculo[]; page: number; pageSize: number; total: number; totalPages: number; hasNext: boolean } | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  readonly memoria = signal<MemoriaCalculo | null>(null);
  readonly memoriaAberta = signal(false);
  readonly carregandoMemoria = signal(false);

  readonly colunas: ColunaTabela[] = [
    { chave: 'criadoFmt', titulo: 'Executado', largura: '150px', fixa: true },
    { chave: 'status', titulo: 'Status', largura: '140px' },
    { chave: 'refFmt', titulo: 'Valor referencia', numerica: true, largura: '160px' },
    { chave: 'alocFmt', titulo: 'Valor alocado', numerica: true, largura: '160px' },
    { chave: 'versao', titulo: 'Regras', largura: '90px' },
  ];

  ngOnInit(): void {
    this.carregar(1);
  }

  private carregar(page: number): void {
    this.carregando.set(true);
    this.srv.listar(page, 25).subscribe({
      next: (p) => {
        this.pagina.set(p);
        this.linhas.set(
          p.items.map((c) => ({
            calculo_id: c.calculo_id,
            criadoFmt: formatarDataHora(c.criado_em),
            status: c.status,
            refFmt: formatarMoeda(c.valor_referencia),
            alocFmt: formatarMoeda(c.valor_alocado),
            versao: c.versao_regras,
          })),
        );
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(e instanceof ErroHttp ? e.message : 'Erro ao consultar calculos.');
        this.carregando.set(false);
      },
    });
  }

  aoPaginar(page: number): void {
    this.carregar(page);
  }

  abrirMemoria(id: string): void {
    this.memoriaAberta.set(true);
    this.carregandoMemoria.set(true);
    this.memoria.set(null);
    this.srv.memoria(id).subscribe({
      next: (m) => {
        this.memoria.set(m);
        this.carregandoMemoria.set(false);
      },
      error: () => this.carregandoMemoria.set(false),
    });
  }

  fecharMemoria(): void {
    this.memoriaAberta.set(false);
  }

  pares(obj: Record<string, unknown>): Array<{ chave: string; valor: string }> {
    return Object.entries(obj ?? {}).map(([chave, valor]) => ({
      chave,
      valor:
        valor !== null && typeof valor === 'object'
          ? JSON.stringify(valor)
          : String(valor),
    }));
  }
}
