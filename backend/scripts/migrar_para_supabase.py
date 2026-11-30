"""Migra o banco FlexCurtail para o Supabase com validacao completa.

## Como usar

    cd backend
    source .venv/Scripts/activate
    python scripts/migrar_para_supabase.py

O script pede a senha com `getpass` — **nao ecoa, nao grava, nao aparece em
argv**.

## Correcoes de auditoria (29/11)

Quatro defeitos encontrados e corrigidos nesta versao:

**1. A senha era interpolada na URL.**
`postgresql://user:SENHA@host/db` quebra se a senha tiver `@ : / ? # %`. O
driver interpretaria isso como sintaxe da URL, e o erro apareceria como
"senha incorreta". Agora a senha vai **por parametro**, nunca na URL.

**2. O `pg_restore` recebia a URL com a senha em `argv`.**
Isso deixaria a credencial visivel em `ps`, WMI e logs de auditoria. Agora a
senha vai por `PGPASSWORD` no ambiente do processo filho.

**3. Cada etapa montava a conexao de forma diferente.**
Agora ha uma unica funcao `_conectar()` usada por todas as etapas.

**4. O script imprimia o tamanho da senha.**
Removido. Nem o tamanho e revelado.

## O que ele faz

1. Valida backup e binarios.
2. Le a senha com `getpass`.
3. Conecta via Session Pooler (SSL obrigatorio).
4. Confirma a identidade do projeto.
5. **Verifica que o destino esta vazio** — aborta se houver dados.
6. Executa `pg_restore --no-owner --no-privileges`.
7. Compara 18 contagens com a origem.
8. Valida hash, sequencia, trigger e funcao.
9. Valida orfaos de FK.

## O que ele NAO faz

Nao toca no banco local, nao altera `.env`, nao roda `alembic upgrade`, nao
apaga o backup, nao faz deploy.
"""

from __future__ import annotations

import getpass
import os
import subprocess
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
BIN = RAIZ / ".venv" / "Lib" / "site-packages" / "pgserver" / "pginstall" / "bin"
BACKUP = RAIZ.parent / "backups" / "flexcurtail-origem-para-supabase-20261129-145412.dump"

# ---------------------------------------------------------------- Supabase
REF = "hikgpluumbqzbhhhjcjb"
HOST = "aws-1-us-west-2.pooler.supabase.com"
PORTA = 5432  # Session Pooler — NUNCA 6543
DATABASE = "postgres"
USUARIO = f"postgres.{REF}"

# ------------------------------------------------- referencias da origem
CONTAGENS_COMPLETAS: dict[str, int] = {
    "event": 222_096,
    "price_observation": 101_664,
    "evidence_association": 37_730,
    "reconciliation": 7_546,
    "source_resource": 37,
    "audit_event": 32,
    "calculation": 8,
    "scenario": 8,
    "calculation_memory": 8,
    "ingestion": 7,
    "user": 4,
    "raw_artifact": 3,
    "execution": 3,
    "source": 2,
    "source_check": 2,
    "audit_chain_state": 1,
    "source_version": 0,
    "validation_diagnostic": 0,
}

HASH_ESPERADO = "0f59ea1888091452"
SEQ_ESPERADA = 4
TRIGGERS_ESPERADOS = 1


def _titulo(texto: str) -> None:
    print()
    print("-" * 74)
    print(f"  {texto}")
    print("-" * 74)


def _abortar(mensagem: str) -> int:
    print()
    print("=" * 74)
    print("  ABORTADO")
    print("=" * 74)
    print(f"  {mensagem}")
    print()
    print("  O banco local NAO foi tocado e continua como ponto de rollback.")
    return 1


def _um(cursor: Any) -> tuple[Any, ...]:
    """`fetchone()` garantindo linha — as consultas usadas sempre devolvem uma."""
    linha = cursor.fetchone()
    if linha is None:
        raise RuntimeError("consulta de linha unica nao devolveu resultado")
    return tuple(linha)  # type: ignore[arg-type]


