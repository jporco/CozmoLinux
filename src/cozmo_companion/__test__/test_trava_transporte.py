"""A política de movimento também cobre comandos enviados diretamente ao UDP."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from pycozmo import protocol_encoder as p, robot
from cozmo_companion.core.companion import Companion
from cozmo_companion.core.conexao import gravar_saude


class TestTravaTransporte(TestCase):
    def setUp(self):
        self.send = Mock()
        self.drive = Mock()
        self.cli = SimpleNamespace(
            conn=SimpleNamespace(send=self.send),
            drive_wheels=self.drive, set_lift_height=Mock(),
            move_lift=Mock(), move_head=Mock(),
            robot_status=robot.RobotStatusFlag.IS_ON_CHARGER,
            robot_picked_up=False,
        )
        self.c = Companion.__new__(Companion)
        self.c.cli = self.cli
        self.c._base = SimpleNamespace(preso_na_base=True, mesa_escolhida=False)
        self.c._vida = SimpleNamespace(dormindo=False)
        self.c._gov = SimpleNamespace(ultimo_rx_ok=True)
        self.c._recuperador = SimpleNamespace(stall_consecutivo=0)
        self.c._udp_quieto_ate = 0
        self.c._ultimo_reconnect_udp = 0
        self.c._face = SimpleNamespace(caminho_observado=True, caminho_bloqueado=False)
        self.c._mesa = SimpleNamespace(sensores=SimpleNamespace(chao_observado=True, perigo_borda=lambda: False))
        self.c._instalar_trava_rodas()

    def test_base_bloqueia_rodas_giros_e_caminhos_sem_bloquear_oled_e_stop(self):
        for pkt in [p.DriveWheels(50, 50), p.AnimBody(speed=50),
                    p.TurnInPlace(), p.TurnInPlaceAtSpeed(),
                    p.AppendPathSegLine(), p.AppendPathSegArc(),
                    p.AppendPathSegPointTurn(), p.ExecutePath()]:
            with self.subTest(packet=type(pkt).__name__):
                self.cli.conn.send(pkt)
                self.send.assert_not_called()
        self.cli.drive_wheels(50, 50)
        self.drive.assert_not_called()
        for pkt in [p.StopAllMotors(), p.DisplayImage(image=b'\x01\x02')]:
            self.cli.conn.send(pkt)
            self.assertIs(self.send.call_args.args[0], pkt)

    def test_base_bloqueia_lift_direto_mas_permite_recolher_com_seguranca(self):
        for pkt in (p.MoveLift(speed_rad_per_sec=1), p.AnimLift(height_mm=65),
                    p.SetLiftHeight(height_mm=80)):
            self.cli.conn.send(pkt)
            self.send.assert_not_called()
        pkt = p.SetLiftHeight(height_mm=robot.MIN_LIFT_HEIGHT.mm)
        self.cli.conn.send(pkt)
        self.send.assert_called_once_with(pkt)

    def test_movimento_programatico_marca_janela_de_supressao_de_carinho(self):
        with patch("cozmo_companion.core.companion.time.monotonic", return_value=100):
            self.cli.conn.send(p.SetHeadAngle(angle_rad=0.15, duration_sec=0.8))
        self.assertGreaterEqual(self.cli._cozmo_cabeca_programatica_ate, 101.5)

    def test_perda_contato_so_libera_apos_pedido_e_fora_da_base(self):
        self.c._base.preso_na_base = False
        self.cli.robot_status = 0
        pkt = p.DriveWheels(20, 20)
        self.cli.conn.send(pkt)
        self.send.assert_not_called()
        self.c._base.mesa_escolhida = True
        self.cli.conn.send(pkt)
        self.send.assert_called_once_with(pkt)
        self.cli.drive_wheels(20, 20)
        self.drive.assert_called_once_with(20, 20)
        self.cli.robot_status = robot.RobotStatusFlag.IS_ON_CHARGER
        self.send.reset_mock()
        self.cli.conn.send(pkt)
        self.send.assert_not_called()

    def test_reinstalar_na_mesma_conexao_nao_empilha_guardas(self):
        guard = self.cli.conn.send
        drive = self.cli.drive_wheels
        self.c._instalar_trava_rodas()
        self.assertIs(self.cli.conn.send, guard)
        self.assertIs(self.cli.drive_wheels, drive)

    def test_animacao_para_avanco_com_camera_sem_imagem_ou_obstaculo(self):
        self.c._base.preso_na_base = False
        self.c._base.mesa_escolhida = True
        self.cli.robot_status = 0
        for observado, bloqueado in [(False, False), (True, True)]:
            self.c._face.caminho_observado = observado
            self.c._face.caminho_bloqueado = bloqueado
            self.send.reset_mock()
            self.cli.conn.send(p.AnimBody(speed=100))
            self.assertIsInstance(self.send.call_args.args[0], p.StopAllMotors)

    def test_animacao_respeita_limite_de_velocidade(self):
        self.c._base.preso_na_base = False
        self.c._base.mesa_escolhida = True
        self.cli.robot_status = 0
        with patch.dict('os.environ', {'MESA_VEL_MAX': '32'}):
            self.cli.conn.send(p.DriveWheels(250, 250))
        pkt = self.send.call_args.args[0]
        self.assertEqual((pkt.lwheel_speed_mmps, pkt.rwheel_speed_mmps), (32, 32))

    def test_giro_de_animacao_limitado_e_bloqueado_sem_camera(self):
        self.c._base.preso_na_base = False
        self.c._base.mesa_escolhida = True
        self.cli.robot_status = 0
        with patch.dict('os.environ', {'MESA_VEL_MAX': '32'}):
            self.cli.conn.send(p.TurnInPlaceAtSpeed(wheel_speed_mmps=250))
        self.assertEqual(self.send.call_args.args[0].wheel_speed_mmps, 32)
        self.c._face.caminho_observado = False
        self.cli.conn.send(p.TurnInPlaceAtSpeed(wheel_speed_mmps=250))
        self.assertIsInstance(self.send.call_args.args[0], p.StopAllMotors)

    def test_giro_interno_sem_limite_de_velocidade_e_rejeitado(self):
        self.c._base.preso_na_base = False
        self.c._base.mesa_escolhida = True
        self.cli.robot_status = 0
        self.send.reset_mock()
        self.cli.conn.send(p.TurnToRecordedHeading())
        self.send.assert_not_called()

    def test_saude_registra_velocidade_e_flag_das_rodas(self):
        self.cli.left_wheel_speed = SimpleNamespace(mmps=12.5)
        self.cli.right_wheel_speed = SimpleNamespace(mmps=-3.0)
        self.cli.robot_status = robot.RobotStatusFlag.ARE_WHEELS_MOVING
        diag = dict(recv_frames=100, sent_frames=20, bateria_v=4.0, estado='CONNECTED')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'health.json'
            with patch('cozmo_companion.core.conexao.diagnostico', return_value=diag), \
                 patch('cozmo_companion.core.conexao.health_file', return_value=path):
                gravar_saude(self.cli)
            data = json.loads(path.read_text())
        self.assertEqual(data['rodas_mmps'], {'esquerda': 12.5, 'direita': -3.0})
        self.assertTrue(data['rodas_em_movimento'])
