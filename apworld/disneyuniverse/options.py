"""Opções da Disney Universe (yaml do jogador)."""
from dataclasses import dataclass

from Options import Choice, PerGameCommonOptions


class Goal(Choice):
    """O que tem de acontecer para ganhar a seed (o cliente envia StatusUpdate)."""
    display_name = "Goal"
    option_all_worlds = 0      # receber os 6 mundos (caminho curto)
    option_all_checks = 1      # enviar as 441 checks todas
    default = 0


@dataclass
class DisneyUniverseOptions(PerGameCommonOptions):
    goal: Goal
