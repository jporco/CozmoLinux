"""Política — guardian NÃO reinicia companion se ping OK (evita desconectar)."""

from __future__ import annotations

import time
import json
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from pathlib import Path

from cozmo_companion.guardian.core.health import Saude
from cozmo_companion.guardian.core import actions
from cozmo_companion.core.paths import health_file

logger = logging.getLogger("cozmo.guardian.policy")


class AcaoGuardian(Enum):
    NADA = auto()
    REINICIAR = auto()
    REINICIAR_TRAVADO = auto()
    WIFI_APENAS = auto()
    PERFIL_ESTAVEL = auto()
    PERFIL_NORMAL = auto()


@dataclass
class EstadoGuardian:
    iniciado_em: float = field(default_factory=time.monotonic)
    ultimo_restart: float | None = None
    restarts_janela: list[float] = field(default_factory=list)
    perfil_estavel: bool = False
    ciclos_ok: int = 0
    ultimo_wifi: float = 0.0
    ultimo_trim_log: float = 0.0
    servico_off_desde: float | None = None
    servico_on_desde: float | None = None
    heartbeat_ja_valido: bool = False
    heartbeat_ausente_desde: float | None = None
    heartbeat_ultimo_aviso: float | None = None
    ultimo_trim_deferido: bool = False

    def registrar_restart(self, *, iniciou: bool = False) -> None:
        agora = time.monotonic()
        if iniciou:
            self.servico_on_desde = agora
            self.heartbeat_ja_valido = False
            self.heartbeat_ausente_desde = None
            self.heartbeat_ultimo_aviso = None
        self.ultimo_restart = agora
        self.restarts_janela = [t for t in self.restarts_janela if agora - t < 900]
        self.restarts_janela.append(agora)

    def pode_reiniciar(self, cooldown_s: float) -> bool:
        if self.ultimo_restart is None:
            return True
        return time.monotonic() - self.ultimo_restart >= cooldown_s

    def marcar_servico(self, ativo: bool) -> None:
        if ativo:
            if self.servico_on_desde is None:
                self.servico_on_desde = (
                    time.monotonic() if self.servico_off_desde is not None else self.iniciado_em
                )
            self.servico_off_desde = None
        elif self.servico_off_desde is None:
            self.servico_off_desde = time.monotonic()
            self.servico_on_desde = None
            self.heartbeat_ja_valido = False
            self.heartbeat_ausente_desde = None
            self.heartbeat_ultimo_aviso = None


def _health_json_idade(root: Path) -> float | None:
    """None distingue heartbeat ausente/inválido de um timestamp estagnado."""
    path = health_file(root)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        ts = datetime.fromisoformat(str(raw["ts"]))
        rx, tx = int(raw["rx"]), int(raw["tx"])
        bateria = float(raw["bateria_v"])
        ratio = float(raw.get("ratio_acum", tx / max(rx, 1)))
        if (
            not isinstance(raw["estado"], str)
            or not raw["estado"]
            or rx < 0
            or tx < 0
            or not math.isfinite(bateria)
            or not math.isfinite(ratio)
        ):
            return None
        idade = time.time() - ts.timestamp()
        # Relógio muito à frente é dado inválido, não evidência de saúde.
        return max(0.0, idade) if idade >= -60.0 else None
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        return None


