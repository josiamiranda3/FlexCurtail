import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';
import { ConfigAppService } from './app/core/config-app.service';

/**
 * Carrega a configuração de runtime ANTES do bootstrap.
 *
 * Assim a URL da API já está resolvida quando o primeiro serviço fizer a
 * primeira requisição — não há corrida entre o boot e a leitura de
 * `/assets/config.json`.
 */
async function iniciar(): Promise<void> {
  const config = new ConfigAppService();
  await config.carregar();

  await bootstrapApplication(App, {
    ...appConfig,
    providers: [
      ...(appConfig.providers ?? []),
      { provide: ConfigAppService, useValue: config },
    ],
  });
}

iniciar().catch((err) => console.error(err));
