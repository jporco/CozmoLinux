"""Escolha de repertório por intenção sem enviar comandos ao robô."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from cozmo_companion.core.anims import (
    GRUPOS_BASE_DESCANSO,
    GRUPOS_BASE_VIVO,
    GRUPOS_CARINHO_BASE,
    GRUPOS_CARINHO_MESA,
    GRUPOS_CURIOSO,
    GRUPOS_MESA,
    GRUPOS_REACAO,
    GRUPOS_SONO,
    GRUPOS_SUSTO,
    ContextoAnim,
    filtrar_por_contexto,
    pool_variacao_oled_base,
)
from cozmo_companion.core.original_app import grupos_oficiais, grupos_reacao_oficiais


class AnimIntent(str, Enum):
    AMBIENT = "ambient"
    LIGHT = "light"
    FACE_SEEN = "face_seen"
    MOTION = "motion"
    SOUND = "sound"
    NOTIFICATION = "notification"
    PET = "pet"
    SLEEP = "sleep"
    CLIFF = "cliff"
    PICKED_UP = "picked_up"
    SHAKE = "shake"
    PUT_DOWN = "put_down"


@dataclass(frozen=True)
class AnimationDirector:
    """Resolve intenção em grupos candidatos filtrados por contexto."""

    def pool(
        self,
        disponiveis: set[str],
        ctx: ContextoAnim,
        intent: AnimIntent,
    ) -> tuple[str, ...]:
        # O aplicativo oficial é a fonte primária de intenção → grupo. As
        # listas abaixo são apenas fallback para instalação sem os resources.
        oficiais = grupos_reacao_oficiais(intent.value, disponiveis)
        if not oficiais:
            oficiais = grupos_oficiais(intent.value, disponiveis)
        if oficiais:
            pool_oficial = filtrar_por_contexto(
                oficiais,
                disponiveis,
                ctx,
                sem_som_carga=ctx == ContextoAnim.BASE,
            )
            if pool_oficial:
                return pool_oficial
        if intent == AnimIntent.SLEEP:
            candidatos = GRUPOS_SONO
        elif intent == AnimIntent.FACE_SEEN:
            candidatos = GRUPOS_CURIOSO + GRUPOS_BASE_VIVO
        elif intent == AnimIntent.MOTION:
            candidatos = (
                "CodeLabHeadsUp",
                "CodeLabCurious",
                "CodeLabAmazed",
                "InterestedFace",
                "LookInPlaceForFacesHeadMovePause",
                "CodeLabWhew",
            )
        elif intent == AnimIntent.SOUND:
            candidatos = (
                "CodeLabAmazed",
                "CodeLabExcited",
                "CodeLabWhew",
                "CodeLabCurious",
                "InterestedFace",
                "Hiccup",
            )
        elif intent == AnimIntent.NOTIFICATION:
            candidatos = (
                "InterestedFace",
                "CodeLabBlink",
                "LookInPlaceForFacesHeadMovePause",
                "Hiccup",
            )
        elif intent == AnimIntent.PET:
            candidatos = GRUPOS_CARINHO_BASE if ctx != ContextoAnim.MESA else GRUPOS_CARINHO_MESA
        elif intent == AnimIntent.CLIFF:
            candidatos = GRUPOS_SUSTO
        elif intent == AnimIntent.PICKED_UP:
            candidatos = (
                "ReactToPokeReaction",
                "CodeLabAmazed",
                "CodeLabWhew",
                "InterestedFace",
                "CodeLabCurious",
            )
        elif intent == AnimIntent.SHAKE:
            candidatos = (
                "DizzyReactionSoft",
                "DizzyReactionMedium",
                "DizzyReactionHard",
                "CodeLabDizzy",
                "CodeLabWhoa",
                "CodeLabWhew",
                "CodeLabUnhappy",
                "ReactToPokeReaction",
                "CodeLabAmazed",
            )
        elif intent == AnimIntent.PUT_DOWN:
            candidatos = (
                "CodeLabHappy",
                "CodeLabYes",
                "CodeLabReactHappy",
                "InterestedFace",
                "NeutralFace",
            )
        elif intent == AnimIntent.LIGHT:
            candidatos = (
                "CodeLabBlink",
                "CodeLabAmazed",
                "CodeLabCurious",
                "InterestedFace",
                "NeutralFace",
            )
        else:
            candidatos = GRUPOS_BASE_DESCANSO if ctx == ContextoAnim.BASE else GRUPOS_MESA

        return filtrar_por_contexto(
            candidatos,
            disponiveis,
            ctx,
            sem_som_carga=ctx == ContextoAnim.BASE,
        )

    def first_available(
        self,
        disponiveis: set[str],
        ctx: ContextoAnim,
        intent: AnimIntent,
    ) -> str | None:
        pool = self.pool(disponiveis, ctx, intent)
        return pool[0] if pool else None
