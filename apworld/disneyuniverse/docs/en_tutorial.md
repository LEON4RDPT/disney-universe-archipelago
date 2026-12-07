# Disney Universe — Setup

1. Install `disneyuniverse.apworld` (double-click it, or copy it to `custom_worlds` in your
   Archipelago folder) and generate a seed with a **Disney Universe** player (see
   `ap/yamls/example.yaml` in the mod).
2. In the mod folder, put the server and your slot name in `runs/server.txt` and start the game
   with one of the launchers in `runs/`. They start the mod and the Archipelago bridge together:
   - **checks are sent by themselves** (levels, jars, scenarios, costume level-ups);
   - **items arrive in game**: worlds unlock, costumes become buyable in the shop, coins go to
     your wallet, stars/power-ups/traps appear when you are inside a level.
3. Goal: finish every scenario and level of the 6 worlds a second time (72 checks); with
   `costumes_in_goal: true`, also every costume level-up (135 checks).

See `docs/en_Disney Universe.md` for the items, options and logic.
