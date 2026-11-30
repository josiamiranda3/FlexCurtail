import { Component, ChangeDetectionStrategy } from '@angular/core';
import { ButtonComponent } from '../../design-system/button/button.component';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { CardComponent } from '../../design-system/card/card.component';
import { KpiCardComponent } from '../../design-system/kpi-card/kpi-card.component';
import { EmptyStateComponent } from '../../design-system/empty-state/empty-state.component';
import {
  DataTableComponent,
  ColunaTabela,
} from '../../design-system/data-table/data-table.component';

/**
 * Página interna de demonstração do Design System.
 *
 * Existe para que todos os componentes sejam compilados e visualizados em seus
 * estados — evitando a coleção de arquivos sem uso. Não é uma página de produto.
 */
@Component({
  selector: 'fc-design-system-page',
  standalone: true,
  imports: [
    ButtonComponent,
    BadgeComponent,
    CardComponent,
    KpiCardComponent,
    EmptyStateComponent,
    DataTableComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="ds">
      <header class="ds__header">
        <h1>Design System — Grid Pulse</h1>
        <p>
          Componentes reutilizáveis com seus estados. Tokens em
          <code>src/styles/_tokens.scss</code>.
        </p>
      </header>

      <section class="ds__section">
        <h2>Botões</h2>
        <div class="ds__row">
          <fc-button variant="primary">Primary</fc-button>
          <fc-button variant="secondary">Secondary</fc-button>
          <fc-button variant="outline">Outline</fc-button>
          <fc-button variant="ghost">Ghost</fc-button>
          <fc-button variant="danger">Danger</fc-button>
          <fc-button variant="primary" [loading]="true">Carregando</fc-button>
          <fc-button variant="primary" [disabled]="true">Desabilitado</fc-button>
        </div>
      </section>

      <section class="ds__section">
        <h2>Badges de status</h2>
        <div class="ds__row">
          <fc-badge label="Associado" tone="success" />
          <fc-badge label="Sem correspondência" tone="info" />
          <fc-badge label="Incompatível" tone="danger" />
          <fc-badge label="Informação insuficiente" tone="warning" />
          <fc-badge label="Sintético" tone="synthetic" />
          <fc-badge label="Neutro" tone="neutral" />
        </div>
      </section>

      <section class="ds__section">
        <h2>KPI Cards</h2>
        <div class="ds__grid">
          <fc-kpi-card
            label="Eventos totais"
            value="7.546"
            source="ONS · restricao_coff_eolica_usi · 2025-09"
          />
          <fc-kpi-card
            label="Associados"
            value="5.635"
            badge="REAL"
            badgeTone="success"
            source="Reconciliação · regra 2026.1"
          />
          <fc-kpi-card
            label="Sintéticos"
            value="20"
            badge="SINTÉTICO"
            badgeTone="synthetic"
            source="SYNTH-DEMO · gerador interno"
          />
        </div>
      </section>

      <section class="ds__section">
        <h2>Data Table</h2>
        <fc-card title="Eventos" subtitle="Exemplo com 3 linhas">
          <fc-data-table
            [colunas]="colunas"
            [linhas]="linhas"
            caption="Eventos de exemplo"
            chaveIdentificacao="id"
          />
        </fc-card>
      </section>

      <section class="ds__section">
        <h2>Estados vazios</h2>
        <div class="ds__grid">
          <fc-empty-state
            variant="no-data"
            title="Nenhum dado ingerido"
            description="Comece por uma ingestão para popular a plataforma."
          />
          <fc-empty-state
            variant="no-results"
            title="Nenhum resultado"
            description="Ajuste os filtros para encontrar registros."
          />
          <fc-empty-state
            variant="insufficient-data"
            title="Informação insuficiente"
            description="Faltam dados para decidir; a associação não é possível."
          />
        </div>
      </section>
    </main>
  `,
  styleUrl: './design-system-page.component.scss',
})
export class DesignSystemPageComponent {
  readonly colunas: ColunaTabela[] = [
    { chave: 'id', titulo: 'Evento', largura: '180px', fixa: true, ordenavel: true },
    { chave: 'usina', titulo: 'Usina', ordenavel: true },
    { chave: 'sub', titulo: 'Sub.', largura: '80px' },
    { chave: 'energia', titulo: 'Energia', numerica: true, largura: '140px' },
    { chave: 'motivo', titulo: 'Razão', largura: '100px' },
  ];

  readonly linhas = [
    { id: 'EVT-0001', usina: 'Conj. Paulino Neves', sub: 'NE', energia: '43,200 MWh', motivo: 'CNF' },
    { id: 'EVT-0002', usina: 'Conj. Aracati', sub: 'NE', energia: '12,500 MWh', motivo: 'REL' },
    { id: 'EVT-0003', usina: 'Conj. Serra Azul', sub: 'S', energia: '8,140 MWh', motivo: 'ENE' },
  ];
}