def decidir(
    saude: Saude,
    estado: EstadoGuardian,
    *,
    root: Path,
    cooldown_restart_s: float = 600.0,
) -> AcaoGuardian:
    import os

    estado.marcar_servico(saude.servico_ativo)

    # Serviço morto — só sobe de novo se ficou parado tempo suficiente (evita restart storm).
    if not saude.servico_ativo:
        morto_s = (
            time.monotonic() - estado.servico_off_desde
            if estado.servico_off_desde is not None
            else 0.0
        )
        limite = float(os.environ.get("GUARDIAN_RESTART_DEAD_S", "120"))
        if morto_s >= limite and estado.pode_reiniciar(cooldown_restart_s):
            return AcaoGuardian.REINICIAR
        return AcaoGuardian.NADA

    # Processo pode continuar "active" enquanto o loop principal morreu.
    # Nesse caso threads OLED antigas ainda escrevem no log, então o heartbeat
    # textual engana. O JSON é escrito apenas pelo loop principal.
    stale_s = float(os.environ.get("GUARDIAN_HEALTH_STALE_S", "240"))
    boot_grace = float(os.environ.get("GUARDIAN_BOOT_GRACE_S", "180"))
    agora = time.monotonic()
    on_desde = estado.servico_on_desde
    passou_boot = on_desde is not None and agora - on_desde >= boot_grace
    idade = _health_json_idade(root)
    if idade is not None:
        estado.heartbeat_ja_valido = True
        estado.heartbeat_ausente_desde = None
        estado.heartbeat_ultimo_aviso = None
        if (
            passou_boot
            and idade >= stale_s
            and estado.pode_reiniciar(cooldown_restart_s)
        ):
            return AcaoGuardian.REINICIAR_TRAVADO
    else:
        if estado.heartbeat_ausente_desde is None:
            estado.heartbeat_ausente_desde = agora
        ausencia = agora - estado.heartbeat_ausente_desde
        tolerancia = float(os.environ.get("GUARDIAN_HEALTH_MISSING_S", str(stale_s)))
        # Um caminho inexistente ou JSON inválido não prova sozinho que o robô
        # travou. Exija que a fonte já tenha escrito um heartbeat válido nesta
        # sessão, ausência sustentada e ausência de sessão saudável recente.
        fallback_vivo = (
            saude.sessao is not None
            and saude.sessao.idade_s < stale_s
            and saude.sessao.estado == "CONNECTED"
            and saude.sessao.rx > 0
            and saude.sessao.ratio < 3.5
        )
        if passou_boot and ausencia >= tolerancia:
            if (
                estado.heartbeat_ja_valido
                and not fallback_vivo
                and estado.pode_reiniciar(cooldown_restart_s)
            ):
                return AcaoGuardian.REINICIAR_TRAVADO
            if (
                estado.heartbeat_ultimo_aviso is None
                or agora - estado.heartbeat_ultimo_aviso >= 300.0
            ):
                estado.heartbeat_ultimo_aviso = agora
                logger.warning(
                    "Heartbeat JSON ausente/inválido há %.0fs; sem evidência suficiente para reiniciar.",
                    ausencia,
                )

    # Sessão UDP recente — companion vivo. ICMP do Cozmo falha intermitentemente
    # mesmo com RX/UDP OK; não reconectar Wi-Fi só por ping.
    s = saude.sessao
    if (
        s
        and s.idade_s < float(os.environ.get("GUARDIAN_SESSAO_FRESH_S", "300"))
    ):
        if s.estado == "CONNECTED" and s.rx > 0 and s.ratio < 3.5:
            estado.ciclos_ok += 1
            if estado.perfil_estavel and estado.ciclos_ok >= 12:
                return AcaoGuardian.PERFIL_NORMAL
            return AcaoGuardian.NADA

    # Ping falhou — reconecta AP se visível ou wlan0 preso em Cozmo.
    if not saude.ping_ok:
        from cozmo_companion.core.conexao import cozmo_ssid_visivel, wlan0_preso_cozmo

        if not cozmo_ssid_visivel(rescan=True) and not wlan0_preso_cozmo():
            return AcaoGuardian.NADA
        wifi_cd = float(os.environ.get("GUARDIAN_WIFI_COOLDOWN_S", "25"))
        if time.monotonic() - estado.ultimo_wifi >= wifi_cd:
            return AcaoGuardian.WIFI_APENAS
        return AcaoGuardian.NADA

    estado.ciclos_ok += 1
    if estado.perfil_estavel and estado.ciclos_ok >= 12:
        return AcaoGuardian.PERFIL_NORMAL

    # Erros UDP / COZMO 01 — companion resolve in-place; guardian só observa.
    return AcaoGuardian.NADA


def executar(acao: AcaoGuardian, root: Path, estado: EstadoGuardian) -> None:
    if acao == AcaoGuardian.NADA:
        return
    if acao == AcaoGuardian.PERFIL_ESTAVEL:
        actions.perfil_estavel(root)
        estado.perfil_estavel = True
        return
    if acao == AcaoGuardian.PERFIL_NORMAL:
        actions.perfil_normal(root)
        estado.perfil_estavel = False
        return
    if acao == AcaoGuardian.WIFI_APENAS:
        actions.reconectar_wifi(root)
        estado.ultimo_wifi = time.monotonic()
        return
    if acao == AcaoGuardian.REINICIAR:
        iniciou = actions.reiniciar_companion()
        estado.registrar_restart(iniciou=iniciou)
        if iniciou:
            actions.aguardar_servico()
        return
    if acao == AcaoGuardian.REINICIAR_TRAVADO:
        iniciou = actions.reiniciar_companion(forcar=True)
        estado.registrar_restart(iniciou=iniciou)
        if iniciou:
            actions.aguardar_servico()
