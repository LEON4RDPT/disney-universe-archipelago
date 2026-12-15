"""Disney Universe player options (YAML)."""
from dataclasses import dataclass

from Options import DeathLink, PerGameCommonOptions, Range, Toggle


class CostumesInGoal(Toggle):
    """The goal is to finish every scenario and level of the 6 worlds a second time (72 checks).
    When enabled, the goal also needs every costume level-up (135 more checks)."""
    display_name = "Costumes in Goal"


class MonsterTraps(Range):
    """How many Monster Traps are in the item pool (they take the place of level-up stars and
    power-ups). Receiving one spawns a pack of enemies around you, but only while you are inside a
    level; outside a level it is ignored."""
    display_name = "Monster Traps"
    range_start = 0
    range_end = 150
    default = 50


@dataclass
class DisneyUniverseOptions(PerGameCommonOptions):
    costumes_in_goal: CostumesInGoal
    monster_traps: MonsterTraps
    death_link: DeathLink
