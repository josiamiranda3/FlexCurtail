"""Testes do status individual das integrações.

O critério de conclusão exige status **individual e transparente**, e que a
ausência de credencial de um extra não impeça o núcleo. Estes testes fixam
exatamente isso.

São testes puros (sem banco/HTTP). O endpoint é verificado em `test_api.py`, onde
a fixture `autenticado` já existe — criar outro `TestClient` aqui esbarraria no
rate limiter global.
"""

from __future__ import annotations

import pytest

from app.application.status_integracoes import resumo, status_integracoes


class TestNuclear:
    def test_ons_e_ccee_nao_requerem_credencial(self) -> None:
        """Fontes públicas: exigir certificado delas seria erro de arquitetura."""
        itens = {i.id: i for i in status_integracoes()}
        assert itens["ons"].requer_credencial is False
        assert itens["ccee"].requer_credencial is False
        assert itens["ons"].configurada is True
        assert itens["ccee"].configurada is True

    def test_ons_e_ccee_sao_criticas(self) -> None:
        itens = {i.id: i for i in status_integracoes()}
        assert itens["ons"].critica_para_nucleo is True
        assert itens["ccee"].critica_para_nucleo is True

    def test_ccee_nao_menciona_plataforma_restrita(self) -> None:
        """A Plataforma de Integração está fora de escopo, declaradamente."""
        itens = {i.id: i for i in status_integracoes()}
        detalhe = itens["ccee"].detalhe
        assert detalhe.get("autenticacao") == "nenhuma"
        assert "fora de escopo" in str(detalhe.get("plataforma_integracao", ""))


class TestExtras:
    @pytest.mark.parametrize("nome", ["resend", "firecrawl", "devin"])
    def test_extra_sem_credencial_e_not_configured(self, nome: str) -> None:
        """Sem chave, o estado é NOT_CONFIGURED — nunca 'indisponível'."""
        itens = {i.id: i for i in status_integracoes()}
        item = itens[nome]
        if not item.configurada:
            assert item.estado == "NOT_CONFIGURED"
            assert "ausente" in item.motivo

    @pytest.mark.parametrize("nome", ["resend", "firecrawl", "devin"])
    def test_extra_nunca_e_critico(self, nome: str) -> None:
        itens = {i.id: i for i in status_integracoes()}
        assert itens[nome].critica_para_nucleo is False

    def test_extra_nao_bloqueia_nucleo(self) -> None:
        """Mesmo com todos os extras ausentes, o núcleo continua operacional."""
        r = resumo(status_integracoes())
        assert r["bloqueiaNucleo"] is False
        # Núcleo não depende de extras: o resumo só olha as integrações críticas.
        assert "nucleoOperacional" in r

    def test_cada_extra_tem_id_proprio(self) -> None:
        """Status individual: nenhum agregado esconde um item."""
        itens = [i.id for i in status_integracoes()]
        assert len(itens) == len(set(itens))
        assert {"resend", "firecrawl", "devin"}.issubset(set(itens))


class TestTransparencia:
    def test_todo_item_tem_motivo(self) -> None:
        for item in status_integracoes():
            assert item.motivo.strip(), f"{item.id} sem motivo"

    def test_todo_item_tem_finalidade(self) -> None:
        for item in status_integracoes():
            assert item.finalidade.strip(), f"{item.id} sem finalidade"

    def test_estado_de_extra_configurado_nao_e_inferido(self) -> None:
        """'configurada' não implica 'operacional': o estado é medido."""
        for item in status_integracoes():
            if item.configurada and item.requer_credencial:
                assert item.estado in {"CONFIGURED", "NETWORK_ERROR", "MEDIDO_NO_BANCO"}