def _conectar(senha: str) -> Any:
    """Abre conexao com o Session Pooler.

    ## Por que kwargs e nao URL

    Numa URL, a senha precisa de percent-encoding para `@ : / ? # %` e espaco.
    Sem isso, o parse quebra e o erro resultante e indistinguivel de "senha
    incorreta". Passando por parametro, o driver recebe o valor **bruto**.

    Esta e a UNICA funcao de conexao do script — todas as etapas a usam, para
    garantir que nao ha divergencia de configuracao entre elas.
    """
    import psycopg

    return psycopg.connect(
        host=HOST,
        port=PORTA,
        dbname=DATABASE,
        user=USUARIO,
        password=senha,
        sslmode="require",
        connect_timeout=15,
    )



def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Migra o FlexCurtail para o Supabase.",
    )
    parser.add_argument(
        "--somente-validar",
        action="store_true",
        help=(
            "Conecta, autentica e verifica o destino, mas NAO restaura. "
            "Use para aprovar a migracao antes de alterar o banco remoto."
        ),
    )
    args = parser.parse_args()

    print("=" * 74)
    print("  MIGRACAO FLEXCURTAIL -> SUPABASE (SESSION POOLER)")
    if args.somente_validar:
        print("  MODO: SOMENTE VALIDAR (nenhum dado sera restaurado)")
    print("=" * 74)
    print(f"  host     : {HOST}")
    print(f"  porta    : {PORTA}")
    print(f"  database : {DATABASE}")
    print(f"  usuario  : {USUARIO}")
    print("  ssl      : require")
    print(f"  backup   : {BACKUP.name}")

    # ---------------------------------------------------------- 0. pre-checks
    _titulo("0. PRE-REQUISITOS")
    if not BACKUP.exists():
        return _abortar(f"Backup nao encontrado: {BACKUP}")
    tamanho_mb = BACKUP.stat().st_size / (1024 * 1024)
    print(f"  backup   : {tamanho_mb:.2f} MB")
    if tamanho_mb < 10:
        return _abortar("Backup menor que o esperado. Suspeito de corrupcao.")

    for exe in ("pg_restore.exe", "psql.exe"):
        if not (BIN / exe).exists():
            return _abortar(f"{exe} nao encontrado em {BIN}")
    print("  binarios : pg_restore e psql OK")

    # ------------------------------------------------------------- 1. senha
    _titulo("1. CREDENCIAL")
    print("  A senha nao sera exibida nem gravada.")
    print()
    senha = os.environ.get("FLEXCURTAIL_SUPABASE_SENHA", "")
    if senha:
        print("  origem   : variavel de ambiente (nao interativa)")
    else:
        try:
            senha = getpass.getpass("  Senha do banco Supabase: ")
        except (KeyboardInterrupt, EOFError):
            return _abortar("Entrada cancelada.")

    # Nao usamos `.strip()`: espaco no inicio/fim pode ser parte da senha.
    # Validamos apenas se esta vazia.
    if not senha:
        return _abortar("Senha vazia.")
    print("  senha    : recebida (conteudo e tamanho nao sao exibidos)")

    # ------------------------------------------------- 2. conexao + auth
    _titulo("2. CONEXAO E AUTENTICACAO")
    print(f"  alvo     : {_url_senha_oculta()}")

    try:
        conn = _conectar(senha)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "password authentication failed" in msg:
            return _abortar(
                "Senha incorreta. Nada foi alterado no destino.\n"
                "  Se a senha foi copiada do painel, verifique se nao houve\n"
                "  truncamento ao colar (especialmente caracteres no final)."
            )
        if "not found" in msg:
            return _abortar("Tenant nao encontrado. Verifique o project-ref.")
        return _abortar(f"Falha de conexao: {msg[:160]}")

    with conn:
        with conn.cursor() as cur:
            versao, db, usr = _identidade(cur)
            cur.execute("show ssl")
            ssl_on = str(_um(cur)[0])
            cur.execute("show server_version")
            srv_ver = str(_um(cur)[0])

        print("  AUTENTICADO")
        print(f"  versao   : {versao[:60]}")
        print(f"  database : {db}")
        print(f"  usuario  : {usr}")
        print(f"  ssl      : {ssl_on}")

        if db != DATABASE:
            return _abortar(f"Database inesperado: {db!r}")
        if not str(usr).startswith("postgres"):
            return _abortar(f"Usuario nao corresponde ao projeto: {usr!r}")
        if ssl_on != "on":
            return _abortar(f"Conexao sem SSL (ssl={ssl_on})")

        # ------------------------------------------ 3. destino vazio?
        _titulo("3. DESTINO VAZIO?")
        with conn.cursor() as cur:
            cur.execute(
                "select count(*) from information_schema.tables "
                "where table_schema='public' and table_type='BASE TABLE'"
            )
            n_relevantes = int(_um(cur)[0])

            tabelas: list[str] = []
            if n_relevantes > 0:
                cur.execute(
                    "select table_name from information_schema.tables "
                    "where table_schema='public' and table_type='BASE TABLE' "
                    "order by 1"
                )
                tabelas = [r[0] for r in cur.fetchall()]

        print(f"  tabelas em public: {n_relevantes}")

        if n_relevantes > 0:
            print(f"  encontradas: {', '.join(tabelas[:12])}")
            return _abortar(
                "O destino NAO esta vazio. Restaurar sobrescreveria dados.\n"
                "  Nada foi alterado. Decida: limpar o destino ou usar outro projeto."
            )

        print("  destino vazio — seguro para restaurar")

        # --------------------------------------- 4. versao e extensoes
        _titulo("4. COMPATIBILIDADE")
        with conn.cursor() as cur:
            cur.execute("select extname from pg_extension order by 1")
            exts = [r[0] for r in cur.fetchall()]
        print(f"  PostgreSQL : {srv_ver}")
        print(f"  extensoes  : {', '.join(exts)}")
        if "plpgsql" not in exts:
            return _abortar("plpgsql ausente — a funcao do trigger nao funcionaria.")

    conn.close()

    # -------------------------------------------- 5. pre-validacao final
    if args.somente_validar:
        _titulo("5. PRE-VALIDACAO CONCLUIDA")
        print("  Autenticacao      : OK")
        print("  SSL               : OK")
        print("  Destino vazio     : SIM")
        print("  Backup disponivel : SIM")
        print()
        print("  NENHUM DADO FOI RESTAURADO.")
        print()
        print("  Para executar a migracao:")
        print("    python scripts/migrar_para_supabase.py")
        print()
        print("  Sem --somente-validar o script restaura o backup.")
        return 0

    # ------------------------------------------------------- 5. restore
    _titulo("5. RESTAURACAO")
    print("  executando pg_restore (pode levar alguns minutos)...")
    print()

    # A senha vai por PGPASSWORD no ambiente do filho — NAO em argv.
    # `argv` e visivel via `ps`/WMI e fica em logs de auditoria.
    ambiente = dict(os.environ)
    ambiente["PGPASSWORD"] = senha
    ambiente["PGSSLMODE"] = "require"
    ambiente["PGCONNECT_TIMEOUT"] = "15"

    comando = [
        str(BIN / "pg_restore.exe"),
        "--no-owner",
        "--no-privileges",
        "--host", HOST,
        "--port", str(PORTA),
        "--username", USUARIO,
        "--dbname", DATABASE,
        str(BACKUP),
    ]

    processo = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
        env=ambiente,
    )

    print(f"  codigo de saida: {processo.returncode}")
    if processo.stderr.strip():
        linhas = processo.stderr.strip().splitlines()
        # Filtra a senha caso o driver a ecoe em alguma mensagem.
        limpas = [ln.replace(senha, "***") for ln in linhas]
        print(f"  avisos ({len(limpas)} linhas):")
        for linha in limpas[:8]:
            print(f"    {linha[:100]}")

    # ------------------------------------------------------- 6. validar
    _titulo("6. VALIDACAO — CONTAGENS")

    conn = _conectar(senha)
    falhas: list[str] = []

    with conn:
        with conn.cursor() as cur:
            print(f"  {'tabela':<24} {'esperado':>10} {'obtido':>10}")
            for tabela, esperado in CONTAGENS_COMPLETAS.items():
                alvo = '"user"' if tabela == "user" else tabela
                try:
                    cur.execute(f"select count(*) from {alvo}")  # noqa: S608
                    obtido = int(_um(cur)[0])
                except Exception:  # noqa: BLE001
                    obtido = -1
                ok = "OK" if obtido == esperado else "DIVERGE"
                if obtido != esperado:
                    falhas.append(f"{tabela}: esperado {esperado}, obtido {obtido}")
                print(f"  {tabela:<24} {esperado:>10} {obtido:>10}  {ok}")

        _titulo("7. VALIDACAO — INTEGRIDADE")
        with conn.cursor() as cur:
            cur.execute("select left(last_hash,16), last_sequencia from audit_chain_state")
            hash_, seq = _um(cur)
            print(f"  hash (16)     : {hash_}  {'OK' if hash_ == HASH_ESPERADO else 'DIVERGE'}")
            if hash_ != HASH_ESPERADO:
                falhas.append(f"hash: esperado {HASH_ESPERADO}, obtido {hash_}")

            cur.execute("select last_value, is_called from audit_event_seq")
            lv, ic = _um(cur)
            print(f"  sequencia     : {lv} / {ic}  "
                  f"{'OK' if lv == SEQ_ESPERADA and ic else 'DIVERGE'}")
            if lv != SEQ_ESPERADA:
                falhas.append(f"sequencia: esperado {SEQ_ESPERADA}, obtido {lv}")

            cur.execute("select count(*) from pg_trigger where not tgisinternal")
            n_trg = int(_um(cur)[0])
            print(f"  triggers      : {n_trg}  "
                  f"{'OK' if n_trg == TRIGGERS_ESPERADOS else 'DIVERGE'}")
            if n_trg != TRIGGERS_ESPERADOS:
                falhas.append(f"triggers: esperado {TRIGGERS_ESPERADOS}, obtido {n_trg}")

            cur.execute(
                "select count(*) from pg_proc p join pg_namespace n "
                "on n.oid=p.pronamespace "
                "where n.nspname='public' and p.proname='flexcurtail_audit_append_only'"
            )
            n_fn = int(_um(cur)[0])
            print(f"  funcao        : {n_fn}  {'OK' if n_fn == 1 else 'DIVERGE'}")
            if n_fn != 1:
                falhas.append("funcao flexcurtail_audit_append_only ausente")

        _titulo("8. VALIDACAO — ORFAOS")
        with conn.cursor() as cur:
            cur.execute(
                "select count(*) from reconciliation r "
                "where not exists (select 1 from event e where e.id = r.event_id)"
            )
            orf_r = int(_um(cur)[0])
            cur.execute(
                "select count(*) from evidence_association ea "
                "where not exists (select 1 from reconciliation r "
                "where r.id = ea.reconciliation_id)"
            )
            orf_e = int(_um(cur)[0])
        print(f"  reconciliacoes orfas : {orf_r}")
        print(f"  evidencias orfas     : {orf_e}")
        if orf_r or orf_e:
            falhas.append(f"orfaos: {orf_r} reconciliacoes, {orf_e} evidencias")

    conn.close()

    # ------------------------------------------------------- resultado
    print()
    print("=" * 74)
    if falhas:
        print("  MIGRACAO COM DIVERGENCIAS")
        print("=" * 74)
        for f in falhas:
            print(f"  - {f}")
        print()
        print("  Nao declare concluida. Investigue antes de apontar o backend.")
        return 1

    print("  MIGRACAO VALIDADA")
    print("=" * 74)
    print("  Todas as referencias conferem.")
    print()
    print("  Proximo passo: apontar FLEXCURTAIL_DATABASE_URL no Render para a")
    print("  connection string do POOLER em runtime (porta 6543).")
    return 0


def _identidade(cursor: Any) -> tuple[str, str, str]:
    """Le versao, database e usuario da conexao."""
    cursor.execute("select version(), current_database(), current_user")
    linha = _um(cursor)
    return str(linha[0]), str(linha[1]), str(linha[2])


def _url_senha_oculta() -> str:
    return f"postgresql://{USUARIO}:***@{HOST}:{PORTA}/{DATABASE}"


if __name__ == "__main__":
    raise SystemExit(main())
