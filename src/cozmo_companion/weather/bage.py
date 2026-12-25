"""Clima de Bagé via Open-Meteo (sem API key)."""

from __future__ import annotations

import logging
import math
import os
import time
from dataclasses import dataclass

import requests

logger = logging.getLogger("cozmo.weather")

BAGE_LAT = -31.3317
BAGE_LON = -54.1069
FUSO = "America/Sao_Paulo"


@dataclass
class Clima:
    temperatura_c: float
    atualizado_em: float
    chuva_3h: int | None = None
    codigo_previsao: int | None = None


class BageWeather:
    def __init__(self) -> None:
        self.lat = float(os.environ.get("BAGE_LAT", BAGE_LAT))
        self.lon = float(os.environ.get("BAGE_LON", BAGE_LON))
        self.cidade = os.environ.get("BAGE_CIDADE", "Bagé-RS")
        self.tz = os.environ.get("BAGE_TZ", FUSO)
        self.cache_seg = float(os.environ.get("WEATHER_CACHE_S", 600))
        self._cache: Clima | None = None

    def _buscar(self) -> Clima | None:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": self.lat,
            "longitude": self.lon,
            "current": "temperature_2m",
            "timezone": self.tz,
            "hourly": "precipitation_probability,weather_code",
            "forecast_hours": 4,
        }
        try:
            r = requests.get(url, params=params, timeout=8)
            r.raise_for_status()
            dados = r.json()
            temp = float(dados["current"]["temperature_2m"])
            if not math.isfinite(temp):
                return None
            horario = dados.get("hourly") or {}
            agora = dados["current"].get("time", "")
            probs = [
                v for t, v in zip(horario.get("time", ()), horario.get("precipitation_probability", ()))
                if t > agora and isinstance(v, (int, float)) and 0 <= v <= 100
            ][:3]
            codigos = [
                int(v) for t,v in zip(horario.get("time", ()), horario.get("weather_code", ()))
                if t > agora and isinstance(v, (int,float)) and 0 <= v <= 99
            ][:3]
            return Clima(temp, time.time(), round(max(probs)) if probs else None,
                         max(codigos) if codigos else None)
        except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
            logger.warning("Clima indisponível: %s", exc)
            return None

    def clima(self) -> Clima | None:
        if self._cache and (time.time() - self._cache.atualizado_em) < self.cache_seg:
            return self._cache
        novo = self._buscar()
        if novo:
            self._cache = novo
        return self._cache

    def temperatura(self) -> float | None:
        c = self.clima()
        return c.temperatura_c if c else None

    def frase(self) -> str:
        t = self.temperatura()
        if t is None:
            return f"Não consegui ver a temperatura de {self.cidade} agora."
        graus = round(t)
        return f"Em {self.cidade} estão {graus} graus agora."

    def texto_tela(self) -> str:
        t = self.temperatura()
        if t is None:
            return f"{self.cidade} ?C"
        return f"{self.cidade} {round(t)}C"
