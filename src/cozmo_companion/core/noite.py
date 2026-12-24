"""Janela noturna local e cadência; sem acesso ao Cozmo, áudio ou OLED."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
import math
import os

logger = logging.getLogger("cozmo.noite")


def minuto_local() -> int:
    agora = datetime.now()
    return agora.hour * 60 + agora.minute


def _minuto(texto: str) -> int:
    """Aceita HH:MM; não transforma configuração inválida em sono integral."""
    hora, minuto = texto.strip().split(":")
    h, m = int(hora), int(minuto)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(texto)
    return h * 60 + m


def dentro_da_janela(minuto: int, inicio: int, fim: int) -> bool:
    if inicio == fim:
        return False
    if inicio < fim:
        return inicio <= minuto < fim
    return minuto >= inicio or minuto < fim


def _limite(nome: str, padrao: float, *, minimo: float) -> float:
    try:
        valor = float(os.environ.get(nome, str(padrao)))
        if not math.isfinite(valor):
            raise ValueError
        return max(minimo, valor)
    except ValueError:
        logger.warning("%s inválido; usando %.0fs", nome, padrao)
        return padrao


def _faixa(prefixo: str, padrao: tuple[float, float], minimo: float) -> tuple[float, float]:
    lo = _limite(f"COZMO_NOITE_{prefixo}_MIN_S", padrao[0], minimo=minimo)
    hi = _limite(f"COZMO_NOITE_{prefixo}_MAX_S", padrao[1], minimo=minimo)
    return lo, max(lo, hi)


@dataclass(frozen=True)
class ConfigNoite:
    habilitada: bool
    inicio: int
    fim: int
    entrada: tuple[float, float]
    sono: tuple[float, float]
    acordado: tuple[float, float]
    ronco: tuple[float, float]
    ronco_habilitado: bool = True

    @classmethod
    def carregar(cls) -> ConfigNoite:
        habilitada = os.environ.get("COZMO_NOITE", "0") == "1"
        try:
            inicio = _minuto(os.environ.get("COZMO_NOITE_INICIO", "22:00"))
            fim = _minuto(os.environ.get("COZMO_NOITE_FIM", "07:00"))
        except ValueError:
            logger.warning("Horário noturno inválido; desativando ciclo seguro")
            habilitada = False
            inicio, fim = 22 * 60, 7 * 60
        return cls(
            habilitada=habilitada,
            inicio=inicio,
            fim=fim,
            entrada=_faixa("ESPERA", (45.0, 120.0), 15.0),
            sono=_faixa("SONO", (1800.0, 3000.0), 120.0),
            acordado=_faixa("ACORDADO", (120.0, 300.0), 60.0),
            ronco=_faixa("RONCO", (480.0, 1080.0), 120.0),
            ronco_habilitado=os.environ.get("COZMO_NOITE_RONCO", "1") == "1",
        )

    def ativa(self, minuto: int | None = None) -> bool:
        return self.habilitada and dentro_da_janela(
            minuto_local() if minuto is None else minuto, self.inicio, self.fim
        )
