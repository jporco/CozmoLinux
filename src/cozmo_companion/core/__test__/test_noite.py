"""Testa a política noturna sem cliente real, TX, som ou relógio real."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cozmo_companion.core import noite, vida
from cozmo_companion.core.noite import ConfigNoite, dentro_da_janela
from cozmo_companion.core.vida import CicloVida, Fase


@pytest.fixture
def cenario(monkeypatch):
    ambiente = {
        "COZMO_NOITE": "1",
        "COZMO_NOITE_INICIO": "22:00",
        "COZMO_NOITE_FIM": "07:00",
        "COZMO_NOITE_ESPERA_MIN_S": "15",
        "COZMO_NOITE_ESPERA_MAX_S": "15",
        "COZMO_NOITE_SONO_MIN_S": "360",
        "COZMO_NOITE_SONO_MAX_S": "360",
        "COZMO_NOITE_ACORDADO_MIN_S": "60",
        "COZMO_NOITE_ACORDADO_MAX_S": "60",
        "COZMO_NOITE_RONCO_MIN_S": "120",
        "COZMO_NOITE_RONCO_MAX_S": "120",
        "COZMO_NOITE_RONCO": "1",
        "COZMO_SLEEP_INTERVAL_MIN": "",
        "COZMO_SONO_NA_BASE": "0",
    }
    for key, value in ambiente.items():
        monkeypatch.setenv(key, value)
    relogio = SimpleNamespace(s=100.0, minuto=22*60)
    monkeypatch.setattr(vida.time, "monotonic", lambda: relogio.s)
    monkeypatch.setattr(noite, "minuto_local", lambda: relogio.minuto)
    monkeypatch.setattr(vida, "SONO_AUTO", False)

    motor = MagicMock()
    motor.modo_sono_oled_ativo.return_value = False
    motor.sono_oled_texto_ativo.return_value = False
    monkeypatch.setattr(vida, "_motor", motor)
    cli = MagicMock()
    face = MagicMock()
    face.ativo = False
    face.buscando = False
    tela = MagicMock()
    tocar = MagicMock()
    ciclo = CicloVida(tela, face, tocar)

    def tick(**kwargs):
        valores = dict(na_base=True, preso_na_base=True, falando=False,
                       pode_animar=False, pode_camera=False,
                       pode_cochilar=True, movendo=False)
        valores.update(kwargs)
        ciclo.tick(cli, **valores)

    def dormir():
        tick()
        relogio.s += 16
        tick()
        assert ciclo.sono_noturno_ativo

    return SimpleNamespace(ciclo=ciclo, cli=cli, relogio=relogio, motor=motor,
                           tela=tela, tocar=tocar, face=face,
                           tick=tick, dormir=dormir)


@pytest.mark.parametrize("minuto,esperado", [
    (21*60+59, False), (22*60, True), (23*60+59, True),
    (0, True), (6*60+59, True), (7*60, False),
])
def test_horarios(minuto, esperado):
    assert dentro_da_janela(minuto, 22*60, 7*60) is esperado


def test_horario_nao_cruza_meia_noite_e_igual():
    assert dentro_da_janela(12*60, 11*60, 13*60)
    assert not dentro_da_janela(13*60, 11*60, 13*60)
    assert not dentro_da_janela(0, 11*60, 11*60)


def test_config_horario_invalido_desativa(monkeypatch):
    monkeypatch.setenv("COZMO_NOITE", "1")
    monkeypatch.setenv("COZMO_NOITE_INICIO", "25:55")
    cfg = ConfigNoite.carregar()
    assert not cfg.habilitada
    assert not cfg.ativa(0)


def test_entrada_invalida_usa_intervalo_padrao(monkeypatch):
    monkeypatch.setenv("COZMO_NOITE_ESPERA_MIN_S", "nan")
    monkeypatch.setenv("COZMO_NOITE_ESPERA_MAX_S", "-10")
    cfg = ConfigNoite.carregar()
    assert cfg.entrada == (45.0, 45.0)


def test_politica_independente_sono_auto_e_motor(cenario):
    c = cenario
    c.dormir()
    assert c.ciclo.fase is Fase.DORMINDO
    assert c.cli._cozmo_noite_ativa is True
    assert c.cli._cozmo_noite_dormindo is True
    assert c.cli._cozmo_noite_ronco_ate == 0.0
    assert {x[0] for x in c.motor.method_calls} <= {
        "modo_sono_oled_ativo", "sono_oled_texto_ativo"
    }
    c.cli.conn.send.assert_not_called()
    c.cli.play_anim_group.assert_not_called()
    c.cli.cancel_anim.assert_not_called()
    c.tela.escurecer.assert_not_called()
    c.tocar.assert_not_called()
    c.face.desligar.assert_not_called()


@pytest.mark.parametrize("kwargs", [
    {"na_base": False}, {"preso_na_base": False},
    {"movendo": True}, {"pode_cochilar": False}, {"falando": True},
])
def test_nao_adormece_sem_seguranca(cenario, kwargs):
    c = cenario
    c.tick(**kwargs)
    c.relogio.s += 3600
    c.tick(**kwargs)
    assert not c.ciclo.sono_noturno_ativo
    assert c.cli._cozmo_noite_dormindo is False


def test_sem_cochilo_se_camera_ativa(cenario):
    c = cenario
    c.face.ativo = True
    c.tick()
    c.relogio.s += 200
    c.tick()
    assert not c.ciclo.sono_noturno_ativo


def test_ronco_esparso_e_janela_monotonica(cenario):
    c = cenario
    c.dormir()
    c.relogio.s += 119
    c.tick()
    assert c.cli._cozmo_noite_ronco_ate == 0.0
    c.relogio.s += 1
    c.tick()
    assert c.cli._cozmo_noite_ronco_ate == c.relogio.s + 5
    c.cli._cozmo_noite_ronco_ate = 0.0  # simula keeper consumindo
    c.relogio.s += 2
    c.tick()
    assert c.cli._cozmo_noite_ronco_ate == 0.0
    c.cli.conn.send.assert_not_called()


def test_ronco_nao_enfileira_quando_gate_ocupado(cenario):
    c = cenario
    c.dormir()
    c.relogio.s += 120
    c.tick(pode_cochilar=False)
    assert c.cli._cozmo_noite_ronco_ate == 0.0
    c.relogio.s += 1
    c.tick()
    assert c.cli._cozmo_noite_ronco_ate == 0.0


def test_despertar_natural_e_reentrada(cenario):
    c = cenario
    c.dormir()
    c.relogio.s += 360
    c.tick()
    assert not c.ciclo.sono_noturno_ativo
    assert c.ciclo.noite_ativa
    assert c.cli._cozmo_noite_dormindo is False
    c.relogio.s += 59
    c.tick()
    assert not c.ciclo.sono_noturno_ativo
    c.relogio.s += 1
    c.tick()
    assert c.ciclo.sono_noturno_ativo


def test_toque_acorda_sem_animacao_pesada_e_segura_hold(cenario):
    c = cenario
    c.dormir()
    c.relogio.s += 120
    c.tick()
    assert c.ciclo.acordar_por_toque(c.cli)
    assert not c.ciclo.sono_noturno_ativo
    assert c.cli._cozmo_noite_ronco_ate == 0.0
    c.relogio.s += 61
    c.tick()
    assert not c.ciclo.sono_noturno_ativo
    c.cli.cancel_anim.assert_not_called()
    c.tocar.assert_not_called()
    c.motor.religar_oled_acordado_base.assert_not_called()
    c.motor.entrar_sono_base_oled.assert_not_called()


def test_voz_acorda_sem_camera_e_hold(cenario):
    c = cenario
    c.dormir()
    c.tick(falando=True)
    assert not c.ciclo.sono_noturno_ativo
    assert c.ciclo._interacao_ate >= c.relogio.s + vida.AWAKE_APOS_DESPERTAR
    c.face.iniciar_busca.assert_not_called()
    c.cli.cancel_anim.assert_not_called()


def test_interacao_sem_cli_ainda_desperta_noturno(cenario):
    c = cenario
    c.dormir()
    c.ciclo.registrar_interacao(90)
    assert not c.ciclo.sono_noturno_ativo
    assert c.cli._cozmo_noite_dormindo is False


@pytest.mark.parametrize("kwargs", [
    {"na_base": False}, {"preso_na_base": False}, {"movendo": True},
])
def test_perde_trava_ou_movimento_durante_sono(cenario, kwargs):
    c = cenario
    c.dormir()
    c.tick(**kwargs)
    assert c.ciclo.fase is Fase.ACORDADO
    assert not c.ciclo.sono_noturno_ativo
    assert c.cli._cozmo_noite_ronco_ate == 0.0


def test_manha_libera_fase_e_mantem_motor_estavel(cenario):
    c = cenario
    c.dormir()
    c.relogio.minuto = 7*60
    c.tick()
    assert c.ciclo.fase is Fase.ACORDADO
    assert not c.ciclo.noite_ativa
    assert not c.cli._cozmo_noite_ativa
    assert c.cli._cozmo_noite_dormindo is False
    c.motor.religar_oled_acordado_base.assert_not_called()
    c.motor.entrar_sono_base_oled.assert_not_called()


def test_transicao_sono_legado_limpa_flags_sem_handshake(cenario):
    c = cenario
    c.ciclo.fase = Fase.DORMINDO
    c.motor.modo_sono_oled_ativo.return_value = True
    c.motor.sono_oled_texto_ativo.return_value = True
    c.tick()
    assert c.ciclo.fase is Fase.ACORDADO
    assert c.cli._cozmo_noite_retomar_keeper is True
    c.motor.definir_modo_sono_oled.assert_called_once_with(False)
    c.motor.desativar_sono_oled_texto.assert_called_once()
    c.motor.religar_oled_acordado_base.assert_not_called()
    c.motor.entrar_sono_base_oled.assert_not_called()
    c.motor._handshake_oled_base.assert_not_called()
    c.cli.cancel_anim.assert_not_called()


def test_solicitacao_manual_noturna_nunca_cai_no_ppclip(cenario):
    c = cenario
    # Antes de qualquer tick com confirmação de topo/base, pedido é ignorado.
    c.ciclo.cochilar(c.cli)
    assert not c.ciclo.sono_noturno_ativo
    c.tick()
    c.ciclo.cochilar(c.cli)
    assert c.ciclo.sono_noturno_ativo
    c.motor.entrar_sono_base_oled.assert_not_called()
    c.ciclo.cochilar(c.cli)
    c.motor.manter_sono_ppclip.assert_not_called()


def test_pedido_sono_nao_interrompe_hold_do_toque(cenario):
    c = cenario
    c.dormir()
    c.ciclo.acordar_por_toque(c.cli)
    c.ciclo.cochilar(c.cli)
    assert not c.ciclo.sono_noturno_ativo


def test_gate_fecha_janela_ronco_pendente(cenario):
    c = cenario
    c.dormir()
    c.relogio.s += 120
    c.tick()
    assert c.cli._cozmo_noite_ronco_ate > c.relogio.s
    c.tick(pode_cochilar=False)
    assert c.cli._cozmo_noite_ronco_ate == 0.0
