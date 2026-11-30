r"""Restore do FlexCurtail no Supabase — streaming, sem carregar 129 MB na RAM.

## Por que este script existe

O `pg_restore` do `pgserver` foi compilado **sem SSL**. Verificado:

    psql -c "select ssl from pg_stat_ssl where pid = pg_backend_pid()"
      ssl = f          <- texto claro

Usá-lo contra o Supabase enviaria a senha e os dados sem criptografia.

## A arquitetura

1. `pg_restore -f arquivo.sql` — so converte formato, **não conecta**.
2. Este script lê o SQL **em streaming** e executa por `psycopg`, cuja libpq
   tem SSL (`ssl_in_use=True`).

## Os quatro obstáculos que este script resolve

**1. Metadados dentro de comentários.**
`-- Name: f(); Type: FUNCTION; Schema: public` — o `;` interno criava
statements falsos.

**2. `COPY ... FROM stdin`.**
Os dados vêm por `COPY`, não `INSERT`. `execute()` não suporta; é preciso
`cursor.copy()`. Sem isso, **nenhum dado entra**.

**3. Divisão O(n²).**
A versão anterior acumulava o buffer inteiro e re-juntava a cada linha
(`"\n".join(buffer)` dentro do loop). Com 129 MB e 370 mil linhas, isso é
quadrático — travava indefinidamente. Agora o acumulador é uma lista e o join
acontece **uma vez por statement**.

**4. `with conn:` faz commit no `__exit__`.**
Com `autocommit=True` gera "another command is already in progress" e desfaz o
que foi aplicado. Conectamos sem context manager.

## Segurança

- Para no primeiro erro — não continua num destino parcial.
- Não imprime a senha.
- Aborta se o TLS não estiver ativo.
- Aborta se o destino não estiver vazio.

## Uso

    cd backend && source .venv/Scripts/activate
    python scripts/restaurar_no_supabase.py
"""

from __future__ import annotations

import getpass
import os
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
BIN = RAIZ / ".venv" / "Lib" / "site-packages" / "pgserver" / "pginstall" / "bin"
DUMP = RAIZ.parent / "backups" / "flexcurtail-origem-para-supabase-20261129-145412.dump"

REF = "hikgpluumbqzbhhhjcjb"
HOST = "aws-1-us-west-2.pooler.supabase.com"
PORTA = 5432
DATABASE = "postgres"
USUARIO = f"postgres.{REF}"

SQL_TEMP = Path(os.environ.get("TEMP", "/tmp")) / "flexcurtail_restore.sql"

#: Metacomandos do psql. `\.` e tratado junto com o bloco COPY.
_META = re.compile(r"^\\(?!\.)(connect|restrict|unrestrict|c|set|echo|q|quit)\b", re.I)


@dataclass(frozen=True)
class Comando:
    """Um comando do dump: SQL simples ou bloco COPY."""

    sql: str
    dados: list[str] | None = None

    @property
    def eh_copy(self) -> bool:
        return self.dados is not None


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


