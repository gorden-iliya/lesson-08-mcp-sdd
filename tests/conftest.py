import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from dotenv import dotenv_values, find_dotenv

import config

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def server_url():
    """Start the real server on a free port for the test session, and always stop it."""
    available = {**dotenv_values(find_dotenv()), **os.environ}
    missing = [name for name in config.REQUIRED if name != "MCP_SERVER_URL" and not available.get(name)]
    if missing:
        pytest.skip(f"integration tests need a working .env (missing: {', '.join(missing)})")
    port = _free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    proc = subprocess.Popen(
        [sys.executable, "server.py"], cwd=ROOT, env={**os.environ, "MCP_SERVER_URL": url},
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                pytest.fail(f"server exited early:\n{proc.stderr.read().decode(errors='replace')}")
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.25)
        else:
            pytest.fail("server did not start within 60s")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)
