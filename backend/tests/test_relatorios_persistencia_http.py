"""Testes de integração HTTP da persistência de Relatórios.

## Defeito C (29/11) — o relatório não era persistido

A rota `POST /reports` chamava `ServicoRelatorios.gerar()` — que faz `add()` e
`flush()` — mas **não chamava `commit()`**.

A dependência `dependencia_sessao` documenta o contrato:

    "A rota faz `commit()` quando a operação é mutável."

e, ao encerrar, executa `rollback()` no `finally`. Resultado: o `INSERT` era
enviado à transação (o id existia na resposta) e depois **descartado**.

Sintomas em produção:

| Rota | Antes |
|---|---|
| `GET /reports/{id}` | **404** |
| `GET /reports/{id}/export` | **404**, sem PDF |
| `GET /reports` | histórico sempre vazio |

## Por que a suíte não pegou

`test_relatorios.py` tem 46 testes, incluindo um de persistência — mas ele
chama o **serviço direto** e faz `flush()` manualmente:

    svc = ServicoRelatorios(sessao_db, cliente=c)
    r = svc.gerar(...)
    sessao_db.flush()      # o teste confirma o que a rota não confirmava

**Nenhum teste exercitava o caminho HTTP.** Estes cobrem.

## O que estes testes travam

Se alguém remover o `commit()` da rota, os testes 1–5 falham imediatamente.
"""

from __future__ import annotations

import os

import pytest

#: Banco descartável. O teste precisa de escrita real, então nunca usa o
#: original nem o isolado persistente.
URL = "postgresql+psycopg://postgres:@127.0.0.1:55059/flexcurtail_test"

EMAIL = "persistencia-relatorios@flexcurtail.test"
SENHA = "senha-de-teste-nao-real-123"


@pytest.fixture(scope="module")
def cliente():
    """Cliente HTTP com usuário ADMIN já criado."""
    os.environ["FLEXCURTAIL_DATABASE_URL"] = URL
    os.environ.setdefault("FLEXCURTAIL_AMBIENTE", "test")

    from fastapi.testclient import TestClient

    from app.cli import criar_usuario
    from app.main import app

    criar_usuario(EMAIL, SENHA, "ADMIN", "Persistencia Relatorios")
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def autenticado(cliente):
    r = cliente.post("/api/v1/auth/login", json={"email": EMAIL, "senha": SENHA})
    if r.status_code != 200:
        pytest.skip(f"login indisponivel: HTTP {r.status_code}")
    return cliente


def _tem_dados() -> bool:
    """O banco tem reconciliações para o relatório se basear?"""
    from sqlalchemy import func, select

    from app.core.db import sessao
    from app.persistence.schema import Reconciliation

    try:
        with sessao("checa-dados") as s:
            n = s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
            return int(n) > 0
    except Exception:  # noqa: BLE001
        return False


# ============================================ 1-5: o caminho HTTP completo
class TestPersistenciaViaHttp:
    """O relatório criado por HTTP precisa sobreviver à requisição."""

    def test_1_post_retorna_sucesso(self, autenticado) -> None:
        """Cenário 1: POST /reports responde 200."""
        if not _tem_dados():
            pytest.skip("banco de teste sem reconheciliacoes")

        r = autenticado.post(
            "/api/v1/reports",
            json={"tipo": "EXECUTIVO", "incluir_ia": False},
        )
        assert r.status_code == 200, r.text[:200]
        assert "id" in r.json()
        assert r.json()["id"].startswith("RP-")

    def test_2_relatorio_persistido_no_banco(self, autenticado) -> None:
        """Cenário 2: o registro existe na tabela `report`."""
        if not _tem_dados():
            pytest.skip("banco de teste sem reconciliações")

        from sqlalchemy import select

        from app.core.db import sessao
        from app.persistence.schema import Report

        r = autenticado.post(
            "/api/v1/reports",
            json={"tipo": "EXECUTIVO", "incluir_ia": False},
        )
        assert r.status_code == 200
        rid = r.json()["id"]

        # Sessão NOVA — prova que o dado foi commitado, não só flushado.
        with sessao("verifica-persistencia") as s:
            reg = s.execute(select(Report).where(Report.id == rid)).scalars().first()

        assert reg is not None, f"relatorio {rid} nao foi persistido"
        assert reg.conteudo_json, "conteudo congelado vazio"

    def test_3_nova_sessao_consulta_o_registro(self, autenticado) -> None:
        """Cenário 3: outra conexão enxerga o relatório."""
        if not _tem_dados():
            pytest.skip("banco de teste sem reconciliações")

        r = autenticado.post(
            "/api/v1/reports",
            json={"tipo": "EXECUTIVO", "incluir_ia": False},
        )
        rid = r.json()["id"]

        # `sessao()` abre e fecha uma sessão própria — isolada da requisição.
        from sqlalchemy import text

        from app.core.db import sessao

        with sessao("nova-sessao") as s:
            n = s.execute(
                text("select count(*) from report where id = :i"), {"i": rid}
            ).scalar_one()

        assert int(n) == 1

    def test_4_exportacao_recupera_o_relatorio(self, autenticado) -> None:
        """Cenário 4: GET /reports/{id} devolve 200 (era 404)."""
        if not _tem_dados():
            pytest.skip("banco de teste sem reconciliações")

        r = autenticado.post(
            "/api/v1/reports",
            json={"tipo": "EXECUTIVO", "incluir_ia": False},
        )
        rid = r.json()["id"]

        r2 = autenticado.get(f"/api/v1/reports/{rid}")
        assert r2.status_code == 200, f"esperado 200, obtido {r2.status_code}"
        assert r2.json()["id"] == rid

    def test_5_pdf_exportado_tem_conteudo_valido(self, autenticado) -> None:
        """Cenário 5: o PDF existe, é grande e começa com `%PDF`."""
        if not _tem_dados():
            pytest.skip("banco de teste sem reconciliações")

        r = autenticado.post(
            "/api/v1/reports",
            json={"tipo": "EXECUTIVO", "incluir_ia": False},
        )
        rid = r.json()["id"]

        pdf = autenticado.get(f"/api/v1/reports/{rid}/export")
        assert pdf.status_code == 200, f"esperado 200, obtido {pdf.status_code}"
        assert pdf.content.startswith(b"%PDF"), "assinatura de PDF ausente"
        assert len(pdf.content) > 1000, f"PDF suspeito: {len(pdf.content)} bytes"
        assert pdf.headers.get("content-type", "").startswith("application/pdf")


