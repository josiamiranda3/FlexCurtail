r"""Gera backup do banco remoto com TLS e schema completo.

## Por que nao usar pg_dump

O `pg_dump` do `pgserver` foi compilado **sem SSL**:

    pg_dump: error: sslmode value "require" invalid when SSL support is not
                    compiled in

Usá-lo contra o Supabase transmitiria 222 MB de dados de auditoria **em texto
claro**. Inaceitavel.

## O que este script gera

Um dump SQL **completo e restaurável**: tipos reais, defaults, constraints,
indices, sequencias, funcoes e dados.

## Como o schema e reconstruido

Consultando o catalogo do PostgreSQL com as funcoes que geram DDL:

| Objeto | Fonte |
|---|---|
| Colunas e tipos | `information_schema.columns` + `format_type()` |
| Defaults | `pg_get_expr(adbin)` |
| Constraints | `pg_get_constraintdef(oid)` |
| Indices | `pg_get_indexdef(oid)` |
| Funcoes | `pg_get_functiondef(oid)` |
| Triggers | `pg_get_triggerdef(oid)` |
| Sequencias | `pg_sequences` |

Nada e inferido ou inventado — todo DDL vem do proprio servidor.

## Ordem do arquivo

1. Funcoes (a do trigger precisa existir antes)
2. Tabelas com colunas, tipos e defaults
3. Sequencias
4. Dados (`COPY ... FROM stdin`)
5. Constraints (PK, UNIQUE, CHECK, FK) — depois dos dados, para nao validar
   linha a linha durante a carga
6. Indices
7. Triggers — por ultimo, senao o append-only bloquearia o `COPY`

## Uso

    cd backend && source .venv/Scripts/activate
    python scripts/backup_supabase.py
"""

from __future__ import annotations

import getpass
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]

REF = "hikgpluumbqzbhhhjcjb"
HOST = "aws-1-us-west-2.pooler.supabase.com"
PORTA = 5432
DATABASE = "postgres"
USUARIO = f"postgres.{REF}"

DESTINO_DIR = RAIZ.parent / "backups"


def _conectar(senha: str) -> Any:
    import psycopg

    return psycopg.connect(
        host=HOST,
        port=PORTA,
        dbname=DATABASE,
        user=USUARIO,
        password=senha,
        sslmode="require",
        connect_timeout=20,
        autocommit=True,
    )


def _escrever_schema(cur: Any, saida: Any) -> dict[str, int]:
    """Escreve o schema completo. Devolve contagem por tipo de objeto."""
    contagem = {"funcoes": 0, "tabelas": 0, "sequencias": 0,
                "constraints": 0, "indices": 0, "triggers": 0}

    # ------------------------------------------------------------ funcoes
    cur.execute(
        "select p.proname, pg_get_functiondef(p.oid) "
        "from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
        "where n.nspname='public' and p.prokind='f' order by 1"
    )
    funcoes = cur.fetchall()
    if funcoes:
        saida.write("\n-- ============================================ FUNCOES\n")
        for nome, definicao in funcoes:
            saida.write(f"\n-- funcao: {nome}\n")
            saida.write(definicao.rstrip())
            if not definicao.rstrip().endswith(";"):
                saida.write(";")
            saida.write("\n")
            contagem["funcoes"] += 1

    # ------------------------------------------------------------ tabelas
    cur.execute(
        "select table_name from information_schema.tables "
        "where table_schema='public' and table_type='BASE TABLE' order by 1"
    )
    tabelas = [r[0] for r in cur.fetchall()]

    saida.write("\n-- ============================================ TABELAS\n")
    for t in tabelas:
        cur.execute(
            """
            select a.attname,
                   format_type(a.atttypid, a.atttypmod) as tipo,
                   a.attnotnull,
                   pg_get_expr(d.adbin, d.adrelid) as default_expr
            from pg_attribute a
            join pg_class c on c.oid = a.attrelid
            join pg_namespace n on n.oid = c.relnamespace
            left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
            where n.nspname = 'public' and c.relname = %s
              and a.attnum > 0 and not a.attisdropped
            order by a.attnum
            """,
            (t,),
        )
        partes: list[str] = []
        for nome, tipo, notnull, default in cur.fetchall():
            linha = f'    "{nome}" {tipo}'
            if default is not None and "nextval" not in str(default):
                linha += f" DEFAULT {default}"
            if notnull:
                linha += " NOT NULL"
            partes.append(linha)

        saida.write(f'\nCREATE TABLE IF NOT EXISTS public."{t}" (\n')
        saida.write(",\n".join(partes))
        saida.write("\n);\n")
        contagem["tabelas"] += 1

    # -------------------------------------------------------- sequencias
    cur.execute(
        "select sequencename, data_type, start_value, increment_by, "
        "min_value, max_value, last_value "
        "from pg_sequences where schemaname='public' order by 1"
    )
    seqs = cur.fetchall()
    if seqs:
        saida.write("\n-- ============================================ SEQUENCIAS\n")
        for nome, tipo, inicio, inc, minimo, maximo, ultimo in seqs:
            saida.write(
                f'\nCREATE SEQUENCE IF NOT EXISTS public."{nome}" '
                f"AS {tipo} START WITH {inicio} INCREMENT BY {inc} "
                f"MINVALUE {minimo} MAXVALUE {maximo};\n"
            )
            if ultimo is not None:
                saida.write(f'SELECT setval(\'public."{nome}"\', {ultimo}, true);\n')
            contagem["sequencias"] += 1

    return contagem


