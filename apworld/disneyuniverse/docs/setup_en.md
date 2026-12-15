# Disney Universe Setup Guide

## Required Software

- Windows 10 or 11.
- **Disney Universe** for PC. The **Steam version** (2024 re-release) is the supported build.
  Steam must be running and logged in while you play.
- The latest [Disney Universe Archipelago mod release](https://github.com/LEON4RDPT/disney-universe-archipelago/releases):
  - `DisneyUniverseAP-<version>.zip` — the mod. It ships its own Python, so there is nothing else to
    install.
  - `disneyuniverse.apworld` — the Archipelago world.
- [Archipelago](https://github.com/ArchipelagoMW/Archipelago/releases) 0.6.0 or newer.

The mod does not modify any game file on disk: it starts the game and patches it in memory. It
checks the game's version and refuses to run on an unknown build.

## Installing the mod

1. Extract `DisneyUniverseAP-<version>.zip` anywhere (for example `Documents\DisneyUniverseAP`).
2. Install the APWorld: double-click `disneyuniverse.apworld`, or copy it into the `custom_worlds`
   folder of your Archipelago installation.

If the game is not in the default Steam folder
(`C:\Program Files (x86)\Steam\steamapps\common\Disney Universe`), set `game_dir` in
`runs\server.txt` (see below).

## Creating a YAML

Make a player YAML with the options you want. You can start from `ap\yamls\example.yaml` in the
mod folder, or generate a template from the Archipelago Launcher ("Generate Template Options").
The `name:` in the YAML is your slot name.

See the [game info page](/games/Disney%20Universe/info/en) for what each option does.

## Generating and hosting a game

Disney Universe is generated like any other game: put the YAMLs in the `Players` folder of your
Archipelago installation and run `Generate` from the Archipelago Launcher. This creates a `.zip` in
the `output` folder.

To host it, either upload the `.zip` on the [Archipelago website](/uploads) and create a room, or
run it locally with the Archipelago Server from the Launcher.

## Connecting to the server

1. Open `runs\server.txt` in the mod folder. If it does not exist yet, run any launcher once: it
   creates the file and opens it in Notepad.
2. Fill it in:
   ```ini
   ip=archipelago.gg
   port=38281
   slot=YourSlotName
   password=
   game_dir=
   ```
   - `ip` / `port`: the server address. For a room on archipelago.gg use `archipelago.gg` and the
     room's port; for a local server use its IP. The mod tries a secure connection (`wss://`) first
     and falls back to `ws://`. To force one, write it in the ip: `ip=ws://192.168.1.10`.
   - `slot`: the `name:` from your YAML.
   - `password`: the room password, if any.
   - `game_dir`: leave empty for the default Steam folder.
3. Start the game with one of the launchers in `runs\`:

   | Launcher | Window | Console |
   |---|---|---|
   | `windowed_archipelago_logs.bat` | 1280x720 window | Archipelago messages and warnings |
   | `windowed_all_logs.bat` | 1280x720 window | Archipelago messages + debug information |
   | `fullscreen_archipelago_logs.bat` | fullscreen | Archipelago messages and warnings |
   | `fullscreen_all_logs.bat` | fullscreen | Archipelago messages + debug information |

   Each launcher starts the game and the Archipelago connection together. Always start the game
   through a launcher; closing the game also closes the connection.

When you are connected, a message appears in the corner of the game window and in the console.

## Playing

- **Checks are sent automatically**: completing levels and scenarios (first and second time),
  picking up jars and levelling up costumes.
- **Items arrive in game**: worlds unlock, costumes become buyable in the shop (you still pay for
  them with coins), coins go to your wallet, and stars, power-ups and traps appear when you are
  inside a level.
- Checks made while disconnected are sent when you reconnect, and items sent while you were offline
  arrive when you connect.
- Messages about your items and checks appear in the corner of the game window. The windowed
  launchers are recommended: in exclusive fullscreen, Windows may hide the overlay.

## Starting a new game

Connecting to a different room (another seed or slot) automatically archives the mod's local data
(in `data\archive\`), so checks from one room are never sent to another. The game's own save is not
switched: to start a seed from a clean game save, close the game and run `reset_save.bat` in the mod
folder before playing.

## Troubleshooting

- **"can't reach server" / "connection refused"**: check `ip`, `port` and `slot` in
  `runs\server.txt`. Rooms on archipelago.gg go to sleep when nobody is connected: open the room's
  page in a browser to wake it up.
- **The game does not start / "unknown build"**: the mod only supports the Steam build. Make sure
  `game_dir` points to the folder that has `DisneyUPC.exe`.
- **Logs**: every run writes its logs to `logs\<date_time>\` in the mod folder (`bridge.txt` for the
  Archipelago connection, `events.txt` for the game). Attach them when
  [reporting a bug](https://github.com/LEON4RDPT/disney-universe-archipelago/issues).
