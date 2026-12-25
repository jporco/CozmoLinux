"""Rosto OLED em pacotes DisplayImage — procedural no estilo Cozmo.

O caminho da base não pode usar o AnimationController 30fps continuamente,
porque no HW5 real isso travou RX e voltou para COZMO 01. Este módulo renderiza
frames proceduralmente usando o mesmo modelo visual do pycozmo e envia só
keyframes pelo keeper leve.
"""

from __future__ import annotations

import math
import random
import threading
import time
from collections import deque
from functools import lru_cache
import logging

import numpy as np
from PIL import Image
from pycozmo import image_encoder, protocol_encoder
from pycozmo.procedural_face import ProceduralFace

_visible_lock = threading.Lock()
_visible_idx = 0
_reaction_expr: str | None = None
_reaction_frames = 0
_reaction_key = ""
_reaction_total = 0
_reaction_until = 0.0
_reaction_gaze = (0, 0)
_idle_expr: str = "idle"
_idle_hold_frames = 0
_recent_exprs: deque[str] = deque(maxlen=5)
_rng = random.Random()
_pet_recentes: deque[str] = deque(maxlen=3)
_wake_recentes: deque[str] = deque(maxlen=3)
_sons_recentes: deque[str] = deque(maxlen=4)
logger = logging.getLogger("cozmo.rosto")

LARGURA = 128
ALTURA = 32

_ALIASES = {
    "idle": "idle",
    "curious": "curious",
    "wake": "curious",
    "focused": "focused",
    "sound": "surprise",
    "face": "happy",
    "motion": "curious",
    "surprise": "surprise",
    "awe": "awe",
    "happy": "happy",
    "pet": "glee",
    "glee": "glee",
    "sleep": "sleepy",
    "sleepy": "sleepy",
    "dark": "sleepy",
    "escuro": "sleepy",
    "bored": "bored",
    "annoyed": "annoyed",
    "skeptical": "skeptical",
    "worried": "worried",
    "sad": "sad",
    "angry": "angry",
    "scared": "scared",
    "blink": "blink",
}

_IDLE_POOL: tuple[tuple[str, float], ...] = (
    # Na câmera/OLED real, diferenças sutis somem. O "idle" fica leve e o
    # descanso vira uma rotação de micro-estados, sem depender de comandos.
    ("curious", 13),
    ("focused", 11),
    ("skeptical", 9),
    ("happy", 8),
    ("bored", 7),
    ("awe", 6),
    ("worried", 6),
    ("surprise", 5),
    ("glee", 4),
    ("annoyed", 4),
    ("scared", 3),
    ("sad", 3),
    ("idle", 2),
)

_GESTOS = {
    "esquerda": (("curious", -11, -2), ("idle", -5, 0)),
    "direita": (("curious", 11, -2), ("idle", 5, 0)),
    "alto": (("awe", 0, -7), ("curious", 5, -2)),
    "sorriso": (("happy", 0, -3), ("blink", 0, 0), ("happy", 0, 0)),
    "piscada": (("blink", 0, 0), ("idle", 0, 0)),
    "curiosidade": (("curious", -5, 3), ("awe", -5, -4)),
}
_REACTION_POSES = {
    "pet": ("glee", "happy", "blink", "glee", "happy", "idle"),
    "sound": ("surprise", "curious", "focused", "happy"),
    "wake": ("awe", "curious", "happy"),
    "face": ("happy", "curious", "happy"),
    "motion": ("curious", "focused", "idle"),
    "shake": ("surprise", "worried", "blink", "curious"),
    "pickup": ("surprise", "awe", "curious"),
    "put_down": ("blink", "happy", "idle"),
    "pet_feliz": ("glee", "happy", "blink", "glee", "happy"),
    "pet_susto": ("surprise", "scared", "awe", "happy", "idle"),
    "pet_brinca": ("awe", "glee", "blink", "curious", "happy"),
    "pet_curioso": ("curious", "skeptical", "awe", "happy", "idle"),
    "pet_calmo": ("happy", "blink", "happy", "sleepy", "idle"),
    "pet_risada": ("glee", "blink", "glee", "blink", "happy"),
    "pet_soluco": ("surprise", "blink", "awe", "blink", "happy"),
    "pet_empolgado": ("awe", "surprise", "glee", "happy", "glee"),
    "pet_ideia": ("focused", "curious", "awe", "glee", "happy"),
    "pet_piscadinha": ("happy", "focused", "blink", "glee", "idle"),
    "pet_desconfiado": ("skeptical", "focused", "curious", "blink", "happy"),
    "pet_resmungo": ("annoyed", "skeptical", "surprise", "happy", "idle"),
    "pet_alivio": ("worried", "blink", "happy", "sleepy", "idle"),
    "wake_curioso": ("sleepy", "blink", "curious", "happy"),
    "wake_surpresa": ("blink", "surprise", "awe", "happy"),
    "wake_feliz": ("sleepy", "blink", "glee", "happy"),
    "wake_resmungao": ("sleepy", "annoyed", "blink", "curious", "idle"),
    "wake_espreguica": ("sleepy", "blink", "awe", "curious", "happy"),
    "wake_ronquinho": ("blink", "sleepy", "surprise", "curious", "idle"),
    "wake_confuso": ("sleepy", "skeptical", "blink", "curious", "happy"),
    "wake_animado": ("blink", "awe", "glee", "happy", "glee"),
}
_REACTION_PRIORITY = {"motion": 0, "face": 1, "pet": 3, "wake": 3, "shake": 3}
def _sons(prefixo: str, n: int = 3) -> tuple[str, ...]:
    return tuple(f"{prefixo}{i}" for i in range(1, n + 1))


