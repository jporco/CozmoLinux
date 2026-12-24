#!/usr/bin/env python3
"""Apoio local à CLI. Consulta heartbeat/processos sem conectar ao Cozmo."""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
import select
import signal
import sys
import time
from datetime import datetime


MODULES = {"companion": b"cozmo_companion", "guardian": b"cozmo_companion.guardian"}


def health_snapshot(path: Path) -> tuple[str, dict | None, float | None]:
    try:
        # O writer publica por rename; ler e medir o mesmo inode.
        with path.open("r", encoding="utf-8") as f:
            info = os.fstat(f.fileno())
            marker = f"{info.st_dev}:{info.st_ino}:{info.st_mtime_ns}"
            raw = json.load(f)
        stamp = datetime.fromisoformat(str(raw["ts"])).timestamp()
        idade = time.time() - stamp
        if not math.isfinite(idade) or idade < -60:
            return marker, None, None
        return marker, raw, max(0.0, idade)
    except (OSError, TypeError, ValueError, KeyError, OverflowError):
        return "ausente", None, None


def conectado(raw: dict | None, idade: float | None) -> bool:
    try:
        return (
            raw is not None
            and idade is not None
            and idade <= 180.0
            and raw.get("estado") == "CONNECTED"
            and raw.get("rx_ok") is True
            and int(raw["rx"]) > 0
        )
    except (ValueError, TypeError, KeyError, OverflowError):
        return False


def heartbeat_after_start(marker: str, started_us: str) -> bool:
    """Compara mtime à partida real da unidade (mesmo segundo, precisão sub-ms)."""
    try:
        start_ns = int(started_us) * 1000
        mtime_ns = int(marker.rsplit(":", 1)[-1])
        before = time.monotonic_ns()
        wall_now = time.time_ns()
        after = time.monotonic_ns()
        mono_now = (before + after) // 2
        if start_ns <= 0 or start_ns > mono_now:
            return False
        wall_start = wall_now - (mono_now - start_ns)
        return mtime_ns >= wall_start
    except (ValueError, TypeError, OverflowError):
        return False


def matching_process(proc: Path, root: Path, kind: str) -> bool:
    """Somente módulos Python próprios deste checkout, no UID corrente."""
    try:
        if proc.stat().st_uid != os.getuid():
            return False
        if not (proc / "cwd").samefile(root):
            return False
        args = (proc / "cmdline").read_bytes().split(b"\0")
        python_name = rb"python(?:[0-9]+(?:\.[0-9]+)*)?"
        exe = os.fsencode((proc / "exe").readlink().name)
        argv0 = os.path.basename(args[0])
        if not (re.fullmatch(python_name, exe) and re.fullmatch(python_name, argv0)):
            return False
        # Não confundir -m de um argumento de script (-c, arquivo.py etc.)
        # com o seletor real de módulo do interpretador.
        i = 1
        allowed_flags = (b"-u", b"-B", b"-I", b"-E", b"-s", b"-S", b"-q", b"-O", b"-OO")
        while i < len(args) and args[i] in allowed_flags:
            i += 1
        return args[i:i + 2] == [b"-m", MODULES[kind]]
    except OSError:
        return False


def manual(root: Path, kind: str, ignored_pid: int, stop: bool) -> int:
    if kind not in MODULES:
        return 1
    pids = [
        int(proc.name)
        for proc in Path("/proc").iterdir()
        if proc.name.isdigit()
        and int(proc.name) not in (os.getpid(), ignored_pid)
        and matching_process(proc, root, kind)
    ]
    if not pids:
        return 0
    if not stop:
        print(f"Instância manual de {kind}: PID(s) {', '.join(map(str, pids))}.")
        return 2
    # PIDFD não sinaliza um processo distinto caso o PID seja reutilizado.
    pendentes: list[tuple[int, int]] = []
    try:
        for pid in pids:
            try:
                fd = os.pidfd_open(pid)
            except ProcessLookupError:
                continue
            if not matching_process(Path("/proc") / str(pid), root, kind):
                os.close(fd)
                continue
            pendentes.append((pid, fd))
            try:
                signal.pidfd_send_signal(fd, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 10.0
        for pid, fd in pendentes:
            poll = select.poll()
            poll.register(fd, select.POLLIN)
            if not poll.poll(max(0, int((deadline - time.monotonic()) * 1000))):
                print(f"Instância manual de {kind} PID {pid} não encerrou.", file=sys.stderr)
                return 1
        print(f"Instância(s) manual(is) de {kind} encerrada(s).")
        return 0
    except (OSError, AttributeError) as exc:
        print(f"Não foi possível encerrar instância manual de {kind}: {exc}", file=sys.stderr)
        return 1
    finally:
        for _, fd in pendentes:
            os.close(fd)


def main() -> int:
    mode = sys.argv[1]
    if mode in ("manual-check", "manual-stop"):
        return manual(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), mode == "manual-stop")
    path = Path(sys.argv[2])
    marker, raw, idade = health_snapshot(path)
    if mode == "marker":
        print(marker)
        return 0
    if mode == "connected-after":
        return 0 if (
            marker != sys.argv[3]
            and heartbeat_after_start(marker, sys.argv[4])
            and conectado(raw, idade)
        ) else 1
    if mode == "health":
        if raw is None or idade is None:
            print("Robô: aguardando heartbeat válido.")
        elif not heartbeat_after_start(marker, sys.argv[3]):
            print("Robô: iniciando; aguardando heartbeat desta sessão.")
        elif conectado(raw, idade):
            local = "base" if raw.get("preso_base") is True else "fora da base" if raw.get("preso_base") is False else "modo não confirmado"
            print(f"Robô: conectado ({local}; heartbeat de {idade:.0f}s).")
        elif idade > 180:
            print(f"Robô: estado não confirmado (último heartbeat há {idade:.0f}s).")
        else:
            print("Robô: aguardando conexão saudável.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
