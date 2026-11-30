import {
  Component,
  inject,
  signal,
  ChangeDetectionStrategy,
  OnInit,
} from '@angular/core';
import { CommonModule } from '@angular/common';

import { IngestoesService } from '../../data-access/servicos';
import { Ingestao, Diagnostico } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { SelectComponent, OpcaoSelect } from '../../design-system/select/select.component';
import { ModalComponent } from '../../design-system/modal/modal.component';
import { KpiCardComponent } from '../../design-system/kpi-card/kpi-card.component';
import {
  ROTULOS,
  formatarDataHora,
  formatarInteiro,
  tomEstadoIngestao,
} from '../../shared/format';

/**
 * Ingestões.
 *
 * Página distinta de "Fontes de Dados": aqui o objeto é o *processo de coleta*
 * (execução, volume lido, rejeições, diagnósticos), não o cadastro da fonte.
 * Antes esta rota reaproveitava `FontesComponent`, o que fazia duas rotas
 * exibirem o mesmo conteúdo.
 */
@Component({
  selector: 'fc-ingestoes',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    BadgeComponent,
    DataTableComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    SelectComponent,
    ModalComponent,
    KpiCardComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Ingestoes</h1>
          <p class="pagina__sub">
            Execucoes de coleta: volume lido, aproveitamento e diagnosticos por linha.
          </p>
        </div>
      </header>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar ingestoes">
          {{ erro() }}
          <button type="button" class="link-btn" (click)="recarregar()">Tentar novamente</button>
        </fc-alert>
      }

      <!-- Indicadores derivados das ingestões efetivamente carregadas. -->
      @if (!carregando() && resumo(); as r) {
        <section class="grade-kpi" aria-label="Resumo das ingestoes">
          <fc-kpi-card
            label="Ingestoes concluidas"
            [value]="formatarInteiro(r.concluidas)"
            badge="REAL"
            badgeTone="success"
            source="Historico persistido"
          />
          <fc-kpi-card
            label="Com erros"
            [value]="formatarInteiro(r.comErros)"
            badge="ATENCAO"
            badgeTone="warning"
            source="Linhas rejeitadas na validacao"
          />
          <fc-kpi-card
            label="Registros validos"
            [value]="formatarInteiro(r.validos)"
            source="Soma de todas as ingestões"
          />
          <fc-kpi-card
            label="Registros rejeitados"
            [value]="formatarInteiro(r.rejeitados)"
            [badge]="r.rejeitados > 0 ? 'REVISAR' : 'ZERO'"
            [badgeTone]="r.rejeitados > 0 ? 'warning' : 'success'"
            source="Diagnosticos com linha"
          />
        </section>
      }

      <fc-card padding="none">
        <div class="filtros">
          <fc-select
            id="filtro-estado"
            label="Estado"
            placeholder="Todos"
            [opcoes]="opcoesEstado"
            (valorAlterado)="aoFiltrar($event)"
          />
        </div>

        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="6" rotulo="Carregando ingestoes" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            @if (filtroEstado) {
              <fc-empty-state
                variant="no-results"
                title="Nenhuma ingestao neste estado"
                description="Remova o filtro para ver todo o historico."
              />
            } @else {
              <fc-empty-state
                variant="no-data"
                title="Nenhuma ingestao registrada"
                description="Execute scripts/preparar_demo.py no backend para popular a base."
              />
            }
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              [clicavel]="true"
              caption="Historico de ingestoes"
              chaveIdentificacao="ingestion_id"
              (linhaClicada)="abrirDetalhe($any($event).ingestion_id)"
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
        Cada ingestao preserva o hash SHA-256 do artefato original. Reingestao do
        mesmo arquivo e detectada e marcada como duplicada, sem reprocessar.
      </p>
    </div>

    <fc-modal
      [aberto]="detalheAberto()"
      [titulo]="'Ingestao ' + (selecionada()?.ingestion_id ?? '')"
      [comoDrawer]="true"
      (fechado)="fecharDetalhe()"
    >
      @if (carregandoDetalhe()) {
        <fc-skeleton [linhas]="8" />
      } @else if (selecionada(); as i) {
        <div class="det-head">
          <fc-badge
            [label]="ROTULOS.ingestao[i.estado]"
            [tone]="tomEstadoIngestao(i.estado)"
            size="md"
          />
        </div>

        <dl class="detalhe">
          <div><dt>Dataset</dt><dd class="fc-mono">{{ i.dataset }}</dd></div>
          <div><dt>Fonte</dt><dd class="fc-mono">{{ i.fonte_id }}</dd></div>
          <div><dt>Modo</dt><dd class="fc-mono">{{ i.modo }}</dd></div>
          <div><dt>Iniciada</dt><dd class="fc-mono">{{ formatarDataHora(i.iniciado_em) }}</dd></div>
          <div><dt>Concluida</dt><dd class="fc-mono">{{ formatarDataHora(i.concluido_em) }}</dd></div>
          <div><dt>Lidos</dt><dd class="fc-mono">{{ formatarInteiro(i.registros_lidos) }}</dd></div>
          <div><dt>Validos</dt><dd class="fc-mono">{{ formatarInteiro(i.registros_validos) }}</dd></div>
          <div><dt>Rejeitados</dt><dd class="fc-mono">{{ formatarInteiro(i.registros_rejeitados) }}</dd></div>
          <div><dt>Duplicados</dt><dd class="fc-mono">{{ formatarInteiro(i.registros_duplicados) }}</dd></div>
          <div><dt>Periodo inicio</dt><dd class="fc-mono">{{ formatarDataHora(i.periodo_inicio) }}</dd></div>
          <div><dt>Periodo fim</dt><dd class="fc-mono">{{ formatarDataHora(i.periodo_fim) }}</dd></div>
          <div><dt>Artefato</dt><dd class="fc-mono">{{ i.artefato_id ?? '—' }}</dd></div>
          @if (i.mensagem) {
            <div class="detalhe__full"><dt>Mensagem</dt><dd>{{ i.mensagem }}</dd></div>
          }
        </dl>

        <h3 class="diag__titulo">Diagnosticos ({{ diagnosticos().length }})</h3>
        @if (diagnosticos().length === 0) {
          <p class="diag__vazio">
            Nenhum diagnostico: todas as linhas foram aceitas na validacao.
          </p>
        } @else {
          <ul class="diag">
            @for (d of diagnosticos(); track d.diagnostico_id) {
              <li class="diag__item">
                <span class="diag__cod fc-mono">{{ d.codigo }}</span>
                <span class="diag__msg">{{ d.mensagem }}</span>
                @if (d.linha !== null) {
                  <span class="diag__linha fc-mono">linha {{ d.linha }}</span>
                }
              </li>
            }
          </ul>
        }
      }
    </fc-modal>
  `,
  styleUrl: './ingestoes.component.scss',
})
export class IngestoesComponent implements OnInit {
  private readonly srv = inject(IngestoesService);

  readonly ROTULOS = ROTULOS;
  readonly formatarDataHora = formatarDataHora;
  readonly formatarInteiro = formatarInteiro;
  readonly tomEstadoIngestao = tomEstadoIngestao;

  readonly pagina = signal<{
    items: Ingestao[];
    page: number;
    pageSize: number;
    total: number;
    totalPages: number;
    hasNext: boolean;
  } | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  readonly detalheAberto = signal(false);
  readonly carregandoDetalhe = signal(false);
  readonly selecionada = signal<Ingestao | null>(null);
  readonly diagnosticos = signal<Diagnostico[]>([]);

  readonly resumo = signal<{
    concluidas: number;
    comErros: number;
    validos: number;
    rejeitados: number;
  } | null>(null);

  filtroEstado = '';
  private paginaAtual = 1;

  readonly opcoesEstado: OpcaoSelect[] = [
    { valor: 'COMPLETED', rotulo: 'Concluida' },
    { valor: 'COMPLETED_WITH_ERRORS', rotulo: 'Concluida com erros' },
    { valor: 'DUPLICATE', rotulo: 'Duplicada' },
    { valor: 'FAILED', rotulo: 'Falhou' },
  ];

  readonly colunas: ColunaTabela[] = [
    { chave: 'iniciadoFmt', titulo: 'Iniciada', largura: '150px', fixa: true },
    { chave: 'dataset', titulo: 'Dataset' },
    { chave: 'estadoFmt', titulo: 'Estado', largura: '170px' },
    { chave: 'lidosFmt', titulo: 'Lidos', numerica: true, largura: '110px' },
    { chave: 'validosFmt', titulo: 'Validos', numerica: true, largura: '110px' },
    { chave: 'rejeitadosFmt', titulo: 'Rejeitados', numerica: true, largura: '110px' },
  ];

  ngOnInit(): void {
    this.carregar(1);
  }

  private carregar(page: number): void {
    this.paginaAtual = page;
    this.carregando.set(true);
    this.erro.set('');
    this.srv.listar(page, 15, this.filtroEstado || undefined).subscribe({
      next: (p) => {
        this.pagina.set(p);
        this.linhas.set(
          p.items.map((i) => ({
            ingestion_id: i.ingestion_id,
            iniciadoFmt: formatarDataHora(i.iniciado_em),
            dataset: i.dataset,
            estadoFmt: ROTULOS.ingestao[i.estado] ?? i.estado,
            lidosFmt: formatarInteiro(i.registros_lidos),
            validosFmt: formatarInteiro(i.registros_validos),
            rejeitadosFmt: formatarInteiro(i.registros_rejeitados),
          })),
        );
        // Resumo calculado sobre a página carregada — não é um total global,
        // e a interface diz isso na fonte de cada KPI.
        this.resumo.set({
          concluidas: p.items.filter((i) => i.estado === 'COMPLETED').length,
          comErros: p.items.filter(
            (i) => i.estado === 'COMPLETED_WITH_ERRORS' || i.estado === 'FAILED',
          ).length,
          validos: p.items.reduce((s, i) => s + i.registros_validos, 0),
          rejeitados: p.items.reduce((s, i) => s + i.registros_rejeitados, 0),
        });
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(
          e instanceof ErroHttp ? e.message : 'Erro ao consultar ingestoes.',
        );
        this.carregando.set(false);
      },
    });
  }

  aoFiltrar(valor: string): void {
    this.filtroEstado = valor;
    this.carregar(1);
  }

  aoPaginar(page: number): void {
    this.carregar(page);
  }

  recarregar(): void {
    this.carregar(this.paginaAtual);
  }

  abrirDetalhe(id: string): void {
    this.detalheAberto.set(true);
    this.carregandoDetalhe.set(true);
    this.selecionada.set(null);
    this.diagnosticos.set([]);

    this.srv.obter(id).subscribe({
      next: (i) => {
        this.selecionada.set(i);
        this.carregandoDetalhe.set(false);
      },
      error: () => this.carregandoDetalhe.set(false),
    });
    this.srv.erros(id).subscribe({
      next: (d) => this.diagnosticos.set(d),
      error: () => this.diagnosticos.set([]),
    });
  }

  fecharDetalhe(): void {
    this.detalheAberto.set(false);
  }
}
