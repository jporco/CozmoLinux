"""Reações e sono OLED: dados sintéticos, nenhuma conexão ou síntese de áudio."""

from types import SimpleNamespace
from unittest.mock import Mock

from cozmo_companion.display import rosto
from cozmo_companion.core.head_touch import HeadPetDetector


def test_repertorio_nao_repete_e_separa_despertar():
    rosto._reset_estado_para_teste(2)
    for acordando, prefixo in ((False, 'pet_'), (True, 'wake_')):
        nomes = [rosto.escolher_reacao_carinho(acordando=acordando) for _ in range(30)]
        assert all(nome.startswith(prefixo) for nome in nomes)
        assert len(set(nomes)) >= 4
        for i, nome in enumerate(nomes):
            assert nome not in nomes[max(0, i-2):i]


def test_rosto_dormindo_preserva_oled_e_despertar_variado():
    rosto._reset_estado_para_teste(3)
    olho = rosto.OlhosKeeper()
    imagens = [olho.proximo(dormindo=True, noite=True).image for _ in range(12)]
    assert all(len(im) > 8 for im in imagens)
    assert len(set(imagens)) > 1
    assert olho.gestos == 0
    rosto.solicitar_reacao_visual('wake_surpresa', frames=4)
    pkt = olho.proximo(noite=True)
    assert olho.reacao_inicio and olho.reacao_atual == 'wake_surpresa'
    assert pkt.image == rosto._pose_keeper('blink', 0, 0)
    assert rosto.som_da_reacao(olho.reacao_atual) in rosto._PET_SONS['wake_surpresa']
    olho.proximo(noite=True)
    assert not olho.reacao_inicio


def test_durante_sono_na_base_so_cabeca_desperta_se_head_only(monkeypatch):
    monkeypatch.setenv('CARINHO_BASE_HEAD_ONLY','1')
    t = [100.0]
    monkeypatch.setattr('cozmo_companion.core.head_touch.time.monotonic', lambda: t[0])
    cb = Mock()
    det = HeadPetDetector(cb)
    cli = SimpleNamespace(robot_picked_up=False, robot_status=0,
        head_angle=SimpleNamespace(radians=.2), accel=SimpleNamespace(x=0,y=0,z=9.8))
    det.update(cli, preso_na_base=True, em_sono=True)
    t[0] += .25
    cli.accel.x = 5.0
    det.update(cli, preso_na_base=True, em_sono=True)
    cb.assert_not_called()
    t[0] += .25
    cli.head_angle.radians = .24
    det.update(cli, preso_na_base=True, em_sono=True)
    cb.assert_called_once()


def test_carinho_ignora_movimentos_proprios_e_detecta_gesto_posterior(monkeypatch):
    monkeypatch.setenv("CARINHO_BASE_HEAD_ONLY", "1")
    monkeypatch.setenv("CARINHO_BASE_AND", "0")
    monkeypatch.setenv("CARINHO_BASE_ANG_MULT", "0.85")
    t = [100.0]
    monkeypatch.setattr('cozmo_companion.core.head_touch.time.monotonic', lambda: t[0])
    cb = Mock()
    det = HeadPetDetector(cb)
    cli = SimpleNamespace(robot_picked_up=False, robot_status=0,
        head_angle=SimpleNamespace(radians=.2), accel=SimpleNamespace(x=0,y=0,z=9.8))
    det.update(cli, preso_na_base=True)
    t[0] += .25
    cli.head_angle.radians = .30
    det.update(cli, preso_na_base=True, cabeca_externa=True)
    cb.assert_not_called()
    for pos in (.32, .36):
        t[0] += .25
        cli.head_angle.radians = pos
        det.update(cli, preso_na_base=True)
    cb.assert_called_once()


