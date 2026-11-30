import {
  ChangeDetectionStrategy,
  Component,
  OnDestroy,
  OnInit,
  inject,
  signal,
} from '@angular/core';

import { AudioService } from '../core/audio.service';

/**
 * Controle de áudio da experiência.
 *
 * Aparece só quando a cena ativa tem faixa de áudio — informar "sem áudio" com
 * um botão desabilitado seria pior que não mostrar nada.
 *
 * Inclui volume, porque ligar/desligar não é controle suficiente: o usuário
 * precisa poder baixar o som sem silenciar.
 */
@Component({
  selector: 'fc-controle-audio',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (audio.controlavel()) {
      <div class="audio" role="group" aria-label="Controles de áudio da cena">
        <button
          type="button"
          class="audio__btn"
          [class.audio__btn--ativo]="audio.ativo()"
          [attr.aria-label]="audio.rotulo()"
          [attr.aria-pressed]="audio.ativo()"
          (click)="audio.alternar()"
        >
          <!-- Ícone desenhado, não emoji: escala e cor controladas. -->
          <svg
            viewBox="0 0 24 24"
            width="16"
            height="16"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M4 9v6h4l5 4V5L8 9H4z" />
            @if (audio.ativo()) {
              <path d="M16.5 8.5a5 5 0 0 1 0 7" />
              <path d="M19 6a8.5 8.5 0 0 1 0 12" />
            } @else {
              <path d="M17 9l4 6M21 9l-4 6" />
            }
          </svg>
        </button>

        @if (audio.ativo()) {
          <label class="audio__volume">
            <span class="audio__volume-rotulo">Volume</span>
            <input
              type="range"
              min="0"
              max="100"
              step="5"
              [value]="percentual()"
              (input)="aoVolume($event)"
              aria-label="Volume do áudio da cena"
            />
          </label>
        }
      </div>
    }
  `,
  styles: [
    `
      :host {
        position: fixed;
        right: clamp(12px, 2vw, 28px);
        bottom: clamp(12px, 2vw, 28px);
        z-index: 900;
      }

      .audio {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        padding: 0.3rem;
        border-radius: 999px;
        background: rgba(6, 12, 11, 0.72);
        border: 1px solid rgba(255, 255, 255, 0.14);
        backdrop-filter: blur(14px);
        box-shadow: 0 8px 32px rgba(0, 0, 0, 0.42);
      }

      .audio__btn {
        display: grid;
        place-items: center;
        width: 2.3rem;
        height: 2.3rem;
        padding: 0;
        border: none;
        border-radius: 999px;
        background: transparent;
        color: #a8bab5;
        cursor: pointer;
        transition:
          color 160ms ease,
          background 160ms ease;
      }

      .audio__btn:hover {
        color: #e6f2ee;
        background: rgba(255, 255, 255, 0.08);
      }

      .audio__btn--ativo {
        color: #04120f;
        background: var(--fc-palette-teal-400, #1fd9c8);
      }

      .audio__btn--ativo:hover {
        background: #35e7d6;
        color: #04120f;
      }

      .audio__btn:focus-visible {
        outline: 2px solid var(--fc-palette-teal-400, #1fd9c8);
        outline-offset: 3px;
      }

      .audio__volume {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        padding-right: 0.7rem;
      }

      .audio__volume-rotulo {
        position: absolute;
        width: 1px;
        height: 1px;
        overflow: hidden;
        clip: rect(0 0 0 0);
        white-space: nowrap;
      }

      .audio__volume input[type='range'] {
        width: 88px;
        height: 3px;
        appearance: none;
        background: rgba(255, 255, 255, 0.22);
        border-radius: 999px;
        cursor: pointer;
      }

      .audio__volume input[type='range']::-webkit-slider-thumb {
        appearance: none;
        width: 11px;
        height: 11px;
        border-radius: 999px;
        background: var(--fc-palette-teal-400, #1fd9c8);
      }

      .audio__volume input[type='range']::-moz-range-thumb {
        width: 11px;
        height: 11px;
        border: none;
        border-radius: 999px;
        background: var(--fc-palette-teal-400, #1fd9c8);
      }

      .audio__volume input[type='range']:focus-visible {
        outline: 2px solid var(--fc-palette-teal-400, #1fd9c8);
        outline-offset: 4px;
      }

      @media (max-width: 760px) {
        .audio__volume input[type='range'] {
          width: 62px;
        }
      }

      @media (prefers-reduced-motion: reduce) {
        .audio__btn {
          transition: none;
        }
      }
    `,
  ],
})
export class ControleAudioComponent implements OnInit, OnDestroy {
  readonly audio = inject(AudioService);
  private readonly _percentual = signal(45);

  readonly percentual = this._percentual.asReadonly();

  ngOnInit(): void {
    this._percentual.set(Math.round(this.audio.volume() * 100));
  }

  ngOnDestroy(): void {
    // Nada a limpar: o serviço é singleton e o botão não registra listeners.
  }

  aoVolume(evento: Event): void {
    const alvo = evento.target as HTMLInputElement;
    const valor = Number(alvo.value);
    this._percentual.set(valor);
    this.audio.definirVolume(valor / 100);
  }
}
