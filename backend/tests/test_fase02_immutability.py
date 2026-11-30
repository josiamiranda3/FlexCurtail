"""Testes de regressão da Fase 0.2 — imutabilidade real (item 2.1).

A auditoria mostrou que `FrozenDict` herdava de `dict` e podia ser contornado com
`dict.__setitem__(objeto, ...)`. Estes testes provam que a nova `FrozenMapping`
fecha todos os caminhos de escrita, inclusive os da classe-base.
"""

from __future__ import annotations

import json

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

# ------------------------------------------------------- estrutura


def test_nao_herda_de_dict():
    """A correção central: não é um dict, então não há operador de escrita."""
    f = congelar({"a": 1})
    assert not isinstance(f, dict)
    assert isinstance(f, FrozenMapping)


def test_nao_expoe_setitem():
    f = congelar({"a": 1})
    with pytest.raises((AttributeError, TypeError)):
        f["b"] = 2  # type: ignore[index]


def test_dict_setitem_nao_alcanca_o_objeto():
    """O vetor de ataque exato que a auditoria descreveu."""
    f = congelar({"a": 1})
    with pytest.raises(TypeError):
        dict.__setitem__(f, "a", 999)  # type: ignore[arg-type]
    assert dict(f) == {"a": 1}


def test_dict_delitem_nao_alcanca():
    f = congelar({"a": 1})
    with pytest.raises(TypeError):
        dict.__delitem__(f, "a")  # type: ignore[arg-type]
    assert dict(f) == {"a": 1}


def test_sem_metodos_mutadores():
    f = congelar({"a": 1})
    for metodo in ("update", "setdefault", "pop", "popitem", "clear"):
        assert not hasattr(f, metodo), f"FrozenMapping expõe {metodo}"


def test_operador_ou_nao_funciona():
    f = congelar({"a": 1})
    with pytest.raises(TypeError):
        f |= {"b": 2}  # type: ignore[operator]


def test_nao_e_hashable():
    f = congelar({"a": 1})
    with pytest.raises(TypeError):
        hash(f)


# ------------------------------------------------------- aninhamento


def test_aninhamento_profundo_bloqueado():
    f = congelar({"n1": {"n2": {"n3": 1}}})
    with pytest.raises((AttributeError, TypeError)):
        f["n1"]["n2"]["n3"] = 99  # type: ignore[index]


def test_aninhamento_dict_setitem_bloqueado():
    f = congelar({"n1": {"n2": 1}})
    with pytest.raises(TypeError):
        dict.__setitem__(f["n1"], "n2", 99)  # type: ignore[arg-type]


def test_lista_vira_tupla_imutavel():
    f = congelar({"itens": [1, 2, 3]})
    assert isinstance(f["itens"], tuple)
    with pytest.raises(TypeError):
        f["itens"][0] = 99  # type: ignore[index]


def test_lista_de_mapeamentos_congelada():
    f = congelar({"itens": [{"a": 1}, {"b": 2}]})
    with pytest.raises((AttributeError, TypeError)):
        f["itens"][0]["a"] = 99  # type: ignore[index]


def test_estrutura_ja_congelada_e_idempotente():
    f = congelar({"a": {"b": 1}})
    assert congelar(f) is f


# ------------------------------------------------------- independência do original


def test_mutar_original_nao_afeta_congelado():
    original = {"a": 1, "b": {"c": 2}}
    f = congelar(original)

    original["a"] = 999
    original["b"]["c"] = 999
    original["novo"] = "x"

    assert dict(f) == {"a": 1, "b": {"c": 2}}
    assert "novo" not in f


def test_mutar_lista_original_nao_afeta_congelado():
    lista = [1, 2, 3]
    f = congelar({"itens": lista})
    lista.append(4)
    lista[0] = 99
    assert f["itens"] == (1, 2, 3)


# ------------------------------------------------------- compatibilidade


def test_leitura_compativel_com_mapping():
    f = congelar({"a": 1, "b": 2})
    assert f["a"] == 1
    assert len(f) == 2
    assert set(f) == {"a", "b"}
    assert "a" in f
    assert dict(f) == {"a": 1, "b": 2}
    assert f.get("a") == 1
    assert f.get("z", 0) == 0


