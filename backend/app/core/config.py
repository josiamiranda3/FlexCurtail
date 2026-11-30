"""Configuração da aplicação.

Toda configuração vem de variáveis de ambiente (12-factor). Nenhum segredo é
versionado, e nenhum valor sensível é exposto ao frontend.

A URL do banco aceita o formato SQLAlchemy (`postgresql+psycopg://`).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração imutável, carregada do ambiente."""

    model_config = SettingsConfigDict(
        env_prefix="FLEXCURTAIL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # ---------------------------------------------------------------- ambiente
    ambiente: Literal["dev", "test", "demo", "prod"] = "dev"
    debug: bool = False

    # ---------------------------------------------------------------- banco
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/flexcurtail",
        description="URL SQLAlchemy do PostgreSQL.",
    )
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # ------------------------------------------------- banco remoto (Supabase)
    # O PostgreSQL embarcado do `pgserver` roda em loopback e nao usa TLS.
    # Um banco hospedado (Supabase) exige SSL e costuma ter um pooler com
    # limite de conexoes menor que o local.
    #
    # `db_sslmode` vazio = deixa o driver decidir (comportamento local).
    # Em producao, defina `FLEXCURTAIL_DB_SSLMODE=require`.
    db_sslmode: str = ""
    #: Timeout de abertura de conexao TCP, em segundos.
    db_connect_timeout_s: int = 10

    # --- Protecao contra transacao longa -----------------------------------
    # Consulta que exceder este limite e cancelada pelo PostgreSQL, liberando
    # os locks que ela mantinha.
    db_statement_timeout_ms: int = 120_000
    # Transacao aberta e ociosa e encerrada pelo proprio servidor. E a defesa
    # final contra o caso `idle in transaction` observado em execucao.
    db_idle_in_transaction_timeout_ms: int = 300_000
    # Limiar de observabilidade: acima disto, a operacao e registrada em log.
    db_transacao_lenta_ms: int = 30_000

    # ---------------------------------------------------------------- API
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:4200,http://127.0.0.1:4200"
    rate_limit_por_minuto: int = 240

    # ---------------------------------------------------------------- sessão
    session_cookie: str = "fc_session"
    session_ttl_minutos: int = 480

    #: Política SameSite do cookie de sessão.
    #:
    #: ## Por que isto precisa ser configurável
    #:
    #: Em desenvolvimento, frontend e API compartilham a origem (proxy do
    #: Angular), e `lax` basta. Em produção eles ficam em **sites
    #: diferentes** (ex.: `app.vercel.app` e `api.onrender.com`, eTLD+1
    #: distintos). Nesse cenário, `SameSite=Lax` faz o navegador **descartar**
    #: o cookie em requisições `fetch` cross-site — o login devolve 200 mas
    #: nenhuma sessão persiste.
    #:
    #: Vazio = derivado do ambiente: `lax` em dev/test, `none` em prod.
    session_samesite: str = ""

    #: Força `Secure` no cookie. Vazio = derivado do ambiente (True em prod).
    #:
    #: `SameSite=None` só é aceito pelo navegador junto com `Secure`; por isso
    #: a derivação garante os dois juntos.
    session_secure: bool | None = None

    #: Chave de assinatura de sessão.
    #:
    #: ## Correção B2 (29/11)
    #:
    #: O default anterior era `"dev-only-nao-usar-em-producao"` — uma string
    #: **pública**, presente no código. Se a variável não fosse definida em
    #: produção, todo token seria assinado com ela e qualquer pessoa poderia
    #: forjar uma sessão de ADMIN.
    #:
    #: Agora o default existe só para dev/test, e `validar_producao()` recusa
    #: iniciar em `prod` com a chave padrão, vazia ou curta demais.
    secret_key: SecretStr = SecretStr("dev-only-nao-usar-em-producao")

    # ---------------------------------------------------------------- integrações
    resend_api_key: SecretStr | None = None
    resend_from: str = "alertas@flexcurtail.local"
    #: Segredo de assinatura dos webhooks do Resend (Svix, prefixo `whsec_`).
    #:
    #: Sem ele não é possível validar autenticidade, e webhook sem validação é
    #: uma porta aberta: qualquer um poderia forjar "e-mail entregue". Vazio
    #: significa webhooks desabilitados — nunca "aceitar tudo".
    resend_webhook_secret: SecretStr | None = None
    firecrawl_api_key: SecretStr | None = None
    devin_api_key: SecretStr | None = None
    #: Organization ID do Devin (prefixo `org-`).
    #:
    #: A API v3 exige o escopo de organizacao na propria URL:
    #: `/v3/organizations/{org_id}/sessions`. Sem este valor a URL nao pode ser
    #: montada e a integracao fica indisponivel — nao ha fallback para v1, que
    #: rejeita credencial de Service User (`cog_`) com HTTP 403.
    devin_org_id: str = ""

    # ------------------------------------------------------- gemini analyst
    #
    # A chave fica APENAS no backend. O frontend nunca a recebe: toda chamada
    # passa por um endpoint autenticado que monta o contexto e fala com a API.
    gemini_api_key: SecretStr | None = None
    #: Modelo. `gemini-2.5-flash` é o padrão por custo/latência em análise
    #: curta. Trocar exige apenas esta variável.
    gemini_modelo: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_s: float = 30.0
    gemini_max_tentativas: int = 2
    #: Teto de tokens de entrada. Protege contra contexto inflado.
    gemini_max_tokens_entrada: int = 12_000
    #: Teto de tokens de saída — PADRÃO DE COMPATIBILIDADE.
    #:
    #: Não é mais o valor usado pelos quatro módulos: cada um tem o seu
    #: (ver `gemini_max_tokens_*` abaixo). Mantido porque é o fallback de
    #: `GeminiCliente` quando nenhum limite específico é passado — chamadas
    #: diretas ao cliente, scripts e testes continuam funcionando.
    gemini_max_tokens_saida: int = 1_200

    #: ---- Orçamento de saída POR MÓDULO ----
    #:
    #: ## Por que limites separados
    #:
    #: O `gemini-2.5-flash` é um modelo de RACIOCÍNIO: os tokens gastos pensando
    #: consomem `maxOutputTokens`. Um teto único de 1.200 truncou o Analyst na
    #: segunda validação real (finishReason=MAX_TOKENS).
    #:
    #: Cada módulo tem um contrato com tamanho diferente:
    #:
    #: | Módulo       | Campos | ~tokens JSON | + raciocínio | Limite |
    #: |--------------|--------|--------------|--------------|--------|
    #: | Analyst      | 7      | ~715         | ~600-900     | 4.000  |
    #: | Intelligence | 7      | ~768         | ~600-900     | 4.000  |
    #: | Relatórios   | 6      | ~647         | ~600-900     | 4.000  |
    #: | Copilot      | livre  | variável     | ~600-900     | 4.000  |
    #:
    #: Os valores são medidos: JSON de exemplo com parágrafos técnicos típicos
    #: (180 chars por string, 3 itens por lista), convertidos a ~3,3 chars/token
    #: para português. A margem cobre raciocínio + variação da resposta.
    #:
    #: ## Por que 4.000 e não 8.192 (o máximo do modelo)
    #:
    #: O teto não é grátis: `maxOutputTokens` reserva orçamento. Um valor igual
    #: ao máximo do modelo não melhora a resposta dos nossos contratos (que
    #: cabem em ~800 tokens) e reduz a folga para o raciocínio variar. 4.000 dá
    #: ~4x a resposta esperada + raciocínio, sem desperdício.
    #:
    #: Ajustável por variável de ambiente, sem tocar código.
    gemini_max_tokens_analyst: int = 4_000
    gemini_max_tokens_intelligence: int = 4_000
    gemini_max_tokens_copilot: int = 4_000
    gemini_max_tokens_relatorio: int = 4_000
    #: Temperatura baixa: análise técnica pede consistência, não criatividade.
    gemini_temperatura: float = 0.2
    #: Circuit breaker: após N falhas seguidas, para de tentar por M segundos.
    gemini_circuito_limite: int = 3
    gemini_circuito_espera_s: int = 120
    #: Limites de uso por usuário.
    gemini_limite_por_hora: int = 30
    gemini_limite_por_dia: int = 200
    #: Cache de análise, em segundos. Invalidado quando a associação muda.
    gemini_cache_ttl_s: int = 3_600
    #: Custo estimado por 1M tokens, em USD. Usado só para relatório de consumo.
    gemini_custo_entrada_por_milhao: float = 0.30
    gemini_custo_saida_por_milhao: float = 2.50

    @property
    def gemini_configurado(self) -> bool:
        """A chave existe E tem conteúdo?

        Reaproveita `_tem_segredo` — uma variável definida vazia no `.env`
        (`FLEXCURTAIL_GEMINI_API_KEY=`) não deve contar como configurada.
        """
        return self._tem_segredo(self.gemini_api_key)

    #: Fonte de dados habilitada para ingestão real.
    onss_base_url: str = "https://dados.ons.org.br"
    onss_s3_base: str = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset"
    ingestao_timeout_segundos: int = 900

    #: Endpoint do servidor MCP do ONS.
    #:
    #: Vazio = usa o endereço oficial padrão, definido em
    #: `infrastructure/ons_mcp.py` (`ENDPOINT_PADRAO`). Preenchido = usa o
    #: endereço alternativo, útil para proxy interno ou servidor espelho.
    #:
    #: DEFEITO CORRIGIDO: o `.env.example` já declarava esta variável, mas o
    #: campo não existia em `Settings`. `ons_mcp.py` contornava com
    #: `getattr(s, "ons_mcp_url", None)` — funcionava por acidente, via
    #: fallback silencioso. Um `FLEXCURTAIL_ONS_MCP_URL` definido no ambiente
    #: era **ignorado** pelo Pydantic (o campo extra não era mapeado), e o
    #: cliente seguia para o endpoint padrão sem avisar ninguém.
    ons_mcp_url: str = ""

    # ---------------------------------------------------------------- derivados
    @property
    def cors_origin_list(self) -> list[str]:
        """Origens autorizadas no CORS.

        ## Por que nunca `*`

        O cookie de sessão exige `allow_credentials=True`. O navegador **rejeita**
        `Access-Control-Allow-Origin: *` nesse modo — a resposta é descartada e o
        login parece falhar sem erro claro.

        Por isso a lista vem de `FLEXCURTAIL_CORS_ORIGINS`, com origens exatas.
        Um `*` acidental é filtrado aqui, em vez de quebrar em produção.
        """
        origens = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return [o for o in origens if o != "*"]

    @property
    def em_producao(self) -> bool:
        return self.ambiente == "prod"

    @property
    def cookie_samesite(self) -> str:
        """Política SameSite efetiva.

        Derivada do ambiente quando não configurada: `lax` em dev/test (o proxy
        torna tudo mesma origem) e `none` em produção (frontend e API em sites
        diferentes).

        `none` obriga `Secure`; a derivação de `cookie_secure` garante o par.
        """
        if self.session_samesite:
            return self.session_samesite.lower()
        return "none" if self.em_producao else "lax"

    @property
    def cookie_secure(self) -> bool:
        """O cookie exige HTTPS?

        `SameSite=None` sem `Secure` é **descartado** pelo navegador. Forçar
        `secure=True` quando o SameSite é `none` evita o par inconsistente que
        produziria um login sem sessão.
        """
        if self.session_secure is not None:
            return self.session_secure
        return self.em_producao or self.cookie_samesite == "none"

    def validar_producao(self) -> list[str]:
        """Recusa iniciar em produção com configuração insegura.

        ## Por que falhar em vez de avisar

        Uma `SECRET_KEY` previsível permite forjar sessão de ADMIN. Se o
        serviço subisse assim, a falha seria **silenciosa e explorável** — pior
        que não subir.

        Devolve a lista de problemas. Lista vazia = configuração aceitável.
        """
        if not self.em_producao:
            return []

        problemas: list[str] = []

        # ---- chave de assinatura de sessão
        chave = self.secret_key.get_secret_value() if self.secret_key else ""
        _PADRAO = "dev-only-nao-usar-em-producao"
        if not chave:
            problemas.append(
                "FLEXCURTAIL_SECRET_KEY ausente. Defina uma chave forte "
                "(>= 32 caracteres) no ambiente de produção."
            )
        elif chave == _PADRAO:
            problemas.append(
                "FLEXCURTAIL_SECRET_KEY está com o valor padrão de "
                "desenvolvimento. Qualquer pessoa poderia forjar tokens."
            )
        elif len(chave) < 32:
            problemas.append(
                f"FLEXCURTAIL_SECRET_KEY tem {len(chave)} caracteres. "
                "Use pelo menos 32 (ex.: `openssl rand -hex 32`)."
            )

        # ---- cookie cross-site precisa de Secure
        if self.cookie_samesite == "none" and not self.cookie_secure:
            problemas.append(
                "SameSite=None exige Secure=True; o navegador descarta o "
                "cookie sem isso."
            )

        # ---- CORS sem wildcard, e precisa listar a origem do frontend
        if not self.cors_origin_list:
            problemas.append(
                "FLEXCURTAIL_CORS_ORIGINS vazio. Defina a origem exata do "
                "frontend (ex.: https://app.vercel.app)."
            )

        return problemas

    @staticmethod
    def _tem_segredo(valor: SecretStr | None) -> bool:
        """O segredo existe E tem conteudo?

        `SecretStr("")` não é `None`: uma variavel definida vazia no `.env`
        (`FLEXCURTAIL_X_API_KEY=`) produzia `configurado=True` sem credencial.
        Isso fazia o adaptador chamar a API com token vazio em vez de reportar
        NAO_CONFIGURADO.
        """
        if valor is None:
            return False
        return bool(valor.get_secret_value().strip())

    @property
    def resend_configurado(self) -> bool:
        return self._tem_segredo(self.resend_api_key)

    @property
    def firecrawl_configurado(self) -> bool:
        return self._tem_segredo(self.firecrawl_api_key)

    @property
    def devin_configurado(self) -> bool:
        return self._tem_segredo(self.devin_api_key)

    @property
    def resend_webhooks_configurados(self) -> bool:
        """Há segredo para validar webhooks do Resend?

        Distinto de `resend_configurado`: é possível enviar e-mail sem receber
        webhooks, e vice-versa (o segredo de assinatura é outro).
        """
        return self._tem_segredo(self.resend_webhook_secret)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton de configuração."""
    return Settings()
