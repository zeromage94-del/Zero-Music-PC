"""Lançador das ferramentas de linha de comando embutidas no Zero Music (spotDL e yt-dlp).

O build do Windows compila este arquivo uma vez só, como programa de console, e copia o
executável com os nomes ``spotdl.exe`` e ``yt-dlp.exe``. Cada cópia descobre pelo próprio nome
qual ferramenta deve rodar; as duas dividem as mesmas bibliotecas na pasta ``tools``.

Também aceita o nome da ferramenta como primeiro argumento (``zm-tools spotdl --version``).
"""
from __future__ import annotations

import multiprocessing
import os
import sys

TOOLS = ('spotdl', 'yt-dlp')


def resolve_tool(argv0: str, args: list[str]) -> tuple[str | None, list[str]]:
    """Qual ferramenta rodar e com quais argumentos."""
    stem = os.path.splitext((argv0 or '').replace('\\', '/').rsplit('/', 1)[-1])[0].lower().replace('_', '-')
    if stem in TOOLS:
        return stem, list(args)
    if args and args[0].lower().replace('_', '-') in TOOLS:
        return args[0].lower().replace('_', '-'), list(args[1:])
    return None, list(args)


def _run(tool: str, args: list[str]) -> int:
    sys.argv = [tool, *args]
    if tool == 'yt-dlp':
        import yt_dlp
        return yt_dlp.main() or 0
    from spotdl import console_entry_point
    return console_entry_point() or 0


def main() -> int:
    argv0 = sys.executable if getattr(sys, 'frozen', False) else sys.argv[0]
    tool, args = resolve_tool(argv0, sys.argv[1:])
    if tool is None:
        print('Uso: spotdl.exe ... | yt-dlp.exe ... | zm-tools (spotdl|yt-dlp) ...', file=sys.stderr)
        return 2
    try:
        return _run(tool, args)
    except SystemExit as exc:  # as duas ferramentas encerram com sys.exit
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        print(code, file=sys.stderr)
        return 1


if __name__ == '__main__':
    multiprocessing.freeze_support()
    sys.exit(main())
