"""Gera as tabelas partilhadas do Archipelago a partir das fontes do mod.

Fonte única de nomenclatura (mod + APWorld leem o mesmo JSON):
  apworld/disneyuniverse/data/locations.json  — 441 locations (nome/param/região/id)
  apworld/disneyuniverse/data/items.json      — 62 items (nome/classificação/params/id)

Correr depois de mudar COSTUMES/WORLDS/WORLD_TOKEN ou o padrão de nomes (CHECKS.md):
  python tools\\gen_ap_data.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "client"))
import events  # noqa: E402  (importar events = só constantes; sem efeitos à carga)

LOC_BASE = 6_600_000
ITEM_BASE = 6_610_000

# Grupo do roster (COSTUMES.md §3) de cada costume -> região onde ficam os checks dele.
# Grupos especiais (special1/2/3) ficam na região livre "Costume Checks".
COSTUME_GROUP = {
    "angelica": "Pirates", "barbossa": "Pirates", "gibbs": "Pirates",
    "jack_sparrow": "Pirates", "black_beard": "Pirates",
    "cheshire_cat": "Alice", "white_rabbit": "Alice", "red_queen": "Alice",
    "alice_costume": "Alice", "mad_hatter": "Alice",
    "pumbaa": "LionKing", "timon": "LionKing", "rafiki": "LionKing",
    "simba": "LionKing", "scar": "LionKing",
    "randall": "Monsters", "celia": "Monsters", "sushi_chef": "Monsters",
    "mike": "Monsters", "sully": "Monsters",
    "jasmine": "Aladdin", "iago": "Aladdin", "abu": "Aladdin",
    "aladdin_costume": "Aladdin", "jafar": "Aladdin",
    "hal": "Walle", "m-o": "Walle", "burn-e": "Walle", "wall-e": "Walle", "eve": "Walle",
    "mickey": "Costume Checks", "quorra": "Costume Checks", "nemo": "Costume Checks",
    "clu_2": "Costume Checks", "robin_hood": "Costume Checks",
    "tron": "Costume Checks", "baloo": "Costume Checks", "sam": "Costume Checks",
    "rapunzel": "Costume Checks", "minnie": "Costume Checks",
    "donald": "Costume Checks", "ariel": "Costume Checks", "stitch": "Costume Checks",
    "goofy": "Costume Checks", "tinkerbell": "Costume Checks",
}


def gen_locations():
    out = []
    for token in events.WORLD_TOKEN.values():
        for scen in (1, 2, 3):
            for try_ in ("firstTry", "secondTry"):            # cenário (CHECKS §7)
                out.append({"name": events.ap_scenario_name(token, scen, try_),
                            "kind": "scenario", "world": token, "scen": scen,
                            "try": try_, "region": token})
            for level in (1, 2, 3):
                for try_ in ("firstTry", "secondTry"):        # nível (CHECKS §1)
                    out.append({"name": events.ap_level_name(token, scen, level, try_),
                                "kind": "level", "world": token, "scen": scen,
                                "level": level, "try": try_, "region": token})
                for jar in (1, 2, 3):                         # frasco (CHECKS §1b)
                    out.append({"name": f"Check_{token}_Scenary{scen}_Level{level}_Colectable{jar}",
                                "kind": "jar", "world": token, "scen": scen,
                                "level": level, "jar": jar, "region": token})
    for alias in sorted(events.COSTUMES):                     # costumes (CHECKS §2)
        region = COSTUME_GROUP[alias]
        for step in (1, 2, 3):
            out.append({"name": events.ap_costume_name(alias, step), "kind": "costume",
                        "alias": alias, "step": step, "region": region})
    assert len(out) == 441, f"esperados 441, obtidos {len(out)}"
    names = [e["name"] for e in out]
    assert len(set(names)) == len(names), "nomes de location duplicados"
    for i, e in enumerate(out, start=1):
        e["id"] = LOC_BASE + i
    return out


def gen_items():
    out = []
    for pt, token in events.WORLD_TOKEN.items():              # progressão (regras planas)
        out.append({"name": f"World_{token}", "class": "progression", "kind": "world", "param": pt})
    for alias in sorted(events.COSTUMES):                     # possibilidade de compra
        v = events.COSTUMES[alias]
        ids = {v} if isinstance(v, int) else set(v)
        if ids & set(events.AUTO_OWN_COSTUMES):               # já vem desbloqueado de fábrica:
            out.append({"name": f"Costume_{alias}", "class": "useful", "kind": "costume",
                        "param": alias, "starts_owned": True})  #   os level-ups não precisam do item
        else:                                                 # progressão: os level-ups precisam dele
            out.append({"name": f"Costume_{alias}", "class": "progression", "kind": "costume",
                        "param": alias})
    for qty in (100, 250, 500, 1000, 2500):                   # filler (CHECKS §6)
        out.append({"name": f"Coins_{qty}", "class": "filler", "kind": "coins", "qty": qty})
    out.append({"name": "Coins_Random", "class": "filler", "kind": "coins", "random": [50, 250]})
    out.append({"name": "Coins_Jackpot", "class": "filler", "kind": "coins", "qty": 10000})
    out.append({"name": "Nada", "class": "filler", "kind": "nothing"})
    # traps — SEMPRE no fim: os ids dos itens anteriores não mudam entre versões
    out.append({"name": "Trap_Monsters", "class": "trap", "kind": "trap", "param": "monsters"})
    # efeitos em jogo (esperam por um nível): estrela de level up e powerup aleatório
    out.append({"name": "Level_Up_Star", "class": "filler", "kind": "pickup", "param": "star"})
    out.append({"name": "Random_PowerUp", "class": "filler", "kind": "pickup", "param": "powerup"})
    assert len(out) == 62, f"esperados 62, obtidos {len(out)}"
    names = [e["name"] for e in out]
    assert len(set(names)) == len(names), "nomes de item duplicados"
    for i, e in enumerate(out, start=1):
        e["id"] = ITEM_BASE + i
    return out


def main():
    dest = os.path.join(ROOT, "apworld", "disneyuniverse", "data")
    os.makedirs(dest, exist_ok=True)
    locations, items = gen_locations(), gen_items()
    with open(os.path.join(dest, "locations.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "base_id": LOC_BASE, "locations": locations},
                  f, indent=2, ensure_ascii=False)
    with open(os.path.join(dest, "items.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "base_id": ITEM_BASE, "items": items},
                  f, indent=2, ensure_ascii=False)
    print(f"locations.json: {len(locations)} ({LOC_BASE + 1}..{LOC_BASE + len(locations)})")
    print(f"items.json:     {len(items)} ({ITEM_BASE + 1}..{ITEM_BASE + len(items)})")


if __name__ == "__main__":
    main()
