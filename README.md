# Disney Universe — Archipelago mod (PC)

🇵🇹 [Versão em português](README.pt.md)

An open-source mod that connects **Disney Universe** (PC, 2011 / Steam re-release 2024) to
[Archipelago](https://archipelago.gg), the multi-game randomizer — plus a few quality-of-life
fixes for modern PCs.

> **Status: beta.** Fully playable with Archipelago (checks out, items in), built as a Python
> prototype that drives the game from the outside. A drop-in DLL version (no Python) is on the
> [roadmap](#roadmap).

> **Unofficial fan project.** Not affiliated with or endorsed by Disney, Eurocom or the
> Archipelago project. No game files are included — you need your own copy of the game.

---

## Features

**Fixes**
- No more **startup crash on PCs with 16+ CPU threads** (the engine's thread table overflows).
- **Windowed mode** (1280×720, movable window) and the game **keeps running when unfocused**.

**Archipelago**
- **441 checks** sent automatically: level completions (1st/2nd try), scenario completions,
  every collectable (Ship in a Bottle, Drink Me Bottle, Grub, Fuzzy Dice, Gem, Combo Meal) and
  the 3 level-ups of each of the 45 costumes.
- **Items received** in-game: the 6 worlds (progression — no coins spent), costumes become
  buyable in the shop, and coin bundles go straight into the wallet.
- An **APWorld** (`apworld/disneyuniverse`, 441 locations, 59 items, `goal` option) and a
  **bridge** (`ap/bridge.py`) that talks to the Archipelago server.
- **In-game notifications:** a small overlay in the corner of the game window shows the
  Archipelago messages — what you send (yellow), what you receive (green), checks between other
  players (blue), players joining/leaving and their goals (purple) — and connection warnings (can't reach the server, refused, connected), 15 s each. The
  game's **own native system dialog** can be used for important messages (it pauses the game
  until OK is pressed).

**Console** — Archipelago messages like the regular AP client (`X sent Y to Z (location)`),
warnings, and test commands to unlock worlds/costumes, inspect prices, etc. The *all logs*
launchers also show the debug feed (ids/offsets, checks, unlocks). Every run keeps its full logs in
`logs/<date_time>/`.

---

## Supported game builds

The mod checks the PE timestamp of `DisneyUPC.exe` and refuses to run on unknown builds (wrong
addresses would crash the game). Addresses live in [`client/builds.py`](client/builds.py).

| Build | PE timestamp | Size | Status |
|---|---|---|---|
| **2024 Steam re-release** (SteamStub) | `0x65F3ACCA` | 9 121 496 B | ✅ **reference build** — everything is developed and tested on it |
| 2011 retail | `0x4E84AA53` | 12 240 896 B | ⚠️ legacy: crash fix, windowed mode and event log only (no unlock/Archipelago addresses) |

On the Steam build, Steam must be running and logged in. The launcher starts the game without a
debugger, neutralises the SteamStub anti-debug (`ThreadHideFromDebugger`), waits for the original
entry point and only then attaches.

---

## Installation

1. **Requirements:** Windows 10/11 and the game (Steam version recommended).
2. **Mod** — from the [Releases page](../../releases) download `DisneyUniverseAP-<version>.zip` and
   extract it anywhere. It ships its own Python, so there is nothing else to install.
   *(Running from a clone of this repository instead: install
   [Python 3.10+](https://www.python.org/downloads/) with "Add python.exe to PATH" ticked and run
   `pip install -r requirements.txt` in the mod folder.)*
3. **Archipelago APWorld** — download `disneyuniverse.apworld` from the same release (or build it
   with `python tools/build_release.py`), drop it in your Archipelago `custom_worlds` folder,
   make a player YAML (see [`ap/yamls/example.yaml`](ap/yamls/example.yaml)) and generate/host the
   seed as usual (Archipelago 0.6.x).
4. **Server settings** — copy `runs/server.example.txt` to **`runs/server.txt`** (the launchers do it
   for you on first run and open it in Notepad) and fill it in:
   ```ini
   ip=127.0.0.1
   port=38281
   slot=YourSlotName
   password=
   game_dir=          # empty = default Steam folder
   ```
5. **Play** — double-click one of the launchers in **`runs/`**. Each one starts the Archipelago
   bridge (in the background, same console) and the game; closing the game stops the bridge.

   | Launcher | Window | Console |
   |---|---|---|
   | `windowed_all_logs.bat` | 1280×720 window | debug/offsets + Archipelago messages (no deaths/kills/coins) |
   | `windowed_archipelago_logs.bat` | 1280×720 window | only Archipelago messages (`X sent Y to Z`) + warnings |
   | `fullscreen_all_logs.bat` | game's own fullscreen | debug/offsets + Archipelago messages (no deaths/kills/coins) |
   | `fullscreen_archipelago_logs.bat` | game's own fullscreen | only Archipelago messages (`X sent Y to Z`) + warnings |

   Full logs (including deaths, coins, kills… that the console no longer shows) are written to a
   new folder on every run: `logs/<date_time>/` — `events.txt` (mod), `events_raw.txt` (raw event
   data) and `bridge.txt` (Archipelago bridge). Old runs are never deleted. The corner overlay is
   guaranteed in the **windowed** launchers; in exclusive fullscreen Windows may draw the game on
   top of it.
   Always start the game through a launcher: closing the console closes the game.

The mod and the bridge talk through JSON files in `data/` (created on first run):
`checks.json` / `collectables.json` (checks → server), `inbox.json` (items → game) and
`ap_messages.jsonl` (Archipelago messages/warnings → corner overlay).

---

## Console commands

Type these in the mod console while the game runs:

| Command | What it does |
|---|---|
| `unlock <world\|costume\|0xid>` / `lock ...` | unlock / lock a world (`pirates`, `alice`, `lionking`, `monsters`, `aladdin`, `walle`) or costume — saved in `data/save.json` |
| `status` | lock state of the worlds |
| `costumes` | list the 45 costumes: id, price, state |
| `price <id>` / `world_price [n]` | price of an item / set the world price |
| `money [n]` | **testing only** — add coins (default +10000) |
| `hello [pause]` | **testing** — show the game's native system dialog |
| `notify [check\|item\|warn\|other\|player] <text>` | **testing** — show a message in the corner overlay |
| `help` | list commands |

The old Portuguese names (`desbloquear`, `estados`, `preco`, `dinheiro`, `ola`, `aviso`, `ajuda`...) still work.

---

## How it works (short version)

The mod is a tiny **WOW64 debugger written in Python** (`client/dudbg.py`) that launches the
32-bit game and patches it in memory — no game file is modified on disk.

- **Crash fix:** `GetProcessAffinityMask` is faked (4 cores) only for calls from game code.
- **Windowed mode:** `D3DPRESENT_PARAMETERS` is patched in `IDirect3D9::CreateDevice` / `Reset`.
- **Events:** every engine `GameEvent_*` goes through one post/send function; a breakpoint there
  feeds the event log and the check detection. (The `PlayerStats::Add` breakpoint for coins/kills
  is off by default — it fired on every coin and caused stutter; `TRACK_STATS` in `events.py`.)
- **Acting inside the game** (unlocks, coins, dialogs) uses *code caves*: the thread is diverted
  at a breakpoint into a small injected routine that calls the game's own functions, then resumes.

Full write-up — methods, addresses, how each thing was found — in
[docs/OVERVIEW.md](docs/OVERVIEW.md) (English) and the detailed Portuguese notes in `docs/`.

---

## Repository layout

```
runs/                   the 4 launchers (windowed/fullscreen × all logs/Archipelago logs)
  server.example.txt    template for runs/server.txt (server ip, port, slot, password, game folder)
reset_save.bat          testing: back up the game autosave and start a fresh profile
client/
  dudbg.py              minimal debugger/launcher + startup, window and focus fixes
  events.py             event hooks, checks, items, console commands, in-game calls
  builds.py             per-build addresses
  overlay.py            corner notification overlay
ap/
  bridge.py             Archipelago client: checks -> server, items -> data/inbox.json,
                        server messages -> console + data/ap_messages.jsonl (overlay)
apworld/disneyuniverse/ the Archipelago world (locations, items, options, tests, docs)
tools/gen_ap_data.py    regenerates the shared item/location tables (single source of truth)
re/                     reverse-engineering helpers (dumping, RTTI, signatures, disassembly)
docs/                   technical documentation
logs/                   one folder per run with the full logs (created at runtime, not in git)
NOTES.md                technical reference: addresses, events, IDs
ROADMAP.md              done / next
```

---

## Tools used

- **Python 3** with [`pefile`](https://github.com/erocarrera/pefile),
  [`capstone`](https://www.capstone-engine.org/) and [`websockets`](https://github.com/python-websockets/websockets)
- **IDA Pro 9** with the Hex-Rays decompiler, and [ida-pro-mcp](https://github.com/mrexodia/ida-pro-mcp)
  to drive IDA from an AI assistant
- **Claude Code** (AI-assisted reverse engineering and coding)
- The game's own **MSVC RTTI** (class names) and unoptimised build (frame pointers everywhere),
  which made the analysis much easier
- **Archipelago 0.6.9** (APWorld development and testing)

---

## Roadmap

- ✅ Startup crash fix, windowed mode, keep running unfocused
- ✅ Event detection, world/costume unlocking, persistent mod save
- ✅ Archipelago checks, APWorld, bridge, items received in-game
- ✅ In-game notifications (overlay + native dialog)
- ✅ Archipelago messages + connection-status warnings in the console and the overlay
- ⬜ **DLL proxy** (`dinput8.dll`) with **byte signatures** instead of fixed addresses — no Python,
  works on more builds
- ⬜ Logic sequencing in the APWorld; more events (badges, which challenge)

Details: [ROADMAP.md](ROADMAP.md).

---

## Contributing

Bug reports, logs and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
**Never attach game files** (executables, memory dumps, IDA databases) to issues or PRs.

## License

[MIT](LICENSE) © 2026 Leonardo Avram. The license covers this project's code and docs only;
Disney Universe and all its assets belong to their respective owners.
