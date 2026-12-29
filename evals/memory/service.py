"""Start the real memory service (memory-service/, Omega Memory) for a test or eval run, with a token and a data
key made for this run only and a store in a temporary folder. None when Node or the service's packages are missing."""
from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from hello60 import memory

SERVICE = Path(__file__).resolve().parents[2] / "memory-service"


def available() -> bool:
    return bool(shutil.which("node")) and (SERVICE / "node_modules" / "@future-agi" / "omega-memory").exists()


@contextmanager
def running() -> Iterator[memory.HttpBackend | None]:
    if not available():
        yield None
        return
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    token = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix="h60-mem-") as data:
        env = {**os.environ, "PORT": str(port), "HOST": "127.0.0.1", "MEMORY_SERVICE_TOKEN": token,
               "OMEGA_MEMORY_FILE_KEY": secrets.token_bytes(32).hex(), "MEMORY_DIR": data,
               "MEMORY_NEW_PEOPLE_PER_MINUTE": "10000"}
        p = subprocess.Popen(["node", "src/main.ts"], cwd=SERVICE, env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    if httpx.get(url + "/health", timeout=0.5, trust_env=False).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("memory service did not start")
            yield memory.HttpBackend(url, token)
        finally:
            p.terminate()
            p.wait(5)
