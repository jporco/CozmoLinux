"""Detecta carinho / toque — acorda se estiver dormindo na base ou no carregador."""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections import deque
from typing import Callable

import pycozmo

from cozmo_companion.core.charger import carregando, em_base, na_base

logger = logging.getLogger("cozmo.carinho")

COOLDOWN_S = float(os.environ.get("CARINHO_COOLDOWN_S", "16"))
COOLDOWN_SONO_S = 2.5
LIMIAR_ANGULO = float(os.environ.get("CARINHO_LIM_ANG", "0.06"))
LIMIAR_ACCEL = float(os.environ.get("CARINHO_LIM_ACC", "0.35"))
LIMIAR_ANGULO_SONO = float(os.environ.get("CARINHO_LIM_ANG_SONO", "0.035"))
LIMIAR_ACCEL_SONO = float(os.environ.get("CARINHO_LIM_ACC_SONO", "0.22"))


def _base_ang_mult() -> float:
    return float(os.environ.get("CARINHO_BASE_ANG_MULT", "3.5"))


def _base_acc_mult() -> float:
    return float(os.environ.get("CARINHO_BASE_ACC_MULT", "2.8"))


def _base_exige_ambos() -> bool:
    return os.environ.get("CARINHO_BASE_AND", "1") == "1"


def _no_carregador(cli: pycozmo.Client) -> bool:
    return em_base(cli) or na_base(cli) or carregando(cli)


class HeadPetDetector:
    def __init__(self, callback: Callable[[], None]):
        self.callback = callback
        self._ultimo_angulo: float | None = None
        self._ultimo_accel = (0.0, 0.0, 0.0)
        self._ultimo_gatilho = 0.0
        self._janela_ang: tuple[float, float] | None = None
        # RobotState chega a ~30 Hz, mas o loop de comportamento roda a 4 Hz.
        # Captura SOMENTE picos de aceleração num buffer curto: não toca motores,
        # não abre câmera e não cria outra thread.
        self._imu_habilitada = os.environ.get("CARINHO_BASE_IMU_GESTO", "0") == "1"
        self._imu_lim = max(100.0, float(os.environ.get("CARINHO_BASE_IMU_LIM_MM_S2", "220")))
        self._imu_forte = max(self._imu_lim, float(os.environ.get("CARINHO_BASE_IMU_FORTE_MM_S2", "280")))
        self._imu_lock = threading.Lock()
        self._imu_prev: tuple[float, tuple[float, float, float]] | None = None
        self._imu_hits: deque[tuple[float, float]] = deque(maxlen=16)

    def amostrar_imu(self, x: float, y: float, z: float, *, agora: float | None = None) -> None:
        """Aceleração bruta RobotState em mm/s², filtrada por diferença entre amostras."""
        if not self._imu_habilitada:
            return
        now = time.monotonic() if agora is None else agora
        atual = (float(x), float(y), float(z))
        if not all(math.isfinite(a) for a in atual):
            return
        with self._imu_lock:
            anterior = self._imu_prev
            self._imu_prev = (now, atual)
            while self._imu_hits and now - self._imu_hits[0][0] > 0.65:
                self._imu_hits.popleft()
            if anterior is None or not 0 < now - anterior[0] < 0.2:
                return
            jerk = math.dist(atual, anterior[1])
            if jerk >= self._imu_lim:
                self._imu_hits.append((now, jerk))

    def _consumir_imu(self, agora: float) -> float:
        if not self._imu_habilitada:
            return 0.0
        with self._imu_lock:
            while self._imu_hits and agora - self._imu_hits[0][0] > 0.65:
                self._imu_hits.popleft()
            # Pelo menos dois picos próximos e um acima do piso forte.
            # O ruído normal observado no robô é várias vezes menor.
            pico = max((v for _, v in self._imu_hits), default=0.0)
            if len(self._imu_hits) >= 2 and pico >= self._imu_forte:
                self._imu_hits.clear()
                return pico
            return 0.0

    def sincronizar_baseline(self, cli: pycozmo.Client) -> None:
        """Atualiza referência — evita falso positivo após anim/TTS/cabeça programática."""
        self._ultimo_angulo = cli.head_angle.radians
        self._janela_ang = None
        self._ultimo_accel = (cli.accel.x, cli.accel.y, cli.accel.z)
        with self._imu_lock:
            self._imu_hits.clear()
            self._imu_prev = None

    def _pode_disparar(self, cooldown: float) -> bool:
        return (time.monotonic() - self._ultimo_gatilho) >= cooldown

    def update(
        self,
        cli: pycozmo.Client,
        *,
        preso_na_base: bool = False,
        em_sono: bool = False,
        face_ativo: bool = False,
        cabeca_externa: bool = False,
    ) -> None:
        if cli.robot_picked_up or face_ativo or cabeca_externa:
            self.sincronizar_baseline(cli)
            return

        angulo = cli.head_angle.radians
        accel = (cli.accel.x, cli.accel.y, cli.accel.z)
        no_carga = _no_carregador(cli)

        if em_sono:
            lim_ang = LIMIAR_ANGULO_SONO
            lim_acc = LIMIAR_ACCEL_SONO
            cooldown = COOLDOWN_SONO_S
            exige_ambos = False
        elif preso_na_base:
            lim_ang = LIMIAR_ANGULO * _base_ang_mult()
            lim_acc = LIMIAR_ACCEL * _base_acc_mult()
            cooldown = float(os.environ.get("CARINHO_BASE_COOLDOWN_S", str(COOLDOWN_S * 1.4)))
            exige_ambos = _base_exige_ambos()
        elif not no_carga:
            lim_ang = LIMIAR_ANGULO
            lim_acc = LIMIAR_ACCEL
            cooldown = COOLDOWN_S
            exige_ambos = False
        else:
            lim_ang = LIMIAR_ANGULO * 2.0
            lim_acc = LIMIAR_ACCEL * 1.6
            cooldown = COOLDOWN_S
            exige_ambos = False

        agora = time.monotonic()
        referencia = self._ultimo_angulo
        head_only = preso_na_base and os.environ.get("CARINHO_BASE_HEAD_ONLY", "0") == "1"
        if preso_na_base and not exige_ambos:
            if self._janela_ang is None or agora - self._janela_ang[0] >= 0.70:
                self._janela_ang = (agora, angulo if referencia is None else referencia)
            referencia = self._janela_ang[1]
        else:
            self._janela_ang = None

        if referencia is not None and self._pode_disparar(cooldown):
            delta_ang = abs(angulo - referencia)
            delta_acc = max(abs(accel[i] - self._ultimo_accel[i]) for i in range(3))
            ang_ok = delta_ang >= lim_ang
            acc_ok = delta_acc >= lim_acc
            if head_only and not exige_ambos:
                # Na base, vibração da mesa e ruído no acelerômetro não
                # contam sozinhos como um gesto da cabeça.
                acc_ok = False
            if exige_ambos:
                if ang_ok and acc_ok:
                    self._ultimo_gatilho = time.monotonic()
                    self.callback()
            else:
                pico_imu = self._consumir_imu(agora) if preso_na_base else 0.0
                if ang_ok or acc_ok or pico_imu:
                    self._ultimo_gatilho = time.monotonic()
                    if pico_imu:
                        logger.info("Toque físico detectado por IMU (pico %.0f mm/s²)", pico_imu)
                    self.callback()

        self._ultimo_angulo = angulo
        self._ultimo_accel = accel
