"""Testes da lógica plana da Disney Universe (beta)."""
from worlds.disneyuniverse import _REGIONS, _ITEMS, _LOCATIONS
from . import DisneyUniverseTestBase


class TestDisneyUniverseLogic(DisneyUniverseTestBase):
    def test_world_regions_are_gated_by_their_item(self) -> None:
        """Cada região de mundo só entra com `World_<Token>`; sem ele, inacessível."""
        for token in ("Alice", "LionKing", "Monsters", "Aladdin", "Walle"):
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
        """6 World_* + 36 Costume_* progression, 9 Costume_* de início useful, filler + 1 trap."""
        by_class = {}
        for e in _ITEMS:
            by_class[e["class"]] = by_class.get(e["class"], 0) + 1
        owned = [e for e in _ITEMS if e.get("starts_owned")]
        self.assertEqual(len(owned), 9)
        self.assertEqual(by_class, {"progression": 42, "useful": 9, "filler": 10, "trap": 1})

    def test_costume_level_ups_need_the_costume(self) -> None:
        """Level-up de um costume comprável só entra na lógica com o Costume_<alias>."""
        for e in _LOCATIONS:
            if e["kind"] != "costume":
                continue
            item = f"Costume_{e['alias']}"
            meta = next(i for i in _ITEMS if i["name"] == item)
            if meta.get("starts_owned"):
                continue
            self.assertAccessDependency([e["name"]], [[item]], only_check_listed=True)

    def test_pirates_open_from_start(self) -> None:
        """World_Pirates vem no start inventory (não na pool) e os níveis de Pirates estão em lógica."""
        self.assertIn("World_Pirates", [i.name for i in self.multiworld.precollected_items[self.player]])
        self.assertNotIn("World_Pirates", [i.name for i in self.multiworld.itempool])
        self.assertTrue(self.can_reach_location("Check_Pirates_Scenary1_Level1_firstTry"))
        self.assertTrue(self.can_reach_location("Check_Costume_mickey_LevelUp3"))   # costume inicial

    def test_monster_traps_default(self) -> None:
        """50 Trap_Monsters por omissão e o total continua 441."""
        names = [i.name for i in self.multiworld.itempool]
        self.assertEqual(names.count("Trap_Monsters"), 50)
        self.assertEqual(len(names), 441)

    def test_filler_mix(self) -> None:
        """Moedas no máximo 250 por item; estrelas e powerups entram; nada de moedas grandes."""
        names = [i.name for i in self.multiworld.itempool]
        for big in ("Coins_500", "Coins_1000", "Coins_2500", "Coins_Jackpot"):
            self.assertEqual(names.count(big), 0, big)
        self.assertEqual(names.count("Level_Up_Star"), 76)   # +1: o lugar do World_Pirates
        self.assertEqual(names.count("Random_PowerUp"), 105)
        self.assertEqual(names.count("Nada"), 0)
        coins = sum(names.count(n) for n in ("Coins_100", "Coins_250", "Coins_Random"))
        self.assertEqual(coins, 160)


class TestDisneyUniverseManyTraps(DisneyUniverseTestBase):
    options = {"monster_traps": 150}

    def test_max_traps(self) -> None:
        names = [i.name for i in self.multiworld.itempool]
        self.assertEqual(names.count("Trap_Monsters"), 150)
        self.assertEqual(names.count("Nada"), 0)
        self.assertEqual(len(names), 441)


class TestDisneyUniverseGoal(DisneyUniverseTestBase):
    def test_goal_is_second_try_everywhere(self) -> None:
        """Meta por omissão: os 72 secondTry; receber os 6 mundos chega (lógica plana)."""
        world = self.multiworld.worlds[self.player]
        goal = world.goal_location_names()
        self.assertEqual(len(goal), 72)
        self.assertTrue(all(n.endswith("_secondTry") for n in goal))
        self.assertEqual(len(world.fill_slot_data()["goal_locations"]), 72)
        self.assertBeatable(False)
        self.collect_by_name([f"World_{t}" for t in
                              ("Pirates", "Alice", "LionKing", "Monsters", "Aladdin")])
        self.assertBeatable(False)
        self.collect_by_name(["World_Walle"])
        self.assertBeatable(True)


class TestDisneyUniverseGoalCostumes(DisneyUniverseTestBase):
    options = {"costumes_in_goal": True}

    def test_goal_includes_costume_level_ups(self) -> None:
        world = self.multiworld.worlds[self.player]
        goal = world.goal_location_names()
        self.assertEqual(len(goal), 72 + 135)
        self.assertEqual(sum("_LevelUp" in n for n in goal), 135)
