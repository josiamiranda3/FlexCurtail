import { Component, inject, signal, ChangeDetectionStrategy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ReactiveFormsModule, FormBuilder, Validators } from '@angular/forms';

import { CenariosService, ReconciliacaoService, CalculosService, SessaoService } from '../../data-access/servicos';
import { Cenario, Calculo, ReconciliacaoResumo } from '../../data-access/api.model';
import { ErroHttp } from '../../data-access/api.service';
import { CardComponent } from '../../design-system/card/card.component';
import { DataTableComponent, ColunaTabela } from '../../design-system/data-table/data-table.component';
import { InputComponent } from '../../design-system/input/input.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { PaginationComponent } from '../../design-system/pagination/pagination.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { ModalComponent } from '../../design-system/modal/modal.component';
import { ToastService } from '../../design-system/toast/toast.service';
import {
  formatarDataHora,
  formatarMoeda,
  formatarEnergia,
  formatarPreco,
  ROTULOS,
} from '../../shared/format';
import { NumeroAnimadoComponent } from '../../shared/numero-animado.component';

/**
 * Cenários.
 *
 * O percentual é PREMISSA do usuário — não elegibilidade regulatória. Cada
 * cenário guarda snapshot imutável de evento, preço e energia para que o
 * resultado seja reproduzível mesmo se a fonte republicar os dados.
 */
