"""Executa todos os passos: planilha -> YAML -> validação -> publicação no CKAN.

Uso:

    uv run python -m scripts.pesquisas [--planilha PATH] [--saida-dir DIR] [--sem-download]
        [--dry-run]

1. `planilha_para_yaml`: lê a planilha, baixa os arquivos e grava `<saida-dir>/pesquisas.yaml`.
2. `scripts.validate`: valida o YAML e compara o modelo com o schema do CKAN em `CKAN_URL`.
3. `scripts.publish`: cria no CKAN as pesquisas que ainda não existem (com `--dry-run`, só mostra
   o que seria enviado).

Se um passo falha, os seguintes não rodam. O `publish` informa como erro cada pesquisa que já
existe no CKAN; por isso, depois da primeira publicação, ele termina com código 1 mesmo quando
só as pesquisas novas foram criadas.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from .. import publish, validate
from . import planilha_para_yaml
from .constants import DEFAULT_PLANILHA, DEFAULT_SAIDA_DIR, YAML_NOME


def executar(nome: str, main: Callable[[list[str]], None], argv: list[str]) -> int:
    """Roda o `main` de um script e devolve o código de saída."""
    print(f"\n=== {nome} ===", flush=True)
    try:
        main(argv)
    except SystemExit as exc:
        if exc.code is None or isinstance(exc.code, int):
            return exc.code or 0
        print(exc.code, file=sys.stderr)  # `sys.exit("mensagem")`
        return 1
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--planilha", default=str(DEFAULT_PLANILHA))
    parser.add_argument("--saida-dir", default=str(DEFAULT_SAIDA_DIR))
    parser.add_argument(
        "--sem-download",
        action="store_true",
        help="não baixa os arquivos; usa os que uma execução anterior deixou em --saida-dir",
    )
    parser.add_argument("--dry-run", action="store_true", help="valida e mostra, sem publicar")
    args = parser.parse_args(argv)

    argv_planilha = ["--planilha", args.planilha, "--saida-dir", args.saida_dir]
    if args.sem_download:
        argv_planilha.append("--sem-download")
    yaml_path = str(Path(args.saida_dir) / YAML_NOME)

    passos: list[tuple[str, Callable[[list[str]], None], list[str]]] = [
        ("1/3 planilha -> YAML", planilha_para_yaml.main, argv_planilha),
        ("2/3 validação", validate.main, [yaml_path]),
        ("3/3 publicação", publish.main, [yaml_path, *(["--dry-run"] if args.dry_run else [])]),
    ]
    for nome, passo, argv_passo in passos:
        codigo = executar(nome, passo, argv_passo)
        if codigo:
            print(f"\n{nome}: terminou com código {codigo}", file=sys.stderr)
            sys.exit(codigo)


if __name__ == "__main__":
    main()
