"""Empacota a entrega: código-fonte, configuração, documentação e evidências.

## Por que este script é defensivo

Já circulou um ZIP de ~142 MB com 33.076 arquivos, contendo `.venv`,
`node_modules` e `dist` — gerado por uma ferramenta que não aplicava exclusão.
O relatório declarava 1,85 MB.

Para que isso não se repita, o script **verifica o próprio resultado**: depois de
gravar, reabre o ZIP e confere entrada por entrada. Se encontrar um diretório
proibido, apaga o arquivo e falha. Não basta confiar na lógica de exclusão.

## Garantias

- Exclusão por segmento de caminho, não por substring (evita falso negativo).
- Varredura de segredos **antes** de gravar; aborta se encontrar.
- Verificação pós-gravação: reabre o ZIP e valida.
- Teste de integridade (`testzip`).
- Relata o tamanho **medido**, nunca estimado.

Uso:
    python scripts/empacotar.py [--extrair-para DIR]
"""

from __future__ import annotations

import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO_DIR = RAIZ / "entrega"

#: Segmentos de caminho que NUNCA entram no pacote.
EXCLUIR_SEGMENTOS = {
    ".venv",
    "venv",
    "env",
    "node_modules",
    "dist",
    ".angular",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".git",
    ".idea",
    ".vscode",
    "entrega",
    "coverage",
    "htmlcov",
    ".next",
    ".turbo",
}

#: Sufixos que nunca entram.
EXCLUIR_SUFIXOS = {
    ".pyc",
    ".pyo",
    ".log",
    ".bak",
    ".tmp",
    ".swp",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".pgdata",
}

#: Nomes exatos que nunca entram.
EXCLUIR_NOMES = {
    ".env",
    ".env.local",
    ".coverage",
    "Thumbs.db",
    ".DS_Store",
    "package-lock.json.bak",
}

#: Padrões de segredo real. Nome de arquivo isento não é varrido.
PADROES_SEGREDO = [
    (r"re_[A-Za-z0-9]{20,}", "chave Resend"),
    (r"fc-[A-Za-z0-9]{20,}", "chave Firecrawl"),
    (r"cog_[A-Za-z0-9]{20,}", "token service user Devin"),
    (r"apk_[A-Za-z0-9]{20,}", "chave legada Devin"),
    (r"sk-[A-Za-z0-9]{20,}", "chave OpenAI/Anthropic"),
    (r"Bearer\s+[A-Za-z0-9._-]{30,}", "token Bearer"),
]

PADRAO_URL_BANCO = re.compile(r"postgresql\+psycopg://([^:/\s]+):([^@\s]+)@")

SENHAS_DEV = {
    "postgres", "pass", "password", "senha", "flexcurtail", "changeme",
    "example", "dev", "test", "123456", "postgresql", "",
}

ISENTOS = {
    ".env.example", "README.md", "INTEGRACOES.md", "VALIDACAO.md",
    "SEGURANCA.md", "PUBLICACAO.md", "BANCO.md", "DEVIN.md",
}

#: Limite de sanidade. Um pacote maior que isto indica falha de exclusão.
TAMANHO_MAXIMO_MB = 25
ARQUIVOS_MAXIMOS = 2000


def deve_incluir(caminho: Path) -> bool:
    """Decide inclusão por segmento de caminho."""
    relativo = caminho.relative_to(RAIZ)

    # Qualquer segmento proibido no caminho exclui o arquivo.
    for parte in relativo.parts[:-1]:
        if parte in EXCLUIR_SEGMENTOS:
            return False

    if caminho.name in EXCLUIR_NOMES:
        return False
    if caminho.name in EXCLUIR_SEGMENTOS:
        return False
    if caminho.suffix in EXCLUIR_SUFIXOS:
        return False
    # `.env.example` e o MODELO que deve ir no pacote. Só os demais `.env.*`
    # (com valores reais) são excluídos.
    if caminho.name.startswith(".env.") and caminho.name != ".env.example":
        return False
    return True


def varrer_segredos(arquivos: list[Path]) -> list[str]:
    achados: list[str] = []
    for f in arquivos:
        if f.name in ISENTOS:
            continue
        if f.suffix not in {
            ".py", ".ts", ".scss", ".json", ".yml", ".yaml",
            ".md", ".txt", ".toml", ".html", ".example", ".cjs", ".js", "",
        }:
            continue
        try:
            texto = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for padrao, rotulo in PADROES_SEGREDO:
            if re.search(padrao, texto):
                achados.append(f"{f.relative_to(RAIZ)} -> possivel {rotulo}")

        for usuario, senha in PADRAO_URL_BANCO.findall(texto):
            if senha.lower() in SENHAS_DEV or senha.startswith("$"):
                continue
            achados.append(
                f"{f.relative_to(RAIZ)} -> URL de banco com senha nao-trivial "
                f"(usuario={usuario})"
            )
    return achados


