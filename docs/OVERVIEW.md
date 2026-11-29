# Technical overview

This is the English summary of how the mod works and how everything was found. The full,
step-by-step notes (in Portuguese) are in the other files of this folder and in `NOTES.md`:

| File | Topic |
|---|---|
| [COMO_FOI_FEITO.md](COMO_FOI_FEITO.md) | the story: crash, encryption, dumping, events, porting to a new build |
| [DESBLOQUEIO_MUNDOS.md](DESBLOQUEIO_MUNDOS.md) | content-lock system, world/level/tile ids, unlocking |
| [COSTUMES.md](COSTUMES.md) | costume ids, prices, wallet, shop purchase gate, level-ups |
| [CHECKS.md](CHECKS.md) | Archipelago check naming, signals, item pool |
| [SAVEFILE.md](SAVEFILE.md) | game save format and reset script |
| [../NOTES.md](../NOTES.md) | address reference, event ids, native dialog |

All addresses below are for the **2024 Steam build** (`0x65F3ACCA`, image base `0x400000`)
unless stated otherwise.

---

## 1. Architecture

```
            ┌──────────── Windows debug API ────────────┐
 runs\*.bat ─► dudbg.py  ── launches / attaches ──►  DisneyUPC.exe (32-bit)
            │  int3 breakpoints, memory patches, code caves
            ▼
         client/events.py ── events, checks, console, in-game calls
            │       ▲
            │ JSON  │ JSON                        client/overlay.py
            ▼       │                             (corner notifications)
         data/checks.json, collectables.json  ──►  ap/bridge.py  ◄──►  Archipelago server
         data/inbox.json  ◄───────────────────────  (websocket)
         data/ap_messages.jsonl ◄─────────────────  (server messages + warnings → overlay)

         logs/<date_time>/events.txt, events_raw.txt, bridge.txt   (full logs, one folder per run)
```

- **No file of the game is modified.** Everything happens in memory while the game runs as a
  debuggee of a small Python debugger.
- The mod and the Archipelago bridge are separate processes that only share JSON files in `data/`
  (atomic writes; every received item has a UUID and is applied once — `inbox.applied.json`).

## 2. The launcher / debugger (`client/dudbg.py`)

A minimal WOW64 debugger: `CreateProcess(DEBUG_ONLY_THIS_PROCESS)` / `WaitForDebugEvent`,
`Wow64Get/SetThreadContext` (64-bit Python, 32-bit game). Breakpoints are `int3` bytes; after a
callback the original byte runs once under the trap flag and the breakpoint is re-armed.

**Steam build (SteamStub `.bind`).** The stub kills the game if it sees a debugger. The launcher
starts the game *without* debugging, blocks `NtSetInformationThread(ThreadHideFromDebugger)` in the
32-bit `ntdll`, waits for the original entry point (`0xAAAD28`), attaches with
`DebugActiveProcess`, hides `PEB.BeingDebugged`, and hooks the 32-bit DLLs that are already loaded
(after attach, WOW64 only reports 64-bit module loads).

**Fixes applied:**

| Problem | Cause | Fix |
|---|---|---|
| Crash at boot on 16+ threads (`EXThreadManager2: too many threads`) | engine thread table has 24 slots and spawns workers per core | fake `GetProcessAffinityMask` = 4 cores, **only for callers inside the game's `.text`** (limiting real affinity makes the game exit) |
| Exclusive fullscreen at odd resolutions | — | `Windowed = TRUE` in `D3DPRESENT_PARAMETERS` on `IDirect3D9::CreateDevice` and `IDirect3DDevice9::Reset`; window kept bordered at 1280×720 |
| Game freezes when unfocused | `hasFocus = (GetForegroundWindow() == hwnd)` | patch the `sete` into `mov byte ptr [flag], 1` |

Game breakpoints are only written once the game code is ready: the signal is the first
`GetProcessAffinityMask` call coming from `.text`.

## 3. Finding the game's events

The build is unoptimised-ish and ships **MSVC RTTI**, so C++ class names are available.

1. **RTTI → vtables** (`re/rtti.py`): `.?AVGameEvent_CharacterDeath@@` → type descriptor →
   complete-object locator → vtable.
