"""Testes da guarda de operações destrutivas.

Motivados pelo incidente de 29/11/2026: `test_fase01_db.py` executou
`TRUNCATE ... CASCADE` em 13 tabelas do banco de trabalho porque a única guarda
era `skipif(not URL)`.

Estes testes cobrem os casos negativos (o que DEVE ser bloqueado) e os
positivos (o que deve ser permitido). Sem os negativos, uma guarda frouxa
passaria despercebida até apagar dados de novo.
"""

from __future__ import annotations

import pytest

from tests.guarda_destrutiva import (
    VARIAVEL_AUTORIZACAO,
    eh_descartavel,
    exigir_banco_descartavel,
    motivo_para_pular_destrutivo,
    nome_banco_atual,
    pode_destruir,
)

BASE = "postgresql+psycopg://postgres:@127.0.0.1:55059/"


def _url(banco: str) -> str:
    return BASE + banco


# ===================================================== 1. NOME DO BANCO
class TestNomeBanco:
    def test_extrai_nome(self) -> None:
        assert nome_banco_atual(_url("flexcurtail_test")) == "flexcurtail_test"

    def test_url_vazia(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Limpa a env: senao `nome_banco_atual("")` cai no fallback do ambiente.
        monkeypatch.delenv("FLEXCURTAIL_DATABASE_URL", raising=False)
        assert nome_banco_atual("") == ""

    def test_url_sem_path(self) -> None:
        assert nome_banco_atual("postgresql://host:5432") == ""


# ============================ 2. BANCOS PROIBIDOS (os que causaram o incidente)
class TestBancosProibidos:
    @pytest.mark.parametrize(
        "banco",
        [
            "flexcurtail_fase2",   # o banco que foi truncado
            "flexcurtail_fase3",
            "flexcurtail_fase5",
            "original",
            "producao",
            "production",
            "prod",
        ],
    )
    def test_nunca_descartavel(self, banco: str) -> None:
        assert eh_descartavel(_url(banco)) is False

    def test_fase2_bloqueado_mesmo_com_autorizacao(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Defesa em profundidade: a variável não deve liberar nome proibido.

        Este é O teste do incidente. Se alguém rodar a suíte apontando para
        `flexcurtail_fase2` e marcar ALLOW=1, o TRUNCATE continua bloqueado.
        """
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_fase2"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")

        assert pode_destruir() is False
        motivo = motivo_para_pular_destrutivo()
        assert motivo is not None
        assert "PROIBIDOS" in motivo

    def test_banco_original_bloqueado(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("postgres"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")
        assert pode_destruir() is False


# ================================================ 3. BANCOS DESCARTÁVEIS
class TestBancosDescartaveis:
    @pytest.mark.parametrize(
        "banco",
        ["flexcurtail_test", "pytest_db", "app_tmp", "dados_temp"],
    )
    def test_sao_descartaveis(self, banco: str) -> None:
        assert eh_descartavel(_url(banco)) is True

    def test_sem_autorizacao_ainda_bloqueia(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ser descartável não basta: exige autorização explícita."""
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_test"))
        monkeypatch.delenv(VARIAVEL_AUTORIZACAO, raising=False)

        assert eh_descartavel(_url("flexcurtail_test")) is True
        assert pode_destruir() is False
        motivo = motivo_para_pular_destrutivo()
        assert motivo is not None
        assert VARIAVEL_AUTORIZACAO in motivo

    def test_com_autorizacao_permite(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_test"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")

        assert pode_destruir() is True
        assert motivo_para_pular_destrutivo() is None

    def test_autorizacao_com_valor_errado_nao_vale(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_test"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "sim")
        assert pode_destruir() is False


# ================================================ 4. BARREIRA DE EXCEÇÃO
class TestBarreiraExcecao:
    def test_levanta_em_banco_proibido(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Segunda barreira: aborta ANTES do SQL, mesmo sem skip."""
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_fase2"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")

        with pytest.raises(RuntimeError, match="BLOQUEADA"):
            exigir_banco_descartavel()

    def test_levanta_em_banco_nao_descartavel(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("dados_producao"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")
        with pytest.raises(RuntimeError):
            exigir_banco_descartavel()

    def test_nao_levanta_quando_permitido(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_test"))
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")
        exigir_banco_descartavel()  # não levanta

    def test_sem_url_levanta(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("FLEXCURTAIL_DATABASE_URL", raising=False)
        monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")
        with pytest.raises(RuntimeError):
            exigir_banco_descartavel()


# ================================================ 5. MENSAGENS ÚTEIS
class TestMensagens:
    def test_motivo_cita_o_banco(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_fase2"))
        motivo = motivo_para_pular_destrutivo()
        assert motivo is not None
        assert "flexcurtail_fase2" in motivo

    def test_motivo_sugere_o_que_fazer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("meu_banco"))
        motivo = motivo_para_pular_destrutivo()
        assert motivo is not None
        assert "test" in motivo, "motivo deve indicar o marcador esperado"


# ================================================ 6. OS TESTES REAIS ESTÃO PROTEGIDOS
class TestArquivosProtegidos:
    @pytest.mark.parametrize(
        "arquivo",
        [
            "tests/test_fase01_db.py",
            "tests/test_fase02_db.py",
            "tests/test_fase03_concurrency.py",
            "tests/test_fase03_migration_history.py",
        ],
    )
    def test_arquivo_importa_guarda(self, arquivo: str) -> None:
        """Verificação estrutural: nenhum teste com TRUNCATE fica sem guarda."""
        from pathlib import Path

        raiz = Path(__file__).resolve().parents[1]
        fonte = (raiz / arquivo).read_text(encoding="utf-8")
        assert (
            "guarda_destrutiva" in fonte or "guarda_schema" in fonte
        ), f"{arquivo} executa operação destrutiva sem guarda"