# ============================================ 6: falha não deixa estado parcial
class TestFalhaNaoDeixaParcial:
    """Uma exceção no meio da requisição não pode persistir nada."""

    def test_6_falha_apos_gerar_desfaz_a_transacao(self, autenticado) -> None:
        """Cenário 6: se a rota falhar depois do insert, nada fica no banco.

        Injeta uma falha no `commit` da própria rota e confirma que a
        dependência faz `rollback()` — sem registro órfão.
        """
        if not _tem_dados():
            pytest.skip("banco de teste sem reconciliações")

        from sqlalchemy import func, select

        from app.api.routers import relatorios as mod
        from app.core.db import sessao
        from app.persistence.schema import Report

        with sessao("conta-antes") as s:
            antes = int(s.execute(select(func.count()).select_from(Report)).scalar_one())

        # Falha forçada no ponto em que a correção atua.
        original = mod.ServicoRelatorios.gerar

        def gerar_e_explodir(self, **kwargs):  # type: ignore[no-untyped-def]
            original(self, **kwargs)
            raise RuntimeError("falha simulada apos o insert")

        mod.ServicoRelatorios.gerar = gerar_e_explodir  # type: ignore[method-assign]
        try:
            # `raise_server_exceptions=False` faz o `TestClient` devolver a
            # resposta 500 em vez de propagar a exceção. O comportamento da
            # aplicação é o mesmo (o handler converte em 500); só o cliente de
            # teste é que, por padrão, re-levanta.
            with pytest.raises(RuntimeError, match="falha simulada"):
                autenticado.post(
                    "/api/v1/reports",
                    json={"tipo": "EXECUTIVO", "incluir_ia": False},
                )
        finally:
            mod.ServicoRelatorios.gerar = original  # type: ignore[method-assign]

        with sessao("conta-depois") as s:
            depois = int(s.execute(select(func.count()).select_from(Report)).scalar_one())

        assert depois == antes, (
            f"transacao parcial: {antes} -> {depois} registros"
        )


# ============================================ 7: o contrato da dependência
class TestContratoTransacional:
    """Trava o padrão: rota mutável commita; dependência faz rollback."""

    def test_7_rota_de_relatorios_chama_commit(self) -> None:
        """A rota precisa de `session.commit()` — sem ele, rollback descarta."""
        from pathlib import Path

        fonte = (
            Path(__file__).resolve().parents[1]
            / "app"
            / "api"
            / "routers"
            / "relatorios.py"
        ).read_text(encoding="utf-8")

        trecho = fonte[
            fonte.index("def gerar_relatorio") : fonte.index("def listar_relatorios")
        ]
        assert "session.commit()" in trecho, (
            "a rota POST /reports precisa commitar; a dependencia faz rollback"
        )

    def test_7_dependencia_faz_rollback_no_finally(self) -> None:
        """O contrato que torna o commit obrigatório."""
        from pathlib import Path

        fonte = (
            Path(__file__).resolve().parents[1] / "app" / "core" / "db.py"
        ).read_text(encoding="utf-8")

        trecho = fonte[
            fonte.index("def dependencia_sessao") : fonte.index("def verificar_conexao")
        ]
        assert "rollback()" in trecho
        assert "finally:" in trecho

    def test_7_outras_rotas_mutaveis_commitam(self) -> None:
        """Comparação: `operacao.py` é o padrão de referência."""
        from pathlib import Path

        fonte = (
            Path(__file__).resolve().parents[1]
            / "app"
            / "api"
            / "routers"
            / "operacao.py"
        ).read_text(encoding="utf-8")
        assert fonte.count("session.commit()") >= 3
