import { inject } from '@angular/core';
import { CanActivateFn, Router, UrlTree } from '@angular/router';
import { map, catchError, of } from 'rxjs';

import { SessaoService } from '../data-access/servicos';

/**
 * Exige sessão válida.
 *
 * Restaura a sessão a partir do cookie HttpOnly antes de decidir — sem isso,
 * um F5 na área operacional expulsaria o usuário para o login.
 */
export const autenticacaoGuard: CanActivateFn = (): ReturnType<CanActivateFn> => {
  const sessao = inject(SessaoService);
  const router = inject(Router);

  if (sessao.autenticado) return true;

  return sessao.restaurar().pipe(
    map((usuario) =>
      usuario !== null ? true : router.createUrlTree(['/entrar']),
    ),
    catchError(() => of(router.createUrlTree(['/entrar']))),
  );
};

/** Redireciona quem já está autenticado para fora do login. */
export const loginGuard: CanActivateFn = (): boolean | UrlTree => {
  const sessao = inject(SessaoService);
  const router = inject(Router);
  return sessao.autenticado ? router.createUrlTree(['/app/overview']) : true;
};
