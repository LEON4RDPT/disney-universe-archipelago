# Disney Universe (PC) – technical reference

User-facing docs: [README.md](README.md). Step-by-step story and how to redo it: [docs/COMO_FOI_FEITO.md](docs/COMO_FOI_FEITO.md).
Desbloqueio de mundos (build 2024, validado em runtime): [docs/DESBLOQUEIO_MUNDOS.md](docs/DESBLOQUEIO_MUNDOS.md) — IDs dos mundos, byte mestre `0xD59BAA`, `Get/SetContentLockedState`, comandos da consola (`unlock alice` / `lock alice` / `status`).
Costumes (`0x616xxxxx`) e carteira: [docs/COSTUMES.md](docs/COSTUMES.md) — categoria `(id & 0x3FF00000) == 0x21600000`, preços `sub_491DF0` (tabela da loja +152/+124), wallet stat `0x60400000` no set `[0xD59B60]` (get `0xA88700` / set `0xA88650`), comandos debug do próprio jogo (`Get Rich Quick!` em `0x4FC970`, registo `0x4FCB50`) e do mod (`costumes` / `price` / `money` / `unlock 0x616…`).

Builds: 2011 SteamGG/RLD `0x4e84aa53` (addresses below) and 2024 Steam `0x65f3acca` (see `client/builds.py`). 32-bit, image base `0x400000`.

> **Build de referência: só a 2024 (`0x65f3acca`).** Todo o trabalho neste projeto — análise (LLM/IDA), endereços, patches e testes a correr o jogo — usa a build 2024. Os endereços desta página são da build 2011 e servem apenas como referência histórica; não os usar diretamente.
Events are now hooked at EXGameEvent post/send (2011: `0x508330`/`0x5083C0`; 2024: `0x747BA0`/`0x747C20`), type id at event `+0x8`:
`0x49900000` PickupSpawned, `01` PickupCollected, `02` CharacterDeath, `04` CarryObject, `05` MiniGame, `06` ContextUsed, `07` EnemySpawn,
`08` PlayerSpawn, `09` BadgeAwarded, `0A` WeaponUpgraded, `0B` ContentStatusChanged, `0C` LevelCompleted, `10` CharacterFreezeDeath.

## Running the game
```
runs\windowed_all_logs.bat   (or any launcher in runs\; manual: python -I client\events.py)
```
Always launch through `client/` – the game runs as a debuggee of `dudbg.py` and closes when it exits.

`dudbg.py` fixes three problems (the third: keep running unfocused, see "Focus" below):
- **Startup crash** – `EXThreadManager2 : Create(Eurosound Main) failed - too many threads`. The engine thread table has 24 slots
  (`cmp esi, 0x18` at `0x725780`) and spawns workers per core. Limiting real process affinity makes the game exit, so
  instead `GetProcessAffinityMask` is faked (4 cores) only for calls coming from game code.
- **Windowed mode** – `Windowed=TRUE` forced in `D3DPRESENT_PARAMETERS` on `IDirect3D9::CreateDevice` and `IDirect3DDevice9::Reset`,
  window kept at 1280x720 with a border.

## Protection
`.text` is encrypted on disk (entropy 8.0, extra section `.kLZQlWb` holds the entry point). Code must be read from memory
after start. `re/dumps/crash.bin` is a raw image dump (base `0x400000`); `re/dumps/DisneyUPC_dump.exe` is the same rebuilt as a PE for IDA.
Game breakpoints may only be written after decryption – `dudbg` calls `on_game_ready` on the first `GetProcessAffinityMask` call from game code.

The build is unoptimised (frame pointers everywhere) and has MSVC RTTI – `re/rtti.py` resolves vtables from class names.

## Focus
`0x95D810`: `hasFocus = (GetForegroundWindow() == [0xF9A610])` stored in `[0xF9A614]`; `IsIconic` then clears it.
Patch `0x95D81E`: `sete al` (`0F 94 C0`) → `mov al,1; nop` (`B0 01 90`).

