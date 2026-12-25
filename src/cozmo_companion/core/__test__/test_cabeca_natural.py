"""Postura real na base, sono e gestos sem rodas, sem cliente/rádio real."""
import math
from types import SimpleNamespace
from unittest.mock import Mock
from cozmo_companion.core import alive
from cozmo_companion.core.alive import VivoNaBase
from cozmo_companion.display import rosto

def test_ciclo_cabeca_postura_cochilo_e_despertar(monkeypatch):
    clock = SimpleNamespace(s=100.0)
    monkeypatch.setattr(alive.time, "monotonic", lambda: clock.s)
    cli = Mock()
    cli.head_angle.radians = math.radians(-25)
    v = VivoNaBase()
    budget = Mock(return_value=True)
    v.tick_cabeca_base(cli, noite=True, reservar=budget)
    centro = cli.set_head_angle.call_args.args[0]
    assert centro > 0.1
    cli.head_angle.radians = centro
    clock.s += 1
    v.tick_cabeca_base(cli, noite=True, reservar=budget)
    assert cli.set_head_angle.call_count == 1
    clock.s += 60
    v.tick_cabeca_base(cli, noite=True, dormindo=True, reservar=budget)
    descanso = cli.set_head_angle.call_args.args[0]
    assert math.isclose(descanso, math.radians(-12))
    cli.head_angle.radians = descanso
    clock.s += 120
    v.tick_cabeca_base(cli, noite=True, dormindo=True, reservar=budget)
    assert cli.set_head_angle.call_count == 2
    v.tick_cabeca_base(cli, noite=True, reservar=budget)
    assert cli.set_head_angle.call_count == 3
    assert cli.set_head_angle.call_args.args[0] == centro
    assert not cli.drive_wheels.called and not cli.set_lift_height.called
    assert budget.call_count == 3

def test_gestos_esparsos_retorno_e_orcamento(monkeypatch):
    clock = SimpleNamespace(s=100.)
    monkeypatch.setattr(alive.time, "monotonic", lambda: clock.s)
    cli = Mock()
    centro = alive.angulo_cabeca_neutro()
    cli.head_angle.radians = centro
    v = VivoNaBase()
    v.tick_cabeca_base(cli)
    clock.s += 100
    v.tick_cabeca_base(cli, permitido=False)
    v.tick_cabeca_base(cli, reservar=lambda: False)
    cli.set_head_angle.assert_not_called()
    v.tick_cabeca_base(cli)
    alvo = cli.set_head_angle.call_args.args[0]
    assert math.radians(5.9) <= abs(alvo-centro) <= math.radians(11.1)
    cli.head_angle.radians = alvo
    clock.s += 10
    v.tick_cabeca_base(cli)
    assert cli.set_head_angle.call_count == 2
    assert cli.set_head_angle.call_args.args[0] == centro
    assert not cli.drive_wheels.called and not cli.set_lift_height.called

def test_olhos_noturnos_nao_voltam_a_loop_diurno():
    rosto._reset_estado_para_teste()
    v = rosto.OlhosKeeper()
    try:
        imagens = [v.proximo(noite=True) for _ in range(80)]
        assert all(p is not None for p in imagens)
        assert v.gestos >= 3
        assert len({bytes(p.image) for p in imagens}) >= 4
        fechado = [v.proximo(noite=True,dormindo=True) for _ in range(16)]
        assert len({bytes(p.image) for p in fechado}) == 2
    finally:
        rosto._reset_estado_para_teste()
