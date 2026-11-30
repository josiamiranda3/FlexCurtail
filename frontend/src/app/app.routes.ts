import { Routes } from '@angular/router';
import { autenticacaoGuard, loginGuard } from './core/guards';

/**
 * Rotas da aplicação.
 *
 * Cada página é um chunk separado (`loadComponent`). O shell é o único chunk
 * carregado junto com a rota autenticada.
 */
export const routes: Routes = [
  // ---------------------------------------------------------------- público
  {
    path: '',
    loadComponent: () =>
      import('./features/landing/landing.component').then(
        (m) => m.LandingComponent,
      ),
    title: 'FlexCurtail — Reconciliacao de restricao de geracao',
  },
  {
    path: 'entrar',
    canActivate: [loginGuard],
    loadComponent: () =>
      import('./features/login/login.component').then((m) => m.LoginComponent),
    title: 'Entrar — FlexCurtail',
  },
  {
    path: 'design-system',
    loadComponent: () =>
      import('./features/design-system-page/design-system-page.component').then(
        (m) => m.DesignSystemPageComponent,
      ),
    title: 'Design System — FlexCurtail',
  },

  // ------------------------------------------------------------ operacional
  {
    path: 'app',
    canActivate: [autenticacaoGuard],
    loadComponent: () =>
      import('./layout/shell/shell.component').then((m) => m.ShellComponent),
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'overview' },
      {
        path: 'overview',
        loadComponent: () =>
          import('./features/overview/overview.component').then(
            (m) => m.OverviewComponent,
          ),
        title: 'Visao geral — FlexCurtail',
      },
      {
        path: 'eventos',
        loadComponent: () =>
          import('./features/eventos/eventos.component').then(
            (m) => m.EventosComponent,
          ),
        title: 'Eventos — FlexCurtail',
      },
      {
        path: 'fontes',
        loadComponent: () =>
          import('./features/fontes/fontes.component').then(
            (m) => m.FontesComponent,
          ),
        title: 'Fontes de dados — FlexCurtail',
      },
      {
        path: 'ingestoes',
        loadComponent: () =>
          import('./features/ingestoes/ingestoes.component').then(
            (m) => m.IngestoesComponent,
          ),
        title: 'Ingestoes — FlexCurtail',
      },
      {
        path: 'precos',
        loadComponent: () =>
          import('./features/precos/precos.component').then(
            (m) => m.PrecosComponent,
          ),
        title: 'Precos — FlexCurtail',
      },
      {
        path: 'reconciliacao',
        loadComponent: () =>
          import('./features/reconciliacao/reconciliacao.component').then(
            (m) => m.ReconciliacaoComponent,
          ),
        title: 'Reconciliacao — FlexCurtail',
      },
      {
        path: 'cenarios',
        loadComponent: () =>
          import('./features/cenarios/cenarios.component').then(
            (m) => m.CenariosComponent,
          ),
        title: 'Cenarios — FlexCurtail',
      },
      {
        path: 'calculos',
        loadComponent: () =>
          import('./features/calculos/calculos.component').then(
            (m) => m.CalculosComponent,
          ),
        title: 'Calculos — FlexCurtail',
      },
      {
        path: 'execucoes',
        loadComponent: () =>
          import('./features/execucoes/execucoes.component').then(
            (m) => m.ExecucoesComponent,
          ),
        title: 'Execucoes — FlexCurtail',
      },
      {
        path: 'auditoria',
        loadComponent: () =>
          import('./features/auditoria/auditoria.component').then(
            (m) => m.AuditoriaComponent,
          ),
        title: 'Auditoria — FlexCurtail',
      },
      {
        path: 'configuracoes',
        loadComponent: () =>
          import('./features/configuracoes/configuracoes.component').then(
            (m) => m.ConfiguracoesComponent,
          ),
        title: 'Configuracoes — FlexCurtail',
      },
      {
        path: 'perfil',
        loadComponent: () =>
          import('./features/perfil/perfil.component').then(
            (m) => m.PerfilComponent,
          ),
        title: 'Perfil — FlexCurtail',
      },
      {
        // Copilot: carregado sob demanda. Quem nao abre a tela nao baixa o
        // componente — o pacote inicial do app nao cresce.
        path: 'copilot',
        loadComponent: () =>
          import('./features/copilot/copilot.component').then(
            (m) => m.CopilotComponent,
          ),
        title: 'Copilot | FlexCurtail',
      },
      {
        // Relatorios: carregado sob demanda. O componente so e baixado por quem
        // abre a tela, mantendo o pacote inicial do app pequeno.
        path: 'relatorios',
        loadComponent: () =>
          import('./features/relatorios/relatorios.component').then(
            (m) => m.RelatoriosComponent,
          ),
        title: 'Relatorios | FlexCurtail',
      },
      {
        // Inteligencia: analise agregada de periodo. Lazy como as demais.
        path: 'inteligencia',
        loadComponent: () =>
          import('./features/intelligence/intelligence.component').then(
            (m) => m.IntelligenceComponent,
          ),
        title: 'Inteligencia | FlexCurtail',
      },
    ],
  },

  { path: '**', redirectTo: '' },
];
