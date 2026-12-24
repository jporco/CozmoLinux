"""Testes do guardian — saúde e política."""

from __future__ import annotations

import tempfile
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from cozmo_companion.guardian.core.health import (
    SessaoLog,
    Saude,
    ler_json,
    ler_log,
    ler_saude,
    sessao_morta,
)
from cozmo_companion.guardian.core.policy import AcaoGuardian, EstadoGuardian, decidir


def _ts(offset_s: float = 0) -> str:
    return datetime.fromtimestamp(time.time() + offset_s).strftime("%Y-%m-%d %H:%M:%S")


def _escrever_health(root: Path, idade_s: float = 0) -> Path:
    path = root / "data" / "cozmo-saude.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({
        "ts": datetime.fromtimestamp(time.time() - idade_s).isoformat(timespec="seconds"),
        "rx": 500, "tx": 80, "bateria_v": 4.2, "estado": "CONNECTED", "rx_ok": True,
    }), encoding="utf-8")
    return path


class TestHealth(unittest.TestCase):
    def test_json_e_fonte_primaria(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "cozmo-saude.json").write_text(
                '{"ts":"' + datetime.now().isoformat(timespec="seconds")
                + '","rx":500,"tx":550,"ratio_acum":1.1,'
                '"bateria_v":4.2,"estado":"CONNECTED","rx_ok":true,'
                '"preso_base":true}',
                encoding="utf-8",
            )
            log = root / "cozmo-companion.log"
            log.write_text("log deliberadamente incompatível", encoding="utf-8")
            with (
                patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True),
                patch("cozmo_companion.guardian.core.health.ping_robo", return_value=True),
            ):
                saude = ler_saude(root, log)
            assert saude.sessao is not None
            self.assertEqual(saude.sessao.rx, 500)
            self.assertEqual(saude.sessao.linha, "health-json")
            self.assertTrue(saude.na_base)

    def test_json_fresco_nao_pinga_robo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cozmo-saude.json"
            path.write_text(
                '{"ts":"' + datetime.now().isoformat(timespec="seconds")
                + '","rx":500,"tx":80,"ratio_acum":0.16,'
                '"bateria_v":4.2,"estado":"CONNECTED","rx_ok":true,'
                '"preso_base":true}',
                encoding="utf-8",
            )
            with (
                patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True),
                patch("cozmo_companion.guardian.core.health.ping_robo") as ping,
            ):
                saude = ler_json(path)
            ping.assert_not_called()
            assert saude is not None
            self.assertTrue(saude.ping_ok)

    def test_json_invalido_retorna_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cozmo-saude.json"
            path.write_text("{", encoding="utf-8")
            self.assertIsNone(ler_json(path))

    def test_servico_ativo_detecta_lock_manual(self) -> None:
        from cozmo_companion.guardian.core.health import servico_ativo

        with patch(
            "cozmo_companion.guardian.core.health.servico_systemd_ativo",
            return_value=False,
        ):
            with patch(
                "cozmo_companion.guardian.core.health.companion_via_lock",
                return_value=True,
            ):
                self.assertTrue(servico_ativo())

    def test_parse_sessao(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log"
            log.write_text(
                f"{_ts(-30)},338 cozmo.conexao INFO "
                "Sessão Cozmo: estado=CONNECTED ping=OK 4.24V status=0x3310 "
                "udp rx=719 tx=770 desc=0 ratio=1.1\n"
                f"{_ts(-5)},903 cozmo.companion ERROR "
                "Robô sem resposta UDP (6/6) — COZMO 01 provável\n",
                encoding="utf-8",
            )
            with patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True):
                with patch("cozmo_companion.guardian.core.health.ping_robo", return_value=True):
                    s = ler_log(log)
            self.assertIsNotNone(s.sessao)
            assert s.sessao is not None
            self.assertEqual(s.sessao.rx, 719)
            self.assertEqual(s.sessao.ratio, 1.1)
            self.assertGreaterEqual(s.erros_recentes, 1)

    def test_sessao_morta_ratio(self) -> None:
        saude = Saude(
            servico_ativo=True,
            ping_ok=True,
            sessao=SessaoLog("CONNECTED", "OK", 4.0, 3000, 15000, 5.0, "", 10.0),
            erros_recentes=0,
            ultimo_erro=None,
            carregando=True,
            na_base=True,
        )
        self.assertTrue(sessao_morta(saude))

    def test_erros_antigos_ignorados(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log"
            log.write_text(
                "2020-01-01 00:00:00,000 cozmo.companion ERROR "
                "Robô sem resposta UDP (6/6) — COZMO 01 provável\n"
                "2026-05-31 10:00:00,338 cozmo.conexao INFO "
                "Sessão Cozmo: estado=CONNECTED ping=OK 4.24V status=0x3310 "
                "udp rx=719 tx=770 desc=0 ratio=1.1\n",
                encoding="utf-8",
            )
            with patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True):
                with patch("cozmo_companion.guardian.core.health.ping_robo", return_value=True):
                    s = ler_log(log)
            self.assertEqual(s.erros_recentes, 0)

    def test_heartbeat_oled_renova_idade_da_sessao(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log"
            log.write_text(
                f"{_ts(-380)},000 cozmo.conexao INFO "
                "Sessão Cozmo: estado=CONNECTED ping=OK 4.24V status=0x3310 "
                "udp rx=719 tx=770 desc=0 ratio=1.1\n"
                f"{_ts(-10)},000 cozmo.motor INFO "
                "Base OLED keeper TX: CodeLabHiccup frame 0/32 (2.5 Hz)\n",
                encoding="utf-8",
            )
            with patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True):
                with patch("cozmo_companion.guardian.core.health.ping_robo", return_value=False):
                    s = ler_log(log)
            self.assertIsNotNone(s.sessao)
            assert s.sessao is not None
            self.assertLess(s.sessao.idade_s, 30.0)


    def test_estado_mais_novo_vence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "cozmo-companion.log"
            log.write_text(
                f"{_ts(-30)},000 cozmo.charger INFO Na base: carregando=True\n"
                f"{_ts(-5)},000 cozmo.charger INFO Saiu da base carregando=False\n",
                encoding="utf-8",
            )
            with (
                patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True),
                patch("cozmo_companion.guardian.core.health.ping_robo", return_value=True),
            ):
                s = ler_log(log)
            self.assertFalse(s.na_base)
            self.assertFalse(s.carregando)

    def test_fallback_legado_so_quando_log_canonico_ausente(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legado = root / "cozmo-companheiro.log"
            canonico = root / "cozmo-companion.log"
            legado.write_text(f"{_ts(-5)},000 cozmo.charger INFO Na base: carregando=True\n")
            with (
                patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True),
                patch("cozmo_companion.guardian.core.health.ping_robo", return_value=True),
            ):
                self.assertTrue(ler_log(canonico).na_base)
                canonico.write_text(f"{_ts(-1)},000 cozmo.charger INFO Saiu da base carregando=False\n")
                self.assertFalse(ler_log(canonico).na_base)

    def test_heartbeat_velho_nao_envelhece_sessao_nova(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "cozmo-companion.log"
            log.write_text(
                f"{_ts(-380)},000 cozmo.motor INFO Base OLED keeper TX: clip\n"
                f"{_ts(-5)},000 cozmo.conexao INFO "
                "Sessão Cozmo: estado=CONNECTED ping=OK 4.24V status=0x3310 "
                "udp rx=719 tx=770 desc=0 ratio=1.1\n",
                encoding="utf-8",
            )
            with (
                patch("cozmo_companion.guardian.core.health.servico_ativo", return_value=True),
                patch("cozmo_companion.guardian.core.health.ping_robo", return_value=True),
            ):
                s = ler_log(log)
            assert s.sessao is not None
            self.assertLess(s.sessao.idade_s, 30)


class TestManutencao(unittest.TestCase):
    def test_trim_respeita_intervalo(self) -> None:
        from cozmo_companion.guardian.core.manutencao import manter_logs
        from cozmo_companion.guardian.core.policy import EstadoGuardian

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "limpar-logs.sh").write_text("#!/bin/bash\nexit 0\n")
            estado = EstadoGuardian()
            estado.ultimo_trim_log = time.monotonic()
            with patch("subprocess.run") as run:
                self.assertFalse(manter_logs(root, estado))
                run.assert_not_called()

    def test_trim_nao_roda_no_boot_grace(self) -> None:
        from cozmo_companion.guardian.core.manutencao import manter_logs
        from cozmo_companion.guardian.core.policy import EstadoGuardian

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "limpar-logs.sh").write_text("#!/bin/bash\nexit 0\n")
            estado = EstadoGuardian()
            with patch("subprocess.run") as run:
                self.assertFalse(manter_logs(root, estado))
                run.assert_not_called()

    def test_trim_executa_script(self) -> None:
        from cozmo_companion.guardian.core.manutencao import manter_logs
        from cozmo_companion.guardian.core.policy import EstadoGuardian

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "limpar-logs.sh").write_text("#!/bin/bash\necho ok\n")
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 1000.0
            with patch("subprocess.run") as run:
                from subprocess import CompletedProcess

                run.return_value = CompletedProcess(
                    args=["limpar-logs.sh"],
                    returncode=0,
                    stdout="OK\n",
                )
                self.assertTrue(manter_logs(root, estado))
                run.assert_called_once()


    def test_trim_adiado_respeita_retry(self) -> None:
        from subprocess import CompletedProcess
        from cozmo_companion.guardian.core.manutencao import manter_logs
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "limpar-logs.sh").write_text("#!/bin/bash\nexit 2\n")
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 1000.0
            with (
                patch("subprocess.run", return_value=CompletedProcess([], 2, stdout="adiado", stderr="")) as run,
                patch.dict("os.environ", {"GUARDIAN_LOG_RETRY_S": "3600"}),
            ):
                self.assertFalse(manter_logs(root, estado))
                self.assertTrue(estado.ultimo_trim_deferido)
                self.assertFalse(manter_logs(root, estado))
                run.assert_called_once()


