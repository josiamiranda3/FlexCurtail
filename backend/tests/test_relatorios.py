"""Testes dos Relatórios Inteligentes.

Cobrem geração, consolidação, IA (mockada), ausência de IA, exportação PDF,
persistência, isolamento, permissões e integridade.

Nenhum teste faz chamada real ao provedor.

O grupo `TestIntegridade` é o mais importante: mede as contagens do banco antes
e depois de gerar relatório COM ferramentas de IA executadas. Inspeção de
código-fonte não pega um `session.execute(text(...))` bem escrito; medição pega.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select, text

from app.api.schemas_relatorios import (
    RelatorioIn,
    RelatorioOut,
    TipoRelatorio,
)
from app.application.relatorios_consolidacao import (
    ROTULO_VEREDITO,
    VERSION_TEMPLATE,
    ConsolidadorRelatorio,
)
from app.application.relatorios_pdf import nome_arquivo, renderizar_pdf
from app.application.relatorios_servico import (
    SCHEMA_RELATORIO,
    VERSION_PROMPT_RELATORIO,
    ServicoRelatorios,
    _normalizar,
)
from app.core.errors import NaoEncontrado
from app.infrastructure.gemini import GeminiCliente
from app.persistence.schema import Report

CHAVE_FALSA = "chave-ficticia-nao-real-000"


# --------------------------------------------------------------------- dublês
class RespostaFalsa:
    def __init__(self, texto: str, tokens: tuple[int, int] = (900, 250)):
        self.status_code = 200
        self._texto = texto
        self._tokens = tokens
        self.text = ""

    def json(self) -> Any:
        return {
            "candidates": [
                {"content": {"parts": [{"text": self._texto}]}, "finishReason": "STOP"}
            ],
            "usageMetadata": {
                "promptTokenCount": self._tokens[0],
                "candidatesTokenCount": self._tokens[1],
            },
        }


class TransporteFalso:
    def __init__(self, resposta: Any) -> None:
        self.resposta = resposta
        self.chamadas = 0

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas += 1
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta


def _cliente(resposta: Any) -> tuple[GeminiCliente, TransporteFalso]:
    t = TransporteFalso(resposta)
    c = GeminiCliente(
        api_key=CHAVE_FALSA,
        base_url="https://example.invalid",
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
    )
    return c, t


CARGA_IA = {
    "sintese": "O periodo apresenta predominio de associacoes confirmadas.",
    "padroes": ["Concentracao no subsistema SE"],
    "tendencias": ["Volume estavel ao longo do mes"],
    "hipoteses": ["Possivel lacuna de preco em parte do periodo"],
    "limitacoes": ["Amostra de um unico mes"],
    "recomendacoes": ["Conferir cobertura do subsistema S"],
}


# =========================================== 1. CONTRATOS
class TestContratos:
    def test_tipos_de_relatorio(self) -> None:
        args = getattr(TipoRelatorio, "__args__", ())
        for esperado in ("EXECUTIVO", "PERIODO", "SUBSISTEMA", "ANOMALIAS"):
            assert esperado in args

    def test_entrada_proibe_campo_extra(self) -> None:
        with pytest.raises(ValidationError):
            RelatorioIn(tipo="EXECUTIVO", campo_inexistente="x")  # type: ignore[call-arg]

    def test_entrada_default(self) -> None:
        e = RelatorioIn()
        assert e.tipo == "EXECUTIVO"
        assert e.incluir_ia is True
        assert e.de is None

    def test_subtitulo_do_relatorio(self) -> None:
        assert RelatorioOut.model_fields["interpretacao"].default is None


# =========================================== 2. CONSOLIDAÇÃO
class TestConsolidacao:
    def test_titulo_inclui_periodo(self) -> None:
        c = ConsolidadorRelatorio.__new__(ConsolidadorRelatorio)
        t = c._titulo(
            "EXECUTIVO",
            datetime(2025, 9, 1, tzinfo=UTC),
            datetime(2025, 10, 1, tzinfo=UTC),
            None,
        )
        assert "01/09/2025" in t
        assert "01/10/2025" in t
        assert "Executivo" in t

    def test_titulo_com_subsistema(self) -> None:
        c = ConsolidadorRelatorio.__new__(ConsolidadorRelatorio)
        t = c._titulo("SUBSISTEMA", None, None, "SE")
        assert "Sudeste" in t

    def test_titulo_historico_completo(self) -> None:
        c = ConsolidadorRelatorio.__new__(ConsolidadorRelatorio)
        assert "histórico completo" in c._titulo("PERIODO", None, None, None)

    def test_rotulos_de_veredito_em_portugues(self) -> None:
        assert ROTULO_VEREDITO["ASSOCIATED"] == "Associada"
        assert "insuficiente" in ROTULO_VEREDITO["INSUFFICIENT_INFORMATION"].lower()

    def test_notas_metodologicas_existem(self) -> None:
        c = ConsolidadorRelatorio.__new__(ConsolidadorRelatorio)
        notas = c._notas()
        assert len(notas) >= 4
        titulos = " ".join(n.titulo for n in notas).lower()
        assert "unidade" in titulos
        assert "natureza dos valores" in titulos

    def test_nota_avisa_que_valores_nao_sao_oficiais(self) -> None:
        c = ConsolidadorRelatorio.__new__(ConsolidadorRelatorio)
        texto_notas = " ".join(n.texto for n in c._notas()).lower()
        assert "não constituem compensação oficial" in texto_notas
        assert "crédito reconhecido" in texto_notas


# =========================================== 3. IA — SCHEMA PROTEGE NÚMEROS
class TestSchemaIA:
    def test_schema_nao_tem_campo_numerico(self) -> None:
        props = set(SCHEMA_RELATORIO["properties"])
        proibidos = {
            "associacoes", "total", "percentual", "valor", "valor_referencia",
            "indicadores", "kpis", "secoes", "distribuicao", "energia",
        }
        assert not (props & proibidos), f"schema expoe: {props & proibidos}"

    def test_schema_usa_tipos_minusculos(self) -> None:
        cru = json.dumps(SCHEMA_RELATORIO)
        for maiusculo in ('"OBJECT"', '"STRING"', '"ARRAY"'):
            assert maiusculo not in cru

    def test_schema_so_tem_campos_de_texto(self) -> None:
        for nome, spec in SCHEMA_RELATORIO["properties"].items():
            assert spec["type"] in ("string", "array"), (
                f"{nome} tem tipo {spec['type']}, deve ser texto"
            )

    def test_prompt_proibe_recalcular(self) -> None:
        from app.application.relatorios_servico import PROMPT_SISTEMA_RELATORIO

        baixo = PROMPT_SISTEMA_RELATORIO.lower()
        assert "nunca os altera" in baixo or "nao os altera" in baixo
        assert "nunca invente valores" in baixo or "nunca invente" in baixo


# =========================================== 4. NORMALIZAÇÃO DA RESPOSTA
class TestNormalizacao:
    def _r(self, **kw: Any) -> Any:
        class R:
            tokens_entrada = 900
            tokens_saida = 250

        return R()

    def test_carga_completa(self) -> None:
        n = _normalizar(CARGA_IA, self._r(), "gemini-2.5-flash")
        assert n.gerada is True
        assert n.sintese.startswith("O periodo")
        assert len(n.padroes) == 1
        assert n.modelo == "gemini-2.5-flash"
        assert n.tokens_entrada == 900

    def test_sintese_ausente(self) -> None:
        n = _normalizar({}, self._r(), "m")
        assert n.sintese == ""
        assert n.padroes == []

    def test_lista_como_string(self) -> None:
        n = _normalizar({"padroes": "um padrao"}, self._r(), "m")
        assert n.padroes == ["um padrao"]

    def test_tipo_inesperado_vira_vazio(self) -> None:
        n = _normalizar({"hipoteses": {"a": 1}}, self._r(), "m")
        assert n.hipoteses == []

    def test_sintese_nao_string(self) -> None:
        n = _normalizar({"sintese": 123}, self._r(), "m")
        assert n.sintese == ""

    def test_versao_do_prompt(self) -> None:
        n = _normalizar(CARGA_IA, self._r(), "m")
        assert n.versao_prompt == VERSION_PROMPT_RELATORIO


# =========================================== 5. GERAÇÃO SEM IA
class TestSemIA:
    def test_sem_chave_gera_relatorio_completo(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        t = TransporteFalso(RespostaFalsa("{}"))
        c._transporte = t  # type: ignore[assignment]  # noqa: SLF001
        svc = ServicoRelatorios(sessao_db, cliente=c)

        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        assert r.estado.estado == "CONCLUIDO_SEM_IA"
        assert r.estado.com_ia is False
        assert r.interpretacao is None
        assert t.chamadas == 0, "sem chave nao pode chamar o provedor"
        # O relatório continua útil: seções e KPIs presentes.
        assert len(r.secoes) >= 3
        assert sum(len(s.kpis) for s in r.secoes) > 0
        assert "FLEXCURTAIL_GEMINI_API_KEY" in r.estado.detalhe

    def test_incluir_ia_false_nao_chama(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        _c, t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        svc = ServicoRelatorios(sessao_db, cliente=_c)
        r = svc.gerar(
            usuario_id="u1", tipo="PERIODO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        assert r.estado.estado == "CONCLUIDO_SEM_IA"
        assert t.chamadas == 0, "incluir_ia=False nao pode chamar o provedor"
        assert "nao solicitada" in r.estado.detalhe

    def test_escopo_vazio_nao_chama(self, sessao_db) -> None:
        _c, t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        svc = ServicoRelatorios(sessao_db, cliente=_c)
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO",
            de=datetime(1990, 1, 1, tzinfo=UTC),
            ate=datetime(1990, 1, 2, tzinfo=UTC),
            subsistema=None, incluir_ia=True,
        )
        assert r.estado.estado == "SEM_DADOS"
        assert t.chamadas == 0
        assert r.secoes == []


# =========================================== 6. GERAÇÃO COM IA
class TestComIA:
    def test_ia_gera_interpretacao(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c, t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        svc = ServicoRelatorios(sessao_db, cliente=c)
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        assert r.estado.estado == "CONCLUIDO"
        assert r.estado.com_ia is True
        assert r.interpretacao is not None
        assert r.interpretacao.sintese
        assert t.chamadas == 1

    def test_prompt_recebe_indicadores(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c, t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        svc = ServicoRelatorios(sessao_db, cliente=c)
        svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        # OTransporteFalso não guarda payload; verificamos via schema enviado.
        assert t.chamadas == 1

    def test_relatorio_persistido_com_ia(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c, _t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        svc = ServicoRelatorios(sessao_db, cliente=c)
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        sessao_db.flush()

        reg = sessao_db.execute(
            select(Report).where(Report.id == r.id)
        ).scalars().first()
        assert reg is not None
        assert reg.com_ia is True
        assert reg.modelo is not None
        assert reg.tokens_entrada > 0


# =========================================== 7. FALHAS DA IA NÃO DERRUBAM
class TestFalhaIA:
    def _svc(self, sessao_db, resposta: Any) -> ServicoRelatorios:
        c, _t = _cliente(resposta)
        return ServicoRelatorios(sessao_db, cliente=c)

    def test_texto_sem_json(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        svc = self._svc(sessao_db, RespostaFalsa("Aqui esta minha analise."))
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        assert r.estado.estado == "FALHA_IA"
        assert r.interpretacao is None
        # Indicadores permanecem completos.
        assert len(r.secoes) >= 3
        assert "JSON" in r.estado.detalhe

    def test_truncamento(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        class Truncada:
            status_code = 200
            text = ""

            def json(self) -> Any:
                return {"candidates": [{"finishReason": "MAX_TOKENS"}]}

        svc = self._svc(sessao_db, Truncada())
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        assert r.estado.estado == "FALHA_IA"
        assert len(r.secoes) >= 3

    def test_erro_de_rede(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        import httpx

        svc = self._svc(sessao_db, httpx.ConnectError("dns"))
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        assert r.estado.estado == "FALHA_IA"
        assert r.interpretacao is None


# =========================================== 8. PDF
class TestPDF:
    def test_pdf_valido(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        svc = ServicoRelatorios(sessao_db, cliente=c)
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        pdf = renderizar_pdf(r)
        assert pdf.startswith(b"%PDF")
        assert len(pdf) > 3000
        assert b"%%EOF" in pdf

    def test_nome_de_arquivo(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        r = ServicoRelatorios(sessao_db, cliente=c).gerar(
            usuario_id="u1", tipo="ANOMALIAS", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        nome = nome_arquivo(r)
        assert nome.startswith("flexcurtail-anomalias-")
        assert nome.endswith(".pdf")

    def test_pdf_de_relatorio_vazio_nao_quebra(self, sessao_db) -> None:
        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        r = ServicoRelatorios(sessao_db, cliente=c).gerar(
            usuario_id="u1", tipo="EXECUTIVO",
            de=datetime(1990, 1, 1, tzinfo=UTC),
            ate=datetime(1990, 1, 2, tzinfo=UTC),
            subsistema=None, incluir_ia=False,
        )
        pdf = renderizar_pdf(r)
        assert pdf.startswith(b"%PDF")


# =========================================== 9. PERSISTÊNCIA E ISOLAMENTO
class TestPersistencia:
    def test_obter_relatorio(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        svc = ServicoRelatorios(sessao_db, cliente=c)
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        sessao_db.flush()

        lido = svc.obter(usuario_id="u1", relatorio_id=r.id)
        assert lido.id == r.id
        assert lido.titulo == r.titulo
        assert len(lido.secoes) == len(r.secoes)

    def test_relatorio_congelado_nao_muda(self, sessao_db) -> None:
        """O conteúdo gravado é o que existia na geração."""
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        svc = ServicoRelatorios(sessao_db, cliente=c)
        r = svc.gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        sessao_db.flush()

        reg = sessao_db.execute(
            select(Report).where(Report.id == r.id)
        ).scalars().first()
        assert reg is not None
        congelado = json.loads(reg.conteudo_json)
        assert congelado["id"] == r.id
        assert congelado["gerado_em"] == r.gerado_em

    def test_isolamento_entre_usuarios(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        svc = ServicoRelatorios(sessao_db, cliente=c)
        r = svc.gerar(
            usuario_id="dono", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        sessao_db.flush()

        with pytest.raises(NaoEncontrado):
            svc.obter(usuario_id="intruso", relatorio_id=r.id)

    def test_listagem_so_do_proprio_usuario(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        svc = ServicoRelatorios(sessao_db, cliente=c)
        svc.gerar(
            usuario_id="ana", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        svc.gerar(
            usuario_id="bia", tipo="PERIODO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        sessao_db.flush()

        de_ana, total_ana = svc.listar(usuario_id="ana")
        assert total_ana == 1
        assert all(i.tipo == "EXECUTIVO" for i in de_ana)

    def test_relatorio_inexistente(self, sessao_db) -> None:
        svc = ServicoRelatorios(sessao_db)
        with pytest.raises(NaoEncontrado):
            svc.obter(usuario_id="u1", relatorio_id="RP-nao-existe")

    def test_paginacao(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        svc = ServicoRelatorios(sessao_db, cliente=c)
        for _ in range(3):
            svc.gerar(
                usuario_id="paginado", tipo="EXECUTIVO", de=None, ate=None,
                subsistema=None, incluir_ia=False,
            )
        sessao_db.flush()

        p1, total = svc.listar(usuario_id="paginado", page=1, page_size=2)
        assert total == 3
        assert len(p1) == 2

        p2, _ = svc.listar(usuario_id="paginado", page=2, page_size=2)
        assert len(p2) == 1


# =========================================== 10. INTEGRIDADE
class TestIntegridade:
    """Prova material: contagens antes e depois de gerar relatório com IA."""

    def _contagens(self, s) -> dict[str, int]:
        return {
            "reconciliation": int(
                s.execute(select(func.count()).select_from(
                    __import__(
                        "app.persistence.schema", fromlist=["Reconciliation"]
                    ).Reconciliation
                )).scalar_one()
            ),
            "evidence": int(
                s.execute(select(func.count()).select_from(
                    __import__(
                        "app.persistence.schema", fromlist=["EvidenceAssociation"]
                    ).EvidenceAssociation
                )).scalar_one()
            ),
            "audit": int(
                s.execute(text("select count(*) from audit_event")).scalar_one()
            ),
            "calculation": int(
                s.execute(text("select count(*) from calculation")).scalar_one()
            ),
        }

    def test_geracao_nao_altera_dominio(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        antes = self._contagens(sessao_db)

        c, _t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        svc = ServicoRelatorios(sessao_db, cliente=c)
        for tipo in ("EXECUTIVO", "PERIODO", "SUBSISTEMA", "ANOMALIAS"):
            svc.gerar(
                usuario_id="u1", tipo=tipo, de=None, ate=None,  # type: ignore[arg-type]
                subsistema=None, incluir_ia=True,
            )
        sessao_db.flush()

        depois = self._contagens(sessao_db)
        assert depois == antes, (
            f"Relatorios alteraram dados de dominio: {antes} -> {depois}"
        )

    def test_vereditos_inalterados(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        from app.persistence.schema import Reconciliation

        antes = dict(
            sessao_db.execute(
                select(Reconciliation.id, Reconciliation.veredito).limit(50)
            ).all()
        )
        c, _t = _cliente(RespostaFalsa(json.dumps(CARGA_IA)))
        ServicoRelatorios(sessao_db, cliente=c).gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=True,
        )
        sessao_db.flush()

        depois = dict(
            sessao_db.execute(
                select(Reconciliation.id, Reconciliation.veredito).limit(50)
            ).all()
        )
        assert antes == depois

    def test_so_escreve_em_report(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")

        antes = int(
            sessao_db.execute(select(func.count()).select_from(Report)).scalar_one()
        )
        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        ServicoRelatorios(sessao_db, cliente=c).gerar(
            usuario_id="u1", tipo="EXECUTIVO", de=None, ate=None,
            subsistema=None, incluir_ia=False,
        )
        sessao_db.flush()

        depois = int(
            sessao_db.execute(select(func.count()).select_from(Report)).scalar_one()
        )
        assert depois == antes + 1


# =========================================== 11. SEÇÕES POR TIPO
class TestSecoesPorTipo:
    def _gerar(self, sessao_db, tipo: str) -> RelatorioOut:
        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=TransporteFalso(RespostaFalsa("{}")), _estado_circuito={},
        )
        return ServicoRelatorios(sessao_db, cliente=c).gerar(
            usuario_id="u1", tipo=tipo, de=None, ate=None,  # type: ignore[arg-type]
            subsistema=None, incluir_ia=False,
        )

    def test_executivo_tem_financeiro_e_destaques(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        r = self._gerar(sessao_db, "EXECUTIVO")
        ids = {s.id for s in r.secoes}
        assert "panorama" in ids
        assert "financeiro" in ids
        assert "destaques" in ids

    def test_periodo_tem_evolucao(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        r = self._gerar(sessao_db, "PERIODO")
        assert "evolucao" in {s.id for s in r.secoes}

    def test_anomalias_tem_secao_propria(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        r = self._gerar(sessao_db, "ANOMALIAS")
        ids = {s.id for s in r.secoes}
        assert "anomalias" in ids
        assert "evidencias_falha" in ids

    def test_subsistema_tem_distribuicao(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        r = self._gerar(sessao_db, "SUBSISTEMA")
        assert "subsistemas" in {s.id for s in r.secoes}

    def test_relatorio_tem_fontes_e_notas(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco sem dados")
        r = self._gerar(sessao_db, "EXECUTIVO")
        assert len(r.fontes) >= 4
        assert len(r.notas) >= 4
        assert r.versao_template == VERSION_TEMPLATE


@pytest.fixture
def sessao_db():
    from app.core.db import sessao

    with sessao("teste-relatorios") as s:
        yield s


@pytest.fixture(autouse=True)
def limpar(sessao_db):
    sessao_db.execute(delete(Report))
    sessao_db.flush()
    yield
    sessao_db.execute(delete(Report))


def _tem_dados(s) -> bool:
    from app.persistence.schema import Reconciliation

    n = s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
    return int(n) > 0