## Addresses (this build)
| Address | What |
|---|---|
| `0xA60AF0` | `GameStatsManager::OnCharacterDeath(GameEvent_CharacterDeath*)` – any character death |
| `0xBBCA80` | `DeathState_Start` vtable[4] (OnEnter?) |
| `0xA5FDD0` | player stats add: `this=PlayerStats, (statId, amount)`; stat ids look like `0x61a000xx` — breakpoint **off by default** (`TRACK_STATS = False`, causava travões) |
| `0x9BA960` | stats add int `(statId, amount)` |
| `0xA5D860` | ContentSetter unlock (`"ContentSetter:Unlocking %s"`) |
| `0xA77460` | MiniBoss unlock |
| `0xA321A0` | `MiniGameState_Success` vtable[4] |
| `0xCA5154` / `0xCA51B0` | IAT: `GetSystemInfo` / `GetProcessAffinityMask` |

Vtables: `GameEvent_CharacterDeath 0xDA6CD4`, `GameStatsManager 0xDBAFFC`, `DeathState_Start 0xD7725C`, `DeathState_Finish 0xD773DC`, `MiniGameState_Success 0xDC26D4`.

## Game events (GameEvent_* constructors, all `__thiscall`, base ctor `0xBFD090(typeId 0x499000NN)`)
`LevelCompleted 0xBFD0C0`, `ContentStatusChanged 0xBFD100`, `WeaponUpgraded 0xBFD150`, `BadgeAwarded 0xBFD1A0`,
`ContextUsed 0xBFD1E0`, `MiniGame 0xBFD220`, `CarryObject 0xBFD270`, `CharacterFreezeDeath 0xBFD2E0`,
`CharacterDeath 0xBFD330`, `EnemySpawn 0xBFD3A0`, `PlayerSpawn 0xBFD400`, `PickupCollected 0xBFD450`, `PickupSpawned 0xBFD4C0`.

Learned from play-testing (2026-11-01, first level):
- `CharacterDeath(victim, killer, pos)`. Player death = victim is the player character; followed ~70 ms later by `PlayerSpawn(Player*, pos)`.
  Kill by a player → `PSTAT 0x61a00001 +1` and `0x61a00003 +1` on that player's stats.
- `PickupCollected(collector, playerIdx, itemId, float value, pos)`: collector `0x60a00000` = player (idx 0).
  Coins: item `0x60400000` (1), `0x6040001c` (5) → `PSTAT 0x61a00060/0x61a00078 +value`. Jar collectable: item `0x60400034`.
  Collector `0x60a00003/4` with idx `-1` = not a player (unknown).
- `ContentStatusChanged(contentId, 1, 2, ContentList*)`: jars `0x64d27011`, `0x64d27012`, `0x64d27023` (probably `0x64d27` + level + jar; unique per jar → Archipelago locations);
  challenge start also changed `0x64f00000` and `0x65c00025`.
- `MiniGame(obj, state, challengeId, float)`: state 0 = started, then 3, then 1 when the challenge ended.
- `Player` objects are RTTI class `Player`; `re/rtti_live.py` prints class names of live objects.

Settings: `%LOCALAPPDATA%\Disney Interactive Studios\Disney Universe\settings.xml`, format `<setting key="..." value="..."/>` (keys still unknown).

## Diálogo de sistema nativo (build 2024, a testar — comando `hello` / `hello pause`)
Evento `MWEventOnRequestCreateDialogue` (type `0x89900012`, ctor `0xA6C980`, thiscall
`(sender, tipo, EXWString*, estilo, a6, a7)`, publicado com `event_post 0x747BA0`). Handler `MWSystemManager`
`0x60D6F0` usa o texto do evento (+0x18) se não vazio, senão o id de localização (+0x1C) → `UITask_System`
(`0x65DA50`) → `UIControllerSystem` (update `0x653510`, dismiss `0x652FC0` publica `0x89900015` com botão em +0x10).
Estilo → nº de botões `dword_B49038` (1 = só OK). `EXWString(const wchar_t*)` = `0x9A3770`. Pausa pedida:
`[0xD51DD8]->sub_A71780(bool, motivo)` (evento `0x89900005`, único ouvinte no PC é um nullsub — por confirmar).
A caixa da loja de costumes é outra (`UITask_Confirmation`, `0x518B00`, texto por id + tokens `##COSTUMENAME`).
Validado 2026-11-28: `hello` mostra o diálogo no menu e em nível (no nível congela o jogo até OK; ~1-2 s de atraso). Em nível
o despacho é feito a partir do BP de `event_post` só quando o 1.º da fila é diálogo/pausa. `RequestPauseGame` sem efeito no PC.
`UIControllerNotifications` (vtable `0xBC5AAC`, update `0x644560`) lê `UITask_Timeline` (`0x65DB60`): elementos de HUD
da timeline dos níveis, sem texto livre — por isso os avisos de checks usam um overlay externo (`client/overlay.py`, comando `notify`).

