#!/usr/bin/env python3
"""Launch the BOF demo service detached and persist pid/log paths."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: launch_bof_service.py <service_script> <log_path> <pid_path>",
            file=sys.stderr,
        )
        return 2

    service_script, log_path_raw, pid_path_raw = argv[1:]
    log_path = Path(log_path_raw)
    pid_path = Path(pid_path_raw)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.parent.mkdir(parents=True, exist_ok=True)

    with log_path.open("ab", buffering=0) as log_fp:
        proc = subprocess.Popen(
            ["python3", service_script],
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )

    pid_path.write_text(str(proc.pid), encoding="utf-8")
    print(proc.pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
