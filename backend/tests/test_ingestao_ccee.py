"""Testes de integração da ingestão PLD — banco real, HTTP mockado.

Cobrem: persistência com `source_id=CCEE` + `tipo_preco=PLD` + `origem=REAL`,
coexistência CMO/PLD sem colisão, idempotência de republicação, e freshness
medido pelo MAX do dado (não pelo metadata).

Requer `FLEXCURTAIL_DATABASE_URL`. Saltam sem banco.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]

#: CSV de contrato: schema idêntico ao dicionário PLD 2026, valores fictícios.
CSV_CONTRATO = (
    "MES_REFERENCIA;SUBMERCADO;PERIODO_COMERCIALIZACAO;DIA;HORA;PLD_HORA\n"
    "202601;SUDESTE;1;01/01/2026;0;288.45\n"
    "202601;SUL;2;01/01/2026;0;280.10\n"
    "202601;NORDESTE;3;01/01/2026;0;-12.34\n"
    "202601;NORTE;4;01/01/2026;1;150.00\n"
)


def _garantir_ingestao_teste(s, ingestao_id: str = "ING-TESTE") -> None:
    """Cria a execucao de teste exigida pela FK de price_observation."""
    from app.persistence.schema import Ingestion

    if s.get(Ingestion, ingestao_id) is None:
        s.add(
            Ingestion(
                id=ingestao_id,
                source_id="CCEE",
                dataset="pld_horario",
                modo="IDEMPOTENT",
                estado="COMPLETED",
                iniciado_em=datetime.now(UTC),
                concluido_em=datetime.now(UTC),
            )
        )
        s.flush()


@pytest.fixture
def limpar_pld():
    """Remove apenas PLD de teste criados por este módulo.

    Identificação por origem CCEE + tipo PLD + janela de 2026-01-01.
    Nunca toca em CMO nem em dados de outros anos.
    """
    from app.core.db import sessao
    from app.persistence.schema import PriceObservation

    # Isolamento por hash do fixture: o banco de demonstracao tem PLD REAL de
    # 2026 inteiro. Filtrar por data atingiria dado real.
    def _apagar() -> None:
        with sessao("limpeza-pld-fixture") as s:
            _garantir_ingestao_teste(s, "ING-TESTE")
            _garantir_ingestao_teste(s, "ING-A")
            _garantir_ingestao_teste(s, "ING-B")
            s.execute(
                delete(PriceObservation).where(
                    PriceObservation.source_id == "CCEE",
                    PriceObservation.hash_artefato.like("f" * 10 + "%"),
                )
            )

    _apagar()
    yield
    _apagar()


HASH_FIXTURE = "f" * 64


def _persistir(
    registros, *, ingestao_id: str = "ING-TESTE", hash_art: str = HASH_FIXTURE
):
    from app.application.ingestao_ccee import _upsert_pld
    from app.core.db import sessao

    with sessao("upsert-teste") as s:
        return _upsert_pld(s, registros, ingestao_id=ingestao_id, hash_art=hash_art)


class TestPersistencia:
    def test_grava_com_tipo_pld_e_origem_real(self, limpar_pld) -> None:
        from app.core.db import sessao
        from app.infrastructure.ccee_ckan import parse_pld_csv
        from app.persistence.schema import PriceObservation

        regs, diags = parse_pld_csv(CSV_CONTRATO)
        assert len(regs) == 4 and diags == []

        inseridos, atualizados = _persistir(regs)
        assert inseridos == 4 and atualizados == 0

        with sessao("verifica") as s:
            linhas = s.execute(
                select(PriceObservation).where(
                    PriceObservation.source_id == "CCEE",
                    PriceObservation.hash_artefato == HASH_FIXTURE,
                )
            ).scalars().all()
        assert len(linhas) == 4
        for linha in linhas:
            assert linha.tipo_preco == "PLD"
            assert linha.origem == "REAL"
            assert linha.unidade_preco == "BRL/MWh"
            assert linha.duracao_horas == Decimal("1.0000")

    def test_preco_negativo_persistido(self, limpar_pld) -> None:
        """PLD negativo é válido e não pode virar zero."""
        from app.core.db import sessao
        from app.infrastructure.ccee_ckan import parse_pld_csv
        from app.persistence.schema import PriceObservation

        regs, _ = parse_pld_csv(CSV_CONTRATO)
        _persistir(regs)

        with sessao("negativo") as s:
            linha = s.execute(
                select(PriceObservation).where(
                    PriceObservation.source_id == "CCEE",
                    PriceObservation.subsistema_codigo == "NE",
                    PriceObservation.hash_artefato == HASH_FIXTURE,
                )
            ).scalar_one()
        assert linha.preco == Decimal("-12.34")


class TestCoexistencia:
    def test_cmo_e_pld_no_mesmo_instante_sem_colisao(self, limpar_pld) -> None:
        """A chave natural inclui tipo_preco: CMO e PLD convivem."""
        from app.core.db import sessao
        from app.infrastructure.ccee_ckan import parse_pld_csv
        from app.persistence.schema import PriceObservation

        regs, _ = parse_pld_csv(CSV_CONTRATO)
        _persistir(regs)

        inicio = datetime(2026, 1, 1, 3, 0, tzinfo=UTC)  # 00:00 BRT
        with sessao("cmo") as s:
            s.add(
                PriceObservation(
                    id="PRC-TESTE-CMO-SE",
                    source_id="ONS",
                    submercado="SE",
                    subsistema_codigo="SE",
                    tipo_preco="CMO",
                    inicio=inicio,
                    fim=inicio + timedelta(hours=1),
                    duracao_horas=Decimal("1"),
                    preco=Decimal("300.00"),
                    unidade_preco="BRL/MWh",
                    origem="REAL",
                    versao_registro=1,
                    criado_em=datetime.now(UTC),
                )
            )

        try:
            with sessao("conta") as s:
                pld = s.execute(
                    select(func.count())
                    .select_from(PriceObservation)
                    .where(
                        PriceObservation.source_id == "CCEE",
                        PriceObservation.hash_artefato == HASH_FIXTURE,
                    )
                ).scalar_one()
                cmo = s.execute(
                    select(func.count())
                    .select_from(PriceObservation)
                    .where(PriceObservation.source_id == "ONS")
                ).scalar_one()
            assert pld == 4
            assert cmo >= 1
        finally:
            with sessao("limpa-cmo") as s:
                s.execute(
                    delete(PriceObservation).where(
                        PriceObservation.id == "PRC-TESTE-CMO-SE"
                    )
                )


class TestIdempotencia:
    def test_republicacao_atualiza_sem_duplicar(self, limpar_pld) -> None:
        """Reingestão do mesmo instante atualiza e incrementa versão."""
        from app.core.db import sessao
        from app.infrastructure.ccee_ckan import parse_pld_csv
        from app.persistence.schema import PriceObservation

        regs, _ = parse_pld_csv(CSV_CONTRATO)
        _persistir(regs, ingestao_id="ING-A")

        # Republica com preço diferente para SUDESTE.
        csv2 = CSV_CONTRATO.replace("288.45", "999.99")
        regs2, _ = parse_pld_csv(csv2)
        inseridos, atualizados = _persistir(regs2, ingestao_id="ING-B")

        assert inseridos == 0
        assert atualizados == 4

        with sessao("verifica") as s:
            linha = s.execute(
                select(PriceObservation).where(
                    PriceObservation.source_id == "CCEE",
                    PriceObservation.subsistema_codigo == "SE",
                    PriceObservation.hash_artefato == HASH_FIXTURE,
                )
            ).scalar_one()
            total = s.execute(
                select(func.count())
                .select_from(PriceObservation)
                .where(
                    PriceObservation.source_id == "CCEE",
                    PriceObservation.hash_artefato == HASH_FIXTURE,
                )
            ).scalar_one()
        assert linha.preco == Decimal("999.99")
        assert linha.versao_registro == 2
        assert total == 4, "republicacao duplicou registros"


class TestFreshness:
    def test_usa_max_do_dado_nao_metadata(self, limpar_pld) -> None:
        """Freshness vem de MAX(inicio), nunca de `metadata_modified`."""
        from app.application.ingestao_ccee import frescor
        from app.core.db import sessao
        from app.infrastructure.ccee_ckan import parse_pld_csv

        regs, _ = parse_pld_csv(CSV_CONTRATO)
        _persistir(regs)

        with sessao("frescor") as s:
            f = frescor(s, hash_artefato=HASH_FIXTURE)

        # Maior inicio do CSV é 2026-01-01 01:00 BRT = 04:00 UTC.
        assert f["dados_ate"] is not None
        assert f["dados_ate"].year == 2026
        assert f["dados_ate"].month == 1
        assert f["dados_ate"].day == 1
        assert f["total_observacoes"] >= 4


class TestSinteticoNaoViraReal:
    def test_pld_nao_e_gravado_como_sintetico(self, limpar_pld) -> None:
        from app.core.db import sessao
        from app.infrastructure.ccee_ckan import parse_pld_csv
        from app.persistence.schema import PriceObservation

        regs, _ = parse_pld_csv(CSV_CONTRATO)
        _persistir(regs)

        with sessao("origem") as s:
            origens = {
                r[0]
                for r in s.execute(
                    select(PriceObservation.origem).where(
                        PriceObservation.source_id == "CCEE",
                        PriceObservation.hash_artefato == HASH_FIXTURE,
                    )
                )
            }
        assert origens == {"REAL"}
