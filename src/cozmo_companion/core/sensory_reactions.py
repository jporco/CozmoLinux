"""Converte movimento físico do Cozmo em eventos emocionais discretos."""

from __future__ import annotations

import math
import os
import time
import threading
from collections import deque
from enum import Enum
from typing import Callable


def rodas_realmente_movendo(cli: object) -> bool:
    """Velocidade medida tem precedência sobre flag transitória do firmware.
    Falta de telemetria não é prova de repouso.
    """
    try:
        l = float(cli.left_wheel_speed.mmps)
        r = float(cli.right_wheel_speed.mmps)
        if math.isfinite(l) and math.isfinite(r):
            return max(abs(l), abs(r)) > 4.0
    except (AttributeError, TypeError, ValueError):
        pass
    return bool(getattr(cli, "robot_moving", True))


class RepousoBase:
    """Só para comportamento (nunca para liberar motor): tolera contato breve instável."""
    def __init__(self):
        self._ultimo_contato = None

    def em_repouso(self, *, contato: bool, picked: bool, movendo: bool, agora: float, modo_base: bool = False) -> bool:
        if picked or movendo:
            self._ultimo_contato = None
            return False
        # Sono acompanha a escolha do botão. Os contatos elétricos oscilam
        # quando a carga chega a 100%; isso não significa que foi levantado.
        # Fora do dock com BASE selecionado, rodas/lift seguem travados.
        if modo_base:
            return True
        if contato:
            self._ultimo_contato = agora
        return self._ultimo_contato is not None and agora - self._ultimo_contato <= 1.5


class SacudidaIMU:
    """Oscilação física na mão, com reversões em vez de vibração de uma pancada.
    Amostra RobotState; consome evento único no loop, nunca toca hardware.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._prev = None
        self._vetor = None
        self._ultimo_pico = 0.0
        self._inicio = 0.0
        self._reversoes = 0
        self._pendente = False
        self._armado = True
        self._ultimo_disparo = -100.0
        self._ultimo_mov = 0.0
        self._limiar = float(os.environ.get("COZMO_SHAKE_IMU_MM_S2", "850"))
        self._cooldown = float(os.environ.get("COZMO_SHAKE_IMU_COOLDOWN_S", "2.0"))

    def amostrar(self, xyz, *, picked: bool, agora: float):
        if not all(math.isfinite(v) for v in xyz):
            return
        with self._lock:
            if not picked:
                self._prev = self._vetor = None
                self._reversoes = 0
                self._armado = True
                return
            anterior = self._prev
            self._prev = (agora, xyz)
            if anterior is None or not 0 < agora - anterior[0] < .25:
                self._armado = True
                self._vetor = None
                self._reversoes = 0
                return
            d = tuple(a-b for a,b in zip(xyz, anterior[1]))
            mag = math.sqrt(sum(a*a for a in d))
            if mag < self._limiar:
                if agora - self._ultimo_mov > .45:
                    self._vetor = None
                    self._reversoes = 0
                    self._armado = True
                return
            self._ultimo_mov = agora
            if agora - self._ultimo_pico < .07:
                return
            self._ultimo_pico = agora
            if self._vetor is None or agora - self._inicio > 1.2:
                self._vetor = d
                self._inicio = agora
                self._reversoes = 0
                return
            dot = sum(a*b for a,b in zip(d,self._vetor))
            norma = math.sqrt(sum(a*a for a in self._vetor))
            if dot < -.45 * mag * norma:
                self._reversoes += 1
                self._vetor = d
            if self._reversoes >= 2 and agora - self._inicio >= .22:
                if self._armado and agora - self._ultimo_disparo >= self._cooldown:
                    self._pendente = True
                    self._armado = False
                    self._ultimo_disparo = agora
                self._vetor = None
                self._reversoes = 0

    def consumir(self) -> bool:
        with self._lock:
            pendente, self._pendente = self._pendente, False
            return pendente


class SensorReaction(str, Enum):
    PICKED_UP = "picked_up"
    SHAKE = "shake"
    PUT_DOWN = "put_down"


class MotionReactionDetector:
    """Detecta pegar, colocar e sacudir sem enviar nada ao robô.

    O detector exige vários picos próximos para não confundir uma animação ou
    uma mudança normal de orientação com uma sacudida humana.
    """

    def __init__(self, callback: Callable[[SensorReaction], None]) -> None:
        self.callback = callback
        self._picked: bool | None = None
        self._accel: tuple[float, float, float] | None = None
        self._shake_hits: deque[float] = deque(maxlen=8)
        self._ultimo_shake = 0.0
        self._imu = SacudidaIMU()
        self._amostra_real = False

    def amostrar(self, xyz, *, picked: bool, agora: float | None = None):
        self._amostra_real = True
        self._imu.amostrar(tuple(map(float, xyz)), picked=picked,
                           agora=time.monotonic() if agora is None else agora)

    def update(self, cli: object, *, agora: float | None = None) -> None:
        now = time.monotonic() if agora is None else agora
        picked = bool(getattr(cli, "robot_picked_up", False))
        acc = getattr(cli, "accel", None)
        atual = (
            float(getattr(acc, "x", 0.0)),
            float(getattr(acc, "y", 0.0)),
            float(getattr(acc, "z", 0.0)),
        )

        if self._picked is None:
            self._picked = picked
        elif picked != self._picked:
            self._picked = picked
            self._shake_hits.clear()
            self.callback(
                SensorReaction.PICKED_UP if picked else SensorReaction.PUT_DOWN
            )

        if self._amostra_real:
            if self._imu.consumir():
                self.callback(SensorReaction.SHAKE)
            return

        anterior = self._accel
        self._accel = atual
        if not picked or anterior is None:
            # Preso na base/carregador o acelerômetro capta o próprio ppclip
            # mexendo a cabeça (jerk contínuo indistinguível de um sacudir real
            # sem o robô sair do chão) — testado e causava disparo falso a
            # cada ciclo de cooldown. Mantém shake só com robot_picked_up.
            return

        jerk = math.sqrt(sum((atual[i] - anterior[i]) ** 2 for i in range(3)))
        limiar = float(os.environ.get("COZMO_SHAKE_JERK", "0.85"))
        janela = float(os.environ.get("COZMO_SHAKE_WINDOW_S", "1.25"))
        hits_min = max(2, int(os.environ.get("COZMO_SHAKE_HITS", "3")))
        cooldown = float(os.environ.get("COZMO_SHAKE_COOLDOWN_S", "5"))
        if jerk < limiar:
            return
        self._shake_hits.append(now)
        while self._shake_hits and now - self._shake_hits[0] > janela:
            self._shake_hits.popleft()
        if len(self._shake_hits) >= hits_min and now - self._ultimo_shake >= cooldown:
            self._ultimo_shake = now
            self._shake_hits.clear()
            self.callback(SensorReaction.SHAKE)
