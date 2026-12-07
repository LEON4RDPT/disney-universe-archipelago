"""Opções da Disney Universe (yaml do jogador)."""
from dataclasses import dataclass

from Options import DeathLink, PerGameCommonOptions, Range, Toggle


class CostumesInGoal(Toggle):
    """Meta: acabar os 6 mundos — todos os cenários e níveis até ao second try (72 checks
    `secondTry`). Ligado: a meta exige TAMBÉM os level ups de todos os costumes (135 checks
    `Check_Costume_*_LevelUp*`)."""
    display_name = "Costumes in Goal"


class MonsterTraps(Range):
    """Quantos itens Trap_Monsters entram na seed (tiram o lugar a estrelas e powerups). Ao
    receber um, nascem vários inimigos à tua volta — só se estiveres num nível; fora é ignorado."""
    display_name = "Monster Traps"
    range_start = 0
    range_end = 150
    default = 50


@dataclass
class DisneyUniverseOptions(PerGameCommonOptions):
    costumes_in_goal: CostumesInGoal
    monster_traps: MonsterTraps
    death_link: DeathLink
