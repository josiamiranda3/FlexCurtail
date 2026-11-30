"""Testes de regressão da Fase 0.3 — imutabilidade real (correção 1).

A auditoria da Fase 0.2 mostrou que `FrozenMapping` guardava os dados num `dict`
privado alcançável:

    objeto._FrozenMapping__dados["chave"] = "valor adulterado"

Estes testes provam que a representação atual (`MappingProxyType` sobre cópia
congelada, `__slots__`, sem `__dict__`) fecha todos os caminhos conhecidos.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from app.domain.calculation import calcular_valor_referencia, hash_memoria
from app.domain.enums import CalculationStatus, CurrencyUnit, DataOrigin
from app.domain.immutability import (
    FrozenMapping,
    congelar,
    descongelar,
    para_estrutura_json,
)
from app.domain.models import ExecucaoCalculo


# =========================================================== estrutura
def test_nao_herda_de_dict():
    f = congelar({"a": 1})
    assert not isinstance(f, dict)
    assert isinstance(f, FrozenMapping)


def test_nao_tem_dict_de_instancia():
    """Sem `__dict__` não há como injetar ou trocar atributos."""
    f = congelar({"a": 1})
    assert not hasattr(f, "__dict__")
    with pytest.raises(AttributeError):
        object.__getattribute__(f, "__dict__")


def test_slots_restringe_atributos():
    assert FrozenMapping.__slots__ == ("_proxy",)
    f = congelar({"a": 1})
    with pytest.raises((AttributeError, TypeError)):
        f.novo_atributo = 1
    assert dict(f) == {"a": 1}


# ============================================ SUBSTITUIÇÃO DO ARMAZENAMENTO
# Fase 0.3.1 — o vetor que a auditoria reproduziu: `__slots__` impede atributos
# NOVOS, mas não impedia REATRIBUIR o slot existente `_proxy`.
def test_substituicao_direta_do_armazenamento_bloqueada():
    f = FrozenMapping({"a": 1})
    with pytest.raises((AttributeError, TypeError)):
        f._proxy = {"evil": 2}  # type: ignore[assignment]
    assert dict(f) == {"a": 1}


def test_substituicao_via_setattr_bloqueada():
    """Exercita a função embutida `setattr`, não a sintaxe de atribuição.

    Distinto de `test_substituicao_direta_do_armazenamento_bloqueada`: aquele usa
    `f._proxy = ...`, este usa `setattr(f, "_proxy", ...)`. Ambos precisam falhar,
    porque um pode passar pelo `__setattr__` e o outro por um caminho diferente.
    """
    f = FrozenMapping({"a": 1})

    with pytest.raises((AttributeError, TypeError)):
        # B010: o uso de `setattr` com nome constante é INTENCIONAL. O objetivo é
        # exercitar a função embutida, que é um caminho de acesso distinto da
        # sintaxe `f._proxy = ...`. Substituir por atribuição anularia o teste.
        setattr(f, "_proxy", {"evil": 2})  # noqa: B010

    assert dict(f) == {"a": 1}


def test_substituicao_via_delattr_bloqueada():
    f = FrozenMapping({"a": 1})
    with pytest.raises((AttributeError, TypeError)):
        del f._proxy  # type: ignore[misc]
    assert dict(f) == {"a": 1}


def test_reinicializacao_bloqueada():
    """`f.__init__({'evil': 2})` não pode trocar o conteúdo."""
    f = FrozenMapping({"a": 1})
    with pytest.raises(TypeError, match="ja inicializado"):
        f.__init__({"evil": 2})
    assert dict(f) == {"a": 1}


def test_substituicao_nao_altera_hash():
    """Tentativas de mutação não mudam o conteúdo nem o hash da memória."""
    r = _resultado()
    antes = r.hash_memoria
    alvo = r.memoria
    for acao in (
        lambda: setattr(alvo, "_proxy", {"evil": 2}),
        lambda: setattr(alvo, "novo", 1),
        lambda: alvo.__init__({"evil": 2}),
    ):
        with pytest.raises((AttributeError, TypeError)):
            acao()
    assert r.hash_memoria == antes
    assert "formula" in r.memoria
    assert "evil" not in r.memoria


def test_atributo_privado_da_fase_anterior_nao_existe():
    """O vetor de ataque exato citado pela auditoria."""
    f = congelar({"a": 1})
    with pytest.raises(AttributeError):
        _ = f._FrozenMapping__dados  # type: ignore[attr-defined]


# =========================================================== escrita
def test_atribuicao_por_colchetes_falha():
    f = congelar({"a": 1})
    with pytest.raises((TypeError, AttributeError)):
        f["a"] = 9  # type: ignore[index]


def test_dict_setitem_no_objeto_falha():
    f = congelar({"a": 1})
    with pytest.raises(TypeError):
        dict.__setitem__(f, "a", 9)  # type: ignore[arg-type]


def test_dict_setitem_no_proxy_falha():
    """Mesmo obtendo o proxy interno, ele é somente-leitura."""
    f = congelar({"a": 1})
    proxy = f._proxy  # type: ignore[attr-defined]
    with pytest.raises((TypeError, AttributeError)):
        proxy["a"] = 9  # type: ignore[index]
    with pytest.raises(TypeError):
        dict.__setitem__(proxy, "a", 9)  # type: ignore[arg-type]


def test_sem_metodos_mutadores():
    f = congelar({"a": 1})
    for metodo in ("update", "setdefault", "pop", "popitem", "clear"):
        assert not hasattr(f, metodo), f"FrozenMapping expõe {metodo}"


# =========================================================== aninhamento
def test_aninhamento_profundo():
    f = congelar({"n1": {"n2": {"n3": 1}}})
    with pytest.raises((TypeError, AttributeError)):
        f["n1"]["n2"]["n3"] = 9  # type: ignore[index]
    with pytest.raises(TypeError):
        dict.__setitem__(f["n1"], "n2", 9)  # type: ignore[arg-type]


def test_lista_vira_tupla():
    f = congelar({"itens": [1, 2, 3]})
    assert isinstance(f["itens"], tuple)
    with pytest.raises(TypeError):
        f["itens"][0] = 9  # type: ignore[index]


def test_lista_de_mapeamentos():
    f = congelar({"itens": [{"a": 1}]})
    with pytest.raises((TypeError, AttributeError)):
        f["itens"][0]["a"] = 9  # type: ignore[index]


def test_conjunto_vira_frozenset_imutavel():
    """Conjuntos são convertidos para `frozenset`, que não expõe escrita.

    Um conjunto nunca pode conter mapeamentos (dict não é hashable), então a
    conversão é direta e a imutabilidade vem do próprio `frozenset`.
    """
    original = {"a", "b"}
    f = congelar({"tags": original})
    assert f["tags"] == frozenset({"a", "b"})
    assert isinstance(f["tags"], frozenset)

    # O original pode mudar; o congelado não.
    original.add("c")
    assert f["tags"] == frozenset({"a", "b"})

    # E não há caminho de escrita.
    with pytest.raises(AttributeError):
        f["tags"].add("d")  # type: ignore[attr-defined]


# =========================================================== independência
def test_mutar_original_nao_afeta():
    original = {"a": 1, "b": {"c": 2}, "d": [1, 2]}
    f = congelar(original)
    original["a"] = 999
    original["b"]["c"] = 999
    original["d"].append(3)
    original["e"] = "novo"
    assert dict(f) == {"a": 1, "b": {"c": 2}, "d": (1, 2)}
    assert "e" not in f


def test_mutar_lista_original_nao_afeta():
    lista = [1, {"x": 2}]
    f = congelar({"itens": lista})
    lista[0] = 999
    lista[1]["x"] = 999
    assert f["itens"] == (1, {"x": 2})


# =========================================================== inicialização direta
def test_init_direto_congela_aninhados():
    """Pular `congelar()` e ir direto no construtor não abre caminho."""
    interno = {"a": 1}
    lista = [1, 2]
    f = FrozenMapping({"nested": interno, "lista": lista})

    assert isinstance(f["nested"], FrozenMapping)
    assert isinstance(f["lista"], tuple)
    with pytest.raises((TypeError, AttributeError)):
        f["nested"]["a"] = 9  # type: ignore[index]

    interno["a"] = 999
    lista.append(3)
    assert dict(f["nested"]) == {"a": 1}
    assert f["lista"] == (1, 2)


def test_init_vazio():
    f = FrozenMapping()
    assert len(f) == 0
    assert dict(f) == {}


def test_init_a_partir_de_frozenmapping():
    base = congelar({"a": {"b": 1}})
    copia = FrozenMapping(base)
    assert dict(copia) == {"a": {"b": 1}}
    with pytest.raises((TypeError, AttributeError)):
        copia["a"]["b"] = 9  # type: ignore[index]


# =========================================================== leitura e serialização
def test_interface_mapping():
    f = congelar({"a": 1, "b": 2})
    assert f["a"] == 1
    assert len(f) == 2
    assert set(f) == {"a", "b"}
    assert "a" in f
    assert f.get("a") == 1
    assert f.get("z", 0) == 0
    assert dict(f) == {"a": 1, "b": 2}
    assert f == {"a": 1, "b": 2}


def test_serializacao_json():
    f = congelar({"a": 1, "b": {"c": [1, 2]}, "d": {"e": 1}})
    texto = json.dumps(descongelar(f), sort_keys=True)
    assert json.loads(texto) == {"a": 1, "b": {"c": [1, 2]}, "d": {"e": 1}}


def test_serializacao_canonica_igual_ao_original():
    original = {"z": 1, "a": {"m": [1, 2]}}
    f = congelar(original)
    assert json.dumps(original, sort_keys=True) == json.dumps(
        descongelar(f), sort_keys=True
    )


def test_descongelar_devolve_mutavel():
    f = congelar({"a": {"b": 1}, "c": [{"d": 2}]})
    d = descongelar(f)
    assert isinstance(d, dict)
    assert isinstance(d["a"], dict)
    assert isinstance(d["c"], list)
    assert isinstance(d["c"][0], dict)
    d["a"]["b"] = 99
    assert d["a"]["b"] == 99


def test_para_estrutura_json():
    estrutura = para_estrutura_json(congelar({"a": {"b": 1}}))
    assert isinstance(estrutura, dict)
    json.dumps(estrutura)


# =========================================================== integração com o motor
def _resultado():
    return calcular_valor_referencia(
        Decimal("10"),
        Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="ONS",
        versao_fonte_preco="1",
        evento_id="E1",
    )


def test_memoria_e_frozenmapping():
    r = _resultado()
    assert isinstance(r.memoria, FrozenMapping)
    assert not isinstance(r.memoria, dict)


def test_memoria_nao_adulteravel():
    r = _resultado()
    with pytest.raises((TypeError, AttributeError)):
        r.memoria["formula"] = "x"  # type: ignore[index]
    with pytest.raises(TypeError):
        dict.__setitem__(r.memoria, "formula", "x")  # type: ignore[arg-type]


def test_hash_reproduzivel_apos_tentativas():
    r = _resultado()
    antes = r.hash_memoria
    for acao in (
        lambda: r.memoria.__setitem__("x", 1),
        lambda: dict.__setitem__(r.memoria, "formula", "x"),  # type: ignore[arg-type]
    ):
        with pytest.raises((TypeError, AttributeError)):
            acao()
    assert r.hash_memoria == antes
    assert hash_memoria(r.memoria) == antes


def test_hash_estavel_entre_instancias():
    assert _resultado().hash_memoria == _resultado().hash_memoria


def test_entradas_de_execucao_congeladas():
    from datetime import UTC, datetime

    x = ExecucaoCalculo(
        execucao_id="X1",
        evento_id="E1",
        associacao_id=None,
        premissa_id=None,
        status=CalculationStatus.CALCULATED,
        valor_referencia=Decimal("100.00"),
        valor_alocado=None,
        unidade_resultado=CurrencyUnit.BRL,
        origem=DataOrigin.REAL,
        entradas={"energia_mwh": "10", "nested": {"a": 1}},
        versao_regras="2026.1",
        criado_em=datetime(2025, 9, 1, 3, tzinfo=UTC),
    )
    assert isinstance(x.entradas, FrozenMapping)
    with pytest.raises((TypeError, AttributeError)):
        x.entradas["energia_mwh"] = "999"  # type: ignore[index]
    with pytest.raises((TypeError, AttributeError)):
        x.entradas["nested"]["a"] = 9  # type: ignore[index]
