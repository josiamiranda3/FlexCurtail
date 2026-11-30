import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

export interface ItemBreadcrumb {
  rotulo: string;
  rota?: string;
}

/** Breadcrumb semântico com `aria-current` no último item. */
@Component({
  selector: 'fc-breadcrumb',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <nav class="fc-crumb" aria-label="Trilha de navegacao">
      <ol class="fc-crumb__list">
        @for (item of itens; track item.rotulo; let ultimo = $last) {
          <li class="fc-crumb__item">
            @if (!ultimo && item.rota) {
              <a [href]="item.rota" class="fc-crumb__link">{{ item.rotulo }}</a>
            } @else {
              <span
                class="fc-crumb__atual"
                [attr.aria-current]="ultimo ? 'page' : null"
                >{{ item.rotulo }}</span
              >
            }
            @if (!ultimo) {
              <span class="fc-crumb__sep" aria-hidden="true">/</span>
            }
          </li>
        }
      </ol>
    </nav>
  `,
  styleUrl: './breadcrumb.component.scss',
})
export class BreadcrumbComponent {
  @Input() itens: ItemBreadcrumb[] = [];
}
