import { Component, inject, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';

import { SessaoService } from '../../data-access/servicos';
import { CardComponent } from '../../design-system/card/card.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { AlertComponent } from '../../design-system/alert/alert.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { ROTULOS, formatarDataHora } from '../../shared/format';

/** Hierarquia real de papéis — espelha `PAPEIS_POR_NIVEL` do backend. */
const PERMISSOES: Array<{
  papel: string;
  nivel: number;
  pode: string[];
}> = [
  {
    papel: 'VIEWER',
    nivel: 1,
    pode: ['Consultar eventos, precos, reconciliacoes', 'Ver memoria de calculo', 'Consultar auditoria'],
  },
  {
    papel: 'AUDITOR',
    nivel: 2,
    pode: ['Tudo de Visualizador', 'Verificar integridade da cadeia', 'Consultar diagnosticos de ingestao'],
  },
  {
    papel: 'ANALYST',
    nivel: 3,
    pode: ['Tudo de Auditor', 'Executar reconciliacao', 'Criar cenarios e executar calculos'],
  },
  {
    papel: 'ADMIN',
    nivel: 4,
    pode: ['Tudo de Analista', 'Gerenciar configuracoes', 'Gerenciar usuarios'],
  },
];

@Component({
  selector: 'fc-perfil',
  standalone: true,
  imports: [CommonModule, CardComponent, BadgeComponent, AlertComponent, ButtonComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="pagina">
      <header class="pagina__head">
        <div>
          <h1>Perfil e permissoes</h1>
          <p class="pagina__sub">Identidade da sessao e o que cada papel pode fazer.</p>
        </div>
      </header>

      @if (usuario(); as u) {
        <fc-card title="Sessao atual" subtitle="Cookie HttpOnly">
          <dl class="perfil">
            <div><dt>Nome</dt><dd>{{ u.nome }}</dd></div>
            <div><dt>E-mail</dt><dd class="fc-mono">{{ u.email }}</dd></div>
            <div><dt>Identificador</dt><dd class="fc-mono">{{ u.usuario_id }}</dd></div>
            <div>
              <dt>Papel</dt>
              <dd>
                <fc-badge [label]="rotuloPapel(u.papel)" [tone]="tomPapel(u.papel)" size="md" />
              </dd>
            </div>
            <div>
              <dt>Situacao</dt>
              <dd>
                <fc-badge
                  [label]="u.ativo ? 'Ativo' : 'Inativo'"
                  [tone]="u.ativo ? 'success' : 'danger'"
                />
              </dd>
            </div>
          </dl>

          <div class="perfil__acoes">
            <fc-button variant="secondary" (clicked)="sair()">Encerrar sessao</fc-button>
          </div>
        </fc-card>
      } @else {
        <fc-alert tone="warning" titulo="Sem sessao ativa">
          Nenhum usuario carregado. Recarregue a pagina ou entre novamente.
        </fc-alert>
      }

      <fc-card title="Papeis e permissoes" subtitle="Hierarquia aplicada pelo backend">
        <div class="papeis">
          @for (p of permissoes; track p.papel) {
            <article class="papel" [class.is-atual]="usuario()?.papel === p.papel">
              <header class="papel__head">
                <h3 class="papel__nome">{{ rotuloPapel(p.papel) }}</h3>
                <span class="papel__nivel fc-mono">nivel {{ p.nivel }}</span>
                @if (usuario()?.papel === p.papel) {
                  <fc-badge label="Seu papel" tone="success" />
                }
              </header>
              <ul class="papel__lista">
                @for (item of p.pode; track item) {
                  <li>{{ item }}</li>
                }
              </ul>
            </article>
          }
        </div>
        <p class="papeis__nota">
          As permissoes sao verificadas no servidor em cada requisicao. O frontend
          apenas oculta o que o papel nao pode fazer — nunca e a unica barreira.
        </p>
      </fc-card>
    </div>
  `,
  styleUrl: './perfil.component.scss',
})
export class PerfilComponent {
  private readonly sessao = inject(SessaoService);

  readonly usuario = this.sessao.usuario;
  readonly permissoes = PERMISSOES;
  readonly formatarDataHora = formatarDataHora;

  rotuloPapel(p: string): string {
    return ROTULOS.papel[p] ?? p;
  }

  tomPapel(p: string): 'success' | 'warning' | 'info' | 'danger' {
    switch (p) {
      case 'ADMIN': return 'danger';
      case 'ANALYST': return 'success';
      case 'AUDITOR': return 'info';
      default: return 'warning';
    }
  }

  sair(): void {
    this.sessao.logout().subscribe({
      next: () => { window.location.href = '/entrar'; },
      error: () => { window.location.href = '/entrar'; },
    });
  }
}
