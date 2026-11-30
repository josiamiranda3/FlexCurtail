import { Injectable, computed, signal } from '@angular/core';

/**
 * Estado global de áudio da experiência.
 *
 * ## Descoberta que redefiniu este serviço (28/11/2026)
 *
 * A V2.1 "corrigiu" três bugs do controle de áudio — e o usuário continuou sem
 * ouvir nada. A investigação com `ffmpeg -af volumedetect` mostrou por quê:
 *
 * ```
 * turbina.mp4  →  mean_volume: -91.0 dB   max_volume: -91.0 dB
 * ```
 *
 * A faixa AAC existe e decodifica, mas é **silêncio digital absoluto**. Os
 * outros seis vídeos aprovados (subestação, sala de controle, inner energy,
 * digital grid, wind sunset) **não têm faixa de áudio nenhuma**.
 *
 * Ou seja: o código estava correto e o resultado era silêncio porque **não há
 * som na mídia**. Nenhum ajuste de `volume`, `muted` ou ordem de `play()` pode
 * criar áudio que o arquivo não contém.
 *
 * ## Consequência para a interface
 *
 * O controle só aparece quando a cena tem áudio **verificadamente audível**.
 * Apresentar um botão que promete som sobre uma faixa muda seria exatamente a
 * simulação que este projeto recusa nos dados — e por que o MONOLITH removeu
 * seus toggles de som.
 *
 * O serviço continua completo: quando uma mídia com som real for aprovada,
 * basta marcar `temAudio: true` e o controle volta a operar com volume,
 * mudo/desmudo e uma trilha por vez.
 */
@Injectable({ providedIn: 'root' })
export class AudioService {
  /** O usuário quer som? */
  private readonly _ativo = signal(false);
  /** Volume 0..1. */
  private readonly _volume = signal(0.45);
  /** A cena atual tem áudio verificadamente audível? */
  private readonly _disponivel = signal(false);
  /** Quem está tocando agora. */
  private donoAtual: { id: string; mutar: (mudo: boolean) => void } | null = null;

  readonly ativo = this._ativo.asReadonly();
  readonly volume = this._volume.asReadonly();
  readonly disponivel = this._disponivel.asReadonly();

  /** O botão deve aparecer? Só quando há som real para controlar. */
  readonly controlavel = computed(() => this._disponivel());

  /** Rótulo do botão, para leitor de tela. */
  readonly rotulo = computed(() => {
    if (!this._disponivel()) return 'Esta cena não tem áudio';
    return this._ativo() ? 'Silenciar áudio da cena' : 'Ativar áudio da cena';
  });

  /**
   * Registra uma cena como dona do áudio.
   *
   * `temAudio` deve refletir a realidade do arquivo, não a intenção do design.
   */
  registrar(
    id: string,
    temAudio: boolean,
    mutar: (mudo: boolean) => void,
  ): void {
    if (this.donoAtual && this.donoAtual.id !== id) {
      this.donoAtual.mutar(true);
    }
    this.donoAtual = { id, mutar };
    this._disponivel.set(temAudio);

    if (!temAudio) {
      this._ativo.set(false);
    }
    mutar(!this._ativo() || !temAudio);
  }

  /** A cena saiu de cena: silencia e libera o registro. */
  liberar(id: string): void {
    if (this.donoAtual?.id !== id) return;
    this.donoAtual.mutar(true);
    this.donoAtual = null;
    this._disponivel.set(false);
    this._ativo.set(false);
  }

  alternar(): void {
    if (!this._disponivel()) return;
    this._ativo.update((v) => !v);
    this.donoAtual?.mutar(!this._ativo());
  }

  definirVolume(v: number): void {
    const clamped = Math.min(1, Math.max(0, v));
    this._volume.set(clamped);

    if (clamped === 0) {
      this._ativo.set(false);
      this.donoAtual?.mutar(true);
      return;
    }

    if (this._ativo() && this.donoAtual) {
      this.donoAtual.mutar(false);
    }
  }

  /** Volume efetivo para aplicar no elemento. */
  volumeEfetivo(): number {
    return this._ativo() ? this._volume() : 0;
  }

  /**
   * Volume configurado, independente de o áudio estar ativo.
   *
   * Aplicado **antes** de `muted = false`, porque o Chrome recusa a transição
   * mudo → com som se o elemento estiver pausado.
   */
  volumeAtual(): number {
    return this._volume();
  }
}
