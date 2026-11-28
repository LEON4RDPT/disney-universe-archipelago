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
for _e in _LOCATIONS:
    _REGIONS.setdefault(_e["region"], []).append(_e)

_CLASSIFICATION = {
    "progression": ItemClassification.progression,
    "useful": ItemClassification.useful,
    "filler": ItemClassification.filler,
}

# Distribuição de filler (CHECKS §6) — sobra para 441: 390 de filler com os 51 de base.
_FILLER_PLAN = [("Coins_100", 85), ("Coins_250", 85), ("Coins_500", 75),
                ("Coins_1000", 60), ("Coins_2500", 30), ("Coins_Random", 10),
                ("Coins_Jackpot", 5), ("Nada", 15)]
_FILLER_ROUND_ROBIN = ["Coins_100", "Coins_250", "Coins_500", "Coins_1000", "Coins_2500"]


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
        pool = [self.create_item(e["name"]) for e in _ITEMS]
        filler_needed = len(self.location_name_to_id) - len(pool)
        counts: Dict[str, int] = {name: n for name, n in _FILLER_PLAN}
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

    def set_rules(self) -> None:
        tokens = {e["region"] for e in _LOCATIONS} - {"Costume Checks"}
        self.multiworld.completion_condition[self.player] = lambda state: all(
            state.has(f"World_{t}", self.player) for t in tokens)

    def fill_slot_data(self) -> Dict[str, Any]:
        return {
            "goal": int(self.options.goal.value),
            "location_count": len(self.location_name_to_id),
            "world_items": sorted(f"World_{e['region']}" for e in _LOCATIONS
                                  if e["region"] != "Costume Checks"),
        }
