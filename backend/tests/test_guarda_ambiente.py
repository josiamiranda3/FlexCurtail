"""Testes da guarda de ambiente — modo fail-closed.

## Correção registrada

A versão anterior assumia `"dev"` quando `FLEXCURTAIL_AMBIENTE` estava ausente.
Esquecer de definir a variável num servidor de produção classificava o ambiente
como `dev` e a operação destrutiva prosseguia.

A guarda atual exige quatro verificações independentes e recusa em **qualquer**
incerteza. Estes testes cobrem cada cenário de recusa exigido.
"""

from __future__ import annotations

import pytest

from app.core.guarda_ambiente import (
    AMBIENTES_PERMITIDOS,
    HOSTS_LOCAIS,
    AmbienteInseguro,
    ambiente_atual,
    diagnosticar,
    exigir_ambiente_de_teste,
    exigir_ou_avisar,
)


@pytest.fixture(autouse=True)
def ambiente_limpo(monkeypatch: pytest.MonkeyPatch):
    """Estado base: ambiente e flag ausentes; DATABASE_URL preservada.

    NAO sobrescreve DATABASE_URL. Fazer isso apontava para um banco inexistente
    e cada teste que inspecionasse o banco esperava timeout de conexao.
    """
    monkeypatch.delenv("FLEXCURTAIL_AMBIENTE", raising=False)
    monkeypatch.delenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", raising=False)
    yield


def _permitir(monkeypatch: pytest.MonkeyPatch, ambiente: str = "test") -> None:
    monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", ambiente)
    monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")