def _gerar_sql() -> None:
    """Converte o dump custom em SQL. Nao conecta em banco nenhum."""
    import subprocess

    if SQL_TEMP.exists() and SQL_TEMP.stat().st_size > 100_000_000:
        print(f"  SQL ja existe: {SQL_TEMP.stat().st_size / 1024 / 1024:.1f} MB")
        return

    print("  gerando SQL a partir do dump (sem conectar)...")
    processo = subprocess.run(
        [
            str(BIN / "pg_restore.exe"),
            "--no-owner",
            "--no-privileges",
            "-f",
            str(SQL_TEMP),
            str(DUMP),
        ],
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    if not SQL_TEMP.exists() or SQL_TEMP.stat().st_size < 1_000_000:
        raise RuntimeError(
            f"pg_restore nao gerou SQL valido. stderr={processo.stderr[:300]}"
        )
    print(f"  SQL gerado: {SQL_TEMP.stat().st_size / 1024 / 1024:.1f} MB")


def _iterar(caminho: Path) -> Iterator[Comando]:
    """Le o SQL linha a linha e emite comandos.

    ## Por que streaming

    Carregar 129 MB e dividir com `join(buffer)` a cada linha e O(n²) — travava.
    Aqui o buffer e uma lista; o `join` ocorre **uma vez** ao fechar o statement.

    ## Como distingue COPY de SQL

    Uma linha `COPY ... FROM stdin;` abre um bloco. Tudo depois e dado bruto ate
    a linha `\\.`. Fora dele, acumula ate o `;` que fecha o statement — so quando
    estamos fora de string literal e de dollar-quote (a funcao do trigger usa
    `$function$`).
    """
    buffer: list[str] = []
    dados: list[str] | None = None
    em_string = False
    em_dollar = False
    tag = ""

    with caminho.open(encoding="utf-8", errors="replace") as arquivo:
        for linha in arquivo:
            bruta = linha.rstrip("\n")

            # ---- dentro de COPY: tudo e dado ate o terminador
            if dados is not None:
                if bruta.strip() == "\\.":
                    yield Comando(sql="\n".join(buffer).strip(), dados=dados)
                    buffer = []
                    dados = None
                    em_string = em_dollar = False
                    tag = ""
                    continue
                dados.append(bruta)
                continue

            # ---- comentarios de metadados: `-- Name: f(); Type: FUNCTION;`
            if bruta.startswith("--"):
                continue

            # ---- metacomandos do psql
            if bruta.startswith("\\") and _META.match(bruta):
                continue

            if not buffer and not bruta.strip():
                continue

            buffer.append(bruta)

            # ---- varre a linha caracter a caracter para rastrear contexto
            i = 0
            n = len(bruta)
            while i < n:
                ch = bruta[i]
                if em_dollar:
                    if bruta.startswith(tag, i):
                        i += len(tag)
                        em_dollar = False
                        continue
                    i += 1
                    continue
                if em_string:
                    if ch == "'":
                        if i + 1 < n and bruta[i + 1] == "'":
                            i += 2
                            continue
                        em_string = False
                    i += 1
                    continue
                if ch == "$":
                    m = re.match(r"\$[A-Za-z_]*\$", bruta[i:])
                    if m:
                        tag = m.group(0)
                        i += len(tag)
                        em_dollar = True
                        continue
                if ch == "'":
                    em_string = True
                i += 1

            if em_string or em_dollar:
                continue

            texto = "\n".join(buffer).strip()

            # ---- inicio de COPY
            if re.search(r"\bFROM\s+stdin\b", texto, re.I) and texto.endswith(";"):
                dados = []
                continue

            # ---- statement completo
            if texto.endswith(";"):
                yield Comando(sql=texto)
                buffer = []

    resto = "\n".join(buffer).strip()
    if resto:
        yield Comando(sql=resto)


def main() -> int:
    print("=" * 74)
    print("  RESTORE NO SUPABASE — STREAMING VIA psycopg (TLS)")
    print("=" * 74)
    print(f"  host  : {HOST}")
    print(f"  porta : {PORTA}")
    print(f"  db    : {DATABASE}")
    print(f"  user  : {USUARIO}")

    if not DUMP.exists():
        print(f"\n  ERRO: backup ausente: {DUMP}")
        return 1
    _gerar_sql()

    senha = os.environ.get("FLEXCURTAIL_SUPABASE_SENHA", "")
    if not senha:
        try:
            senha = getpass.getpass("  Senha do Supabase: ")
        except (KeyboardInterrupt, EOFError):
            print("  cancelado")
            return 1
    if not senha:
        print("  ERRO: senha vazia")
        return 1

    print()
    print("  conectando (TLS obrigatorio)...")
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

    cur: Any = conn.cursor()
    cur.execute(
        "select count(*) from information_schema.tables "
        "where table_schema='public' and table_type='BASE TABLE'"
    )
    existentes = cur.fetchone()[0]
    print(f"  tabelas em public antes: {existentes}")
    if existentes > 0:
        print("  ERRO: destino nao esta vazio. Abortando sem alterar nada.")
        conn.close()
        return 1

    print()
    print("  executando (streaming)...")
    total = 0
    copias = 0
    ultimo_rotulo = ""

    try:
        for cmd in _iterar(SQL_TEMP):
            total += 1
            try:
                if cmd.eh_copy:
                    copias += 1
                    instrucao = cmd.sql.rstrip(";")
                    with cur.copy(instrucao) as copia:
                        for linha in cmd.dados or []:
                            copia.write(linha + "\n")
                    alvo = instrucao.split()[1] if len(instrucao.split()) > 1 else "?"
                    ultimo_rotulo = f"COPY {alvo}"
                else:
                    cur.execute(cmd.sql)
                    cabeca = cmd.sql.strip().split("\n")[0][:60]
                    ultimo_rotulo = cabeca

                if total % 200 == 0:
                    print(f"    {total} comandos | {copias} COPY | {ultimo_rotulo[:50]}",
                          flush=True)
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)[:200].replace(senha, "***")
                print()
                print("  FALHA — restore interrompido")
                print(f"    comando #{total}: {cmd.sql.strip().split(chr(10))[0][:80]}")
                print(f"    erro: {msg}")
                cur.close()
                conn.close()
                return 1
    finally:
        pass

    cur.close()
    conn.close()

    print()
    print(f"  RESTORE CONCLUIDO — {total} comandos ({copias} blocos COPY)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