2. **Constructors** (`re/event_ctors.py`): code that writes each `GameEvent_*` vtable.
3. **One funnel:** every event goes through `EXGameEvent::Post` (queued, `0x747BA0`) or `Send`
   (immediate, `0x747C20`) with the event in `ecx`. Layout is identical across builds: `+0x8` =
   type id (`0x499000NN`), fields from `+0xC`.
4. **Play-testing** to interpret fields (e.g. `CharacterDeath(victim, killer, pos)`; player death
   is followed ~70 ms later by `PlayerSpawn`).

| Type id | Event | | Type id | Event |
|---|---|---|---|---|
| `0x49900000` | PickupSpawned | | `0x49900008` | PlayerSpawn |
| `0x49900001` | PickupCollected | | `0x49900009` | BadgeAwarded |
| `0x49900002` | CharacterDeath | | `0x4990000A` | WeaponUpgraded (costume level-up) |
| `0x49900005` | MiniGame (challenge) | | `0x4990000B` | ContentStatusChanged (collectables) |
| `0x49900007` | EnemySpawn | | `0x4990000C` | LevelCompleted |

Stats (coins `0x61A00060`, kills `0x61A00001`) can be read from `PlayerStats::Add`, but that
breakpoint is **off by default** (`TRACK_STATS = False` in `client/events.py`): it fired on every
coin and enemy, every breakpoint briefly stops the game, and no check depends on it.

## 4. Acting inside the game: code caves

Writing bytes is not enough for most things (e.g. a level with no content item yet must be
*created* by the game). So the mod calls the game's own functions:

1. A 4 KB RWX page is allocated in the game (`VirtualAllocEx`).
2. A routine is written there: `pushfd; pushad; <push args; call game function>; popad; popfd;
   int3`.
3. At a breakpoint the mod already has (UI lock queries, or the event post when a dialog is
   queued), the thread's `EIP` is saved and redirected into the cave.
4. The final `int3` is a breakpoint too: the mod restores `EIP` and the game continues as if
   nothing happened.

Calls are queued (`_REMOTE` in `client/events.py`) and run one at a time, always on a game thread.

## 5. Unlocks, costumes and coins

- **Content lock system:** `GetContentLockedState` (`0x5DFA60`, fastcall id) /
  `SetContentLockedState` (`0x5DFA20`). Ids by category: tiles `0x624xxxxx` (what the world
  carousel checks), worlds/levels `0x414xxxxx`, costumes `0x616xxxxx`, collectables `0x64Dxxxxx`.
- **Worlds** are unlocked by setting tile + world + level ids to `0` (via the cave, so missing
  items get created). Buying worlds with coins is blocked — they only come from Archipelago.
- **Costumes:** purchase is allowed only for costumes received from Archipelago (allow-list, gate
  in the shop commit `0x62E781`, before the coins are debited).
- **Wallet:** stat `0x60400000` on `[0xD59B60]` (get `0xA88700` / set `0xA88650`) — the same path as
  the game's own debug command *"Get Rich Quick!"*.

## 6. Checks

| Kind | Signal | Name pattern | Count |
|---|---|---|---|
| Level | `LevelCompleted` + position in the world's level chain | `Check_<World>_Scenary<S>_Level<L>_firstTry/secondTry` | 108 |
| Scenario | scenario-end routine (`0x523E60`) + `LevelCompleted` | `Check_<World>_Scenary<S>_firstTry/secondTry` | 36 |
| Collectable | `ContentStatusChanged` with uid `0x64D…LLJJ` | `…_Level<L>_Colectable<J>` (`data/collectables.json`) | 162 |
| Costume level-up | `WeaponUpgraded` (uid, step 1..3) | `Check_Costume_<name>_LevelUp<N>` | 135 |

Total **441**. Collectable names per world (display only): Pirates — Ship in a Bottle,
Alice — Drink Me Bottle, Lion King — Grub, Monsters, Inc. — Fuzzy Dice, Aladdin — Gem,
WALL-E — Combo Meal.

## 7. In-game messages