# ------------------------------------------------- ambiente declarado
class TestAmbienteAusente:
    def test_nao_aplica_default(self) -> None:
        """Ausência é `None`, nunca `'dev'`."""
        assert ambiente_atual() is None

    def test_recusa_operacao(self) -> None:
        with pytest.raises(AmbienteInseguro, match="nao definida"):
            exigir_ambiente_de_teste("zerar auditoria")

    def test_recusa_mesmo_com_flag(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A flag sozinha não substitui a identificação do ambiente."""
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")
        with pytest.raises(AmbienteInseguro, match="nao definida"):
            exigir_ambiente_de_teste("zerar auditoria")

    def test_diagnostico_reporta_ausente(self) -> None:
        d = diagnosticar()
        assert d.seguro is False
        assert "ausente" in d.ambiente_declarado


class TestAmbienteVazio:
    def test_string_vazia_e_ausencia(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "")
        assert ambiente_atual() is None

    def test_apenas_espacos(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "   ")
        assert ambiente_atual() is None

    def test_recusa(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "")
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")
        with pytest.raises(AmbienteInseguro):
            exigir_ambiente_de_teste("zerar auditoria")


class TestAmbienteInvalido:
    @pytest.mark.parametrize(
        "valor", ["prod", "production", "prd", "staging", "homolog", "xyz", "DEV2"]
    )
    def test_recusa_valor_fora_da_lista(
        self, monkeypatch: pytest.MonkeyPatch, valor: str
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", valor)
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")
        with pytest.raises(AmbienteInseguro):
            exigir_ambiente_de_teste("zerar auditoria")

    def test_aceita_case_insensitive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "TEST")
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")
        assert ambiente_atual() == "test"


# ------------------------------------------------------ a flag destrutiva
class TestFlagDestrutiva:
    @pytest.mark.parametrize("ambiente", ["dev", "test"])
    def test_sem_flag_recusa(
        self, monkeypatch: pytest.MonkeyPatch, ambiente: str
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", ambiente)
        with pytest.raises(AmbienteInseguro, match="CONFIRMACAO"):
            exigir_ambiente_de_teste("zerar auditoria")

    @pytest.mark.parametrize("valor", ["", "true", "yes", "0", "2", "TRUE", "on"])
    def test_valor_diferente_de_1_recusa(
        self, monkeypatch: pytest.MonkeyPatch, valor: str
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", valor)
        with pytest.raises(AmbienteInseguro):
            exigir_ambiente_de_teste("zerar auditoria")

    @pytest.mark.parametrize("ambiente", ["dev", "test"])
    def test_com_flag_permite(
        self, monkeypatch: pytest.MonkeyPatch, ambiente: str
    ) -> None:
        _permitir(monkeypatch, ambiente)
        exigir_ambiente_de_teste("zerar auditoria")  # não levanta


# ------------------------------------------------------- verificacao do banco
class TestBancoDeDestino:
    def test_banco_com_nome_de_producao_recusa(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`AMBIENTE=dev` apontando para `flexcurtail_prod` é recusado."""
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "dev")
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")
        monkeypatch.setenv(
            "FLEXCURTAIL_DATABASE_URL",
            "postgresql+psycopg://postgres:@127.0.0.1:5432/flexcurtail_prod",
        )
        with pytest.raises(AmbienteInseguro, match="prod"):
            exigir_ambiente_de_teste("zerar auditoria")

    def test_host_remoto_recusa(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Banco remoto não é tratado como local de teste."""
        _permitir(monkeypatch)
        monkeypatch.setenv(
            "FLEXCURTAIL_DATABASE_URL",
            "postgresql+psycopg://user:pass@db.exemplo.com:5432/flexcurtail_test",
        )
        with pytest.raises(AmbienteInseguro, match="nao e local"):
            exigir_ambiente_de_teste("zerar auditoria")

    @pytest.mark.parametrize("host", sorted(HOSTS_LOCAIS))
    def test_hosts_locais_reconhecidos(
        self, monkeypatch: pytest.MonkeyPatch, host: str
    ) -> None:
        """Verifica a extracao de host sem abrir conexao.

        Chamar `diagnosticar()` aqui abriria conexao real — com `0.0.0.0` ou
        `::1` a conexao pendura. A classificacao de host e funcao pura.
        """
        _permitir(monkeypatch)
        monkeypatch.setenv(
            "FLEXCURTAIL_DATABASE_URL",
            f"postgresql+psycopg://postgres:@[{host}]:5432/flexcurtail_test"
            if ":" in host
            else f"postgresql+psycopg://postgres:@{host}:5432/flexcurtail_test",
        )
        from app.core.guarda_ambiente import _extrair_host_banco

        extraido, banco = _extrair_host_banco()
        assert extraido == host
        assert banco == "flexcurtail_test"

    def test_url_invalida_recusa(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """URL malformada impede determinar o alvo -> recusa."""
        _permitir(monkeypatch)
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", "nao-e-uma-url")
        with pytest.raises(AmbienteInseguro):
            exigir_ambiente_de_teste("zerar auditoria")

    def test_banco_desconhecido_recusa(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sem nome de banco na URL, não há como identificar o alvo."""
        _permitir(monkeypatch)
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", "postgresql+psycopg://")
        with pytest.raises(AmbienteInseguro):
            exigir_ambiente_de_teste("zerar auditoria")


class TestMarcadorNoBanco:
    """A evidência mais forte: o ambiente declarado dentro do banco."""

    def test_marcador_de_producao_recusa(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from sqlalchemy import text

        from app.core import db as db_mod

        _permitir(monkeypatch)

        # Cria a tabela marcador com valor 'prod' no banco de teste.
        with db_mod.get_engine().begin() as conn:
            conn.execute(
                text(
                    "create table if not exists ambiente_marcador "
                    "(ambiente varchar(16) not null)"
                )
            )
            conn.execute(text("delete from ambiente_marcador"))
            conn.execute(
                text("insert into ambiente_marcador values ('prod')")
            )

        try:
            with pytest.raises(AmbienteInseguro, match="ambiente_marcador"):
                exigir_ambiente_de_teste("zerar auditoria")
        finally:
            with db_mod.get_engine().begin() as conn:
                conn.execute(text("drop table if exists ambiente_marcador"))

    def test_marcador_ausente_nao_bloqueia(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sem a tabela marcador, a decisão fica com host e nome do banco."""
        from sqlalchemy import text

        from app.core import db as db_mod

        _permitir(monkeypatch)
        with db_mod.get_engine().begin() as conn:
            conn.execute(text("drop table if exists ambiente_marcador"))

        d = diagnosticar()
        assert d.seguro is True


# ---------------------------------------------------- versao nao-fatal
class TestVersaoNaoFatal:
    def test_false_em_producao(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "prod")
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")

        assert exigir_ou_avisar("limpar") is False
        assert "RECUSADA" in capsys.readouterr().err.upper()

    def test_true_quando_seguro(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _permitir(monkeypatch)
        assert exigir_ou_avisar("limpar") is True


# -------------------------------------------------- scripts protegidos
class TestScriptsProtegidos:
    @pytest.mark.parametrize(
        "script",
        [
            "validar_auditoria.py",
            "rebuild_audit.py",
            "verify_audit_real.py",
            "verify_audit_chain.py",
            "run_ci_locally.py",
            "limpar_fixtures.py",
            "reprocessar_artefato.py",
        ],
    )
    def test_script_usa_a_guarda(self, script: str) -> None:
        import pathlib

        raiz = pathlib.Path(__file__).resolve().parents[1]
        caminho = raiz / "scripts" / script
        if not caminho.exists():
            pytest.skip(f"{script} ausente")

        texto = caminho.read_text(encoding="utf-8")
        assert "exigir_ambiente_de_teste" in texto, (
            f"{script} executa operacao destrutiva sem guarda de ambiente"
        )

    def test_nenhum_script_tem_caminho_alternativo(self) -> None:
        """Nenhum script desativa trigger sem importar a guarda."""
        import pathlib

        raiz = pathlib.Path(__file__).resolve().parents[1]
        for caminho in (raiz / "scripts").glob("*.py"):
            texto = caminho.read_text(encoding="utf-8")
            destrutivo = (
                "disable trigger" in texto.lower()
                or "delete from audit_event" in texto.lower()
            )
            if destrutivo:
                assert "exigir_ambiente_de_teste" in texto, (
                    f"{caminho.name} desativa protecao sem guarda"
                )


class TestConstantes:
    def test_ambientes_permitidos_nao_inclui_producao(self) -> None:
        assert {"test", "dev"} == AMBIENTES_PERMITIDOS
        assert "prod" not in AMBIENTES_PERMITIDOS
