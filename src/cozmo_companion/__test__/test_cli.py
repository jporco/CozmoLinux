"""CLI Cozmo: serviços fictícios, arquivos temporários e nenhum robô/rede."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from datetime import datetime
import textwrap

import pytest

ROOT = Path(__file__).resolve().parents[3]
C = "cozmo-companion.service"
G = "cozmo-guardian.service"

FAKE_SYSTEMCTL = '''#!/usr/bin/env python3
import json, os, sys, time
from datetime import datetime
from pathlib import Path
args = sys.argv[1:]
assert args.pop(0) == "--user", args
cmd = args.pop(0)
statefile = Path(os.environ["MOCK_SYSTEMD_STATE"])
started = Path(os.environ["MOCK_SYSTEMD_STARTED"])
state = json.loads(statefile.read_text())
log = Path(os.environ["MOCK_SYSTEMD_LOG"])
with log.open("a") as out:
    out.write(" ".join([cmd, *args]) + "\\n")
unit = args[-1]
assert unit in state, args
if cmd == "show":
    assert args[1] == "--value"
    if args[0] == "--property=ActiveState":
        print(state[unit])
    elif args[0] == "--property=MainPID":
        print(900001 if state[unit] == "active" else 0)
    elif args[0] == "--property=ExecMainStartTimestampMonotonic":
        print(started.read_text() if state[unit] == "active" else 0)
    else:
        raise SystemExit(2)
elif cmd == "start":
    if os.environ.get("MOCK_FAIL_START") == unit:
        raise SystemExit(7)
    if unit == "cozmo-companion.service" and state[unit] != "active":
        started.write_text(str(time.monotonic_ns() // 1000))
        health = Path(os.environ["COZMO_HEALTH_FILE"])
        health.parent.mkdir(parents=True, exist_ok=True)
        fresh = health.with_suffix(".tmp")
        fresh.write_text(json.dumps({"ts": datetime.now().isoformat(), "estado": "CONNECTED", "rx": 20, "rx_ok": True, "preso_base": True}))
        fresh.replace(health)
    state[unit] = "active"
elif cmd == "stop":
    if os.environ.get("MOCK_FAIL_STOP") == unit:
        raise SystemExit(7)
    state[unit] = "inactive"
else:
    raise SystemExit(9)
statefile.write_text(json.dumps(state))
'''


@pytest.fixture
def cli(tmp_path):
    project = tmp_path / "demo"
    (project / "bin").mkdir(parents=True)
    (project / "scripts").mkdir()
    if not (ROOT / "bin/cozmo").is_file() or not (ROOT / "scripts/cozmo-cli-helper.py").is_file():
        pytest.skip("CLI não incluída na cópia isolada")
    shutil.copy2(ROOT / "bin/cozmo", project / "bin/cozmo")
    shutil.copy2(ROOT / "scripts/cozmo-cli-helper.py", project / "scripts/cozmo-cli-helper.py")
    config = project / "config.env"
    config.write_text("COZMO_VOLUME=12000\nOUTRA_CONFIG=preservar\n")
    fake = tmp_path / "fake-bin"
    fake.mkdir()
    systemctl = fake / "systemctl"
    systemctl.write_text(textwrap.dedent(FAKE_SYSTEMCTL))
    systemctl.chmod(0o755)
    state = tmp_path / "mock-state.json"
    log = tmp_path / "mock-calls.log"
    started = tmp_path / "mock-started.txt"
    started.write_text(str(time.monotonic_ns() // 1000 - 1000000))
    state.write_text(json.dumps({C: "active", G: "active"}))
    env = {
        "PATH": f"{fake}:/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
        "COZMO_HEALTH_FILE": str(tmp_path / "health.json"),
        "MOCK_SYSTEMD_STATE": str(state),
        "MOCK_SYSTEMD_LOG": str(log),
        "MOCK_SYSTEMD_STARTED": str(started),
        "COZMO_REBOOT_TIMEOUT_S": "5",
    }

    def run(*args, **extra):
        return subprocess.run([str(project / "bin/cozmo"), *args], env={**env, **extra},
                              capture_output=True, text=True, timeout=10)

    return run, state, log, config, project


def commands(log):
    return [line for line in log.read_text().splitlines() if line.startswith(("start ", "stop "))]


def test_stop_then_start_preserves_service_policy(cli):
    run, state, log, _, _ = cli
    stopped = run("stop")
    assert stopped.returncode == 0, stopped.stderr
    assert json.loads(state.read_text()) == {C: "inactive", G: "inactive"}
    assert commands(log) == [f"stop {G}", f"stop {C}"]
    status = run("status")
    assert status.returncode == 3
    assert "Cozmo parado no PC" in status.stdout
    started = run("start")
    assert started.returncode == 0, started.stderr
    assert commands(log) == [f"stop {G}", f"stop {C}", f"start {C}", f"start {G}"]
    assert "Robô: conectado" in started.stdout
    assert json.loads(state.read_text()) == {C: "active", G: "active"}
    assert not any(x in log.read_text() for x in ("disable ", "enable ", "mask "))


def test_stop_guardian_failure_never_stops_companion(cli):
    run, state, log, _, _ = cli
    result = run("stop", MOCK_FAIL_STOP=G)
    assert result.returncode != 0
    assert commands(log) == [f"stop {G}"]
    assert json.loads(state.read_text())[C] == "active"
    assert "Cozmo parado no PC" not in result.stdout


def test_start_guardian_failure_does_not_claim_success(cli):
    run, state, _, _, _ = cli
    state.write_text(json.dumps({C: "inactive", G: "inactive"}))
    result = run("start", MOCK_FAIL_START=G)
    assert result.returncode != 0
    assert "Cozmo iniciado no PC" not in result.stdout


def test_reboot_waits_for_new_health_and_orders_units(cli):
    run, state, log, _, _ = cli
    result = run("reboot")
    assert result.returncode == 0, result.stderr
    assert commands(log) == [f"stop {G}", f"stop {C}", f"start {C}", f"start {G}"]
    assert "sessão saudável" in result.stdout
    assert json.loads(state.read_text()) == {C: "active", G: "active"}


def test_help_volume_and_config(cli):
    run, _, log, config, project = cli
    help_result = run("help")
    for keyword in ("cozmo stop", "cozmo start", "cozmo status", "cozmo reboot"):
        assert keyword in help_result.stdout
    assert "18%" in run("volume").stdout
    assert run("volume", "50").returncode == 0
    assert "COZMO_VOLUME=32768" in config.read_text()
    assert "OUTRA_CONFIG=preservar" in config.read_text()
    assert (project / "data/volume.txt").read_text() == "32768\n"
    assert run("+").returncode == 0
    assert "COZMO_VOLUME=39321" in config.read_text()
    assert run("-").returncode == 0
    assert "COZMO_VOLUME=32768" in config.read_text()
    assert run("volume", "999").returncode != 0
    assert run("+", COZMO_VOLUME_STEP="abc").returncode != 0
    assert not log.exists()  # volume não usa systemd


def test_volume_config_nao_executa_expressoes(cli):
    run, _, _, config, project = cli
    config.write_text(f"COZMO_VOLUME=$(touch {project / 'nao-criar'})\n")
    result = run("volume")
    assert result.returncode == 0
    assert "inválido" in result.stderr
    assert not (project / "nao-criar").exists()


def test_heartbeat_anterior_a_partida_nao_confirma_conexao(cli):
    run, state, log, _, project = cli
    root = project.parent
    hp = root / "health.json"
    hp.write_text(json.dumps({"ts": datetime.now().isoformat(), "estado":"CONNECTED", "rx":20, "rx_ok": True, "preso_base": True}))
    # Exatamente o caso real: heartbeat antigo ainda fresco, serviço recém-iniciado.
    (root / "mock-started.txt").write_text(str(time.monotonic_ns() // 1000))
    result = run("status")
    assert result.returncode == 0
    assert "aguardando heartbeat desta sessão" in result.stdout
    assert "Robô: conectado" not in result.stdout
    result = run("start")  # idempotente, fake não cria outro heartbeat
    assert "aguardando heartbeat desta sessão" in result.stdout
    assert "Robô: conectado" not in result.stdout
    # Um novo heartbeat, mesmo no mesmo segundo, agora confirma a sessão.
    hp.write_text(json.dumps({"ts": datetime.now().isoformat(), "estado":"CONNECTED", "rx":21, "rx_ok": True, "preso_base": True}))
    assert "Robô: conectado" in run("status").stdout


def test_stop_manual_so_sinaliza_modulos_reais_do_checkout(cli):
    run, _, _, _, project = cli
    modules = project / "fake-modules" / "cozmo_companion"
    modules.mkdir(parents=True)
    (modules / "__init__.py").touch()
    dummy = "import os,time; from pathlib import Path; Path(os.environ['READY']).touch(); time.sleep(45)"
    (modules / "__main__.py").write_text(dummy)
    (modules / "guardian.py").write_text(dummy)
    processes = []
    try:
        for name, args in (
            ("companion", ["-m", "cozmo_companion"]),
            ("guardian", ["-m", "cozmo_companion.guardian"]),
            ("lookalike", ["-c", dummy, "-m", "cozmo_companion"]),
        ):
            ready = project / ("ready-" + name)
            proc = subprocess.Popen([sys.executable, *args], cwd=project,
                                    env={"PATH":"/usr/bin:/bin", "PYTHONPATH":str(modules.parent), "READY": str(ready)})
            processes.append(proc)
            deadline = time.monotonic() + 3
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(.02)
            assert ready.exists()
        r = run("stop")
        assert r.returncode == 0, r.stderr
        assert processes[0].wait(timeout=2) != 0
        assert processes[1].wait(timeout=2) != 0
        assert processes[2].poll() is None  # -m é argumento de -c, não módulo executado
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=3)
