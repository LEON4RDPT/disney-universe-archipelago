# Contributing

Thanks for helping! Issues and pull requests can be written in **English or Portuguese**.

## Reporting a bug

Please include:
- your game build (the mod prints it at startup, e.g. `2024 (Steam re-release)`),
- what you did and what happened,
- the relevant part of `logs/<date_time>/events.txt` (and `bridge.txt` in the same folder for Archipelago issues).

Remove anything private from logs (server address, passwords) before posting.

## Never share game files

Do **not** attach or commit `DisneyUPC.exe`, memory dumps (`re/dumps/`), other builds
(`re/builds/`) or IDA databases (`*.i64`, `*.id0`…). They contain the game's copyrighted code. The
`.gitignore` already excludes them — please don't force-add them.

## Code guidelines

- **One reference build:** all addresses and tests target the 2024 Steam build (`0x65F3ACCA`).
  New addresses go into `client/builds.py`, never hard-coded in the logic.
- **Observe first, change second:** breakpoint callbacks return `False` (only observe) unless they
  deliberately redirect execution; document why and where in a comment.
- **Calling game code** goes through the code-cave queue in `client/events.py` (`_REMOTE`), never
  from the console thread directly.
- **Document how you found it:** add the method and the address to `NOTES.md` or the matching file
  in `docs/`, so the next build/port can be redone.
- Run the APWorld tests with your Archipelago checkout after changing `apworld/` or
  `tools/gen_ap_data.py`.

## Supporting another game build

See [docs/OVERVIEW.md](docs/OVERVIEW.md#supporting-another-build) and
`docs/COMO_FOI_FEITO.md` ("Suportar outra versão do jogo"): `re/find_build_addrs.py` and
`re/sigmatch.py` find most per-build addresses automatically.