## Menu de costumes / loja (build 2024, validado 2026-12-05)
`UIControllerCostumeManager` (vtable `0xBC3350`, update = vtable[7] `sub_62E980`) trata as abas World e Costumes.
Topo da pilha de selecção (`this+0x308/0x30C`, item via `sub_473880(this+0x310, idx)`) = tile do mundo (`0x624…`).
Costume mostrado = `sub_630BB0(&out, tile, [this+0x42C])` → `CostumeInfo*`, **uid em `+8`** (mesma leitura do commit
de compra `sub_62E630`). Hook do mod: `0x62EAD4` (EDI = CostumeInfo) → aviso "Can buy / Already bought / Cannot buy"
(`[LOJA]` na log + overlay). O "pode-comprar?" `sub_630370` (0x6303ED) só corre para tiles, não para costumes.

## Fullscreen / overlay
`runs\fullscreen_*.bat` usam `DU_WINDOWED=borderless` (janela popup do tamanho do monitor; D3D em modo janela).
O fullscreen exclusivo (`DU_WINDOWED=0`) minimiza o jogo quando o overlay aparece. Overlay: topmost só com o jogo em
1.º plano, devolve o foco ao jogo, relógio das mensagens pára com o jogo minimizado, mensagens anteriores à janela
ficam em espera (a ponte põe `ts` em `data/ap_messages.jsonl`).

## Traps / itens em jogo (build 2024, IDA 2026-12-07 — comandos de TESTE)

- **Comandos de debug do próprio jogo** (registo `sub_A8B810`/`sub_A8BA30`): `End Level` `0x4FC9C0`
  (cdecl, sem args; recusa o hub `0x61700006/07/2A`), `Set Weapon 1..4` → `sub_5DD770(nível)` (stdcall;
  escreve as stats `0x60400020/21` do jogador 0 e chama `sub_46DFC0` → `WeaponUpgraded`).
- **Jogador:** `[[0xD4D1A0]]` = jogador 0 (`sub_A25B80`), `+0x30` = entidade do personagem (`sub_A26DE0`);
  posição das entidades em `+0xE4/+0xE8/+0xEC`. Nível actual: `[0xD4E698]` (`0x617xxxxx`).
- **Pickups:** `sub_5CF8B0(defId, qtd, &pos, &vel, f32, u8, u32, f32)` stdcall `retn 20h` (dispara
  `PickupSpawned`). Registo `0xD5C7D8` (`sub_68A4C0`: `+0x20` array 12 B `{id, obj, next}` ordenado, `+0x24` n);
  `def+0x30` = item. **Estrela = `0x48100058`** → item `0x60400020` (nos logs, todo o `WeaponUpgraded` vem logo
  a seguir a um `PickupCollected ... 0x60400020`). Moeda `0x48100017` → `0x60400000`. Powerups = defs das
  classes `DefPickupPowerUpNode` `0xBB97B0`, `…SkullNode` `0xBB96F0`, `…FairyNode` `0xBB9750`, `…TeethNode` `0xBB9690`.
- **Inimigos:** `EnemySpawner::Spawn` = `sub_4D7C00` thiscall `(origem, EnemySpawnPosition, ptr|0, idx)` `retn 10h`
  (dispara `EnemySpawn`). Spawner do nível = id `0x61E00000` na tabela `[0xD5DC84]`/`[0xD5DC88]` (8 B `{id, obj}`);
  `+0xC`/`+0x10` = pontos de spawn (posição em `+0xE4`). Origem = `SpawnableObject` (vtable `0xBBEA5C`, 16 B):
  `+8` def do inimigo (ref; o dtor `sub_603340` liberta-a), `+0xC` nó `EnemySpawnTemplate`. Modelo: o handler
  `SpawnEnemy` do template (`sub_4D8E60`). O tipo vem da def (`[origem+8]`), que o template tira do registo
  `0xD4D210` pelo id em `node+0x210`. A tabela de nomes de debug (`[0xC46574]`) está vazia nesta build.
