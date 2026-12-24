"""Sondagem não bloqueante: somente mocks, sem Wi-Fi ou robô reais."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from cozmo_companion.core import conexao


class _Objeto:
    pass


def _cliente():
    cli = _Objeto()
    cli.conn = _Objeto()
    cli.conn.state = 3
    cli.conn.recv_thread = _Objeto()
    cli.conn.recv_thread.received_frames = 100
    cli.conn.send_thread = SimpleNamespace(sent_frames=100)
    cli.battery_voltage = 4.0
    cli.robot_status = 1
    return cli


@pytest.fixture
def ambiente(monkeypatch):
    agora = [100.0]
    pendentes = []
    rota = Mock(return_value=True)
    ping = Mock(return_value=True)

    class ThreadControlada:
        def __init__(self, *, target, args, name, daemon):
            assert name == "cozmo-rede-probe"
            assert daemon is True
            self.executar = lambda: target(*args)

        def start(self):
            pendentes.append(self.executar)

    monkeypatch.setattr(conexao.time, "monotonic", lambda: agora[0])
    monkeypatch.setattr(conexao.threading, "Thread", ThreadControlada)
    monkeypatch.setattr(conexao, "cozmo_rota_ap", rota)
    monkeypatch.setattr(conexao, "_ping_rota_confirmada", ping)
    monkeypatch.setenv("COZMO_REDE_STATUS_CACHE_S", "10")
    monkeypatch.setenv("COZMO_REDE_RX_FRESCO_S", "5")
    monkeypatch.setattr(
        conexao.subprocess, "run", Mock(side_effect=AssertionError("I/O real proibido"))
    )
    cache = conexao._CacheRedeCozmo()
    monkeypatch.setattr(conexao, "_cache_rede_cozmo", cache)
    return cache, agora, pendentes, rota, ping


def test_poll_agenda_uma_sonda_sem_esperar_e_reusa_cache(ambiente):
    _, agora, pendentes, rota, ping = ambiente
    assert pendentes == []  # construir/importar não cria thread
    for _ in range(100):
        s = conexao.status_rede_cozmo()
        assert s.online is None and s.sondando
    assert len(pendentes) == 1
    rota.assert_not_called()
    ping.assert_not_called()
    pendentes.pop()()
    s = conexao.status_rede_cozmo()
    assert (s.online, s.rota_ap, s.ping_wifi, s.sondando) == (True, True, True, False)
    agora[0] += 9
    for _ in range(100):
        assert conexao.status_rede_cozmo().online is True
    assert pendentes == []
    assert rota.call_count == ping.call_count == 1
    agora[0] += 2
    assert conexao.status_rede_cozmo().online is None
    assert len(pendentes) == 1


def test_rx_incrementado_prevalece_sobre_icmp_e_expira(ambiente):
    _, agora, pendentes, rota, ping = ambiente
    ping.return_value = False
    cli = _cliente()
    assert conexao.status_rede_cozmo(cli).online is None
    pendentes.pop()()
    assert conexao.status_rede_cozmo(cli).online is False
    cli.conn.recv_thread.received_frames += 1
    s = conexao.status_rede_cozmo(cli)
    assert s.rx_recente and s.online is True and s.ping_wifi is False
    agora[0] += 4
    assert conexao.status_rede_cozmo(cli).online is True
    assert pendentes == []
    agora[0] += 2
    s = conexao.status_rede_cozmo(cli)
    assert not s.rx_recente and s.online is False
    assert rota.call_count == ping.call_count == 1


def test_contador_acumulado_novo_cliente_e_reset_nao_sao_rx_fresco(ambiente):
    _, _, pendentes, _, ping = ambiente
    ping.return_value = False
    cli = _cliente()
    conexao.status_rede_cozmo(cli)
    pendentes.pop()()
    cli.conn.recv_thread.received_frames += 1
    assert conexao.status_rede_cozmo(cli).rx_recente
    cli.conn.recv_thread.received_frames = 0
    assert not conexao.status_rede_cozmo(cli).rx_recente
    cli.conn.recv_thread.received_frames += 100
    assert conexao.status_rede_cozmo(cli).rx_recente
    outro = _cliente()
    assert not conexao.status_rede_cozmo(outro).rx_recente


def test_rota_errada_nao_envia_ping(ambiente):
    _, _, pendentes, rota, ping = ambiente
    rota.return_value = False
    assert conexao.status_rede_cozmo().online is None
    pendentes.pop()()
    s = conexao.status_rede_cozmo()
    assert s.online is False and s.rota_ap is False and s.ping_wifi is None
    ping.assert_not_called()


def test_mudanca_wifi_invalida_sonda_em_voo_e_impede_nova_durante_script(ambiente):
    cache, _, pendentes, _, _ = ambiente
    conexao.status_rede_cozmo()
    assert len(pendentes) == 1
    cache.iniciar_mudanca_wifi()
    pendentes.pop()()  # resultado antigo não pode ser publicado
    s = conexao.status_rede_cozmo()
    assert s.online is None and not s.sondando and not pendentes
    cache.terminar_mudanca_wifi()
    assert conexao.status_rede_cozmo().online is None
    assert len(pendentes) == 1
    pendentes.pop()()
    assert conexao.status_rede_cozmo().online is True


def test_mudanca_perfil_observada_invalida_cache(ambiente):
    cache, _, pendentes, _, _ = ambiente
    cache.observar_wifi("100 (connected)", "DEMO")
    conexao.status_rede_cozmo()
    pendentes.pop()()
    assert conexao.status_rede_cozmo().online is True
    cache.observar_wifi("30 (disconnected)", "")
    assert conexao.status_rede_cozmo().online is None


def test_forcado_publica_cache_e_resposta_antiga_nao_sobrescreve(ambiente):
    _, _, pendentes, _, ping = ambiente
    conexao.status_rede_cozmo()
    assert conexao.cozmo_alcanavel() is True
    ping.return_value = False
    pendentes.pop()()
    assert conexao.status_rede_cozmo().online is True
    assert conexao.cozmo_alcanavel() is False
    assert conexao.status_rede_cozmo().online is False


def test_diagnostico_e_medidor_nao_chamam_check_forcado(ambiente, monkeypatch):
    _, _, pendentes, _, _ = ambiente
    proibido = Mock(side_effect=AssertionError("check síncrono em tick"))
    monkeypatch.setattr(conexao, "cozmo_alcanavel", proibido)
    cli = _cliente()
    d = conexao.diagnostico(cli)
    assert d["rede_online"] is None
    assert d["ping_wifi"] is None
    cli.conn.recv_thread.received_frames += 10
    assert conexao.diagnostico(cli)["rede_online"] is True
    conexao.MedidorUdp().amostra(cli)
    assert len(pendentes) == 1
    proibido.assert_not_called()


def test_rx_explicito_nao_dispara_sonda(ambiente):
    _, _, pendentes, rota, ping = ambiente
    assert conexao.status_rede_cozmo(rx_recente=True).online is True
    assert pendentes == []
    rota.assert_not_called()
    ping.assert_not_called()


def test_worker_real_nao_bloqueia_chamador(monkeypatch):
    import threading
    import time

    cache = conexao._CacheRedeCozmo()
    monkeypatch.setattr(conexao, "_cache_rede_cozmo", cache)
    iniciou = threading.Event()
    liberar = threading.Event()
    mock_rota = Mock(return_value=True)
    monkeypatch.setattr(conexao, "cozmo_rota_ap", mock_rota)

    def ping_lento():
        iniciou.set()
        assert liberar.wait(2.0)
        return True

    monkeypatch.setattr(conexao, "_ping_rota_confirmada", ping_lento)
    monkeypatch.setattr(
        conexao.subprocess, "run", Mock(side_effect=AssertionError("I/O real proibido"))
    )
    try:
        s = conexao.status_rede_cozmo()
        assert s.online is None and s.sondando
        assert iniciou.wait(1.0)
        for _ in range(100):
            assert conexao.status_rede_cozmo().online is None
        assert not liberar.is_set()
        mock_rota.assert_called_once()
    finally:
        liberar.set()
        # Aguarda o worker mockado terminar antes de restaurar patches.
        fim = time.monotonic() + 2.0
        while conexao.status_rede_cozmo().sondando and time.monotonic() < fim:
            time.sleep(0.005)
    assert conexao.status_rede_cozmo().online is True


def test_ping_forcado_repete_timeout_sem_rota_duplicada(monkeypatch):
    import subprocess

    monkeypatch.setattr(conexao, "_cache_rede_cozmo", conexao._CacheRedeCozmo())
    monkeypatch.setenv("COZMO_PING_TIMEOUT_S", "4")
    mock_rota = Mock(return_value=True)
    monkeypatch.setattr(conexao, "cozmo_rota_ap", mock_rota)
    run = Mock(side_effect=[
        subprocess.TimeoutExpired(cmd=["ping"], timeout=5.5),
        SimpleNamespace(returncode=0),
    ])
    monkeypatch.setattr(conexao.subprocess, "run", run)
    assert conexao.cozmo_alcanavel() is True
    mock_rota.assert_called_once()
    assert run.call_count == 2
    assert all(c.kwargs["timeout"] == 5.5 for c in run.call_args_list)
    assert conexao.status_rede_cozmo().online is True
