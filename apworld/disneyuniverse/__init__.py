"""Disney Universe (DisneyUPC) — APWorld beta.

Lógica PLANA (decisão 2026-11-11): só os 6 `World_*` são itens de progressão; cada mundo é
uma região ligada ao `Menu` com regra `state.has("World_<Token>")` e dentro do mundo tudo é
acessível (sequenciamento S1→S2→S3 fica para depois). A região `Costume Checks` (costumes dos
grupos especiais) é livre. Tabelas geradas por `tools/gen_ap_data.py` em `data/*.json` —
fonte única de nomenclatura, partilhada com o mod.
"""
import json
import os
from typing import Any, Dict

from BaseClasses import Item, Location, Region, ItemClassification
from worlds.AutoWorld import WebWorld, World

from .options import DisneyUniverseOptions

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

def _load(name: str):
    # pkgutil works both from a source folder and from inside a zipped .apworld
    import pkgutil
    return json.loads(pkgutil.get_data(__name__, "data/" + name).decode("utf-8"))

_LOCATIONS = _load("locations.json")["locations"]
_ITEMS = _load("items.json")["items"]
_LOCATION_BY_NAME = {e["name"]: e for e in _LOCATIONS}
_ITEM_BY_NAME = {e["name"]: e for e in _ITEMS}
_REGIONS: Dict[str, list] = {}
for _e in _LOCATIONS:          # level-ups de costume: em QUALQUER nível (Pirates está sempre aberto)
    _REGIONS.setdefault("Costume Checks" if _e["kind"] == "costume" else _e["region"], []).append(_e)
START_WORLD = "World_Pirates"  # aberto de início no jogo (novo save) -> start inventory, fora da pool

_CLASSIFICATION = {
    "progression": ItemClassification.progression,
    "useful": ItemClassification.useful,
    "filler": ItemClassification.filler,
    "trap": ItemClassification.trap,
}

# Distribuição de filler — 441 locations - 51 de base (6 mundos + 45 costumes) = 390 de filler.
# Moedas no máximo 250 por item (Coins_500/1000/2500/Jackpot e "Nada" ficam definidos — ids
# estáveis — mas não entram); o resto são efeitos em jogo. Os Trap_Monsters (opção) tiram o lugar
# às estrelas e aos powerups, metade a cada um.
_FILLER_PLAN = [("Coins_100", 80), ("Coins_250", 60), ("Coins_Random", 20),
                ("Level_Up_Star", 100), ("Random_PowerUp", 130)]
_FILLER_ROUND_ROBIN = ["Level_Up_Star", "Random_PowerUp"]   # sobra (ex.: o lugar do mundo inicial)


class DisneyUniverseItem(Item):
    game = "Disney Universe"


class DisneyUniverseLocation(Location):
    game = "Disney Universe"


class DisneyUniverseWeb(WebWorld):
    """Páginas web da beta — tutorial/game-info por escrever na submissão."""


class DisneyUniverseWorld(World):
    """Disney Universe — plataformas da Disney com 6 mundos × 3 cenários × 3 níveis,
    frascos por nível e 45 personagens compráveis na loja. Beta: lógica plana por mundo."""
    game = "Disney Universe"
    options_dataclass = DisneyUniverseOptions
    options: DisneyUniverseOptions
    topology_present = True

    item_name_to_id = {e["name"]: e["id"] for e in _ITEMS}
    location_name_to_id = {e["name"]: e["id"] for e in _LOCATIONS}
    web = DisneyUniverseWeb()

    def create_regions(self) -> None:
        menu = Region("Menu", self.player, self.multiworld)
        self.multiworld.regions.append(menu)
        for rname, entries in _REGIONS.items():
            region = Region(rname, self.player, self.multiworld)
            region.add_locations({e["name"]: e["id"] for e in entries},
                                 DisneyUniverseLocation)
            self.multiworld.regions.append(region)
            if rname == "Costume Checks":          # região livre — não exige mundo
                menu.connect(region, "Browse Costumes")
            else:                                  # entra-se no mundo com o item dele
                menu.connect(region, f"Enter {rname}",
                             lambda state, item=f"World_{rname}":
                                 state.has(item, self.player))

    def create_item(self, item: str) -> DisneyUniverseItem:
        meta = _ITEM_BY_NAME[item]
        return DisneyUniverseItem(item, _CLASSIFICATION[meta["class"]], meta["id"], self.player)

    def create_items(self) -> None:
        self.multiworld.push_precollected(self.create_item(START_WORLD))
        pool = [self.create_item(e["name"]) for e in _ITEMS        # mundos + costumes (1 de cada)
                if e["class"] in ("progression", "useful") and e["name"] != START_WORLD]
        filler_needed = len(self.location_name_to_id) - len(pool)
        counts: Dict[str, int] = {name: n for name, n in _FILLER_PLAN}
        traps = int(self.options.monster_traps.value)          # metade estrelas, metade powerups
        counts["Level_Up_Star"] -= traps // 2
        counts["Random_PowerUp"] -= traps - traps // 2
        counts["Trap_Monsters"] = traps
        extra = filler_needed - sum(counts.values())
        i = 0
        while extra > 0:                            # sobra em rodízio pelas moedas
            counts[_FILLER_ROUND_ROBIN[i % len(_FILLER_ROUND_ROBIN)]] += 1
            extra -= 1
            i += 1
        for name, n in counts.items():
            pool += [self.create_item(name) for _ in range(n)]
        assert len(pool) == len(self.location_name_to_id), len(pool)
        self.multiworld.itempool += pool

    def goal_location_names(self) -> list:
        """Checks que a meta exige: todos os `secondTry` (cenários + níveis dos 6 mundos) e,
        com `costumes_in_goal`, os level ups de todos os costumes."""
        names = [e["name"] for e in _LOCATIONS if e.get("try") == "secondTry"]
        if self.options.costumes_in_goal:
            names += [e["name"] for e in _LOCATIONS if e["kind"] == "costume"]
        return names

    def set_rules(self) -> None:
        # level-up de costume: precisa do item Costume_<alias> (recebê-lo -> comprar -> jogar com
        # ele), excepto os costumes que o jogo já dá de início (starts_owned no items.json)
        owned = {e["param"] for e in _ITEMS if e["kind"] == "costume" and e.get("starts_owned")}
        for e in _LOCATIONS:
            if e["kind"] == "costume" and e["alias"] not in owned:
                loc = self.multiworld.get_location(e["name"], self.player)
                item = f"Costume_{e['alias']}"
                prev = loc.access_rule
                loc.access_rule = (lambda state, item=item, prev=prev:
                                   prev(state) and state.has(item, self.player))
        goal = self.goal_location_names()
        self.multiworld.completion_condition[self.player] = lambda state: all(
            state.can_reach_location(n, self.player) for n in goal)

    def fill_slot_data(self) -> Dict[str, Any]:
        return {
            # a ponte manda CLIENT_GOAL quando TODOS estes ids estiverem feitos
            "goal_locations": sorted(_LOCATION_BY_NAME[n]["id"]
                                     for n in self.goal_location_names()),
            "costumes_in_goal": bool(self.options.costumes_in_goal),
            "death_link": bool(self.options.death_link),
            "location_count": len(self.location_name_to_id),
            "world_items": sorted(f"World_{e['region']}" for e in _LOCATIONS
                                  if e["region"] != "Costume Checks"),
        }