# Todos os sons são os efeitos do robô existentes no pacote local, nunca
# sintetizados. Os grupos antigos continuam como alternativas compatíveis.
_PET_SONS = {
    "pet_feliz": _sons("PetAlegria") + ("CodeLabHappy",),
    "pet_susto": _sons("PetSurpresa") + ("CodeLabAmazed",),
    "pet_brinca": _sons("PetRisada") + _sons("PetSoluco") + ("Hiccup",),
    "pet_curioso": _sons("PetCurioso") + ("CodeLabSquint1",),
    "pet_risada": _sons("PetRisada"), "pet_soluco": _sons("PetSoluco"),
    "pet_empolgado": _sons("PetEmpolgado", 2) + _sons("PetAlegria"),
    "pet_ideia": _sons("PetIdeia"),
    "pet_piscadinha": _sons("PetAlegria") + _sons("PetCurioso"),
    "pet_desconfiado": _sons("PetDesconfiado", 2) + _sons("PetCurioso"),
    "pet_resmungo": _sons("PetResmungo", 2),
    "pet_alivio": _sons("PetSuspiro", 2),
    "wake_curioso": _sons("PetCurioso") + ("CodeLabSquint1",),
    "wake_surpresa": _sons("PetSurpresa") + ("CodeLabAmazed",),
    "wake_feliz": _sons("PetAlegria") + ("CodeLabHappy",),
    "wake_resmungao": _sons("PetResmungo", 2) + _sons("WakeRonquinho", 2),
    "wake_espreguica": _sons("WakeEspreguica", 2) + _sons("WakeAcordar", 2),
    "wake_ronquinho": _sons("WakeRonquinho", 2),
    "wake_confuso": _sons("PetDesconfiado", 2) + _sons("PetCurioso"),
    "wake_animado": _sons("WakeAcordar", 2) + _sons("PetAlegria"),
}
_AMBIENTE_SONS = {
    "CodeLabHappy": _PET_SONS["pet_risada"] + _PET_SONS["pet_feliz"],
    "CodeLabAmazed": _PET_SONS["pet_ideia"] + _PET_SONS["pet_susto"],
    "CodeLabSquint1": _PET_SONS["pet_curioso"],
    "Hiccup": _PET_SONS["pet_soluco"],
    "CodeLabBored": _PET_SONS["pet_alivio"],
}