def test_keeper_prioriza_reacao_e_envia_som_original_sem_motores(monkeypatch):
    from cozmo_companion.core import motor_cozmo as motor
    from cozmo_companion.display import extras_base
    import pycozmo

    rosto._reset_estado_para_teste(4)
    original = Mock()
    som = pycozmo.protocol_encoder.OutputAudio(samples=bytes([1]) * 744)
    carregar = Mock(return_value=(som,))
    send, oled = Mock(), Mock()
    cli = SimpleNamespace(
        anim_controller=SimpleNamespace(thread=None, playing_audio=False, playing_animation=False),
        conn=SimpleNamespace(send=send),
        animation_groups={"CodeLabHappy": None}, _cozmo_som_ambiente_livre=True,
        _cozmo_som_noturno_livre=True, _cozmo_noite_ativa=False, _cozmo_noite_dormindo=False,
    )
    monkeypatch.setenv("COZMO_BASE_STABLE_OLED", "1")
    monkeypatch.setenv("COZMO_BASE_OLHOS_ANKI", "1")
    monkeypatch.setenv("COZMO_BASE_SOM_ANKI", "1")
    for name in ("_base_oled_animado_desativado","_base_oled_ppclip_em_backoff",
                 "_keeper_pausa_anim_audio","_keeper_segura_tx_backpressure",
                 "modo_sono_oled_ativo","base_oled_loop_segurado","_display_keeper_cancelado"):
        monkeypatch.setattr(motor, name, lambda *_: False)
    monkeypatch.setattr(motor, "_sono_oled_texto_ativo", False)
    monkeypatch.setattr(motor, "_oled_fase_aplicada", "verde")
    monkeypatch.setattr(motor, "_oled_tx_permitido", lambda *_: True)
    monkeypatch.setattr(motor, "rx_link_ok", lambda: True)
    monkeypatch.setattr(motor, "_frames_clip_oled", lambda *_: (original,))
    monkeypatch.setattr(motor, "_handshake_frame_oled", Mock())
    monkeypatch.setattr(motor, "enviar_oled", oled)
    monkeypatch.setattr("cozmo_companion.core.charger.na_base_oled", lambda *_: True)
    monkeypatch.setattr(extras_base, "som_original", carregar)
    espera = Mock(side_effect=[False, True])  # áudio e tick do keeper
    monkeypatch.setattr(motor._display_stop, "wait", espera)
    rosto.solicitar_reacao_visual("pet_feliz", frames=5)
    motor._loop_display_clip_keeper(cli, "IdleOnCharger", .8, 0)
    assert carregar.call_count == 1
    assert carregar.call_args.args[0] in rosto._PET_SONS["pet_feliz"]
    assert carregar.call_args.args[1] == .48
    send.assert_called_once_with(som)
    assert oled.call_args.args[1].image == rosto._pose_keeper("glee", 0, 0)


def test_keeper_ronco_local_baixo_somente_no_cochilo(monkeypatch):
    from cozmo_companion.core import motor_cozmo as motor
    from cozmo_companion.display import extras_base
    from pycozmo.protocol_encoder import OutputAudio

    rosto._reset_estado_para_teste(5)
    som = OutputAudio(samples=bytes([1])*744)
    carregar = Mock(return_value=(som,))
    send, oled = Mock(), Mock()
    cli = SimpleNamespace(
        anim_controller=SimpleNamespace(thread=None, playing_audio=False, playing_animation=False),
        conn=SimpleNamespace(send=send), animation_groups={},
        _cozmo_som_ambiente_livre=False, _cozmo_som_noturno_livre=True,
        _cozmo_noite_ativa=True, _cozmo_noite_dormindo=True,
        _cozmo_noite_ronco_ate=105.0
    )
    monkeypatch.setenv("COZMO_BASE_STABLE_OLED", "1")
    monkeypatch.setenv("COZMO_BASE_OLHOS_ANKI", "1")
    monkeypatch.setenv("COZMO_BASE_SOM_ANKI", "1")
    monkeypatch.setattr(motor.time, "monotonic", lambda: 100.0)
    for n in ("_base_oled_animado_desativado","_base_oled_ppclip_em_backoff",
              "_keeper_pausa_anim_audio","_keeper_segura_tx_backpressure",
              "modo_sono_oled_ativo","base_oled_loop_segurado","_display_keeper_cancelado"):
        monkeypatch.setattr(motor, n, lambda *_: False)
    monkeypatch.setattr(motor, "_sono_oled_texto_ativo", False)
    monkeypatch.setattr(motor, "_oled_fase_aplicada", "verde")
    monkeypatch.setattr(motor, "_oled_tx_permitido", lambda *_: True)
    monkeypatch.setattr(motor, "rx_link_ok", lambda: True)
    monkeypatch.setattr(motor, "_frames_clip_oled", lambda *_: ())
    monkeypatch.setattr(motor, "_handshake_frame_oled", Mock())
    monkeypatch.setattr(motor, "enviar_oled", oled)
    monkeypatch.setattr("cozmo_companion.core.charger.na_base_oled", lambda *_: True)
    monkeypatch.setattr(extras_base, "som_original", carregar)
    monkeypatch.setattr(motor._display_stop, "wait", Mock(side_effect=[False, True]))
    motor._loop_display_clip_keeper(cli, "IdleOnCharger", .8, 0)
    assert carregar.call_args.args[0] in ("Ronco1","Ronco2","Ronco3")
    assert carregar.call_args.args[1] == .10
    assert cli._cozmo_noite_ronco_ate == 0.0
    send.assert_called_once_with(som)
    assert oled.call_args.args[1].image in (rosto._pose_keeper("blink",0,0),rosto._pose_keeper("sleepy",0,0))


