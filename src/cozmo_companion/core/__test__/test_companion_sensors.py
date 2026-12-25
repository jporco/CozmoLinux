from types import SimpleNamespace
from unittest.mock import Mock
import time
from cozmo_companion.core.sensory_reactions import SacudidaIMU, RepousoBase, rodas_realmente_movendo
from cozmo_companion.core.motors import MotorWatchdog
from cozmo_companion.core.mesa import SensoresMesa
from cozmo_companion.core.state import HardwareSnapshot, decide_state
from cozmo_companion.weather.visor import VisorClima
from cozmo_companion.weather.bage import Clima
from cozmo_companion.core.companion import Companion
from cozmo_companion.core.sensory_reactions import SensorReaction

def test_flag_falso_nao_interrompe_repouso_ou_cabeca():
    cli=SimpleNamespace(robot_moving=True, robot_picked_up=False,
                        left_wheel_speed=SimpleNamespace(mmps=0),
                        right_wheel_speed=SimpleNamespace(mmps=0), stop_all_motors=Mock())
    assert not rodas_realmente_movendo(cli)
    MotorWatchdog().tick(cli, na_base=True, movimento_permitido=False, rosto_procedural=True)
    cli.stop_all_motors.assert_not_called()
    cli.left_wheel_speed.mmps=12
    MotorWatchdog().tick(cli, na_base=True, movimento_permitido=False, rosto_procedural=True)
    cli.stop_all_motors.assert_called_once()

def test_repouso_tolera_contato_breve_mas_nao_levantamento():
    r=RepousoBase()
    assert r.em_repouso(contato=True,picked=False,movendo=False,agora=10)
    assert r.em_repouso(contato=False,picked=False,movendo=False,agora=11)
    assert not r.em_repouso(contato=False,picked=False,movendo=False,agora=12)
    assert not r.em_repouso(contato=True,picked=True,movendo=False,agora=13)
    assert not r.em_repouso(contato=True,picked=False,movendo=True,agora=14)
    assert r.em_repouso(contato=False,picked=False,movendo=False,agora=100,modo_base=True)
    assert not r.em_repouso(contato=False,picked=True,movendo=False,agora=101,modo_base=True)

def test_shake_oscila_e_nao_repete_um_gesto(monkeypatch):
    monkeypatch.setenv("COZMO_SHAKE_IMU_MM_S2","850")
    d=SacudidaIMU()
    for i,x in enumerate((0,1500,0,1500,0,1500,0)):
        d.amostrar((x,0,9800),picked=True,agora=10+i*.12)
    assert d.consumir() and not d.consumir()
    for i,x in enumerate((0,1500,0,1500,0,1500,0)):
        d.amostrar((x,0,9800),picked=True,agora=11+i*.12)
    assert not d.consumir()
    for i,x in enumerate((0,1500,0,1500,0,1500,0)):
        d.amostrar((x,0,9800),picked=True,agora=15+i*.12)
    assert d.consumir()

def test_shake_ignora_toque_ou_ausencia_de_pickup():
    d=SacudidaIMU()
    for i,x in enumerate((0,1800,0,0,0,0)):
        d.amostrar((x,0,9800),picked=True,agora=10+i*.1)
    assert not d.consumir()
    for i,x in enumerate((0,1500,0,1500,0,1500)):
        d.amostrar((x,0,9800),picked=False,agora=20+i*.12)
    assert not d.consumir()

def test_gesto_cicla_um_cartao_por_sacudida():
    c=Companion.__new__(Companion)
    c._base=SimpleNamespace(mesa_escolhida=False)
    c._vida=Mock()
    c.cli=Mock()
    c._cartao_gesto_pendente=None
    c._proximo_cartao_gesto=0
    c._visor_clima=VisorClima(Mock())
    c._visor_clima.atualizar=Mock()
    c._visor_clima.resultado=Clima(24.3,time.time(),70,61)
    c._gov=SimpleNamespace(ultimo_rx_ok=True)
    c._falando=False
    c._fila=SimpleNamespace(livre=True)
    c._cartao_clima_base=Mock(return_value=True)
    for n,expected in enumerate((None,"24°C","Chuva 70%",None)):
        c._pedir_cartao_gesto(10+n*3)
        c._tick_cartao_gesto(10+n*3)
        texto=c._cartao_clima_base.call_args.args[0]
        if expected is not None:
            assert texto==expected
        else:
            assert len(texto)==5 and ":" in texto
        assert c._proximo_cartao_gesto==(n+1)%3

def test_sacudida_modo_livre_nao_abre_cartao():
    c=Companion.__new__(Companion)
    c._base=SimpleNamespace(mesa_escolhida=True)
    c._pedir_cartao_gesto=Mock()
    c._on_motion_reaction(SensorReaction.SHAKE)
    assert c._shake_livre_ate>time.monotonic()
    c._pedir_cartao_gesto.assert_not_called()

def test_cliff_canal_real_e_amostra_fresca(monkeypatch):
    monkeypatch.setenv("COZMO_CLIFF_CHANNELS","0")
    s=SensoresMesa.__new__(SensoresMesa)
    s.cli=SimpleNamespace(robot_status=0)
    s._segura=SimpleNamespace(movimento_travado=lambda _:False)
    s._baseline=[850,0,0,0]
    s.cliff=[850,0,0,0]
    s._ultima_amostra=time.monotonic()
    assert s.chao_observado
    s.cliff=[0,0,0,0]
    assert s.perigo_borda() and not s.chao_observado
    s.cliff=[850,0,0,0]; s._ultima_amostra-=2
    assert not s.chao_observado

def test_orientacao_e_bateria_nao_alteram_modo_mas_travam_motores():
    for flags in ({"upright":False},{"battery_ok":False}):
        s=decide_state(HardwareSnapshot(False,True,False,False,False,False,False,True,**flags))
        assert s.free_armed and not s.movement_allowed and not s.wheels_allowed