@Component({
  selector: 'fc-cenarios',
  standalone: true,
  imports: [CommonModule,
    ReactiveFormsModule,
    CardComponent,
    DataTableComponent,
    InputComponent,
    ButtonComponent,
    PaginationComponent,
    SkeletonComponent,
    EmptyStateComponent,
    AlertComponent,
    BadgeComponent,
    ModalComponent,
    NumeroAnimadoComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Cenarios</h1>
          <p class="pagina__sub">
            Premissas parametricas sobre associacoes associadas.
          </p>
        </div>
        <fc-button variant="primary" (clicked)="abrirNovo()">Novo cenario</fc-button>
      </header>

      <fc-alert tone="info" titulo="O percentual e premissa, nao elegibilidade">
        O percentual de alocacao e uma premissa declarada por voce. Ele nao
        representa elegibilidade regulatoria, ressarcimento ou credito
        reconhecido.
      </fc-alert>

      @if (erro()) {
        <fc-alert tone="danger" titulo="Falha ao consultar cenarios">{{ erro() }}</fc-alert>
      }

      <fc-card padding="none">
        @if (carregando()) {
          <fc-skeleton tipo="table" [linhas]="5" />
        } @else if (pagina(); as p) {
          @if (p.items.length === 0) {
            <fc-empty-state
              variant="no-data"
              title="Nenhum cenario criado"
              description="Crie um cenario a partir de uma associacao para gerar um calculo reproduzivel."
            >
              <fc-button variant="primary" (clicked)="abrirNovo()">Criar cenario</fc-button>
            </fc-empty-state>
          } @else {
            <fc-data-table
              [colunas]="colunas"
              [linhas]="linhas()"
              [clicavel]="true"
              caption="Cenarios parametricos"
              chaveIdentificacao="cenario_id"
              (linhaClicada)="abrirCenario($any($event).cenario_id)"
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

    <!-- Criar cenario -->
    <fc-modal
      [aberto]="novoAberto()"
      titulo="Novo cenario"
      (fechado)="fecharNovo()"
    >
      <form [formGroup]="form" (ngSubmit)="criar()" class="form">
        @if (erroForm()) {
          <fc-alert tone="danger" titulo="Nao foi possivel criar">{{ erroForm() }}</fc-alert>
        }

        <fc-input
          id="cen-nome"
          label="Nome do cenario"
          formControlName="nome"
          placeholder="Ex.: 25% sobre associados NE"
          [erro]="erroNome()"
        />

        <div class="form__grupo">
          <label class="form__label" for="cen-assoc">Associacao vinculada</label>
          <select id="cen-assoc" class="form__select" formControlName="associacao">
            <option value="">Selecione uma associacao…</option>
            @for (a of associacoes(); track a.associacao_id) {
              <option [value]="a.associacao_id">
                {{ a.usina ?? a.ons_id }} — {{ a.subsistema }} — {{ formatarDataHora(a.evento_inicio) }}
              </option>
            }
          </select>
          @if (associacoes().length === 0) {
            <p class="form__hint">
              Nenhuma associacao com veredito "Associado" disponivel. Execute uma
              reconciliacao primeiro.
            </p>
          }
        </div>

        <fc-input
          id="cen-percentual"
          label="Percentual de alocacao (%)"
          type="text"
          inputmode="decimal"
          formControlName="percentual"
          hint="Premissa declarada. Valores entre 0 e 100."
          [erro]="erroPercentual()"
        />

        <fc-input
          id="cen-desc"
          label="Descricao (opcional)"
          formControlName="descricao"
          placeholder="Contexto da premissa"
        />
      </form>

      <div slot="footer">
        <fc-button variant="ghost" (clicked)="fecharNovo()">Cancelar</fc-button>
        <fc-button
          variant="primary"
          [loading]="criando()"
          [disabled]="form.invalid"
          (clicked)="criar()"
        >
          Criar cenario
        </fc-button>
      </div>
    </fc-modal>

    <!-- Detalhe / executar -->
    <fc-modal
      [aberto]="cenarioAberto()"
      [titulo]="cenarioSel()?.nome ?? 'Cenario'"
      [comoDrawer]="true"
      (fechado)="fecharCenario()"
    >
      @if (cenarioSel(); as c) {
        <dl class="detalhe">
          <div><dt>Identificador</dt><dd class="fc-mono">{{ c.cenario_id }}</dd></div>
          <div><dt>Criado em</dt><dd class="fc-mono">{{ formatarDataHora(c.criado_em) }}</dd></div>
          <div><dt>Percentual</dt><dd class="fc-mono">{{ c.percentual }}%</dd></div>
          <div>
            <dt>Origem</dt>
            <dd>
              <fc-badge
                [label]="ROTULOS.origem[c.origem]"
                [tone]="c.origem === 'REAL' ? 'success' : 'synthetic'"
              />
            </dd>
          </div>
          <div>
            <dt>Energia snapshot</dt>
            <dd class="fc-mono">
              <fc-numero-animado
                [valor]="c.snapshot_energia_mwh"
                [casasDecimais]="3"
                sufixo=" MWh"
                rotulo="Energia snapshot"
              />
            </dd>
          </div>
          <div>
            <dt>Preco snapshot</dt>
            <dd class="fc-mono">
              <fc-numero-animado
                [valor]="c.snapshot_preco_brl_mwh"
                [casasDecimais]="2"
                prefixo="R$ "
                sufixo="/MWh"
                rotulo="Preco snapshot"
              />
            </dd>
          </div>
          <div>
            <dt>Valor de referencia</dt>
            <dd class="fc-mono">
              <fc-numero-animado
                [valor]="c.snapshot_valor_referencia"
                [casasDecimais]="2"
                prefixo="R$ "
                rotulo="Valor de referencia"
              />
            </dd>
          </div>
          <div><dt>Snapshot em</dt><dd class="fc-mono">{{ formatarDataHora(c.snapshot_em) }}</dd></div>
          @if (c.descricao) {
            <div class="detalhe__full"><dt>Descricao</dt><dd>{{ c.descricao }}</dd></div>
          }
        </dl>

        <h3 class="exec__titulo">Executar calculo</h3>
        <p class="exec__texto">
          O calculo usa o snapshot do cenario — nao os dados atuais da fonte. Isso
          garante reproducibilidade historica.
        </p>

        @if (calculoResultado(); as r) {
          <fc-alert tone="success" titulo="Calculo executado">
            Valor alocado:
            <strong class="fc-mono">
              <fc-numero-animado
                [valor]="r.valor_alocado"
                [casasDecimais]="2"
                prefixo="R$ "
                rotulo="Valor alocado"
              />
            </strong>
            · Valor de referencia: <span class="fc-mono">{{ formatarMoeda(r.valor_referencia) }}</span>
          </fc-alert>
          <p class="exec__hash fc-mono">hash da memoria: {{ r.hash_memoria ?? '—' }}</p>
        }

        <fc-button
          variant="primary"
          [loading]="executando()"
          (clicked)="executar()"
        >
          Executar calculo
        </fc-button>
      }
    </fc-modal>
  `,
  styleUrl: './cenarios.component.scss',
})
export class CenariosComponent implements OnInit {
  private readonly srv = inject(CenariosService);
  private readonly recSrv = inject(ReconciliacaoService);
  private readonly calcSrv = inject(CalculosService);
  private readonly sessao = inject(SessaoService);
  private readonly toast = inject(ToastService);
  private readonly fb = inject(FormBuilder);

  readonly ROTULOS = ROTULOS;
  readonly formatarDataHora = formatarDataHora;
  readonly formatarMoeda = formatarMoeda;
  readonly formatarEnergia = formatarEnergia;
  readonly formatarPreco = formatarPreco;

  readonly pagina = signal<{ items: Cenario[]; page: number; pageSize: number; total: number; totalPages: number; hasNext: boolean } | null>(null);
  readonly linhas = signal<Array<Record<string, unknown>>>([]);
  readonly carregando = signal(true);
  readonly erro = signal('');

  readonly novoAberto = signal(false);
  readonly criando = signal(false);
  readonly erroForm = signal('');
  readonly associacoes = signal<ReconciliacaoResumo[]>([]);

  readonly cenarioAberto = signal(false);
  readonly cenarioSel = signal<Cenario | null>(null);
  readonly executando = signal(false);
  readonly calculoResultado = signal<Calculo | null>(null);

  private paginaAtual = 1;

  readonly form = this.fb.nonNullable.group({
    nome: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(80)]],
    associacao: ['', [Validators.required]],
    percentual: ['25', [Validators.required]],
    descricao: [''],
  });

  readonly colunas: ColunaTabela[] = [
    { chave: 'nome', titulo: 'Nome', fixa: true },
    { chave: 'percentualFmt', titulo: 'Percentual', numerica: true, largura: '110px' },
    { chave: 'refFmt', titulo: 'Valor referencia', numerica: true, largura: '160px' },
    { chave: 'origemFmt', titulo: 'Origem', largura: '100px' },
    { chave: 'criadoFmt', titulo: 'Criado', largura: '150px' },
  ];

  ngOnInit(): void {
    this.carregar(1);
  }

  private carregar(page: number): void {
    this.paginaAtual = page;
    this.carregando.set(true);
    this.srv.listar(page, 20).subscribe({
      next: (p) => {
        this.pagina.set(p);
        this.linhas.set(
          p.items.map((c) => ({
            cenario_id: c.cenario_id,
            nome: c.nome,
            percentualFmt: `${c.percentual}%`,
            refFmt: formatarMoeda(c.snapshot_valor_referencia),
            origemFmt: ROTULOS.origem[c.origem] ?? c.origem,
            criadoFmt: formatarDataHora(c.criado_em),
          })),
        );
        this.carregando.set(false);
      },
      error: (e: unknown) => {
        this.erro.set(e instanceof ErroHttp ? e.message : 'Erro ao consultar cenarios.');
        this.carregando.set(false);
      },
    });
  }

  aoPaginar(page: number): void {
    this.carregar(page);
  }

  abrirNovo(): void {
    this.novoAberto.set(true);
    this.erroForm.set('');
    this.form.reset({ nome: '', associacao: '', percentual: '25', descricao: '' });
    this.recSrv
      .listar({ veredito: 'ASSOCIATED', pageSize: 100 })
      .subscribe({
        next: (p) => this.associacoes.set(p.items),
        error: () => this.associacoes.set([]),
      });
  }

  fecharNovo(): void {
    this.novoAberto.set(false);
  }

  erroNome(): string {
    const c = this.form.controls.nome;
    if (!c.touched) return '';
    if (c.hasError('required')) return 'Informe um nome.';
    if (c.hasError('minlength')) return 'Ao menos 3 caracteres.';
    return '';
  }

  erroPercentual(): string {
    const v = this.form.controls.percentual.value;
    if (!v) return 'Informe o percentual.';
    const normalizado = v.replace(',', '.');
    if (!/^\d+(\.\d+)?$/.test(normalizado)) return 'Use apenas numeros.';
    const n = Number(normalizado);
    if (Number.isNaN(n) || n < 0 || n > 100) return 'Entre 0 e 100.';
    return '';
  }

  criar(): void {
    this.form.markAllAsTouched();
    if (this.form.invalid || this.erroPercentual()) return;

    this.criando.set(true);
    this.erroForm.set('');
    const v = this.form.getRawValue();
    const percentual = v.percentual.replace(',', '.');

    this.srv
      .criar(v.nome, v.associacao, percentual, v.descricao)
      .subscribe({
        next: (c) => {
          this.criando.set(false);
          this.novoAberto.set(false);
          this.toast.sucesso('Cenario criado', c.nome);
          this.carregar(1);
        },
        error: (e: unknown) => {
          this.criando.set(false);
          this.erroForm.set(
            e instanceof ErroHttp ? e.message : 'Falha ao criar cenario.',
          );
        },
      });
  }

  abrirCenario(id: string): void {
    this.cenarioAberto.set(true);
    this.calculoResultado.set(null);
    this.srv.obter(id).subscribe({
      next: (c) => this.cenarioSel.set(c),
      error: () => this.cenarioSel.set(null),
    });
  }

  fecharCenario(): void {
    this.cenarioAberto.set(false);
  }

  executar(): void {
    const c = this.cenarioSel();
    if (!c) return;
    this.executando.set(true);
    this.calcSrv.executar(c.cenario_id).subscribe({
      next: (r) => {
        this.executando.set(false);
        this.calculoResultado.set(r);
        this.toast.sucesso('Calculo executado', `Valor alocado: ${r.valor_alocado}`);
      },
      error: (e: unknown) => {
        this.executando.set(false);
        this.toast.erro(
          'Falha no calculo',
          e instanceof ErroHttp ? e.message : 'Erro ao executar.',
        );
      },
    });
  }
}
