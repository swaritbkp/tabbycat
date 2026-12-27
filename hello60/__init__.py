"""Hello60. Loads a local .env (if present) before any module reads its settings.

Values already set in the environment win, so a server's real environment overrides the file. The file is not
loaded under pytest, so tests never call live services by accident.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value:
            os.environ.setdefault(key, value)


if "pytest" not in sys.modules and os.getenv("HELLO60_NO_DOTENV") != "1":
    _load_dotenv(Path(__file__).resolve().parent.parent / ".env")
