"""Testes da proteção SSRF do cliente Firecrawl.

## O defeito corrigido (29/11)

A validação anterior usava lista fixa e `startswith("127.")`:

```python
internos = {"localhost", "127.0.0.1", "0.0.0.0", "::1", ...}
if host in internos or host.startswith("127.") or host.endswith(".local"):
```

**Bloqueava loopback e aceitava todo o resto.** Verificado na auditoria:

| URL | Antes | Depois |
|---|---|---|
| `http://10.0.0.1/x` | aceita ❌ | **rejeitada** ✅ |
| `http://192.168.0.1/x` | aceita ❌ | **rejeitada** ✅ |
| `http://169.254.169.254/x` | aceita ❌ | **rejeitada** ✅ |

`169.254.169.254` é o endpoint de metadados de instância cloud — o alvo clássico
de SSRF.

## Como a correção funciona

`ipaddress` classifica por faixa real (`is_private`, `is_loopback`,
`is_link_local`, `is_multicast`, `is_reserved`, `is_unspecified`), e hostnames
são resolvidos via `getaddrinfo` para validar **todos** os endereços.

## Nenhuma requisição real é feita

DNS é mockado com `monkeypatch.setattr(socket, "getaddrinfo", ...)`. Nenhum
pacote sai da máquina.
"""

from __future__ import annotations

import socket
from typing import Any

import pytest

from app.infrastructure.firecrawl import url_publica_valida


def _dns(monkeypatch: pytest.MonkeyPatch, enderecos: list[str]) -> None:
    """Substitui `getaddrinfo` por uma resposta fixa."""

    def falso(host: str, porta: Any, **_: Any) -> list[tuple[Any, ...]]:
        saida: list[tuple[Any, ...]] = []
        for e in enderecos:
            familia = socket.AF_INET6 if ":" in e else socket.AF_INET
            saida.append((familia, socket.SOCK_STREAM, 6, "", (e, 0, 0, 0)))
        return saida

    monkeypatch.setattr(socket, "getaddrinfo", falso)


def _dns_falha(monkeypatch: pytest.MonkeyPatch) -> None:
    def falso(host: str, porta: Any, **_: Any) -> list[tuple[Any, ...]]:
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", falso)


# ============================================== IPv4 literais
class TestIPv4Literal:
    """IPs literais não passam por DNS — são classificados direto."""

    @pytest.mark.parametrize(
        "url",
        [
            "http://127.0.0.1/x",
            "http://127.1.2.3/x",
            "http://127.255.255.255/x",
        ],
    )
    def test_loopback_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "loopback" in motivo

    @pytest.mark.parametrize(
        "url",
        [
            "http://10.0.0.1/x",
            "http://10.255.255.255/x",
            "http://172.16.0.1/x",
            "http://172.31.255.255/x",
            "http://192.168.0.1/x",
            "http://192.168.255.255/x",
        ],
    )
    def test_rfc1918_rejeitado(self, url: str) -> None:
        """As três faixas privadas — o núcleo do defeito anterior."""
        ok, motivo = url_publica_valida(url)
        assert not ok, f"{url} deveria ser rejeitada"
        assert "privada" in motivo

    @pytest.mark.parametrize(
        "url",
        [
            "http://169.254.169.254/x",
            "http://169.254.0.1/x",
            "http://169.254.255.255/x",
        ],
    )
    def test_link_local_rejeitado(self, url: str) -> None:
        """`169.254.169.254` é o endpoint de metadados de cloud."""
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "link-local" in motivo

    @pytest.mark.parametrize("url", ["http://0.0.0.0/x", "http://0.0.0.0:8080/x"])
    def test_nao_especificado_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "nao especificado" in motivo

    @pytest.mark.parametrize(
        "url",
        ["http://224.0.0.1/x", "http://239.255.255.250/x"],
    )
    def test_multicast_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "multicast" in motivo

    @pytest.mark.parametrize("url", ["http://240.0.0.1/x", "http://255.255.255.255/x"])
    def test_reservado_rejeitado(self, url: str) -> None:
        ok, _ = url_publica_valida(url)
        assert not ok

    def test_ip_publico_aceito(self) -> None:
        ok, motivo = url_publica_valida("http://8.8.8.8/x")
        assert ok, motivo

    def test_ip_publico_outro_aceito(self) -> None:
        ok, _ = url_publica_valida("https://1.1.1.1/")
        assert ok


