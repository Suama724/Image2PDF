from __future__ import annotations

import sys
from pathlib import Path


def _prepare_src_path() -> None:
    root = Path(__file__).resolve().parent
    src = root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def main() -> int:
    _prepare_src_path()
    from image2pdf.cli import main as cli_main

    return cli_main()


if __name__ == "__main__":
    raise SystemExit(main())