def escolher_reacao_carinho(*, acordando: bool = False) -> str:
    """Variedade sem repetir as três últimas respostas; nenhum comando de motor."""
    pesos = (
        (("wake_curioso", 4), ("wake_surpresa", 2), ("wake_feliz", 4), ("wake_resmungao", 2),
         ("wake_espreguica", 3), ("wake_ronquinho", 2), ("wake_confuso", 2), ("wake_animado", 3))
        if acordando else
        (("pet_feliz", 5), ("pet_susto", 2), ("pet_brinca", 4), ("pet_curioso", 3),
         ("pet_calmo", 2), ("pet_risada", 4), ("pet_soluco", 2), ("pet_empolgado", 3),
         ("pet_ideia", 3), ("pet_piscadinha", 2), ("pet_desconfiado", 2),
         ("pet_resmungo", 1), ("pet_alivio", 2))
    )
    with _visible_lock:
        recentes = _wake_recentes if acordando else _pet_recentes
        candidatos = [(k, peso) for k, peso in pesos if k not in recentes]
        nomes, chances = zip(*candidatos)
        escolhido = _rng.choices(nomes, weights=chances, k=1)[0]
        recentes.append(escolhido)
        return escolhido


def _escolher_som(candidatos: tuple[str, ...]) -> str | None:
    if not candidatos:
        return None
    with _visible_lock:
        disponiveis = [nome for nome in candidatos if nome not in _sons_recentes]
        if not disponiveis:
            # Se uma categoria tiver poucas alternativas, prioriza a menos recente.
            disponiveis = sorted(candidatos, key=lambda n: list(_sons_recentes).index(n))[:1]
        escolhido = _rng.choice(disponiveis)
        _sons_recentes.append(escolhido)
        return escolhido


def som_da_reacao(tipo: str | None) -> str | None:
    return _escolher_som(_PET_SONS.get(tipo or "", ()))


def som_ambiente(grupo: str) -> str | None:
    return _escolher_som(_AMBIENTE_SONS.get(grupo, ()))


def _prioridade(tipo: str) -> int:
    return 3 if tipo.startswith(("pet_", "wake_")) else _REACTION_PRIORITY.get(tipo, 2)

def solicitar_reacao_visual(
    tipo: str, *, frames: int = 5, olhar: tuple[float, float] = (0.0, 0.0)
) -> None:
    """Agenda uma expressão curta para o keeper OLED da base."""
    global _reaction_expr, _reaction_frames, _reaction_total, _idle_hold_frames
    global _reaction_key, _reaction_until, _reaction_gaze
    agora = time.monotonic()
    with _visible_lock:
        passivo = tipo in ("face", "motion")
        if agora < _reaction_until and (_reaction_frames or passivo):
            if tipo == _reaction_key:
                # Rosto detectado em quadros consecutivos atualiza a direção,
                # sem reiniciar a expressão nem estender sua duração.
                _reaction_gaze = _quantizar_olhar(olhar)
                return
            if _prioridade(tipo) < _prioridade(_reaction_key):
                return
        _reaction_key = tipo
        _reaction_expr = _REACTION_POSES.get(tipo, (_normalizar_expr(tipo),))[0]
        _reaction_total = _reaction_frames = max(1, min(6, int(frames)))
        _reaction_until = agora + 9.0
        _reaction_gaze = _quantizar_olhar(olhar)
        _idle_hold_frames = 0


def _quantizar_olhar(olhar: tuple[float, float]) -> tuple[int, int]:
    x, y = olhar
    return round(max(-1.0, min(1.0, x)) * 3) * 4, round(max(-1.0, min(1.0, y)) * 2) * 3


def _consumir_reacao() -> tuple[str, str, int, tuple[int, int]] | None:
    global _reaction_frames
    with _visible_lock:
        if time.monotonic() >= _reaction_until:
            _reaction_frames = 0
        if not _reaction_frames or _reaction_expr is None:
            return None
        passo = _reaction_total - _reaction_frames
        _reaction_frames -= 1
        return _reaction_key, _reaction_expr, passo, _reaction_gaze


def _normalizar_expr(tipo: str | None) -> str:
    return _ALIASES.get((tipo or "").strip().lower(), "curious")


def _reset_estado_para_teste(seed: int = 1) -> None:
    """Reseta o gerador procedural para testes determinísticos."""
    global _visible_idx, _reaction_expr, _reaction_frames, _reaction_until
    global _idle_expr, _idle_hold_frames
    with _visible_lock:
        _visible_idx = 0
        _reaction_expr = None
        _reaction_frames = 0
        _reaction_until = 0.0
        _idle_expr = "idle"
        _idle_hold_frames = 0
        _recent_exprs.clear()
        _pet_recentes.clear()
        _wake_recentes.clear()
        _sons_recentes.clear()
        _rng.seed(seed)


