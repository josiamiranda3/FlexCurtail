"""Inicia o backend local com segurança de ciclo de vida do PostgreSQL.

## As duas falhas que este script corrige

### 1. O PostgreSQL podia ser derrubado por uma falha do Uvicorn (causa raiz)

`pgserver.get_server()` usa `cleanup_mode='stop'` por padrão. O pacote mantém
um registro em disco — `<pgdata>/.handle_pids.json` — com os PIDs que "seguram"
o servidor. Quando o último handle é liberado (`atexit` do processo), ele roda:

```python
pg_ctl(['-w', 'stop'], pgdata=...)   # postgres_server.py:220
```

A ordem antiga do script era:

```
get_server()  →  ...  →  uvicorn falha (porta ocupada)  →  exit  →  atexit
                                                                      ↓
                                                          PostgreSQL PARA
```

Qualquer outro backend que estivesse usando o mesmo cluster perdia o banco e
passava a responder **HTTP 503 `{"banco": false}`**. Foi exatamente a sequência
observada em 29/11.

**Correção:** `cleanup_mode=None`. O `pgserver` deixa de registrar `atexit` de
encerramento. O PostgreSQL sobrevive ao fim do processo Python.

### 2. A porta era ocupada antes de qualquer verificação

O script adquiria o PostgreSQL e só depois descobria que a porta HTTP estava
presa. Isso consumia o handle e, ao sair, derrubava o banco dos outros.

**Correção:** a porta é verificada **antes** de tocar no PostgreSQL.

## Ordem nova

1. Já existe um backend saudável nesta porta? → reutiliza e sai.
2. A porta está livre? → se não, falha **sem** tocar no PostgreSQL.
3. Adquire o cluster com `cleanup_mode=None`.
4. Descobre a porta por `get_uri()`.
5. Valida a conexão (uma leitura).
6. Sobe o uvicorn.

## O que ele NÃO faz

Não altera `.env`, não roda migrations, não escreve no banco, não fixa a porta
dinâmica, não encerra o PostgreSQL ao sair.

Uso:
    python scripts/iniciar_backend.py
    python scripts/iniciar_backend.py --port 8010 --recarregar
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
BACKEND = RAIZ

#: Diretório de dados do cluster embarcado. Mesmo usado pelos scripts de E2E.
DATA_DIR_PADRAO = Path(os.environ.get("TEMP", "/tmp")) / "flexcurtail_pg_demo"

#: Banco padrão — o ORIGINAL. Nunca trocar sem intenção explícita.
BANCO_PADRAO = "postgres"

#: Segundos que um `/health/ready` pode levar para provar que está saudável.
TIMEOUT_HEALTH = 5.0


# ---------------------------------------------------------------- utilidades
def _normalizar_uri(uri: str) -> str:
    """`pgserver` devolve `postgresql://`; o projeto usa o driver psycopg 3."""
    if uri.startswith("postgresql://"):
        uri = uri.replace("postgresql://", "postgresql+psycopg://", 1)
    return uri


def _mascarar(url: str) -> str:
    """Remove a senha para exibição."""
    if "@" not in url:
        return url
    esquema, resto = url.split("://", 1)
    return f"{esquema}://***:***@{resto.split('@', 1)[1]}"


def _porta_de(uri: str) -> str:
    """Extrai a porta de uma URI de conexão."""
    return uri.split("@")[-1].split("/")[0].split(":")[-1]


def _health(porta: int, host: str = "127.0.0.1") -> dict[str, Any] | None:
    """Consulta `/health/ready`. Devolve o corpo JSON ou `None` se não responder."""
    url = f"http://{host}:{porta}/health/ready"
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_HEALTH) as resposta:  # noqa: S310
            if resposta.status != 200:
                return None
            dados: dict[str, Any] = json.loads(resposta.read().decode("utf-8"))
            return dados
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None


def _backend_saudavel(porta: int) -> bool:
    """Existe um FlexCurtail saudável nesta porta?

    Considera saudável apenas `{"status": "ready", "banco": true}`. Um 503 com
    `banco: false` é justamente o sintoma que queremos corrigir — reutilizá-lo
    perpetuaria o problema.
    """
    corpo = _health(porta)
    return bool(corpo and corpo.get("status") == "ready" and corpo.get("banco"))


def _estado_da_porta(porta: int, host: str = "127.0.0.1") -> str:
    """Classifica a porta HTTP para o host que sera usado.

    Devolve:
    - `'livre'`    — o bind funciona.
    - `'ocupada'`  — ha um processo respondendo HTTP.
    - `'orfa'`     — socket em LISTEN sem processo vivo (Windows).
    """
    familia = socket.AF_INET6 if ":" in host else socket.AF_INET
    alvo = host

    sonda = socket.socket(familia, socket.SOCK_STREAM)
    if familia == socket.AF_INET6:
        sonda.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    try:
        sonda.bind((alvo, porta))
        return "livre"
    except OSError:
        pass
    finally:
        sonda.close()

    # Ocupada. Responde HTTP?
    sonda = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sonda.settimeout(2.0)
    try:
        sonda.connect(("127.0.0.1", porta))
    except OSError:
        return "ocupada"
    finally:
        sonda.close()

    return "ocupada" if _health(porta) is not None else "orfa"


def _loopback_preso(porta: int) -> bool:
    """`127.0.0.1:<porta>` esta preso por socket orfao?

    Mesmo quando `0.0.0.0` aceita bind, o socket preso no loopback continua
    interceptando requisicoes para `127.0.0.1` e `localhost`. Saber disso
    permite avisar o usuario em vez de esconder o problema.
    """
    sonda = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sonda.bind(("127.0.0.1", porta))
        return False
    except OSError:
        pass
    finally:
        sonda.close()

    if _health(porta) is not None:
        return False  # ocupado por algo que responde: nao e orfao

    teste = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    teste.settimeout(2.0)
    try:
        teste.connect(("127.0.0.1", porta))
        return True  # aceitou TCP mas nao respondeu HTTP -> orfao
    except OSError:
        return False
    finally:
        teste.close()


def _validar_conexao(url: str, banco_esperado: str) -> tuple[bool, str, int]:
    """Abre UMA conexão e faz UMA leitura. Não escreve nada."""
    try:
        from sqlalchemy import create_engine, text

        engine = create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 10},
        )
        try:
            with engine.connect() as conexao:
                atual = conexao.execute(text("select current_database()")).scalar_one()
                total = conexao.execute(
                    text("select count(*) from reconciliation")
                ).scalar_one()
        finally:
            engine.dispose()
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {str(exc)[:150]}", 0

    if atual != banco_esperado:
        return False, f"conectou em {atual!r}, esperado {banco_esperado!r}", 0

    return True, str(atual), int(total)


# --------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser(description="Inicia o backend local.")
    parser.add_argument("--port", type=int, default=8000, help="porta do uvicorn")
    parser.add_argument(
        "--banco",
        default=BANCO_PADRAO,
        help="database a usar (padrao: postgres = ORIGINAL)",
    )
    parser.add_argument(
        "--data-dir",
        default=str(DATA_DIR_PADRAO),
        help="diretorio de dados do cluster embarcado",
    )
    parser.add_argument(
        "--recarregar", action="store_true", help="ativa --reload do uvicorn"
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="interface do uvicorn (padrao: 0.0.0.0)",
    )
    args = parser.parse_args()

    print("=" * 74)
    print("INICIANDO O BACKEND — POSTGRESQL COM PORTA DINAMICA")
    print("=" * 74)
    print(f"  data dir : {args.data_dir}")
    print(f"  banco    : {args.banco}")
    print(f"  porta    : {args.port}")
    print()

    # ==================================================================
    # PASSO 1 — Reutilizar um backend já saudável.
    #
    # Se já existe um FlexCurtail respondendo `ready` + `banco:true` nesta
    # porta, não há nada a fazer. Iniciar um segundo processo criaria
    # duplicata e disputaria o cluster.
    # ==================================================================
    if _backend_saudavel(args.port):
        print(f"  Já existe um backend saudável na porta {args.port}.")
        print(f"  Reutilizando: http://127.0.0.1:{args.port}")
        print()
        print("  Nada a fazer. Para reiniciar, encerre o processo atual.")
        return 0

    # ==================================================================
    # PASSO 2 — A porta está livre?
    #
    # ESTE É O PASSO QUE FALTAVA. A versão anterior adquiria o PostgreSQL
    # primeiro; se o uvicorn falhasse depois, o `atexit` do pgserver parava
    # o banco de TODO MUNDO (cleanup_mode='stop').
    # ==================================================================
    estado = _estado_da_porta(args.port, args.host)

    if estado == "orfa":
        # O host escolhido esta preso. Se for 127.0.0.1, tentamos 0.0.0.0.
        if args.host == "127.0.0.1" and _estado_da_porta(args.port, "0.0.0.0") == "livre":
            print(f"  AVISO: 127.0.0.1:{args.port} está preso por socket órfão.")
            print(f"  Usando 0.0.0.0:{args.port}, que está livre.")
            print("  (127.0.0.1 e localhost vão falhar até o socket ser liberado)")
            args.host = "0.0.0.0"
            estado = "livre"
        else:
            print(f"  BLOQUEADO: a porta {args.port} está presa por socket órfão.")
            print()
            print("  O que é isso: um processo Python morreu (provavelmente travado")
            print("  em ConnectionTimeout) e o Windows manteve o socket em LISTEN.")
            print("  Ele ACEITA a conexão TCP e não responde HTTP — por isso o")
            print("  timeout nas requisições.")
            print()
            print("  Não é possível liberá-lo por código: o handle pertence ao")
            print("  kernel. Soluções:")
            print("    1. Reiniciar o terminal (às vezes basta)")
            print("    2. Reiniciar a máquina (garante)")
            print()
            print("  O PostgreSQL NÃO foi tocado — nenhum dano foi causado.")
            return 2

    if estado == "ocupada":
        print(f"  BLOQUEADO: a porta {args.port} está em uso por outro processo")
        print("  que responde HTTP mas não é um FlexCurtail saudável.")
        print()
        print(f"  Verifique: http://127.0.0.1:{args.port}/health/ready")
        print("  O PostgreSQL NÃO foi tocado.")
        return 2

    print(f"  porta    : {args.host}:{args.port} livre")

    # ==================================================================
    # PASSO 3 — Adquirir o cluster SEM permitir que ele seja encerrado.
    #
    # `cleanup_mode=None` é a correção central: sem ele, o `atexit` do
    # pgserver roda `pg_ctl -w stop` quando este processo termina, derrubando
    # o banco de qualquer outro backend que dependa do mesmo cluster.
    # ==================================================================
    try:
        from pgserver import get_server  # type: ignore[attr-defined]
    except ImportError:
        print("\nERRO: pgserver não instalado no venv.")
        print("  Instale com: uv pip install pgserver")
        return 1

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    try:
        servidor = get_server(str(data_dir), cleanup_mode=None)  # type: ignore[call-arg]
    except Exception as exc:  # noqa: BLE001
        print(f"\nERRO ao adquirir o PostgreSQL: {type(exc).__name__}: {exc}")
        print("  O banco NÃO foi alterado. Verifique o log em:")
        print(f"    {data_dir / 'log'}")
        return 1

    url_base = _normalizar_uri(servidor.get_uri())
    if args.banco != "postgres":
        url_base = url_base.rsplit("/", 1)[0] + "/" + args.banco

    print(f"  URL      : {_mascarar(url_base)}")
    print(f"  porta PG : {_porta_de(url_base)}")
    print("  cleanup  : desativado (o PostgreSQL sobrevive ao fim deste processo)")

    # ==================================================================
    # PASSO 4 — Validar a conexão antes de subir o FastAPI.
    # ==================================================================
    print()
    print("  validando conexao (1 leitura)...")
    ok, detalhe, total = _validar_conexao(url_base, args.banco)
    if not ok:
        print(f"  FALHOU: {detalhe}")
        print()
        print("  O backend NÃO será iniciado. Melhor falhar aqui do que subir")
        print("  um servidor que responderia 503 em toda consulta.")
        print("  O PostgreSQL continua rodando.")
        return 1

    print(f"  OK — database {detalhe!r} | {total:,} reconciliacoes".replace(",", "."))
    if args.banco == "postgres":
        print("  (banco ORIGINAL confirmado)")

    # ==================================================================
    # PASSO 5 — Subir o uvicorn com a URL apenas no ambiente do filho.
    # ==================================================================
    print()
    print(f"  iniciando uvicorn em {args.host}:{args.port}...")
    print()

    ambiente = dict(os.environ)
    ambiente["FLEXCURTAIL_DATABASE_URL"] = url_base

    comando = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    if args.recarregar:
        comando.append("--reload")

    if _loopback_preso(args.port):
        print()
        print("  AVISO: 127.0.0.1 e localhost NÃO vão responder — socket órfão.")
        print(f"  Use http://<IP-da-maquina>:{args.port} ou reinicie a máquina.")
        print("  O proxy do Angular aponta para 127.0.0.1 e será afetado.")

    print(f"  $ FLEXCURTAIL_DATABASE_URL={_mascarar(url_base)}")
    print(f"  $ uvicorn app.main:app --host {args.host} --port {args.port}")
    print()

    try:
        return int(subprocess.call(comando, cwd=str(BACKEND), env=ambiente))
    except KeyboardInterrupt:
        print()
        print("  Encerrado pelo usuario. O PostgreSQL continua rodando.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
