"""Pacote de dominio do FlexCurtail.

Regra de dependencia (verificada por teste arquitetural):
    app.domain NAO importa fastapi, sqlalchemy, pydantic nem app.persistence.

O dominio e puro: dataclasses imutaveis, Decimal, enums e funcoes determinisicas.
"""
