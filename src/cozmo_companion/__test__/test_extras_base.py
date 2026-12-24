from types import SimpleNamespace
from unittest.mock import Mock

from cozmo_companion.display.extras_base import CartoesBase
from cozmo_companion.display.icones import quadros_icone, tipo_icone
from cozmo_companion.notifications.core.handler import aplicar_notificacao
from cozmo_companion.notifications.core.listener import Notificacao
from cozmo_companion.weather.bage import Clima
from cozmo_companion.weather.visor import VisorClima


def test_cartao_prioritario_preempta_e_expira():
    c = CartoesBase()
    assert c.pedir(("a", "b"), "clima", 0)
    assert not c.pedir(("x",), "outro", 0)
    assert c.pedir(("n", "m"), "icone", 1, prioridade=3)
    assert c.retirar(2) == ("n", "icone")
    assert c.retirar(8) == (None, None)


def test_icones_diferentes_e_com_movimento():
    wa = quadros_icone(tipo_icone("WhatsApp", ""))
    em = quadros_icone(tipo_icone("Thunderbird", ""))
    assert wa[0].image != wa[1].image
    assert wa[0].image != em[0].image
    assert tipo_icone("Sem app", "") == "sino"


def test_notif_enfileira_apenas_icone_e_nao_acorda(monkeypatch):
    monkeypatch.setenv("NOTIF_ENABLED", "1")
    monkeypatch.setenv("COZMO_NOTIF_ICONE", "1")
    vida = SimpleNamespace(dormindo=False, em_sono=False, despertar=Mock())
    c = CartoesBase()
    host = SimpleNamespace(cli=SimpleNamespace(_cozmo_cartoes_base=c), _vida=vida,
                           _fila=SimpleNamespace(ocupada=False), _ultima_notif=0,
                           _falando=False, _llm_ocupado=False, _modo_udp_leve=False,
                           _na_base_efetivo=lambda: True)
    notif = Notificacao("WhatsApp", "", "não mostrar", "texto privado")
    assert aplicar_notificacao(host, notif, carregando=False, preso_na_base=True)
    import time
    assert c.retirar(time.monotonic())[1] == "ícone telefone"
    vida.despertar.assert_not_called()
    assert host._ultima_notif_titulo == ""


def test_clima_histerese_toque_e_cache_vencido(monkeypatch):
    monkeypatch.setattr("cozmo_companion.weather.visor.time.time", lambda: 10_000)
    v = VisorClima(None)
    v.resultado = Clima(29, 10_000, 30)
    assert v.aviso(10) == "Bagé 29°C"
    v.exibido(10, "Bagé 29°C")
    assert v.toque() is None
    assert v.toque() == "Bagé 29°C"
    v.resultado = Clima(29, 10_000, 45)
    assert v.aviso(100) is None
    v.resultado = Clima(29, 10_000, 64)
    assert v.aviso(200) == "Chuva 3h: 64%"
    v.exibido(200, "Chuva 3h: 64%")
    v.resultado = Clima(29, 10_000, 30)
    assert v.aviso(201) is None
    assert v.aviso(2000) == "Chuva diminuiu"
    v.resultado = Clima(22, 7000, 80)
    assert v.texto() is None


def test_carinho_tem_prioridade_e_nao_vira_cartao_de_clima(monkeypatch):
    from cozmo_companion.core.companion import Companion

    monkeypatch.setenv("CARINHO_COOLDOWN_S", "6")
    monkeypatch.setenv("CARINHO_BURST_GAP_S", "6")
    monkeypatch.setattr("cozmo_companion.core.charger.carga_prioritaria", lambda: False)
    monkeypatch.setattr("cozmo_companion.core.motor_cozmo.olhos_keeper_ativo", lambda: True)
    monkeypatch.setattr("cozmo_companion.core.motor_cozmo.cartoes_base_disponiveis", lambda _cli: True)
    monkeypatch.setattr("cozmo_companion.weather.visor.time.time", lambda: 10000)
    agora = [50]
    monkeypatch.setattr("cozmo_companion.core.companion.time.monotonic", lambda: agora[0])
    c = Companion.__new__(Companion)
    c._vida = SimpleNamespace(dormindo=False, registrar_interacao=Mock())
    c._detector_escuro = Mock()
    c._carinho = Mock()
    c._na_base_efetivo = lambda: True
    c._periodo_quieto_ativo = c._pos_tts_ativo = lambda: False
    c._falando = False
    c._ultimo_carinho = 0
    c._clima_no_oled = True
    c._visor_clima = VisorClima(None)
    c._visor_clima.resultado = Clima(29, 10000)
    c.cli = SimpleNamespace(_cozmo_cartoes_base=CartoesBase())
    reacao = Mock()
    monkeypatch.setattr("cozmo_companion.display.rosto.solicitar_reacao_visual", reacao)
    c._ao_carinho_cabeca()
    assert reacao.call_args.args[0].startswith("pet_")
    assert c.cli._cozmo_cartoes_base.retirar(50) == (None, None)
    agora[0] = 51
    c._ao_carinho_cabeca()
    assert reacao.call_count == 1
    agora[0] = 57
    c._ao_carinho_cabeca()
    assert reacao.call_count == 2
    assert c.cli._cozmo_cartoes_base.retirar(57) == (None, None)
    assert reacao.call_args_list[0].args[0] != reacao.call_args_list[1].args[0]