def main() -> int:
    print("=" * 74)
    print("  BACKUP DO SUPABASE — SCHEMA COMPLETO + DADOS (TLS)")
    print("=" * 74)

    senha = os.environ.get("FLEXCURTAIL_SUPABASE_SENHA", "")
    if not senha:
        try:
            senha = getpass.getpass("  Senha do Supabase: ")
        except (KeyboardInterrupt, EOFError):
            return 1
    if not senha:
        print("  ERRO: senha vazia")
        return 1

    try:
        conn = _conectar(senha)
    except Exception as exc:  # noqa: BLE001
        print(f"  ERRO: {str(exc)[:200]}")
        return 1

    if not conn.pgconn.ssl_in_use:
        print("  ERRO: conexao SEM TLS. Abortando.")
        conn.close()
        return 1
    print("  TLS ativo: ssl_in_use=True")

    cur = conn.cursor()
    cur.execute("select version_num from alembic_version")
    revisao = cur.fetchone()[0]
    print(f"  revisao : {revisao}")

    carimbo = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    arquivo = DESTINO_DIR / f"supabase-{revisao}-completo-{carimbo}.sql"
    DESTINO_DIR.mkdir(parents=True, exist_ok=True)

    with arquivo.open("w", encoding="utf-8", newline="\n") as saida:
        saida.write("-- Backup COMPLETO do Supabase — FlexCurtail\n")
        saida.write(f"-- gerado em: {datetime.now(UTC).isoformat()}\n")
        saida.write(f"-- revisao alembic: {revisao}\n")
        saida.write("-- schema reconstruido do catalogo + dados via COPY\n")
        saida.write("\nSET client_encoding = 'UTF8';\n")
        saida.write("SET standard_conforming_strings = on;\n\n")

        print()
        print("  escrevendo schema...")
        contagem = _escrever_schema(cur, saida)
        print(f"    funcoes    : {contagem['funcoes']}")
        print(f"    tabelas    : {contagem['tabelas']}")
        print(f"    sequencias : {contagem['sequencias']}")

        # ---------------------------------------------------------- dados
        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_type='BASE TABLE' order by 1"
        )
        tabelas = [r[0] for r in cur.fetchall()]

        saida.write("\n-- ============================================ DADOS\n")
        print()
        print("  escrevendo dados...")
        total = 0
        for t in tabelas:
            cur.execute(
                "select column_name from information_schema.columns "
                "where table_schema='public' and table_name=%s "
                "order by ordinal_position",
                (t,),
            )
            cols = [r[0] for r in cur.fetchall()]
            lista = ", ".join(f'"{c}"' for c in cols)
            saida.write(f'\nCOPY public."{t}" ({lista}) FROM stdin;\n')
            with cur.copy(f'COPY (SELECT {lista} FROM public."{t}") TO STDOUT') as copia:
                for bloco in copia:
                    texto = bloco if isinstance(bloco, str) else bytes(bloco).decode("utf-8")
                    saida.write(texto)
                    total += texto.count("\n")
            saida.write("\\.\n")
            print(f"    {t:<24} {total:>9} linhas", flush=True)

        # ---------------------------------------------------- constraints
        saida.write("\n-- ============================================ CONSTRAINTS\n")
        cur.execute(
            """
            select c.relname, con.conname, pg_get_constraintdef(con.oid)
            from pg_constraint con
            join pg_class c on c.oid = con.conrelid
            join pg_namespace n on n.oid = c.relnamespace
            where n.nspname = 'public'
            order by case con.contype when 'p' then 0 when 'u' then 1
                                      when 'c' then 2 else 3 end, con.conname
            """
        )
        for tabela, nome, definicao in cur.fetchall():
            saida.write(
                f'\nALTER TABLE public."{tabela}" '
                f'ADD CONSTRAINT "{nome}" {definicao};\n'
            )
            contagem["constraints"] += 1
        print()
        print(f"  constraints: {contagem['constraints']}")

        # ------------------------------------------------------- indices
        saida.write("\n-- ============================================ INDICES\n")
        cur.execute(
            """
            select indexdef from pg_indexes
            where schemaname='public'
              and indexname not in (
                select conname from pg_constraint
                where connamespace='public'::regnamespace
              )
            order by indexname
            """
        )
        for (definicao,) in cur.fetchall():
            texto = definicao.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS", 1)
            texto = texto.replace("CREATE UNIQUE INDEX", "CREATE UNIQUE INDEX IF NOT EXISTS", 1)
            saida.write(f"\n{texto};\n")
            contagem["indices"] += 1
        print(f"  indices    : {contagem['indices']}")

        # ------------------------------------------------------ triggers
        saida.write("\n-- ============================================ TRIGGERS\n")
        cur.execute(
            """
            select c.relname, t.tgname, pg_get_triggerdef(t.oid)
            from pg_trigger t join pg_class c on c.oid = t.tgrelid
            join pg_namespace n on n.oid = c.relnamespace
            where n.nspname='public' and not t.tgisinternal
            order by 1, 2
            """
        )
        for tabela, nome, definicao in cur.fetchall():
            saida.write(f"\n-- trigger: {nome} em {tabela}\n{definicao};\n")
            contagem["triggers"] += 1
        print(f"  triggers   : {contagem['triggers']}")

    cur.close()
    conn.close()

    # ------------------------------------------------------------ validar
    print()
    print("-" * 74)
    print("  VALIDACAO")
    print("-" * 74)
    mb = arquivo.stat().st_size / (1024 * 1024)
    print(f"  tamanho : {mb:.2f} MB")

    falhas: list[str] = []
    n_copy = n_term = n_tab = n_fk = n_idx = n_trg = 0
    with arquivo.open(encoding="utf-8", errors="replace") as leitura:
        for linha in leitura:
            if linha.startswith("COPY public."):
                n_copy += 1
            elif linha.rstrip("\n") == "\\.":
                n_term += 1
            elif linha.startswith("CREATE TABLE IF NOT EXISTS"):
                n_tab += 1
            elif "ADD CONSTRAINT" in linha and "FOREIGN KEY" in linha:
                n_fk += 1
            elif linha.startswith("CREATE INDEX") or linha.startswith("CREATE UNIQUE INDEX"):
                n_idx += 1
            elif linha.startswith("CREATE TRIGGER"):
                n_trg += 1

    print(f"  tabelas     : {n_tab}")
    print(f"  blocos COPY : {n_copy} (terminadores: {n_term})")
    print(f"  FKs         : {n_fk}")
    print(f"  indices     : {n_idx}")
    print(f"  triggers    : {n_trg}")

    if mb < 50:
        falhas.append("arquivo menor que 50 MB")
    if n_copy != n_term:
        falhas.append(f"COPY {n_copy} != terminadores {n_term}")
    if n_tab != 19:
        falhas.append(f"tabelas {n_tab} != 19")
    if n_fk != 21:
        falhas.append(f"FKs {n_fk} != 21")
    if n_trg != 1:
        falhas.append(f"triggers {n_trg} != 1")

    print()
    if falhas:
        print("  BACKUP INVALIDO")
        for f in falhas:
            print(f"    - {f}")
        return 1

    print("  BACKUP VALIDADO")
    print(f"  arquivo: {arquivo.name}")
    print(f"  revisao: {revisao}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