def test_imu_detecta_carinho_de_cabeca_imovel_e_ignora_ruido(monkeypatch):
    monkeypatch.setenv("CARINHO_BASE_IMU_GESTO", "1")
    monkeypatch.setenv("CARINHO_BASE_HEAD_ONLY", "1")
    monkeypatch.setenv("CARINHO_BASE_AND", "0")
    monkeypatch.setenv("CARINHO_BASE_IMU_LIM_MM_S2", "220")
    monkeypatch.setenv("CARINHO_BASE_IMU_FORTE_MM_S2", "280")
    monkeypatch.setenv("CARINHO_BASE_COOLDOWN_S", "6")
    t = [100.]
    monkeypatch.setattr("cozmo_companion.core.head_touch.time.monotonic", lambda: t[0])
    cb = Mock()
    det = HeadPetDetector(cb)
    cli = SimpleNamespace(robot_picked_up=False, robot_status=0,
        head_angle=SimpleNamespace(radians=.315), accel=SimpleNamespace(x=3000,y=150,z=9880))
    for i in range(40):
        t[0] += .033
        det.amostrar_imu(3000+20*(i%3),150,9880,agora=t[0])
        if i % 8==0: det.update(cli,preso_na_base=True)
    cb.assert_not_called()
    # A mão toca a carcaça, o ângulo permanece imóvel e dois picos passam entre ticks.
    for x in (3000,3380,2860,3000):
        t[0]+=.033
        det.amostrar_imu(x,150,9880,agora=t[0])
    det.update(cli,preso_na_base=True)
    cb.assert_called_once()
    for x in (3000,3500,2860):
        t[0]+=.033
        det.amostrar_imu(x,150,9880,agora=t[0])
    det.update(cli,preso_na_base=True)
    cb.assert_called_once()  # cooldown, sem recursão por áudio


def test_imu_bloqueada_por_movimento_interno_e_pico_expirado(monkeypatch):
    monkeypatch.setenv("CARINHO_BASE_IMU_GESTO", "1")
    monkeypatch.setenv("CARINHO_BASE_HEAD_ONLY", "1")
    monkeypatch.setenv("CARINHO_BASE_AND", "0")
    t=[100.0]
    monkeypatch.setattr("cozmo_companion.core.head_touch.time.monotonic",lambda:t[0])
    cb=Mock(); det=HeadPetDetector(cb)
    cli=SimpleNamespace(robot_picked_up=False,robot_status=0,
        head_angle=SimpleNamespace(radians=.315),accel=SimpleNamespace(x=3000,y=0,z=9880))
    det.update(cli,preso_na_base=True)
    for x in (3000,3600,3000):
        t[0]+=.033; det.amostrar_imu(x,0,9880,agora=t[0])
    det.update(cli,preso_na_base=True,cabeca_externa=True)
    t[0]+=.1;det.update(cli,preso_na_base=True)
    cb.assert_not_called()
    for x in (3000,3500,3000):
        t[0]+=.033;det.amostrar_imu(x,0,9880,agora=t[0])
    t[0]+=.8
    det.update(cli,preso_na_base=True)
    cb.assert_not_called()


def test_repertorio_expandido_varia_as_expressoes_e_sons():
    rosto._reset_estado_para_teste(31)
    for acorda, minimo in ((False, 13), (True, 8)):
        escolhas = [rosto.escolher_reacao_carinho(acordando=acorda) for _ in range(150)]
        assert len(set(escolhas)) == minimo
        for i, nome in enumerate(escolhas):
            assert nome not in escolhas[max(0,i-3):i]
            assert nome in rosto._REACTION_POSES
    sons = [rosto.som_da_reacao("pet_feliz") for _ in range(16)]
    assert len(set(sons)) >= 4
    assert all(a != b for a,b in zip(sons,sons[1:]))
    assert rosto.som_da_reacao("pet_calmo") is None