class TestRotacaoLog(unittest.TestCase):
    """Apenas arquivos fictícios; sem acesso aos logs e processos reais do Cozmo."""

    def _preparar(self, root: Path) -> tuple[Path, Path]:
        origem = Path(__file__).resolve().parents[4] / "scripts" / "limpar-logs.sh"
        if not origem.is_file():
            self.skipTest("script fora da cópia isolada")
        scripts = root / "scripts"
        scripts.mkdir()
        script = scripts / "limpar-logs.sh"
        shutil.copyfile(origem, script)
        log = root / "cozmo-companion.log"
        with log.open("wb") as dest:
            for i in range(60000):
                dest.write(self._linha(i))
        return script, log

    @staticmethod
    def _linha(i: int) -> bytes:
        return f"{i:07d} ".encode() + b"X" * 92 + b"\n"

    def test_rotacao_com_append_concorrente_preserva_cauda_ou_adia(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script, log = self._preparar(root)
            # Nunca mexer em logs de outros programas.
            (root / ".cursor").mkdir()
            outro = root / ".cursor" / "debug-trace.log"
            outro.write_text("preservar")
            inode = log.stat().st_ino
            fd = os.open(log, os.O_WRONLY | os.O_APPEND)
            iniciou = threading.Event()

            def append() -> None:
                for i in range(60000, 61000):
                    os.write(fd, self._linha(i))
                    if i == 60010:
                        iniciou.set()
                    if i % 10 == 0:
                        time.sleep(0.0005)

            writer = threading.Thread(target=append)
            writer.start()
            try:
                self.assertTrue(iniciou.wait(2))
                r = subprocess.run(
                    ["bash", str(script)], capture_output=True, text=True, timeout=10
                )
            finally:
                writer.join()
                os.close(fd)
            self.assertIn(r.returncode, (0, 2))
            self.assertEqual(log.stat().st_ino, inode)
            linhas = [
                int(l[:7]) for l in log.read_bytes().splitlines()
                if re.fullmatch(rb"\d{7} X{92}", l)
            ]
            self.assertEqual(linhas, list(range(linhas[0], 61000)))
            self.assertGreaterEqual(len(linhas), 12000)
            if r.returncode == 0:
                self.assertLess(len(linhas), 20000)
            else:
                # Filesystems sem collapse-range não perdem sequer o prefixo.
                self.assertEqual(len(linhas), 61000)
            self.assertEqual(outro.read_text(), "preservar")

    def test_descritor_sem_append_adia_sem_mudar_arquivo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script, log = self._preparar(Path(tmp))
            dados = log.read_bytes()
            fd = os.open(log, os.O_WRONLY)
            try:
                r = subprocess.run(
                    ["bash", str(script)], capture_output=True, text=True, timeout=10
                )
            finally:
                os.close(fd)
            self.assertEqual(r.returncode, 2)
            self.assertIn("sem O_APPEND", r.stdout)
            self.assertEqual(log.read_bytes(), dados)


class TestPolicy(unittest.TestCase):
    def test_reinicia_servico_ativo_com_health_json_estagnado(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _escrever_health(root, 600)
            saude = Saude(True, True, None, 0, None, True, True)
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 300
            with patch.dict("os.environ", {"GUARDIAN_HEALTH_STALE_S": "240"}):
                acao = decidir(saude, estado, root=root)
            self.assertEqual(acao, AcaoGuardian.REINICIAR_TRAVADO)

    def test_boot_grace_nao_reinicia_por_json_do_boot_anterior(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _escrever_health(root, 3600)
            saude = Saude(True, True, None, 0, None, True, True)
            with patch.dict("os.environ", {"GUARDIAN_BOOT_GRACE_S": "180"}):
                acao = decidir(saude, EstadoGuardian(), root=root)
            self.assertEqual(acao, AcaoGuardian.NADA)

    def test_heartbeat_invalido_sem_historico_nao_reinicia(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "data" / "cozmo-saude.json"
            path.parent.mkdir()
            path.write_text("{")
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 600
            estado.heartbeat_ausente_desde = time.monotonic() - 300
            s = Saude(True, True, None, 0, None, None, None)
            self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.NADA)
            self.assertFalse(estado.heartbeat_ja_valido)

    def test_perdeu_heartbeat_aguarda_e_reinicia_com_evidencia(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = _escrever_health(root)
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 600
            s = Saude(True, True, None, 0, None, None, None)
            self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.NADA)
            self.assertTrue(estado.heartbeat_ja_valido)
            path.unlink()
            self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.NADA)
            estado.heartbeat_ausente_desde = time.monotonic() - 300
            with patch.dict("os.environ", {"GUARDIAN_HEALTH_MISSING_S": "240"}):
                self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.REINICIAR_TRAVADO)

    def test_heartbeat_ausente_com_fallback_saudavel_nao_reinicia(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 600
            estado.heartbeat_ja_valido = True
            estado.heartbeat_ausente_desde = time.monotonic() - 300
            saudavel = Saude(True, True, SessaoLog("CONNECTED", "OK", 4.0, 500, 80, .16, "", 10), 0, None, True, True)
            self.assertEqual(decidir(saudavel, estado, root=root), AcaoGuardian.NADA)

    def test_heartbeat_com_campos_ausentes_nao_e_valido(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = _escrever_health(root)
            path.write_text(json.dumps({"ts": datetime.now().isoformat()}))
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 600
            s = Saude(True, True, None, 0, None, None, None)
            self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.NADA)
            self.assertFalse(estado.heartbeat_ja_valido)

    def test_socket_desconhecido_ainda_prova_heartbeat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = _escrever_health(root)
            raw = json.loads(path.read_text())
            raw["estado"] = "?"
            path.write_text(json.dumps(raw))
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 600
            s = Saude(True, True, None, 0, None, None, None)
            self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.NADA)
            self.assertTrue(estado.heartbeat_ja_valido)

    def test_grace_recomeca_apos_servico_voltar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _escrever_health(root, 600)
            estado = EstadoGuardian()
            estado.iniciado_em = time.monotonic() - 3600
            estado.servico_off_desde = time.monotonic() - 125
            s = Saude(True, True, None, 0, None, None, None)
            self.assertEqual(decidir(s, estado, root=root), AcaoGuardian.NADA)

    def test_reinicia_so_apos_morto_longo(self) -> None:
        estado = EstadoGuardian()
        estado.servico_off_desde = time.monotonic() - 250.0
        saude = Saude(False, False, None, 0, None, None, None)
        acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.REINICIAR)

    def test_nao_reinicia_servico_recém_parado(self) -> None:
        estado = EstadoGuardian()
        estado.servico_off_desde = time.monotonic() - 5.0
        saude = Saude(False, False, None, 0, None, None, None)
        acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.NADA)

    def test_sessao_fresh_com_ping_ok_bloqueia_wifi(self) -> None:
        estado = EstadoGuardian()
        saude = Saude(
            True,
            True,
            SessaoLog("CONNECTED", "OK", 4.0, 500, 600, 1.1, "", 30.0),
            0,
            None,
            None,
            None,
        )
        acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.NADA)

    def test_sessao_fresh_com_ping_fail_mantem_udp(self) -> None:
        estado = EstadoGuardian()
        saude = Saude(
            True,
            False,
            SessaoLog("CONNECTED", "OK", 4.0, 500, 600, 1.1, "", 30.0),
            0,
            None,
            None,
            None,
        )
        with patch(
            "cozmo_companion.core.conexao.cozmo_ssid_visivel",
            return_value=True,
        ):
            acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.NADA)

    def test_wifi_sem_reiniciar_quando_ping_falha(self) -> None:
        estado = EstadoGuardian()
        saude = Saude(True, False, None, 5, "erro", None, None)
        with patch(
            "cozmo_companion.core.conexao.cozmo_ssid_visivel",
            return_value=True,
        ):
            acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.WIFI_APENAS)