def _encode_face(im: Image.Image) -> protocol_encoder.DisplayImage:
    arr = np.array(im)
    if arr.ndim >= 2 and (arr.shape[0] != ALTURA or arr.shape[1] != LARGURA):
        pil = Image.fromarray(arr).resize((LARGURA, ALTURA))
    else:
        pil = Image.fromarray(arr)
    if pil.size != (LARGURA, ALTURA):
        pil = pil.resize((LARGURA, ALTURA))
    if pil.mode != "1":
        pil = pil.convert("1")
    enc = image_encoder.ImageEncoder(pil)
    return protocol_encoder.DisplayImage(image=bytes(enc.encode()))


def _base_face(idx: int) -> ProceduralFace:
    face = ProceduralFace(width=128, height=64)
    # Olhos um pouco mais próximos, como no app original.
    face.eyes[0].center_x += 9
    face.eyes[1].center_x -= 9
    # Saccades discretos e irregulares. O keeper roda lento, então cada frame
    # precisa parecer vivo sem depender de 30fps.
    fase_x = (-8, -4, 0, 5, 8, 2, -5, 0)[(idx // 3) % 8]
    fase_y = (0, -7, -2, 4, 0, -4, 5, 0)[(idx // 5) % 8]
    face.center_x = fase_x
    face.center_y = fase_y + math.sin(idx * 0.45) * 2.0
    return face


def _set_top(face: ProceduralFace, y: float, *, bend: float = 0.25, angle_l: float = 0.0, angle_r: float = 0.0) -> None:
    face.eyes[0].lids[0].y = y
    face.eyes[1].lids[0].y = y
    face.eyes[0].lids[0].bend = bend
    face.eyes[1].lids[0].bend = bend
    face.eyes[0].lids[0].angle = angle_l
    face.eyes[1].lids[0].angle = angle_r


def _set_bottom(face: ProceduralFace, y: float, *, bend: float = 0.25, angle_l: float = 0.0, angle_r: float = 0.0) -> None:
    face.eyes[0].lids[1].y = y
    face.eyes[1].lids[1].y = y
    face.eyes[0].lids[1].bend = bend
    face.eyes[1].lids[1].bend = bend
    face.eyes[0].lids[1].angle = angle_l
    face.eyes[1].lids[1].angle = angle_r


def _aplicar_expr(face: ProceduralFace, expr: str, idx: int) -> None:
    expr = _normalizar_expr(expr)
    pulse = math.sin(idx * 0.7) * 0.04

    if expr == "idle":
        face.eyes[0].scale_y = 0.92 + pulse
        face.eyes[1].scale_y = 0.92 - pulse
        return

    if expr == "curious":
        face.eyes[0].scale_x = 1.12
        face.eyes[0].scale_y = 1.06
        face.eyes[1].scale_x = 0.92
        face.eyes[1].scale_y = 0.82
        face.eyes[0].angle = -2
        face.eyes[1].angle = 2
        face.center_x += 5
        return

    if expr == "focused":
        face.eyes[0].scale_y = 0.72
        face.eyes[1].scale_y = 0.72
        face.eyes[0].scale_x = 1.12
        face.eyes[1].scale_x = 1.12
        _set_top(face, 0.18, bend=0.15)
        _set_bottom(face, 0.12, bend=0.1)
        return

    if expr == "skeptical":
        face.eyes[0].scale_y = 0.72
        face.eyes[1].scale_y = 0.95
        _set_top(face, 0.22, bend=0.2, angle_l=-7, angle_r=4)
        face.center_x -= 4
        return

    if expr == "happy":
        face.eyes[0].scale_x = 1.12
        face.eyes[1].scale_x = 1.12
        face.eyes[0].scale_y = 0.74
        face.eyes[1].scale_y = 0.74
        _set_bottom(face, 0.28, bend=0.45)
        face.center_y -= 5
        return

    if expr == "glee":
        face.eyes[0].scale_x = 1.35
        face.eyes[1].scale_x = 1.35
        face.eyes[0].scale_y = 0.62
        face.eyes[1].scale_y = 0.62
        _set_bottom(face, 0.34, bend=0.65)
        face.center_y -= 6
        return

    if expr == "surprise":
        face.eyes[0].scale_x = 1.05
        face.eyes[1].scale_x = 1.05
        face.eyes[0].scale_y = 1.18
        face.eyes[1].scale_y = 1.18
        face.center_y -= 5
        return

    if expr == "awe":
        face.eyes[0].scale_x = 1.25
        face.eyes[1].scale_x = 1.25
        face.eyes[0].scale_y = 1.22
        face.eyes[1].scale_y = 1.22
        face.center_y -= 4
        return

    if expr == "worried":
        face.eyes[0].scale_y = 0.88
        face.eyes[1].scale_y = 0.88
        _set_top(face, 0.15, bend=0.25, angle_l=7, angle_r=-7)
        _set_bottom(face, 0.10, bend=0.1)
        face.center_y += 4
        return

    if expr == "sad":
        face.eyes[0].scale_y = 0.72
        face.eyes[1].scale_y = 0.72
        _set_top(face, 0.28, bend=0.25, angle_l=8, angle_r=-8)
        _set_bottom(face, 0.18, bend=0.2)
        face.center_y += 10
        return

    if expr == "bored":
        face.eyes[0].scale_x = 1.25
        face.eyes[1].scale_x = 1.25
        face.eyes[0].scale_y = 0.40
        face.eyes[1].scale_y = 0.40
        _set_top(face, 0.30, bend=0.15)
        face.center_y += 5
        return

    if expr == "annoyed":
        face.eyes[0].scale_y = 0.55
        face.eyes[1].scale_y = 0.55
        _set_top(face, 0.33, bend=0.2, angle_l=-6, angle_r=6)
        face.eyes[0].angle = -2
        face.eyes[1].angle = 2
        return

    if expr == "angry":
        face.eyes[0].scale_y = 0.62
        face.eyes[1].scale_y = 0.62
        face.eyes[0].scale_x = 1.12
        face.eyes[1].scale_x = 1.12
        _set_top(face, 0.35, bend=0.15, angle_l=-12, angle_r=12)
        _set_bottom(face, 0.10, bend=0.1, angle_l=4, angle_r=-4)
        return

    if expr == "scared":
        face.eyes[0].scale_y = 1.12
        face.eyes[1].scale_y = 1.12
        _set_bottom(face, 0.18, bend=0.3)
        face.center_y -= 3
        return

    if expr == "sleepy":
        face.eyes[0].scale_x = 1.35
        face.eyes[1].scale_x = 1.35
        face.eyes[0].scale_y = 0.22
        face.eyes[1].scale_y = 0.22
        _set_top(face, 0.40, bend=0.6)
        face.center_y += 7
        return

    if expr == "blink":
        # Nunca y=0: a OLED não pode parecer apagada.
        face.eyes[0].scale_x = 1.65
        face.eyes[1].scale_x = 1.65
        face.eyes[0].scale_y = 0.18
        face.eyes[1].scale_y = 0.18
        face.center_y += 2


def _render_olhos_visiveis(
    expr: str, idx: int, *, olhar: tuple[int, int] | None = None
) -> Image.Image:
    face = _base_face(idx)
    if olhar is not None:
        face.center_x, face.center_y = olhar
    _aplicar_expr(face, expr, idx)
    for eye in face.eyes:
        # A câmera/webcam e o OLED real deixam diferenças sutis parecidas.
        # Aumenta a assinatura visual sem voltar ao desenho genérico antigo.
        eye.scale_x *= 1.18
        eye.scale_y *= 1.08
    im64 = face.render()
    im32 = Image.fromarray(np.array(im64)[::2]).convert("1")
    return im32.resize((LARGURA, ALTURA)) if im32.size != (LARGURA, ALTURA) else im32


@lru_cache(maxsize=96)
def _pose_keeper(expr: str, x: int, y: int) -> bytes:
    im = _render_olhos_visiveis(expr, 0, olhar=(x, y))
    if im.getbbox() is None:
        im = _render_olhos_visiveis("idle", 0)
    return bytes(image_encoder.ImageEncoder(im).encode())


class OlhosKeeper:
    """Varia o conteúdo de uma vaga do keeper, mantendo o mesmo ritmo de TX."""

    def __init__(self) -> None:
        self._espera = 2
        self._gesto: deque[tuple[str, int, int]] = deque()
        self._recentes: deque[str] = deque(maxlen=3)
        self.gestos = 0
        self.reacao_atual: str | None = None
        self.reacao_inicio = False
        self._sono_frame = 0

    def proximo(self, *, dormindo: bool = False, noite: bool = False) -> protocol_encoder.DisplayImage | None:
        self.reacao_atual = None
        self.reacao_inicio = False
        if dormindo:
            # OLED continua ligado, apenas olhos fechados e respiração visual leve.
            self._gesto.clear()
            self._sono_frame += 1
            pose = "sleepy" if self._sono_frame % 8 in (0, 1) else "blink"
            return protocol_encoder.DisplayImage(image=_pose_keeper(pose, 0, 0))
        self._sono_frame = 0
        reacao = _consumir_reacao()
        if reacao is not None:
            tipo, expr, passo, (x, y) = reacao
            self.reacao_atual = tipo
            self.reacao_inicio = passo == 0
            sequencia = _REACTION_POSES.get(tipo, (expr, "idle"))
            self._gesto.clear()
            self._espera = 3
            if passo == 0:
                logger.info("OLED reação: %s", tipo)
            pose = sequencia[min(passo, len(sequencia) - 1)]
            return protocol_encoder.DisplayImage(image=_pose_keeper(pose, x, y))

        if not self._gesto:
            if self._espera > 0:
                self._espera -= 1
                if noite:
                    return protocol_encoder.DisplayImage(image=_pose_keeper("idle", 0, 0))
                return None
            pool = ("sorriso", "piscada", "curiosidade", "esquerda", "direita") if noite else tuple(_GESTOS)
            candidatos = [nome for nome in pool if nome not in self._recentes] or list(pool)
            nome = _rng.choice(candidatos)
            self._recentes.append(nome)
            self._gesto.extend(_GESTOS[nome])
            self._espera = _rng.randint(6, 14) if noite else _rng.randint(2, 5)
            self.gestos += 1
        return protocol_encoder.DisplayImage(image=_pose_keeper(*self._gesto.popleft()))


def _expressao_idle(idx: int) -> str:
    global _idle_expr, _idle_hold_frames
    # Piscadas são raras e curtas; não entram como "estado" para não virar
    # repetição visível em 0.5 Hz.
    if idx % 29 == 7 or idx % 47 == 19:
        return "blink"

    if _idle_hold_frames > 0:
        _idle_hold_frames -= 1
        return _idle_expr

    candidatos = [
        (expr, peso)
        for expr, peso in _IDLE_POOL
        if expr not in _recent_exprs
    ]
    if not candidatos:
        candidatos = list(_IDLE_POOL)
    exprs, pesos = zip(*candidatos)
    _idle_expr = _rng.choices(exprs, weights=pesos, k=1)[0]
    _recent_exprs.append(_idle_expr)
    # Não segura por padrão. A taxa real pode cair para 0.5 Hz em link ruim; se
    # segurarmos frames aqui, a webcam enxerga sempre as mesmas 2-3 expressões.
    _idle_hold_frames = 0
    return _idle_expr


def _proximo_frame_visivel() -> Image.Image:
    global _visible_idx
    reacao = _consumir_reacao()
    with _visible_lock:
        _visible_idx += 1
        idx = _visible_idx
        if reacao:
            tipo, fallback, passo, gaze = reacao
            poses = _REACTION_POSES.get(tipo, (fallback, "idle"))
            expr = poses[min(passo, len(poses) - 1)]
        else:
            expr, gaze = _expressao_idle(idx), None
    if idx % 12 == 0:
        logger.info("OLED procedural expressão=%s frame=%d", expr, idx)
    return _render_olhos_visiveis(expr, idx, olhar=gaze)


def pkt_rosto_neutro() -> protocol_encoder.DisplayImage:
    """Frame estático (fallback)."""
    return _encode_face(_render_olhos_visiveis("idle", 0))


def pkt_rosto_procedural(cli=None) -> protocol_encoder.DisplayImage:
    """Um frame procedural — thread-safe para DisplayKeeper e main loop."""
    del cli
    return _encode_face(_proximo_frame_visivel())