# ============================================== IPv6
class TestIPv6:
    @pytest.mark.parametrize(
        "url",
        ["http://[::1]/x", "http://[::1]:8080/x"],
    )
    def test_loopback_ipv6_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "loopback" in motivo

    @pytest.mark.parametrize(
        "url",
        ["http://[fe80::1]/x", "http://[fe80::abcd:1234]/x"],
    )
    def test_link_local_ipv6_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "link-local" in motivo

    @pytest.mark.parametrize(
        "url",
        ["http://[fc00::1]/x", "http://[fd12:3456::1]/x"],
    )
    def test_unique_local_ipv6_rejeitado(self, url: str) -> None:
        """`fc00::/7` é o equivalente IPv6 do RFC 1918."""
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "privada" in motivo

    @pytest.mark.parametrize("url", ["http://[::]/x"])
    def test_nao_especificado_ipv6_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "nao especificado" in motivo

    @pytest.mark.parametrize("url", ["http://[ff02::1]/x"])
    def test_multicast_ipv6_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "multicast" in motivo

    def test_ipv4_mapeado_em_ipv6_rejeitado(self) -> None:
        """`::ffff:127.0.0.1` é loopback disfarçado de IPv6."""
        ok, motivo = url_publica_valida("http://[::ffff:127.0.0.1]/x")
        assert not ok, "IPv4 mapeado deveria ser desembrulhado e rejeitado"
        assert "loopback" in motivo

    def test_ipv4_mapeado_privado_rejeitado(self) -> None:
        ok, motivo = url_publica_valida("http://[::ffff:10.0.0.1]/x")
        assert not ok
        assert "privada" in motivo

    def test_ipv4_mapeado_publico_aceito(self) -> None:
        ok, _ = url_publica_valida("http://[::ffff:8.8.8.8]/x")
        assert ok


