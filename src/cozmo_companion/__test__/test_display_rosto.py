"""Frames OLED visiveis para keeper da base."""

from __future__ import annotations

from unittest.mock import Mock

from cozmo_companion.display import rosto


def test_olhos_visiveis_ocupam_oled() -> None:
    im = rosto._render_olhos_visiveis("idle", 1)

    assert im.mode == "1"
    assert im.size == (128, 32)
    bbox = im.getbbox()
    assert bbox is not None
    x0, y0, x1, y1 = bbox
    assert x0 < 35
    assert x1 > 90
    assert y0 < 10
    assert y1 > 22


def test_reacao_visual_muda_frame_seguinte() -> None:
    base = rosto._render_olhos_visiveis("idle", 1).tobytes()

    rosto.solicitar_reacao_visual("sound", frames=1)
    reacao = rosto._proximo_frame_visivel().tobytes()

    assert reacao != base


def test_pkt_rosto_procedural_binario_valido() -> None:
    pkt = rosto.pkt_rosto_procedural()

    assert len(pkt.image) > 8


def test_blink_nunca_apaga_oled() -> None:
    im = rosto._render_olhos_visiveis("blink", 1)

    assert im.getbbox() is not None


def test_idle_tem_variedade_e_anti_repeticao() -> None:
    rosto._reset_estado_para_teste(seed=7)

    exprs = [rosto._expressao_idle(i) for i in range(1, 36)]
    sem_blink = [e for e in exprs if e != "blink"]

    assert len(set(sem_blink)) >= 7
    for a, b, c in zip(sem_blink, sem_blink[1:], sem_blink[2:]):
        assert not (a == b == c)


def test_keeper_preserva_prioridade_e_expira_reacao(monkeypatch) -> None:
    relogio = Mock(return_value=100.0)
    monkeypatch.setattr(rosto.time, "monotonic", relogio)
    rosto._reset_estado_para_teste()
    try:
        olhos = rosto.OlhosKeeper()
        rosto.solicitar_reacao_visual("pet", frames=3)
        rosto.solicitar_reacao_visual("motion", olhar=(1.0, 0.0))
        assert olhos.proximo().image == rosto._pose_keeper("glee", 0, 0)
        assert olhos.proximo().image == rosto._pose_keeper("happy", 0, 0)

        relogio.return_value = 110.0
        assert olhos.proximo() is None
    finally:
        rosto._reset_estado_para_teste()


def test_keeper_substitui_quadros_sem_aumentar_envios(monkeypatch) -> None:
    from cozmo_companion.core import motor_cozmo as motor

    rosto._reset_estado_para_teste()
    n = 14
    frame_original = Mock()
    enviar = Mock()
    espera = Mock(side_effect=[False] * (n - 1) + [True])
    monkeypatch.setattr(motor._display_stop, "wait", espera)
    monkeypatch.setattr(motor, "_frames_clip_oled", lambda *_: (frame_original,))
    monkeypatch.setattr(motor, "_display_keeper_cancelado", lambda *_: False)
    monkeypatch.setattr(motor, "_oled_tx_permitido", lambda *_: True)
    monkeypatch.setattr(motor, "rx_link_ok", lambda: True)
    monkeypatch.setattr(motor, "_handshake_frame_oled", Mock())
    monkeypatch.setattr(motor, "enviar_oled", enviar)
    for gate in (
        "_base_oled_animado_desativado", "_base_oled_ppclip_em_backoff",
        "_keeper_pausa_anim_audio", "_keeper_segura_tx_backpressure",
        "modo_sono_oled_ativo", "base_oled_loop_segurado",
    ):
        monkeypatch.setattr(motor, gate, lambda *_: False)
    monkeypatch.setattr(motor, "_sono_oled_texto_ativo", False)
    monkeypatch.setenv("COZMO_BASE_STABLE_OLED", "1")
    cli = Mock()
    try:
        rosto.solicitar_reacao_visual("sound", frames=2)
        motor._loop_display_clip_keeper(cli, "IdleOnCharger", 0.8, 0)
        enviados = [chamada.args[1] for chamada in enviar.call_args_list]
        assert len(enviados) == n
        assert all(chamada.args == (1.25,) for chamada in espera.call_args_list)
        assert enviados[0].image == rosto._pose_keeper("surprise", 0, 0)
        assert enviados[1].image == rosto._pose_keeper("curious", 0, 0)
        assert frame_original in enviados
        assert len({pkt.image for pkt in enviados if pkt is not frame_original}) >= 4
    finally:
        rosto._reset_estado_para_teste()
