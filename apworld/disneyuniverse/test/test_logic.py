"""Testes da lógica plana da Disney Universe (beta)."""
from worlds.disneyuniverse import _REGIONS, _ITEMS, _LOCATIONS
from . import DisneyUniverseTestBase


class TestDisneyUniverseLogic(DisneyUniverseTestBase):
    def test_world_regions_are_gated_by_their_item(self) -> None:
        """Cada região de mundo só entra com `World_<Token>`; sem ele, inacessível."""
        for token in ("Pirates", "Alice", "LionKing", "Monsters", "Aladdin", "Walle"):
            locs = [e["name"] for e in _REGIONS[token]][:3]   # cenários + 1 nível
            self.assertAccessDependency(locs, [[f"World_{token}"]], only_check_listed=True)

    def test_pool_matches_locations(self) -> None:
        """itempool == locations (441) — regra de ouro do fill AP."""
        self.assertEqual(len(self.multiworld.itempool), len(self.multiworld.get_locations(self.player)))
        self.assertEqual(len(self.multiworld.get_locations(self.player)), 441)

    def test_tables_are_consistent(self) -> None:
        """Tabelas geradas: sem ids/nomes repetidos e todas as regiões ligadas ao Menu."""
        loc_ids = [e["id"] for e in _LOCATIONS]
        item_ids = [e["id"] for e in _ITEMS]
        self.assertEqual(len(set(loc_ids)), len(loc_ids))
        self.assertEqual(len(set(item_ids)), len(item_ids))
        self.assertTrue(set(loc_ids).isdisjoint(item_ids))     # podem partilhar, mas beta: não
        regions = {r.name for r in self.multiworld.regions}
        self.assertEqual(regions, {"Menu", "Costume Checks"} |
                         {e["region"] for e in _LOCATIONS if e["region"] != "Costume Checks"})

    def test_progression_items_cover_worlds(self) -> None:
        """6 World_* progression + 45 Costume_* useful + filler."""
        by_class = {}
        for e in _ITEMS:
            by_class[e["class"]] = by_class.get(e["class"], 0) + 1
        self.assertEqual(by_class, {"progression": 6, "useful": 45, "filler": 8})
