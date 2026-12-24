from types import SimpleNamespace
from unittest.mock import Mock, patch

from cozmo_companion.display.ankiface import VitrineAnki
from cozmo_companion.core.cozmo01_recovery import RecuperadorCozmo01
from cozmo_companion.core.governador import FaseLink, TickGovernador


def test_expressao_ocupa_uma_vaga_por_tick_sem_repetir_o_grupo():
    frames = [SimpleNamespace(image=bytes([i])) for i in (1, 1, 2, 3, 4, 5)]
    load = Mock(return_value=frames)
    vitrine = VitrineAnki(load, agora=0, grupos=("pisca", "surpresa"))
    assert vitrine.proximo(11, livre=True) is None
    assert [vitrine.proximo(i, livre=True).image for i in (12, 14, 16)] == [
        bytes([i]) for i in (1, 3, 5)
    ]
    assert vitrine.proximo(37, livre=True) is None
    assert vitrine.proximo(38, livre=True) is frames[0]
    assert vitrine.grupo == "surpresa"
    assert [c.args[0] for c in load.call_args_list] == ["pisca", "surpresa"]
    assert vitrine.proximo(65, livre=True) is frames[3]
    assert vitrine.proximo(66, livre=True) is frames[-1]
    assert vitrine.proximo(67, livre=True) is frames[0]
    assert load.call_count == 2


def test_queda_do_link_descarta_expressao_em_andamento():
    frames = [SimpleNamespace(image=b"a"), SimpleNamespace(image=b"b")]
    vitrine = VitrineAnki(Mock(return_value=frames), agora=0, grupos=("pisca", "surpresa"))
    assert vitrine.proximo(12, livre=True) is frames[0]
    assert vitrine.proximo(13, livre=False) is None
    assert vitrine.proximo(14, livre=True) is None
    assert vitrine.proximo(38, livre=True) is frames[0]
    assert vitrine.grupo == "surpresa"


def test_base_estavel_com_rx_usa_recuperacao_leve():
    rec = RecuperadorCozmo01()
    medidor = Mock()
    medidor.amostra.return_value = (0, 220, 0.0)
    g = TickGovernador(FaseLink.AMARELO, True, False, True, True, False, False, 0., 0.)
    with (
        patch("cozmo_companion.core.cozmo01_recovery.cozmo_alcanavel", return_value=True),
        patch("cozmo_companion.core.motor_cozmo.base_oled_stable_only", return_value=True),
        patch("cozmo_companion.core.motor_cozmo.rx_link_ok", return_value=True),
        patch("cozmo_companion.core.motor_cozmo.keeper_base_ativo", return_value=True),
        patch("cozmo_companion.core.motor_cozmo.oled_frame_recente", return_value=True),
        patch("cozmo_companion.core.motor_cozmo.cortar_flood_udp_base") as leve,
        patch("cozmo_companion.core.motor_cozmo.recuperar_cozmo01_auto") as pesada,
    ):
        r = rec.tick_base(
            Mock(), g, Mock(), medidor, busy=False, quieto=False, na_base=True,
            ultimo_reconnect_udp=0., reconnect_udp=Mock(), recuperar_inplace=Mock(),
        )
        assert r.in_place and not r.reset_udp
        leve.assert_called_once()
        pesada.assert_not_called()