def validar_zip(destino: Path) -> list[str]:
    """Reabre o ZIP e confere entrada por entrada. Devolve problemas."""
    problemas: list[str] = []

    try:
        with zipfile.ZipFile(destino) as z:
            corrompido = z.testzip()
            if corrompido is not None:
                problemas.append(f"arquivo corrompido no ZIP: {corrompido}")

            nomes = z.namelist()

            if len(nomes) > ARQUIVOS_MAXIMOS:
                problemas.append(
                    f"{len(nomes)} arquivos excede o limite de {ARQUIVOS_MAXIMOS}"
                )

            for nome in nomes:
                partes = nome.split("/")
                for parte in partes[:-1]:
                    if parte in EXCLUIR_SEGMENTOS:
                        problemas.append(f"diretorio proibido no ZIP: {nome}")
                        break

                base = partes[-1]
                if base in EXCLUIR_NOMES:
                    problemas.append(f"arquivo proibido no ZIP: {nome}")
                if base.startswith(".env.") and base != ".env.example":
                    problemas.append(f"arquivo .env nao-exemplo no ZIP: {nome}")
                if Path(base).suffix in EXCLUIR_SUFIXOS:
                    problemas.append(f"sufixo proibido no ZIP: {nome}")
    except zipfile.BadZipFile as exc:
        problemas.append(f"ZIP invalido: {exc}")

    return problemas


def main(argv: list[str]) -> int:
    DESTINO_DIR.mkdir(exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M")
    destino = DESTINO_DIR / f"flexcurtail-reconciliation-{carimbo}.zip"

    arquivos = sorted(p for p in RAIZ.rglob("*") if p.is_file() and deve_incluir(p))
    print(f"arquivos elegiveis: {len(arquivos)}")

    if len(arquivos) > ARQUIVOS_MAXIMOS:
        print(
            f"\nABORTADO: {len(arquivos)} arquivos elegiveis excede "
            f"{ARQUIVOS_MAXIMOS}. A regra de exclusao esta falhando.",
            file=sys.stderr,
        )
        return 1

    # --- Segredos ANTES de gravar ---
    suspeitos = varrer_segredos(arquivos)
    if suspeitos:
        print("\nPOSSIVEIS SEGREDOS — pacote NAO gerado:", file=sys.stderr)
        for s in suspeitos:
            print(f"   {s}", file=sys.stderr)
        return 1
    print("verificacao de segredos: nenhum achado")

    # --- Grava ---
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for f in arquivos:
            z.write(f, f.relative_to(RAIZ).as_posix())

    # --- Verificacao pos-gravacao ---
    print("\nvalidando o ZIP gerado...")
    problemas = validar_zip(destino)
    if problemas:
        print("\nZIP INVALIDO — removendo:", file=sys.stderr)
        for p in problemas[:20]:
            print(f"   {p}", file=sys.stderr)
        destino.unlink(missing_ok=True)
        return 1
    print("validacao do ZIP: OK")

    tamanho_mb = destino.stat().st_size / (1024 * 1024)
    if tamanho_mb > TAMANHO_MAXIMO_MB:
        print(
            f"\nABORTADO: {tamanho_mb:.2f} MB excede {TAMANHO_MAXIMO_MB} MB. "
            "Provavel falha de exclusao.",
            file=sys.stderr,
        )
        destino.unlink(missing_ok=True)
        return 1

    # --- Relatorio com numeros MEDIDOS ---
    with zipfile.ZipFile(destino) as z:
        entradas = z.namelist()

    print()
    print(f"pacote  : {destino}")
    print(f"tamanho : {destino.stat().st_size:,} bytes ({tamanho_mb:.2f} MB)")
    print(f"entradas: {len(entradas)}")

    resumo: dict[str, int] = {}
    for nome in entradas:
        topo = nome.split("/")[0] if "/" in nome else "(raiz)"
        resumo[topo] = resumo.get(topo, 0) + 1
    print()
    for k in sorted(resumo):
        print(f"  {k:24} {resumo[k]:>5} arquivos")

    # --- Extracao opcional para prova de reprodutibilidade ---
    if "--extrair-para" in argv:
        idx = argv.index("--extrair-para")
        alvo = Path(argv[idx + 1])
        alvo.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destino) as z:
            z.extractall(alvo)
        extraidos = sum(1 for _ in alvo.rglob("*") if _.is_file())
        print(f"\nextraido para {alvo}: {extraidos} arquivos")
        if extraidos != len(entradas):
            print("FALHA: contagem extraida difere do ZIP", file=sys.stderr)
            return 1
        print("reprodutibilidade: OK")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