**Native system dialog** — event `MWEventOnRequestCreateDialogue` (`0x89900012`, constructor
`0xA6C980`, published with `0x747BA0`). Its handler in `MWSystemManager` (`0x60D6F0`) uses the
event's text if non-empty (otherwise a localisation id) and fills `UITask_System`, displayed by
`UIControllerSystem`. Style `1` = one "OK" button. The dialog freezes the game until dismissed
(`MWEventOnDialogueDismissed`, `0x89900015`). The mod builds an `EXWString` (`0x9A3770`) in the cave
and posts the event — see `cmd_ola` / `_cave_dialog` (console command `hello`).

**Corner overlay** — the game's `UIControllerNotifications` only shows timeline-authored HUD
elements (no free text), so notifications use a separate borderless, click-through, transparent
window (`client/overlay.py`, Tkinter) owned by the game window and glued to a corner of its client
area. Messages expire after 15 s. It shows:

- **Archipelago messages** — the bridge turns the server's `PrintJSON`
  packets into text (`X sent Y to Z (location)`, names from `GetDataPackage`) and appends them to
  `data/ap_messages.jsonl`; a thread in the mod reads the new lines twice a second. Colours: sent by
  you = yellow, received by you = green, checks between other players = blue, someone joined/left
  the room or another player's goal/release/collect = purple.
- **Warnings:** bridge connection state (can't reach server / refused — once per outage —,
  connected, goal) and mod errors (rejected inbox items, failed calls).

The old local notices (`Check: …`, `Received: World …`) are behind `HUD_LOCAL_NOTICES = False`, since
the AP message already says the same thing.

## 8. Console and logs

| Launcher | Console shows |
|---|---|
| `runs\*_archipelago_logs.bat` (`DU_CONSOLE=checks`) | Archipelago messages (all players, like the AP client), warnings/errors, command responses |
| `runs\*_all_logs.bat` | everything above + debug (ids/offsets, `[CHECK]`, `[AP]`, `[UNLOCK]`…), **without** gameplay lines (deaths, kills, coins, pickups, challenges, badges) |

Everything — gameplay lines included — is always written to `logs/<date_time>/`: `events.txt` and
`events_raw.txt` (mod), `bridge.txt` (bridge). The launcher sets `DU_LOG_STAMP` so both processes
share one folder; old runs are never deleted.

Test commands (typed in the console): `unlock|lock <world|costume|0xid>`, `status`, `costumes`,
`price <id>`, `world_price [n]`, `money [n]`, `hello [pause]`, `notify [check|item|warn|other|player] <text>`,
`help`. The old Portuguese names still work as aliases.

## 9. Supporting another build

What stays the same across builds: event object layout and type ids, stat/item/content ids, the
affinity and Direct3D fixes. What changes: code addresses — they all live in `client/builds.py`.

- `re/find_build_addrs.py <exe> [dump]` finds post/send/stat-add/focus automatically
  (RTTI → vtable writes → first call with the event ready; `push 0x61a00001`; `GetForegroundWindow`).
- If `.text` is encrypted on disk (2011 build: entropy 8.0, extra section), dump it from memory
  first: `re/crash_debugger.py` or `re/dump_running.py`, then `re/rebuild_pe.py` for IDA/Ghidra.
- `re/sigmatch.py` checks whether functions of one build exist in another (relocated operands are
  wildcarded). The 2024 build was recompiled, so 2011 signatures don't match.

## 10. Reverse-engineering toolkit (`re/`)

| Script | Purpose |
|---|---|
| `pe_info.py` | sections, entropy, entry point |
| `crash_debugger.py` / `dump_running.py` | get decrypted code from memory |
| `rebuild_pe.py` | turn a raw dump back into a loadable PE |
| `rtti.py` / `rtti_live.py` | class name → vtable; object → class name at runtime |
| `event_ctors.py` | every `GameEvent_*` constructor and its arguments |
| `find_strings.py` | ASCII/UTF-16 strings by regex, with referencing functions |
| `disasm.py` | quick disassembly (Capstone) |
| `find_build_addrs.py` / `sigmatch.py` | port addresses to another build |

IDA Pro 9 (Hex-Rays) was used for decompilation, partly driven through
[ida-pro-mcp](https://github.com/mrexodia/ida-pro-mcp) from Claude Code.