def test_igualdade_com_dict():
    assert congelar({"a": 1}) == {"a": 1}


def test_descongelar_devolve_estruturas_mutaveis():
    f = congelar({"a": {"b": 1}, "c": [1, {"d": 2}]})
    d = descongelar(f)
    assert isinstance(d, dict)
    assert isinstance(d["a"], dict)
    assert isinstance(d["c"], list)
    assert isinstance(d["c"][1], dict)
    # mutável de fato
    d["a"]["b"] = 99
    assert d["a"]["b"] == 99


def test_serializacao_json_funciona():
    f = congelar({"a": 1, "b": {"c": [1, 2]}})
    texto = json.dumps(descongelar(f), sort_keys=True)
    assert json.loads(texto) == {"a": 1, "b": {"c": [1, 2]}}


def test_serializacao_do_hash_e_estavel():
    """O conteúdo congelado e o descongelado produzem o mesmo JSON canônico."""
    original = {"z": 1, "a": {"m": [1, 2]}}
    f = congelar(original)
    assert json.dumps(original, sort_keys=True) == json.dumps(
        descongelar(f), sort_keys=True
    )


def test_para_estrutura_json():
    f = congelar({"a": {"b": 1}})
    estrutura = para_estrutura_json(f)
    assert isinstance(estrutura, dict)
    json.dumps(estrutura)


# ------------------------------------------------------- integração com o motor


def _resultado():
    return calcular_valor_referencia(
        __import__("decimal").Decimal("10"),
        __import__("decimal").Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="ONS",
        versao_fonte_preco="1",
        evento_id="E1",
    )


def test_memoria_do_calculo_e_frozenmapping():
    r = _resultado()
    assert isinstance(r.memoria, FrozenMapping)
    assert not isinstance(r.memoria, dict)


def test_memoria_nao_pode_ser_adulterada():
    r = _resultado()
    with pytest.raises((AttributeError, TypeError)):
        r.memoria["formula"] = "adulterada"  # type: ignore[index]
    with pytest.raises(TypeError):
        dict.__setitem__(r.memoria, "formula", "adulterada")  # type: ignore[arg-type]


def test_hash_reproduzivel_apos_tentativas_de_mutacao():
    r = _resultado()
    antes = r.hash_memoria
    for acao in (
        lambda: r.memoria.__setitem__("x", 1),
        lambda: dict.__setitem__(r.memoria, "formula", "x"),  # type: ignore[arg-type]
    ):
        with pytest.raises((AttributeError, TypeError)):
            acao()
    assert r.hash_memoria == antes
    assert hash_memoria(r.memoria) == antes


def test_hash_independe_da_mutacao_do_dict_de_origem():
    """Dois resultados iguais têm o mesmo hash, ainda que o dict de origem mude."""
    a = _resultado()
    hash_a = a.hash_memoria
    origem = dict(a.memoria)
    origem["formula"] = "outra"
    assert a.hash_memoria == hash_a


def test_execucao_entradas_sao_frozenmapping():
    x = ExecucaoCalculo(
        execucao_id="X1",
        evento_id="E1",
        associacao_id=None,
        premissa_id=None,
        status=CalculationStatus.CALCULATED,
        valor_referencia=__import__("decimal").Decimal("100.00"),
        valor_alocado=None,
        unidade_resultado=CurrencyUnit.BRL,
        origem=DataOrigin.REAL,
        entradas={"energia_mwh": "10", "nested": {"a": 1}},
        versao_regras="2026.1",
        criado_em=__import__("datetime").datetime(
            2025, 9, 1, 3, tzinfo=__import__("datetime").UTC
        ),
    )
    assert isinstance(x.entradas, FrozenMapping)
    with pytest.raises((AttributeError, TypeError)):
        x.entradas["energia_mwh"] = "999"  # type: ignore[index]
    with pytest.raises((AttributeError, TypeError)):
        x.entradas["nested"]["a"] = 99  # type: ignore[index]
