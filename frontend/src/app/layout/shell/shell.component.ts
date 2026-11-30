import { Component, inject, signal, ChangeDetectionStrategy, computed } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { CommonModule } from '@angular/common';

import { SessaoService, FontesService } from '../../data-access/servicos';
import { FonteStatus } from '../../data-access/api.model';
import { ToastRegionComponent } from '../../design-system/toast/toast.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import {
  ROTULOS,
  ROTULO_ESTADO_FONTE,
  tomEstadoFonte,
} from '../../shared/format';

interface ItemNav {
  rota: string;
  rotulo: string;
  icone: string;
  /** Papéis que veem o item. Vazio = todos. */
  papeis?: string[];
}

const NAV: ItemNav[] = [
  { rota: '/app/overview', rotulo: 'Visao geral', icone: 'grid' },
  { rota: '/app/eventos', rotulo: 'Eventos', icone: 'bolt' },
  { rota: '/app/fontes', rotulo: 'Fontes de dados', icone: 'database' },
  { rota: '/app/ingestoes', rotulo: 'Ingestoes', icone: 'download' },
  { rota: '/app/precos', rotulo: 'Precos', icone: 'tag' },
  { rota: '/app/reconciliacao', rotulo: 'Reconciliacao', icone: 'link' },
  { rota: '/app/cenarios', rotulo: 'Cenarios', icone: 'sliders' },
  { rota: '/app/calculos', rotulo: 'Calculos', icone: 'calculator' },
  { rota: '/app/execucoes', rotulo: 'Execucoes', icone: 'play' },
  { rota: '/app/auditoria', rotulo: 'Auditoria', icone: 'shield' },
  { rota: '/app/configuracoes', rotulo: 'Configuracoes', icone: 'gear' },
  // ---- Modulos de inteligencia artificial.
  // Ficam no fim do menu porque sao camada complementar: o motor deterministico
  // (eventos, reconciliacao, calculos) e o fluxo principal do produto.
  { rota: '/app/copilot', rotulo: 'Assistente IA', icone: 'chat' },
  { rota: '/app/inteligencia', rotulo: 'Inteligencia', icone: 'sparkles' },
  { rota: '/app/relatorios', rotulo: 'Relatorios', icone: 'document' },
  { rota: '/app/perfil', rotulo: 'Perfil e permissoes', icone: 'user' },
];

