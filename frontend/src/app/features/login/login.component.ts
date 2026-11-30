import { Component, inject, signal, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ReactiveFormsModule, FormBuilder, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { SessaoService } from '../../data-access/servicos';
import { ErroHttp } from '../../data-access/api.service';
import { ButtonComponent } from '../../design-system/button/button.component';
import { InputComponent } from '../../design-system/input/input.component';
import { AlertComponent } from '../../design-system/alert/alert.component';

@Component({
  selector: 'fc-login',
  standalone: true,
  imports: [
    CommonModule,
    ReactiveFormsModule,
    RouterLink,
    ButtonComponent,
    InputComponent,
    AlertComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="entrar">
      <div class="entrar__panel">
        <header class="entrar__head">
          <a routerLink="/" class="entrar__brand">
            <span class="entrar__mark" aria-hidden="true"></span>
            <span>FlexCurtail</span>
          </a>
          <h1 class="entrar__title">Acessar a plataforma</h1>
          <p class="entrar__sub">
            Reconciliacao rastreavel entre restricoes de geracao e precos de
            referencia.
          </p>
        </header>

        @if (erro()) {
          <fc-alert tone="danger" titulo="Nao foi possivel entrar">
            {{ erro() }}
          </fc-alert>
        }

        <form [formGroup]="form" (ngSubmit)="enviar()" novalidate>
          <fc-input
            id="email"
            label="E-mail"
            type="email"
            formControlName="email"
            placeholder="seu.email@exemplo.com"
            [erro]="erroEmail()"
          />
          <fc-input
            id="senha"
            label="Senha"
            type="password"
            formControlName="senha"
            placeholder="Sua senha"
            [erro]="erroSenha()"
          />

          <fc-button
            type="submit"
            variant="primary"
            [loading]="enviando()"
            [fullWidth]="true"
            [disabled]="form.invalid"
          >
            Entrar
          </fc-button>
        </form>

        <p class="entrar__nota">
          A sessao e mantida em cookie <code>HttpOnly</code>. Nenhum token e
          gravado no navegador.
        </p>

        @if (modoDemo()) {
          <div class="entrar__demo">
            <p class="entrar__demo-title">Ambiente de demonstracao</p>
            <p class="entrar__demo-hint">
              Use as credenciais fornecidas com o projeto. Os dados exibidos
              incluem registros reais da ONS e registros sinteticos
              identificados.
            </p>
          </div>
        }
      </div>
    </main>
  `,
  styleUrl: './login.component.scss',
})
export class LoginComponent {
  private readonly fb = inject(FormBuilder);
  private readonly sessao = inject(SessaoService);
  private readonly router = inject(Router);

  readonly enviando = signal(false);
  readonly erro = signal('');
  readonly modoDemo = signal(true);

  readonly form = this.fb.nonNullable.group({
    email: ['', [Validators.required, Validators.email]],
    senha: ['', [Validators.required, Validators.minLength(8)]],
  });

  erroEmail(): string {
    const c = this.form.controls.email;
    if (!c.touched) return '';
    if (c.hasError('required')) return 'Informe o e-mail.';
    if (c.hasError('email')) return 'Formato de e-mail invalido.';
    return '';
  }

  erroSenha(): string {
    const c = this.form.controls.senha;
    if (!c.touched) return '';
    if (c.hasError('required')) return 'Informe a senha.';
    if (c.hasError('minlength')) return 'A senha tem ao menos 8 caracteres.';
    return '';
  }

  enviar(): void {
    this.form.markAllAsTouched();
    if (this.form.invalid) return;

    this.enviando.set(true);
    this.erro.set('');

    const { email, senha } = this.form.getRawValue();
    this.sessao.login(email, senha).subscribe({
      next: () => {
        this.enviando.set(false);
        void this.router.navigate(['/app/overview']);
      },
      error: (e: unknown) => {
        this.enviando.set(false);
        this.erro.set(
          e instanceof ErroHttp
            ? e.message
            : 'Falha ao autenticar. Tente novamente.',
        );
      },
    });
  }
}
