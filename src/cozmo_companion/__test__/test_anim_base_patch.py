"""Patch de anim na base — imobiliza corpo na dock."""

import os
import unittest

from cozmo_companion.core.anim_base_patch import (
    clip_imobilizar_na_base,
    instalar_play_anim_sem_rodas_na_base,
    ppclip_filtrar_pacotes_rodas,
    ppclip_sem_deslocamento,
)
from cozmo_companion.core.motor_cozmo import instalar_anim_id_seguro
from pycozmo import anim_encoder
from pycozmo import protocol_encoder
from pycozmo import anim as pycozmo_anim


class TestAnimBasePatch(unittest.TestCase):
    def test_grupo_livre_descarta_clip_invalido_sem_interromper_a_acao(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        cli = MagicMock()
        cli._cozmo_sem_rodas_patch = False
        cli._next_anim_id = 1
        cli._ppclips = {}
        cli._clips = {'ruim': 'ruim', 'bom': 'bom'}
        cli.animation_groups = {'grupo': SimpleNamespace(members=[
            SimpleNamespace(name='ruim', weight=1), SimpleNamespace(name='bom', weight=1)
        ])}
        cli._cozmo_ppclip_core = MagicMock()
        pp = pycozmo_anim.PreprocessedClip({0: [protocol_encoder.DisplayImage(image=b'\xaa' * 128)]})

        def render(clip):
            if clip == 'ruim':
                raise ValueError('y1 must be greater than or equal to y0')
            return pp

        with patch('cozmo_companion.core.anim_base_patch._na_base_anim', return_value=False), \
             patch.object(pycozmo_anim.PreprocessedClip, 'from_anim_clip', side_effect=render) as preparar, \
             patch('random.choices', side_effect=lambda membros, **kw: [membros[0]]):
            instalar_play_anim_sem_rodas_na_base(cli, preso_na_base_fn=lambda: False)
            cli.play_anim_group('grupo')
            cli.play_anim_group('grupo')
        self.assertEqual(preparar.call_count, 2)
        self.assertEqual(cli._cozmo_ppclip_core.call_count, 2)

    def test_livre_remove_rodas_mas_preserva_gestos_oled_e_duracao(self) -> None:
        from unittest.mock import MagicMock, patch

        cli = MagicMock()
        cli._cozmo_sem_rodas_patch = False
        cli._next_anim_id = 1
        core = MagicMock()
        cli._cozmo_ppclip_core = core
        olhos = protocol_encoder.DisplayImage(image=b"\xaa" * 128)
        head = protocol_encoder.AnimHead(duration_ms=100, angle_deg=25)
        lift = protocol_encoder.AnimLift(duration_ms=100, height_mm=60)
        som = protocol_encoder.OutputSilence()
        pp = pycozmo_anim.PreprocessedClip({
            0: [protocol_encoder.AnimBody(speed=250), head, lift, olhos, som],
            200: [protocol_encoder.TurnInPlaceAtSpeed(wheel_speed_mmps=250),
                  protocol_encoder.TurnToRecordedHeading(), protocol_encoder.ExecutePath()],
            400: [protocol_encoder.DriveWheels()],
        })
        with patch("cozmo_companion.core.anim_base_patch._na_base_anim", return_value=False):
            instalar_play_anim_sem_rodas_na_base(cli, preso_na_base_fn=lambda: False)
            cli.play_anim_ppclip(pp)
        filtrado = core.call_args.args[0]
        self.assertEqual(filtrado.keyframes, {0: [head, lift, olhos, som], 200: [], 400: []})
        # A filtragem não modifica o clip original em cache.
        self.assertEqual(len(pp.keyframes[0]), 5)

    def test_remove_corpo_e_neutraliza_cabeca(self) -> None:
        kf_roda = anim_encoder.AnimBodyMotion(
            trigger_time_ms=0,
            duration_ms=500,
            radius_mm="STRAIGHT",
            speed=80.0,
        )
        kf_lift = anim_encoder.AnimLiftHeight(
            trigger_time_ms=0,
            duration_ms=200,
            height_mm=80,
            variability_mm=0,
        )
        kf_cabeca = anim_encoder.AnimHeadAngle(
            trigger_time_ms=0,
            duration_ms=200,
            angle_deg=25.0,
            variability_deg=5.0,
        )
        clip = anim_encoder.AnimClip(
            name="test",
            keyframes=[kf_roda, kf_lift, kf_cabeca],
        )
        limpo = clip_imobilizar_na_base(clip)
        self.assertEqual(len(limpo.keyframes), 1)
        cab = limpo.keyframes[0]
        self.assertIsInstance(cab, anim_encoder.AnimHeadAngle)
        self.assertLessEqual(abs(cab.angle_deg), 25)
        self.assertEqual(cab.variability_deg, 0.0)

    def test_ppclip_sem_drive_nem_lift(self) -> None:
        pp = pycozmo_anim.PreprocessedClip(
            {
                0: [
                    protocol_encoder.DriveWheels(lwheel_speed_mmps=50, rwheel_speed_mmps=50),
                    protocol_encoder.AnimLift(duration_ms=100, height_mm=50, variability_mm=0),
                    protocol_encoder.AnimHead(
                        duration_ms=100, angle_deg=0.0, variability_deg=0.0
                    ),
                ],
            }
        )
        filtrado = ppclip_filtrar_pacotes_rodas(pp)
        tipos = {type(p) for t in filtrado.keyframes.values() for p in t}
        self.assertNotIn(protocol_encoder.DriveWheels, tipos)
        self.assertNotIn(protocol_encoder.AnimLift, tipos)
        self.assertIn(protocol_encoder.AnimHead, tipos)

    def test_reinstalar_patch_mantem_anim_id_seguro(self) -> None:
        from unittest.mock import MagicMock

        cli = MagicMock()
        cli._cozmo_sem_rodas_patch = False
        cli._cozmo_anim_id_seguro = False
        cli._next_anim_id = 256
        usados: list[int] = []

        def core(_pp: object) -> None:
            usados.append(int(cli._next_anim_id))
            cli._next_anim_id = int(cli._next_anim_id) + 1

        cli.play_anim = lambda _n: None
        cli.play_anim_group = lambda _g: None
        cli.play_anim_ppclip = core
        cli._cozmo_ppclip_core = core
        instalar_play_anim_sem_rodas_na_base(cli, preso_na_base_fn=lambda: True)
        instalar_play_anim_sem_rodas_na_base(cli, preso_na_base_fn=lambda: True)
        pp = pycozmo_anim.PreprocessedClip(
            {0: [protocol_encoder.DisplayImage(image=b"\x01\x02")]}
        )
        cli.play_anim_ppclip(pp)
        self.assertEqual(usados, [1])


if __name__ == "__main__":
    os.environ.setdefault("PYTHONPATH", "src")
    unittest.main()
