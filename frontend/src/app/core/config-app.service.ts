import { Injectable } from '@angular/core';

/**
 * Configuração de runtime.
 *
 * Por que não usar `environment.ts` do Angular: aquele arquivo é compilado
 * dentro do bundle, então trocar a URL da API exigiria recompilar. Aqui a
 * configuração é buscada de `/assets/config.json` no boot, o que permite o mesmo
 * artefato apontar para backends diferentes (local, homologação, produção).
 *
 * Isso resolve o problema do `vercel.json`: a Vercel não interpola variáveis de
 * ambiente no destino de um `rewrite`, então o proxy com URL vinda do ambiente
 * era impossível. O frontend chama a API diretamente, e o backend libera a
 * origem via CORS.
 */
export interface ConfigApp {
  apiBase: string;
}

const PADRAO: ConfigApp = { apiBase: '/api/v1' };

@Injectable({ providedIn: 'root' })
export class ConfigAppService {
  private config: ConfigApp = PADRAO;

  /** Carrega a configuração antes do bootstrap das rotas. */
  async carregar(): Promise<void> {
    try {
      const resposta = await fetch('/assets/config.json', { cache: 'no-cache' });
      if (!resposta.ok) {
        this.config = PADRAO;
        return;
      }
      const json = (await resposta.json()) as Partial<ConfigApp>;
      const base = typeof json.apiBase === 'string' ? json.apiBase.trim() : '';
      this.config = { apiBase: base.length > 0 ? base : PADRAO.apiBase };
    } catch {
      // Config ausente não pode impedir o app de subir: cai no padrão.
      this.config = PADRAO;
    }
  }

  get apiBase(): string {
    return this.config.apiBase;
  }
}