@Component({
  selector: 'fc-shell',
  standalone: true,
  imports: [
    CommonModule,
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
    ToastRegionComponent,
    BadgeComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="shell" [class.is-collapsed]="recolhida()">
      <!-- Sidebar desktop -->
      <aside class="shell__sidebar" [attr.aria-label]="'Navegacao principal'">
        <div class="shell__brand">
          <a routerLink="/" class="shell__logo">
            <span class="shell__logo-mark" aria-hidden="true"></span>
            @if (!recolhida()) {
              <span class="shell__logo-text">FlexCurtail</span>
            }
          </a>
          <button
            type="button"
            class="shell__collapse"
            [attr.aria-label]="recolhida() ? 'Expandir menu' : 'Recolher menu'"
            [attr.aria-expanded]="!recolhida()"
            (click)="alternarRecolhida()"
          >
            {{ recolhida() ? '»' : '«' }}
          </button>
        </div>

        <nav class="shell__nav">
          @for (item of itensVisiveis(); track item.rota) {
            <a
              class="shell__link"
              [routerLink]="item.rota"
              routerLinkActive="is-active"
              [attr.title]="recolhida() ? item.rotulo : null"
            >
              <span class="shell__link-dot" aria-hidden="true"></span>
              @if (!recolhida()) {
                <span class="shell__link-label">{{ item.rotulo }}</span>
              } @else {
                <span class="fc-visually-hidden">{{ item.rotulo }}</span>
              }
            </a>
          }
        </nav>

        <div class="shell__foot">
          @if (!recolhida()) {
            <div class="shell__sources">
              <span class="shell__sources-title">Fontes</span>
              @for (f of fontes(); track f.fonte) {
                <div class="shell__source-row">
                  <span class="shell__source-name">{{ f.fonte }}</span>
                  <fc-badge
                    [label]="rotuloEstadoFonte(f.estado)"
                    [tone]="tomEstadoFonteBadge(f.estado)"
                  />
                </div>
              }
              @if (fontes().length === 0) {
                <span class="shell__source-vazio">Nenhuma fonte</span>
              }
            </div>
          }
        </div>
      </aside>

      <!-- Drawer mobile -->
      @if (drawerAberto()) {
        <div class="shell__drawer-backdrop" (click)="fecharDrawer()" aria-hidden="true"></div>
        <aside class="shell__drawer" role="dialog" aria-modal="true" aria-label="Menu de navegacao">
          <div class="shell__drawer-head">
            <span class="shell__logo-text">FlexCurtail</span>
            <button type="button" class="shell__collapse" aria-label="Fechar menu" (click)="fecharDrawer()">
              ✕
            </button>
          </div>
          <nav class="shell__nav">
            @for (item of itensVisiveis(); track item.rota) {
              <a
                class="shell__link"
                [routerLink]="item.rota"
                routerLinkActive="is-active"
                (click)="fecharDrawer()"
              >
                <span class="shell__link-dot" aria-hidden="true"></span>
                <span class="shell__link-label">{{ item.rotulo }}</span>
              </a>
            }
          </nav>
        </aside>
      }

      <!-- Coluna principal -->
      <div class="shell__main">
        <header class="shell__topbar">
          <button
            type="button"
            class="shell__menu-btn"
            aria-label="Abrir menu de navegacao"
            (click)="abrirDrawer()"
          >
            ☰
          </button>

          <div class="shell__topbar-right">
            @if (usuario(); as u) {
              <div class="shell__user">
                <span class="shell__user-name">{{ u.nome }}</span>
                <span class="shell__user-role">{{ rotuloPapel(u.papel) }}</span>
              </div>
            }

            <button
              type="button"
              class="shell__logout"
              (click)="sair()"
              [disabled]="saindo()"
            >
              Sair
            </button>
          </div>
        </header>

        <main class="shell__content" id="conteudo">
          <router-outlet />
        </main>
      </div>
    </div>

    <fc-toast-region />
  `,
  styleUrl: './shell.component.scss',
})
export class ShellComponent {
  private readonly sessao = inject(SessaoService);
  private readonly fontesSrv = inject(FontesService);

  readonly usuario = this.sessao.usuario;
  readonly recolhida = signal(false);
  readonly drawerAberto = signal(false);
  readonly saindo = signal(false);
  readonly fontes = signal<FonteStatus[]>([]);

  private readonly itens = computed(() => {
    const papel = this.usuario()?.papel ?? 'VIEWER';
    return NAV.filter((i) => !i.papeis || i.papeis.includes(papel));
  });

  itensVisiveis(): ItemNav[] {
    return this.itens();
  }

  constructor() {
    this.fontesSrv.status().subscribe({
      next: (f) => this.fontes.set(f),
      error: () => this.fontes.set([]),
    });
  }

  alternarRecolhida(): void {
    this.recolhida.update((v) => !v);
  }

  abrirDrawer(): void {
    this.drawerAberto.set(true);
  }

  fecharDrawer(): void {
    this.drawerAberto.set(false);
  }

  rotuloPapel(p: string): string {
    return ROTULOS.papel[p] ?? p;
  }

  rotuloEstadoFonte(estado: string): string {
    return ROTULO_ESTADO_FONTE[estado] ?? estado;
  }

  tomEstadoFonteBadge(
    estado: string,
  ): 'success' | 'warning' | 'danger' | 'info' | 'neutral' {
    return tomEstadoFonte(estado);
  }

  sair(): void {
    this.saindo.set(true);
    this.sessao.logout().subscribe({
      next: () => {
        window.location.href = '/entrar';
      },
      error: () => {
        window.location.href = '/entrar';
      },
    });
  }
}