class TestActions(unittest.TestCase):
    def test_restart_forcado_nao_confunde_lock_do_systemd_com_manual(self) -> None:
        """O lock do companion também existe no unit systemd."""
        from subprocess import CompletedProcess

        from cozmo_companion.guardian.core.actions import reiniciar_companion

        with (
            patch(
                "cozmo_companion.guardian.core.health.companion_via_lock",
                return_value=True,
            ),
            patch("cozmo_companion.guardian.core.actions.subprocess.run") as run,
        ):
            run.side_effect = [
                CompletedProcess(["systemctl"], 0, stdout="active\n", stderr=""),
                CompletedProcess(["systemctl"], 0, stdout="", stderr=""),
            ]
            self.assertTrue(reiniciar_companion(forcar=True))
            self.assertEqual(run.call_args_list[1].args[0][2], "restart")

    def test_start_parado_respeita_lock_manual(self) -> None:
        from subprocess import CompletedProcess

        from cozmo_companion.guardian.core.actions import reiniciar_companion

        with (
            patch(
                "cozmo_companion.guardian.core.health.companion_via_lock",
                return_value=True,
            ),
            patch("cozmo_companion.guardian.core.actions.subprocess.run") as run,
        ):
            run.return_value = CompletedProcess(
                ["systemctl"], 3, stdout="inactive\n", stderr=""
            )
            self.assertFalse(reiniciar_companion())
            self.assertEqual(run.call_count, 1)

    def test_wifi_offline_nao_mexe_rede(self) -> None:
        estado = EstadoGuardian()
        saude = Saude(True, False, None, 0, None, None, None)
        with patch(
            "cozmo_companion.core.conexao.cozmo_ssid_visivel",
            return_value=False,
        ):
            with patch(
                "cozmo_companion.core.conexao.wlan0_preso_cozmo",
                return_value=False,
            ):
                acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.NADA)

    def test_wifi_wlan0_preso_tenta_reconectar(self) -> None:
        estado = EstadoGuardian()
        saude = Saude(True, False, None, 0, None, None, None)
        with patch(
            "cozmo_companion.core.conexao.cozmo_ssid_visivel",
            return_value=False,
        ):
            with patch(
                "cozmo_companion.core.conexao.wlan0_preso_cozmo",
                return_value=True,
            ):
                acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.WIFI_APENAS)

    def test_erros_udp_nao_reinicia(self) -> None:
        estado = EstadoGuardian()
        saude = Saude(
            True,
            True,
            SessaoLog("CONNECTED", "OK", 4.0, 100, 5000, 5.0, "", 5.0),
            10,
            "sem resposta UDP",
            True,
            True,
        )
        acao = decidir(saude, estado, root=Path("/tmp"))
        self.assertEqual(acao, AcaoGuardian.NADA)


if __name__ == "__main__":
    unittest.main()