# ============================================== Esquemas
class TestEsquemas:
    @pytest.mark.parametrize(
        "url",
        [
            "file:///etc/passwd",
            "ftp://exemplo.com/x",
            "javascript:alert(1)",
            "data:text/html,<script>x</script>",
            "gopher://exemplo.com/",
            "ws://exemplo.com/x",
        ],
    )
    def test_esquema_nao_http_rejeitado(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "esquema" in motivo

    @pytest.mark.parametrize("url", ["http://exemplo.com/x", "https://exemplo.com/x"])
    def test_http_e_https_aceitos(self, url: str, monkeypatch: pytest.MonkeyPatch) -> None:
        _dns(monkeypatch, ["93.184.216.34"])
        ok, _ = url_publica_valida(url)
        assert ok


# ============================================== Credenciais
class TestCredenciais:
    @pytest.mark.parametrize(
        "url",
        [
            "http://user:senha@exemplo.com/x",
            "https://admin:1234@exemplo.com/",
            "http://user@exemplo.com/x",
        ],
    )
    def test_credenciais_embutidas_rejeitadas(self, url: str) -> None:
        """Parsers diferentes leem hosts diferentes — rejeitar é mais seguro."""
        ok, motivo = url_publica_valida(url)
        assert not ok
        assert "credenciais" in motivo


# ============================================== Portas
class TestPortas:
    @pytest.mark.parametrize(
        "url",
        ["http://exemplo.com:0/x", "http://exemplo.com:70000/x"],
    )
    def test_porta_fora_de_faixa_rejeitada(
        self, url: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _dns(monkeypatch, ["93.184.216.34"])
        ok, _ = url_publica_valida(url)
        assert not ok

    def test_porta_valida_aceita(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _dns(monkeypatch, ["93.184.216.34"])
        ok, _ = url_publica_valida("http://exemplo.com:8080/x")
        assert ok


# ============================================== DNS
class TestDns:
    def test_hostname_publico_aceito(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _dns(monkeypatch, ["93.184.216.34"])
        ok, _ = url_publica_valida("https://exemplo.com/x")
        assert ok

    def test_hostname_privado_rejeitado(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """O nome parece público, o destino não é."""
        _dns(monkeypatch, ["10.0.0.5"])
        ok, motivo = url_publica_valida("https://interno.exemplo.com/x")
        assert not ok
        assert "privada" in motivo

    def test_multiplos_registros_um_proibido_rejeita(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Se QUALQUER registro for privado, a URL inteira é rejeitada.

        Quem controla o DNS controla a ordem da resposta. Aceitar "o primeiro
        é público" deixa o destino ao sabor do atacante.
        """
        _dns(monkeypatch, ["93.184.216.34", "127.0.0.1"])
        ok, motivo = url_publica_valida("https://misto.exemplo.com/x")
        assert not ok
        assert "loopback" in motivo

    def test_multiplos_registros_todos_publicos_aceita(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _dns(monkeypatch, ["93.184.216.34", "1.1.1.1"])
        ok, _ = url_publica_valida("https://misto.exemplo.com/x")
        assert ok

    def test_registro_ipv6_privado_rejeita(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _dns(monkeypatch, ["fc00::1"])
        ok, motivo = url_publica_valida("https://exemplo.com/x")
        assert not ok
        assert "privada" in motivo

    def test_falha_de_dns_rejeita(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Host que não resolve não pode ser coletado."""
        _dns_falha(monkeypatch)
        ok, motivo = url_publica_valida("https://naoexiste.invalid/x")
        assert not ok
        assert "nao resolve" in motivo

    def test_dns_vazio_rejeita(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _dns(monkeypatch, [])
        ok, motivo = url_publica_valida("https://vazio.exemplo.com/x")
        assert not ok
        assert "sem enderecos" in motivo


# ============================================== Formatos malformados
class TestMalformados:
    @pytest.mark.parametrize(
        "url",
        ["", "   ", "http://", "https:///caminho", "://sem-esquema", "http://[invalido]"],
    )
    def test_formatos_invalidos_rejeitados(self, url: str) -> None:
        ok, _ = url_publica_valida(url)
        assert not ok

    def test_nao_string_rejeitado(self) -> None:
        ok, _ = url_publica_valida(None)  # type: ignore[arg-type]
        assert not ok

    def test_url_sem_host_rejeitada(self) -> None:
        ok, motivo = url_publica_valida("http:///caminho")
        assert not ok
        assert "host" in motivo


# ============================================== Regressão
class TestRegressao:
    """Casos que já eram rejeitados — não podem voltar a passar."""

    @pytest.mark.parametrize(
        "url",
        [
            "http://127.0.0.1/admin",
            "http://localhost/x",
            "http://0.0.0.0/x",
            "https://metadata.google.internal/x",
        ],
    )
    def test_antigos_continuam_rejeitados(
        self, url: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # `metadata.google.internal` precisa de DNS falso para não depender de rede.
        if "metadata" in url:
            _dns(monkeypatch, ["169.254.169.254"])
        ok, _ = url_publica_valida(url)
        assert not ok, f"{url} deveria continuar rejeitada"

    def test_algo_local_continua_rejeitado(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`.local` resolvia para loopback na versão antiga por regra textual."""
        _dns(monkeypatch, ["127.0.0.1"])
        ok, _ = url_publica_valida("https://algo.local/x")
        assert not ok

    def test_publico_continua_aceito(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _dns(monkeypatch, ["93.184.216.34"])
        ok, _ = url_publica_valida("https://exemplo.com/x")
        assert ok
