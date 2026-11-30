"""Reprocessa um dataset cujo artefato já foi ingerido.

Cenário real que originou este script: uma limpeza indevida removeu 2 preços.
A reingestão normal responde `DUPLICATE` (hash já conhecido) e **não reprocessa** —
que é o comportamento correto de idempotência, mas impede recuperar o dado.

Este script remove **apenas o registro do artefato**, preservando os dados
normalizados existentes. A próxima ingestão roda o upsert normalmente:
  - linhas existentes: atualizadas (versao_registro++)
  - linhas ausentes: recriadas

Não apaga eventos, preços nem reconciliações.

Uso:
    FLEXCURTAIL_AMBIENTE=test FLEXCURTAIL_ALLOW_DESTRUCTIVE=1 \
        python scripts/reprocessar_artefato.py cmo
"""

from __future__ import annotations

import os
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

os.environ.setdefault(
    "FLEXCURTAIL_DATABASE_URL",
    "postgresql+psycopg://postgres:@127.0.0.1:51640/postgres",
)

from sqlalchemy import delete, func, select  # noqa: E402

from app.core.db import sessao  # noqa: E402
from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402
from app.persistence.schema import PriceObservation, RawArtifact  # noqa: E402

#: Nome de arquivo por dataset conhecido.
ARQUIVOS = {
    "cmo": "CMO_SEMIHORARIO_2025.csv",
    "eventos": "RESTRICAO_COFF_EOLICA_2025_09.csv",
}


def main(argv: list[str]) -> int:
    dataset = argv[1] if len(argv) > 1 else ""
    if dataset not in ARQUIVOS:
        print(f"uso: python scripts/reprocessar_artefato.py {{{'|'.join(ARQUIVOS)}}}")
        return 2

    exigir_ambiente_de_teste(f"permitir reprocessamento de {dataset}")

    nome = ARQUIVOS[dataset]

    with sessao("reprocessar-antes") as s:
        precos_antes = int(
            s.execute(
                select(func.count())
                .select_from(PriceObservation)
                .where(PriceObservation.source_id == "ONS")
            ).scalar_one()
        )
        registro = s.execute(
            select(RawArtifact).where(RawArtifact.nome_arquivo == nome)
        ).scalar_one_or_none()

    if registro is None:
        print(f"artefato {nome} nao registrado; nada a fazer.")
        return 0

    print(f"artefato encontrado: {registro.nome_arquivo}")
    print(f"  hash: {registro.hash_sha256[:16]}...")
    print(f"  precos ONS antes: {precos_antes}")

    # Remove SOMENTE o registro do artefato. Dados normalizados permanecem.
    with sessao("reprocessar") as s:
        s.execute(delete(RawArtifact).where(RawArtifact.id == registro.id))

    print("registro de artefato removido (dados normalizados preservados).")
    print("agora execute: python -m app.cli_ons --ano 2025 --mes 9")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
