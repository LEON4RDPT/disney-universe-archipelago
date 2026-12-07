# Disney Universe

Disney Universe is a Disney platformer: **6 worlds** (Pirates of the Caribbean, Alice in
Wonderland, The Lion King, Monsters Inc., Aladdin and WALL-E), each with **3 scenarios x 3 levels**,
collectable jars in every level and a shop with **45 characters/costumes** bought with coins.

## What is randomized

**Locations (441 checks)**
- Every level and every scenario, completed a first and a second time (`firstTry` / `secondTry`).
- The collectable jars of every level.
- The 3 level-ups of each of the 45 costumes.

**Items**
- **Worlds (progression):** Pirates of the Caribbean is open from the start (you begin with
  `World_Pirates`); every other world needs its `World_<World>` item. Worlds can no longer be bought
  with coins.
- **Costumes:** `Costume_<name>` unlocks the costume in the shop; you still buy it with coins.
- **Coins:** 100, 250 or a random 50-250 — small amounts on purpose.
- **Level_Up_Star:** a level-up star appears at your feet and levels up the costume you are using.
- **Random_PowerUp:** one of the game's 41 power-ups (good or bad) appears at your feet.
- **Trap_Monsters (trap):** a pack of enemies from the current level spawns around you.

Stars and power-ups received outside a level wait until you enter one. Traps received outside a
level are ignored.

## Goal

Finish every scenario and every level of the 6 worlds a second time (the 72 `secondTry` checks).
With `costumes_in_goal: true` the goal also needs every costume level-up (135 more checks).

## Options

| Option | Default | What it does |
|---|---|---|
| `costumes_in_goal` | `false` | Also require every costume level-up for the goal. |
| `monster_traps` | `50` | How many Trap_Monsters (0-150); they take the place of stars and power-ups. |
| `death_link` | `false` | When another DeathLink player dies you die too (only inside a level), and your deaths are sent to them. |

## Logic

Once you have a world, every scenario and level inside it is in logic, in any order — the game
lets you play any unlocked scenario. A costume's level-ups only need that costume (`Costume_<name>`):
you can level it up in any level, and Pirates is always open. The 9 costumes the game gives you from
the start need nothing.

> Not an official Archipelago game: install `disneyuniverse.apworld` as a custom world.
