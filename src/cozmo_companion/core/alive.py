"""Comportamento vivo na base — gestos esparsos, sem sair da base."""

from __future__ import annotations

import logging
import math
import os
import random
import time
from typing import TYPE_CHECKING

from pycozmo import robot

from cozmo_companion.core.motor_cozmo import angulo_cabeca_neutro
from cozmo_companion.core.anims import (
    GRUPOS_LATIDO,
    GRUPOS_REACAO,
    GRUPOS_SUSTO,
    ContextoAnim,
    escolher_ctx,
    filtrar_na_base,
)

if TYPE_CHECKING:
    import pycozmo

logger = logging.getLogger("cozmo.alive")

# Re-export para compatibilidade
GRUPOS_IDLE = (
    "NeutralFace",
    "InterestedFace",
    "LookInPlaceForFacesHeadMovePause",
    "InteractWithFaceTrackingIdle",
)


class VivoNaBase:
    """Gestos ocasionais — nunca movimento contínuo."""

    def __init__(self) -> None:
        self._ultimo_braco = 0.0
        self._braco_baixar_em = 0.0
        self._braco_seq: list[tuple[float, float]] = []
        self._ultimo_cabeca = 0.0
        self._estado_cabeca: str | None = None
        self._proximo_gesto_cabeca = 0.0
        self._retorno_cabeca = 0.0

    def braco_notif(self, cli: "pycozmo.Client") -> None:
        """Dois toques rápidos — braço sobe/desce."""
        agora = time.monotonic()
        if agora - self._ultimo_braco < 2.0:
            return
        self._ultimo_braco = agora
        try:
            baixo = robot.MIN_LIFT_HEIGHT.mm
            self._braco_seq = [
                (agora + 0.0, baixo + 24),
                (agora + 0.18, baixo),
                (agora + 0.36, baixo + 20),
                (agora + 0.54, baixo),
            ]
        except (AttributeError, TypeError):
            pass

    def reagir_ouvir(self, cli: "pycozmo.Client") -> None:
        min_a = robot.MIN_HEAD_ANGLE.radians
        max_a = robot.MAX_HEAD_ANGLE.radians
        centro = angulo_cabeca_neutro()
        alvo = centro + random.uniform(-0.05, 0.10)
        cli._cozmo_cabeca_programatica_ate = time.monotonic() + 1.5
        cli.set_head_angle(max(min_a, min(max_a, alvo)))

    def tick_cabeca_base(
        self, cli: "pycozmo.Client", *, noite: bool = False,
        dormindo: bool = False, permitido: bool = True, reservar=lambda: True,
    ) -> None:
        """Postura e gestos esparsos, apenas cabeça; nunca insistir no motor."""
        if not permitido or os.environ.get("BASE_HEAD_RESET", "1") != "1":
            return
        agora = time.monotonic()
        if agora - self._ultimo_cabeca < 3.0:
            return
        try:
            atual = float(cli.head_angle.radians)
        except (AttributeError, TypeError, ValueError):
            return
        if not math.isfinite(atual):
            return
        centro = angulo_cabeca_neutro()
        estado = "sono" if dormindo else "noite" if noite else "dia"
        repouso = math.radians(-12)  # folga do fim de curso (-25°)
        alvo = None
        motivo = ""
        if estado != self._estado_cabeca:
            alvo = repouso if dormindo else centro
            motivo = "cochilar" if dormindo else "acordar" if self._estado_cabeca == "sono" else "postura"
        elif dormindo:
            if agora >= self._proximo_gesto_cabeca and abs(atual - repouso) > math.radians(9):
                alvo, motivo = repouso, "repouso"
        elif self._retorno_cabeca and agora >= self._retorno_cabeca:
            alvo, motivo = centro, "retorno"
        elif not self._retorno_cabeca and agora >= self._proximo_gesto_cabeca:
            if abs(atual - centro) > math.radians(9):
                alvo, motivo = centro, "corrigir postura"
            else:
                alvo = centro + math.radians(random.choice((-1, 1)) * random.uniform(6, 11))
                motivo = "olhar"
        if alvo is None:
            return
        alvo = max(robot.MIN_HEAD_ANGLE.radians, min(robot.MAX_HEAD_ANGLE.radians, alvo))
        if abs(atual - alvo) >= math.radians(2.5):
            if not reservar():
                return
            self._ultimo_cabeca = agora
            cli._cozmo_cabeca_programatica_ate = agora + 2.5
            try:
                cli.set_head_angle(alvo, accel=3.0, max_speed=1.4 if noite else 1.8, duration=0.0)
            except Exception as exc:
                logger.warning("Cabeça base: comando adiado: %s", exc)
                return
            logger.info("Cabeça base: %s %.1f° → %.1f° (%s)", motivo,
                        math.degrees(atual), math.degrees(alvo), estado)
        self._estado_cabeca = estado
        intervalo = max(20.0, float(os.environ.get("BASE_HEAD_MOVE_S", "40")))
        if motivo == "olhar":
            self._retorno_cabeca = agora + random.uniform(5.0, 9.0)
        else:
            self._retorno_cabeca = 0.0
            self._proximo_gesto_cabeca = agora + (
                60.0 if dormindo else random.uniform(45.0, 80.0) if noite
                else intervalo * random.uniform(0.8, 1.3)
            )

    def reagir_falar(self, cli: "pycozmo.Client") -> None:
        agora = time.monotonic()
        if agora - self._ultimo_braco < 6.0:
            return
        self._ultimo_braco = agora
        try:
            baixo = robot.MIN_LIFT_HEIGHT.mm
            cli.set_lift_height(baixo + random.uniform(6, 16))
            self._braco_baixar_em = agora + 1.2
        except (AttributeError, TypeError):
            pass

    def braco_susto_iniciar(self, cli: "pycozmo.Client") -> None:
        try:
            baixo = robot.MIN_LIFT_HEIGHT.mm
            cli.set_lift_height(baixo + random.uniform(38, 58))
            self._braco_baixar_em = time.monotonic() + 0.55
            self._ultimo_braco = time.monotonic()
        except (AttributeError, TypeError):
            pass

    def tick_braco(self, cli: "pycozmo.Client") -> None:
        agora = time.monotonic()
        if self._braco_seq:
            while self._braco_seq and agora >= self._braco_seq[0][0]:
                _, altura = self._braco_seq.pop(0)
                try:
                    cli.set_lift_height(altura)
                except (AttributeError, TypeError):
                    pass
            return
        if self._braco_baixar_em <= 0:
            return
        if agora >= self._braco_baixar_em:
            try:
                cli.set_lift_height(robot.MIN_LIFT_HEIGHT.mm)
            except (AttributeError, TypeError):
                pass
            self._braco_baixar_em = 0.0

    def tocar(
        self,
        cli: "pycozmo.Client",
        candidatos: tuple[str, ...],
        *,
        ctx: ContextoAnim = ContextoAnim.BASE,
    ) -> bool:
        grupos = set(cli.animation_groups.keys())
        nome = escolher_ctx(
            grupos,
            candidatos,
            ctx,
            sem_som_carga=ctx == ContextoAnim.BASE,
        )
        if not nome:
            return False
        from cozmo_companion.core.motor_cozmo import (
            _base_clip_sem_rodas_ativo,
            parar_rodas_apos_anim_base,
        )

        if not _base_clip_sem_rodas_ativo(cli):
            cli.cancel_anim()
            cli.stop_all_motors()
        cli.play_anim_group(nome)
        parar_rodas_apos_anim_base(cli)
        return True


def filtrar_animacoes_base(candidatos, grupos_disponiveis):
    return filtrar_na_base(candidatos, grupos_disponiveis)
