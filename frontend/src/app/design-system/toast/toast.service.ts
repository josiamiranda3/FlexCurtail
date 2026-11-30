import { Injectable, signal, computed } from '@angular/core';

export interface Toast {
  id: number;
  tone: 'success' | 'danger' | 'warning' | 'info';
  titulo: string;
  mensagem?: string;
}

/** Fila de toasts. Múltiplos simultâneos, com remoção automática. */
@Injectable({ providedIn: 'root' })
export class ToastService {
  private contador = 0;
  private readonly _toasts = signal<Toast[]>([]);

  readonly toasts = this._toasts.asReadonly();
  readonly temToasts = computed(() => this._toasts().length > 0);

  mostrar(tone: Toast['tone'], titulo: string, mensagem?: string): void {
    const id = ++this.contador;
    this._toasts.update((atual) => [...atual, { id, tone, titulo, mensagem }]);
    setTimeout(() => this.remover(id), tone === 'danger' ? 9000 : 5000);
  }

  sucesso(titulo: string, mensagem?: string): void {
    this.mostrar('success', titulo, mensagem);
  }
  erro(titulo: string, mensagem?: string): void {
    this.mostrar('danger', titulo, mensagem);
  }
  aviso(titulo: string, mensagem?: string): void {
    this.mostrar('warning', titulo, mensagem);
  }
  info(titulo: string, mensagem?: string): void {
    this.mostrar('info', titulo, mensagem);
  }

  remover(id: number): void {
    this._toasts.update((atual) => atual.filter((t) => t.id !== id));
  }
}
