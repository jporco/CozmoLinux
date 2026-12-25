"""Botão, exploração e display continuam coerentes fora do carregador."""

import os
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from pycozmo import robot
from pycozmo import protocol_encoder
from cozmo_companion.core.companion import Companion
from cozmo_companion.core.charger import BaseGuard
from cozmo_companion.core.mesa import ExploradorMesa, MesaSegura
from cozmo_companion.core.face_watch import FaceWatch
from cozmo_companion.core import motor_cozmo


def cliente():
    return MagicMock(
        robot_status=0, robot_picked_up=False, robot_moving=False,
        battery_voltage=3.75,
        left_wheel_speed=SimpleNamespace(mmps=0),
        right_wheel_speed=SimpleNamespace(mmps=0),
        accel=SimpleNamespace(x=0, y=0, z=9.8),
        conn=SimpleNamespace(send=Mock()), add_handler=Mock(),
        drive_wheels=Mock(), stop_all_motors=Mock(), cancel_anim=Mock(),
        set_lift_height=Mock(), animation_groups={},
        play_anim_group=Mock(),
    )


class TestModoLivre(TestCase):
    def test_camera_durante_andar_nao_move_cabeca_para_seguir_rostos(self):
        c = Companion.__new__(Companion)
        c._face = MagicMock(ativo=True)
        c._base = SimpleNamespace(mesa_escolhida=True)
        c._safety_state = lambda: SimpleNamespace(camera_allowed=True, effective_base=False)
        c._gov = MagicMock()
        c._gov.pode.return_value = True
        c._falando = False
        c._pos_tts_ativo = lambda: False
        c._carinho_recente = lambda: False
        c._explorador = SimpleNamespace(movendo_rodas=True, explorando=True)
        c._tick_face()
        c._face.ativar_vigilancia_obstaculo.assert_called_once_with(True)
        c._face.tick.assert_called_once_with(permitido=False, corpo_permitido=False)

    def test_rosto_livre_nao_compete_com_clips_audio_texto_ou_fila(self):
        c = Companion.__new__(Companion)
        c.cli = cliente()
        ac = c.cli.anim_controller
        c._falando = False
        c._fila = SimpleNamespace(ocupada=False)
        c.tela = SimpleNamespace(ocupada=lambda: False)
        c._ultimo_manter_rosto = 0
        c._safety_state = lambda: SimpleNamespace(animation_allowed=True)
        ac.playing_animation = False
        ac.playing_audio = False
        ac.queue.is_empty.return_value = True
        with patch('cozmo_companion.display.rosto.pkt_rosto_procedural', return_value='olhos'):
            c._manter_rosto_livre()
        ac.display_image.assert_called_once_with('olhos')
        ac.display_image.reset_mock()
        for campo in ('playing_animation', 'playing_audio'):
            setattr(ac, campo, True)
            c._ultimo_manter_rosto = 0
            c._manter_rosto_livre()
            setattr(ac, campo, False)
        c.tela.ocupada = lambda: True
        c._manter_rosto_livre()
        c.tela.ocupada = lambda: False
        ac.queue.is_empty.return_value = False
        c._manter_rosto_livre()
        ac.display_image.assert_not_called()

    def test_animation_ended_livre_preserva_olhos_e_evento_de_conclusao(self):
        from pycozmo.anim_controller import AnimationController
        from pycozmo import event

        cli = cliente()
        cli.conn.post_event = Mock()
        cli.anim_controller = AnimationController(cli)
        ac = cli.anim_controller
        olhos = protocol_encoder.DisplayImage(image=b'\xaa' * 128)
        ac.last_image_pkt = olhos
        ac.playing_animation = True
        with patch.object(motor_cozmo, 'base_oled_usa_charger', return_value=False), \
             patch('cozmo_companion.core.pycozmo_cli.resolver_cliente', return_value=cli):
            motor_cozmo.instalar_guard_anim_base(cli)
            ac._on_animation_ended(cli, None)
        self.assertIs(ac.last_image_pkt, olhos)
        self.assertFalse(ac.playing_animation)
        cli.conn.post_event.assert_called_once_with(event.EvtAnimationCompleted, cli)

    def test_botao_na_thread_udp_so_para_e_agenda_troca(self):
        c = Companion.__new__(Companion)
        c.cli = cliente()
        c._botao_liberado = True
        c._ultimo_botao = 0
        c._toggle_pendente = False
        c._ao_toggle_botao = Mock()
        handlers = {}
        c.cli.add_handler.side_effect = lambda evt, fn: handlers.update({evt: fn})
        c._eventos()
        handlers[protocol_encoder.ButtonPressed](c.cli, protocol_encoder.ButtonPressed(pressed=True))
        self.assertTrue(c._toggle_pendente)
        c.cli.stop_all_motors.assert_called_once()
        c._ao_toggle_botao.assert_not_called()

    def test_escolha_livre_persiste_ate_o_proximo_aperto(self):
        cli = cliente()
        with patch.dict(os.environ, {'BASE_MODO_BOTAO': '1', 'COZMO_BASE_SEMPRE_CARGA': '1'}), \
             patch('cozmo_companion.core.charger.salvar_modo_botao'):
            base = BaseGuard()
            base.alternar_modo_botao(cli)
            for _ in range(BaseGuard.TICKS_SAIR + 20):
                base.tick(cli)
            self.assertTrue(base.mesa_escolhida)
            self.assertFalse(base.preso_na_base)
            base._ultimo_toggle_botao = 0
            base.alternar_modo_botao(cli)
            self.assertFalse(base.mesa_escolhida)
            self.assertTrue(base.preso_na_base)

    def test_segundo_aperto_cancela_livre_armado_no_carregador(self):
        cli = cliente()
        cli.robot_status = robot.RobotStatusFlag.IS_ON_CHARGER
        with patch.dict(os.environ, {'BASE_MODO_BOTAO': '1'}), \
             patch('cozmo_companion.core.charger.salvar_modo_botao'):
            base = BaseGuard()
            base.alternar_modo_botao(cli)
            self.assertTrue(base.mesa_escolhida)
            self.assertTrue(base.preso_na_base)
            base._ultimo_toggle_botao = 0
            base.alternar_modo_botao(cli)
            self.assertFalse(base.mesa_escolhida)
            self.assertTrue(base.preso_na_base)

    def explorador(self, *, visao=True, obstaculo=False):
        cli = cliente()
        segura = MesaSegura(cli)
        segura.set_bloqueado(False)
        segura.sensores.cliff = [700] * 4
        segura.sensores._ultima_amostra = __import__("time").monotonic()
        exp = ExploradorMesa(segura, visao_disponivel=lambda: visao,
                             obstaculo_frontal=lambda: obstaculo)
        exp._proxima = 0
        return cli, segura, exp

    def test_livre_explora_com_carga_fixa_configurada_e_bateria_abaixo_60(self):
        cli, _, exp = self.explorador()
        with patch.dict(os.environ, {'BASE_MODO_BOTAO': '1', 'COZMO_BASE_SEMPRE_CARGA': '1'}), \
             patch('random.choices', return_value=['andar']):
            exp.tick(cli)
        self.assertEqual(exp._estado, 'andar')
        cli.drive_wheels.assert_called_once()

    def test_nao_avanca_sem_camera_recente_ou_com_obstaculo(self):
        for visao, obstaculo in [(False, False), (True, True)]:
            with self.subTest(visao=visao, obstaculo=obstaculo):
                cli, _, exp = self.explorador(visao=visao, obstaculo=obstaculo)
                with patch('random.choices', return_value=['andar']):
                    exp.tick(cli)
                cli.drive_wheels.assert_not_called()
                self.assertEqual(exp._estado, 'olhar')

    def test_perda_da_camera_para_um_passo_em_andamento(self):
        cli, _, exp = self.explorador(visao=False)
        exp._estado = 'andar'
        with patch.dict(os.environ, {'BASE_MODO_BOTAO': '1'}):
            exp.tick(cli)
        cli.stop_all_motors.assert_called_once()
        self.assertEqual(exp._estado, 'pausa')

    def test_giro_e_recuo_param_se_camera_ou_chao_sumirem(self):
        for estado in ('girar', 'recuando'):
            for sem_chao in (False, True):
                with self.subTest(estado=estado, sem_chao=sem_chao):
                    cli, segura, exp = self.explorador(visao=sem_chao)
                    if sem_chao:
                        segura.sensores.cliff = [0] * 4
                    exp._estado = estado
                    with patch.dict(os.environ, {'BASE_MODO_BOTAO': '1'}):
                        exp.tick(cli)
                    cli.stop_all_motors.assert_called_once()
                    self.assertEqual(exp._estado, 'pausa')

    def test_borda_presente_bloqueia_partida(self):
        cli, _, exp = self.explorador()
        cli.robot_status = robot.RobotStatusFlag.CLIFF_DETECTED
        with patch('random.choices', return_value=['andar']):
            exp.tick(cli)
        cli.drive_wheels.assert_not_called()

    def test_nao_reconfigura_cliff_nem_apaga_baseline_em_cada_tick(self):
        cli = cliente()
        segura = MesaSegura(cli)
        segura.set_bloqueado(False)
        segura.sensores._baseline = [700] * 4
        for _ in range(20):
            segura.set_bloqueado(False)
        self.assertEqual(segura.sensores._baseline, [700] * 4)
        cli.conn.send.assert_called_once()

    def test_display_livre_para_emitentes_da_base(self):
        cli = SimpleNamespace(anim_controller=SimpleNamespace(
            enable_animations=Mock(), enable_procedural_face=Mock()))
        with patch('cozmo_companion.core.charger.na_base_oled', return_value=False), \
             patch('cozmo_companion.core.conexao.cozmo_alcanavel', return_value=True), \
             patch.object(motor_cozmo, 'rx_link_ok', return_value=True), \
             patch.object(motor_cozmo, 'resetar_sessao_oled_base') as reset, \
             patch.object(motor_cozmo, '_garantir_thread_anim'):
            motor_cozmo.modo_mesa_vivo(cli)
        reset.assert_called_once()
        cli.anim_controller.enable_animations.assert_called_once_with(True)

    def test_emissor_da_base_nao_renderiza_clip_no_livre(self):
        with patch('cozmo_companion.core.charger.na_base_oled', return_value=False), \
             patch.object(motor_cozmo, '_frames_clip_oled') as frames:
            self.assertFalse(motor_cozmo.variar_clip_base_oled(cliente(), forcado=True))
        frames.assert_not_called()

    def test_fim_da_busca_preserva_camera_de_obstaculos(self):
        fw = FaceWatch.__new__(FaceWatch)
        fw.ativo = True
        fw._amostra_luz_ate = 0
        fw._busca_ativa = True
        fw._busca_ate = 0
        fw._obstaculo_ativo = True
        fw._processar_fila_imagem = Mock()
        fw.desligar = Mock()
        fw.tick()
        fw.desligar.assert_not_called()
        fw._processar_fila_imagem.assert_called_once()

    def test_vigilancia_processa_imagem_mesmo_com_interacao_suspensa(self):
        fw = FaceWatch.__new__(FaceWatch)
        fw.ativo = True
        fw._obstaculo_ativo = True
        fw._processar_fila_imagem = Mock()
        fw.tick(permitido=False)
        fw._processar_fila_imagem.assert_called_once_with(luz_apenas=True)
