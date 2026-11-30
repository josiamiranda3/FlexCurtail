import { Component, inject, signal, ChangeDetectionStrategy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';

import { ConfigService, SessaoService } from '../../data-access/servicos';
import { IntegracoesEstado } from '../../data-access/api.model';
import { CardComponent } from '../../design-system/card/card.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import { ToastService } from '../../design-system/toast/toast.service';
import { ErroHttp } from '../../data-access/api.service';
import { formatarDataHora } from '../../shared/format';

@Component({
  selector: 'fc-configuracoes',
  standalone: true,
  imports: [
    CommonModule,
    CardComponent,
    BadgeComponent,
    AlertComponent,
    ButtonComponent,
    SkeletonComponent,
    EmptyStateComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Configuracoes</h1>
          <p class="pagina__sub">Preferencias de exibicao e estado real das integracoes.</p>
        </div>
      </header>

      <fc-alert tone="info" titulo="Parametros de dominio sao imutaveis">
        Regras de reconciliacao, quantum decimal e versao de regras sao fixados no
        backend e versionados. Alterar esses valores invalidaria a
        reproducibilidade dos calculos ja executados.
      </fc-alert>

      <fc-card title="Preferencias de exibicao" subtitle="Aplicadas neste navegador">
        <div class="prefs">
          <div class="prefs__linha">
            <div class="prefs__info">
              <span class="prefs__nome">Densidade da interface</span>
              <span class="prefs__desc">Compacta reduz a altura das linhas de tabela.</span>
            </div>
            <div class="prefs__opcoes" role="group" aria-label="Densidade da interface">
              <button
                type="button"
                class="seg"
                [class.is-active]="densidade() === 'confortavel'"
                [attr.aria-pressed]="densidade() === 'confortavel'"
                (click)="definirDensidade('confortavel')"
              >
                Confortavel
              </button>
              <button
                type="button"
                class="seg"
                [class.is-active]="densidade() === 'compacta'"
                [attr.aria-pressed]="densidade() === 'compacta'"
                (click)="definirDensidade('compacta')"
              >
                Compacta
              </button>
            </div>
          </div>

          <div class="prefs__linha">
            <div class="prefs__info">
              <span class="prefs__nome">Movimento reduzido</span>
              <span class="prefs__desc">Segue a preferencia do sistema operacional.</span>
            </div>
            <fc-badge
              [label]="movimentoReduzido() ? 'Ativo' : 'Inativo'"
              [tone]="movimentoReduzido() ? 'success' : 'neutral'"
            />
          </div>
        </div>
      </fc-card>

      <fc-card title="Integracoes" subtitle="Estado lido do servidor — nao simulado">
        @if (carregando()) {
          <fc-skeleton [linhas]="4" />
        } @else if (estado(); as e) {
          <ul class="integracoes">
            @for (i of e.integracoes; track i.id) {
              <li class="integracoes__linha">
                <div class="integracoes__info">
                  <span class="integracoes__nome">{{ i.nome }}</span>
                  <span class="integracoes__meta">{{ i.finalidade }}</span>
                </div>
                <div class="integracoes__estado">
                  <fc-badge
                    [label]="i.configurada ? 'Configurada' : 'Nao configurada'"
                    [tone]="i.configurada ? 'success' : 'neutral'"
                  />
                  @if (i.obrigatoria) {
                    <span class="integracoes__obrig">essencial</span>
                  }
                </div>
              </li>
            }
          </ul>
          <p class="integracoes__nota">
            Derivado das variaveis de ambiente do servidor. Nenhuma integracao e
            simulada: se ausente, aparece como nao configurada.
          </p>

          <div class="integracoes__acoes">
            <fc-button variant="secondary" [loading]="testando()" (clicked)="testar()">
              Testar conectividade
            </fc-button>
            @if (resultadoTeste()) {
              <p class="integracoes__resultado fc-mono">{{ resultadoTeste() }}</p>
            }
          </div>
        } @else {
          <fc-empty-state
            variant="error"
            title="Nao foi possivel ler o estado das integracoes"
            description="O endpoint /config/integrations nao respondeu."
          />
        }
      </fc-card>

      @if (estado(); as e) {
        <fc-card title="Limites operacionais" subtitle="Aplicados pelo servidor">
          <dl class="limites">
            <div><dt>Ambiente</dt><dd class="fc-mono">{{ e.ambiente }}</dd></div>
            <div><dt>Janela de reconciliacao</dt><dd class="fc-mono">{{ e.limites.reconciliacaoDiasPorExecucao }} dias</dd></div>
            <div><dt>Page size maximo</dt><dd class="fc-mono">{{ e.limites.pageSizeMaximo }}</dd></div>
          </dl>
        </fc-card>
      }

      <fc-card title="Sessao" subtitle="Seguranca">
        <div class="sessao">
          <p class="sessao__texto">
            A autenticacao usa cookie <code>HttpOnly</code> com assinatura HMAC e
            <code>SameSite=Lax</code>. Nenhum token e gravado em
            <code>localStorage</code>.
          </p>
          <fc-button variant="secondary" (clicked)="sair()">Encerrar sessao</fc-button>
        </div>
      </fc-card>
    </div>
  `,
  styleUrl: './configuracoes.component.scss',
})
export class ConfiguracoesComponent implements OnInit {
  private readonly configSrv = inject(ConfigService);
  private readonly sessao = inject(SessaoService);
  private readonly toast = inject(ToastService);

  readonly estado = signal<IntegracoesEstado | null>(null);
  readonly carregando = signal(true);
  readonly densidade = signal<'confortavel' | 'compacta'>('confortavel');
  readonly movimentoReduzido = signal(false);
  readonly testando = signal(false);
  readonly resultadoTeste = signal('');

  readonly formatarDataHora = formatarDataHora;

  ngOnInit(): void {
    this.movimentoReduzido.set(
      window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    );

    const salva = localStorage.getItem('fc-densidade');
    if (salva === 'compacta' || salva === 'confortavel') {
      this.densidade.set(salva);
      this.aplicarDensidade(salva);
    }

    this.configSrv.integracoes().subscribe({
      next: (e) => {
        this.estado.set(e);
        this.carregando.set(false);
      },
      error: () => this.carregando.set(false),
    });
  }

  testar(): void {
    this.testando.set(true);
    this.resultadoTeste.set('');
    this.configSrv.testarIntegracoes().subscribe({
      next: (r) => {
        this.testando.set(false);
        const resend = (r as { resend?: { verificada?: boolean; detalhe?: string } }).resend;
        this.resultadoTeste.set(
          resend?.verificada
            ? 'Resend: chave valida (nenhum e-mail enviado).'
            : 'Resend: ' + (resend?.detalhe ?? 'nao verificado.'),
        );
      },
      error: (e: unknown) => {
        this.testando.set(false);
        this.resultadoTeste.set(
          e instanceof ErroHttp ? e.message : 'Falha ao testar integracoes.',
        );
      },
    });
  }

  definirDensidade(d: 'confortavel' | 'compacta'): void {
    this.densidade.set(d);
    localStorage.setItem('fc-densidade', d);
    this.aplicarDensidade(d);
    this.toast.info('Preferencia salva', `Densidade: ${d}`);
  }

  private aplicarDensidade(d: string): void {
    if (d === 'compacta') {
      document.documentElement.setAttribute('data-density', 'compact');
    } else {
      document.documentElement.removeAttribute('data-density');
    }
  }

  sair(): void {
    this.sessao.logout().subscribe({
      next: () => { window.location.href = '/entrar'; },
      error: () => { window.location.href = '/entrar'; },
    });
  }
}
