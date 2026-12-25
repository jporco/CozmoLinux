"""Uma caixa de entrada curta para o keeper; nada aqui toca motores ou TX."""
from collections import deque
from functools import lru_cache
from pathlib import Path
import re
from threading import Lock


class CartoesBase:
    def __init__(self):
        self._lock = Lock()
        self._fila = deque()
        self._vence = self._prioridade = 0
        self._rotulo = None

    def pedir(self, quadros, rotulo, agora, *, prioridade=1):
        with self._lock:
            if self._fila and agora < self._vence and prioridade <= self._prioridade:
                return False
            self._fila = deque(quadros)
            self._vence = agora + 7
            self._prioridade = prioridade
            self._rotulo = rotulo
            return True

    def retirar(self, agora, *, somente_prioritario=False):
        with self._lock:
            if agora >= self._vence:
                self._fila.clear()
            if not self._fila or (somente_prioritario and self._prioridade < 2):
                return None, None
            pkt, rotulo = self._fila.popleft(), self._rotulo
            self._rotulo = None
            return pkt, rotulo


@lru_cache(maxsize=48)
def som_original(grupo, ganho=1.0):
    from cozmo_companion.display.ankiface import GRUPOS
    from cozmo_companion.voice.tts import _load_wav

    ronco = grupo in ("Ronco1", "Ronco2", "Ronco3")
    novo = bool(re.fullmatch(
        r"(?:Pet(?:Alegria|Risada|Surpresa|Curioso|Ideia|Soluco|Empolgado|Desconfiado|Resmungo|Suspiro)|Wake(?:Ronquinho|Acordar|Espreguica))[1-3]",
        grupo or "",
    ))
    if grupo not in GRUPOS and not ronco and not novo:
        return ()
    arquivo = Path(__file__).resolve().parents[3] / "data" / "sons-anki" / f"{grupo}.wav"
    if not arquivo.is_file() or arquivo.stat().st_size > (36000 if ronco or novo else 16000):
        return ()
    limite = 24 if ronco or grupo.startswith("Wake") else 18 if novo else 9
    return tuple(_load_wav(arquivo, ganho=ganho)[:limite])
