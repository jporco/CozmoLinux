"""Expressões originais na base, usando as vagas já existentes do OLED."""

from collections import deque

GRUPOS = (
    "CodeLabBlink", "CodeLabSquint1", "CodeLabAmazed",
    "CodeLabHappy", "CodeLabBored", "Hiccup",
)


class VitrineAnki:
    """Escolhe alguns quadros distintos sem enviar nada nem criar threads."""

    def __init__(self, carregar, *, agora: float, grupos=GRUPOS):
        self._carregar = carregar
        self._grupos = tuple(grupos)
        self._cache = {}
        self._cursor = 0
        self._proxima = agora + 12.0
        self._ativos = deque()
        self.grupo = None

    def adiantar(self, agora: float):
        self._ativos.clear()
        self._proxima = agora

    def proximo(self, agora: float, *, livre: bool):
        if not livre:
            self._ativos.clear()
            self._proxima = max(self._proxima, agora + 12.0)
            return None
        if self._ativos:
            return self._ativos.popleft()
        if agora < self._proxima or not self._grupos:
            return None
        # Apenas um grupo por vez, inclusive se faltar um asset.
        grupo = self._grupos[self._cursor]
        self._cursor = (self._cursor + 1) % len(self._grupos)
        if grupo not in self._cache:
            distintos = {}
            for frame in self._carregar(grupo):
                if frame.image:
                    distintos.setdefault(bytes(frame.image), frame)
            quadros = list(distintos.values())
            self._cache[grupo] = (
                tuple(quadros[i] for i in sorted({0, len(quadros) // 2, len(quadros) - 1}))
                if len(quadros) >= 2 else ()
            )
        self._ativos.extend(self._cache[grupo])
        self._proxima = agora + (26.0 if self._ativos else 3.0)
        if not self._ativos:
            return None
        self.grupo = grupo
        return self._ativos.popleft()
