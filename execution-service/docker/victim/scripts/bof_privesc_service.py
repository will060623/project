#!/usr/bin/env python3

from __future__ import annotations

import os
import socketserver
import subprocess
from pathlib import Path

BINARY = Path("/opt/attack-sim/targets/bin/bof_privesc")
LISTEN_HOST = os.environ.get("ATTACK_SIM_BOF_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("ATTACK_SIM_BOF_PORT", "31337"))


class _ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _BOFHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        payload = b""
        while True:
            chunk = self.request.recv(4096)
            if not chunk:
                break
            payload += chunk

        proc = subprocess.Popen(
            [str(BINARY)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        stdout, _ = proc.communicate(payload, timeout=10)
        if stdout:
            self.request.sendall(stdout)


def main() -> None:
    if not BINARY.exists():
        raise SystemExit(f"missing target binary: {BINARY}")
    with _ThreadedTCPServer((LISTEN_HOST, LISTEN_PORT), _BOFHandler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
