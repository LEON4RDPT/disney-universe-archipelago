"""Launch Disney Universe and log gameplay events (prototype of the Archipelago client).

All engine game events (GameEvent_*) go through one of two functions, EXGameEvent post (queued) or
send (immediate), with the event object in ecx. Event objects have the same layout in every build:
  +0x0 vtable, +0x4 refcount, +0x8 type id (0x499000NN), +0xC.. fields in constructor-argument order.
So two hooks per build give a complete, named event feed. Per-build addresses live in builds.py.

Readable lines go to logs/<date_time>/events.txt, raw event data to events_raw.txt (new folder per run).
"""
import datetime, json, os, struct, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dudbg import Debugger

# logs: UMA pasta nova por execução — logs/<AAAA-MM-DD_HH-MM-SS>/events.txt (+ events_raw.txt e
# bridge.txt da ponte). O .bat põe DU_LOG_STAMP para o mod e a ponte partilharem a mesma pasta;
# sem ele (python à mão) usa a hora de arranque. Nada é apagado — cada sessão fica com a sua.
LOG_STAMP = os.environ.get("DU_LOG_STAMP") or f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}"
LOG_DIR = os.path.join(os.path.dirname(HERE), "logs", LOG_STAMP)

class _SessionLog:
    """Ficheiro de log aberto só na 1.ª escrita (a ponte importa este módulo e não deve criar
    ficheiros vazios do mod)."""
    def __init__(self, name):
        self.name, self.f = name, None

    def write(self, s):
        if self.f is None:
            os.makedirs(LOG_DIR, exist_ok=True)
            self.f = open(os.path.join(LOG_DIR, self.name), "a", buffering=1, encoding="utf-8")
        self.f.write(s)

LOG = _SessionLog("events.txt")
RAW = _SessionLog("events_raw.txt")

def _stamp():
    return f"{datetime.datetime.now():%H:%M:%S.%f}"[:-3]

# O que aparece na CONSOLA (o logs/<data_hora>/events.txt continua a gravar TUDO — debug mantém-se lá):
#   runs\*_archipelago_logs.bat (DU_CONSOLE=checks): só as mensagens do Archipelago (impressas
#     pela ponte, ex. "X sent Y to Z (Check_...)") + avisos/erros + respostas aos comandos.
#   runs\*_all_logs.bat: tudo (offsets, checks, [AP]...) MENOS a jogabilidade (_TAGS_GAMEPLAY).
_QUIET_CHECKS = os.environ.get("DU_CONSOLE", "") == "checks"
_TAGS_CHECKS = ("[CHECK]", "[AP]")
# jogabilidade (mortes, inimigos, moedas, challenges...): nunca na consola nem no overlay — eram
# uma linha (print+flush) por moeda/inimigo dentro do breakpoint e entupiam a consola
_TAGS_GAMEPLAY = ("[DEATH]", "[SPAWN]", "[KILL]", "[COINS]", "[JAR]", "[PICKUP]",
                  "[CHALLENGE]", "[BADGE]", "[MONEY]")
# modo Archipelago: além dos avisos, mostra a consola de comandos (o que o jogador escreve)
_TAGS_CMD = ("[CMD]", "[NOTICE]")
_ALERT_WORDS = ("error", "rejected", "invalid", "failed", "unavailable", "discarded")

def _is_alert(msg):
    """Aviso/erro que o jogador deve ver (consola e overlay) em qualquer modo."""
    if msg.startswith(("[crash]", "game exited")):
        return True
    low = msg.lower()
    return any(w in low for w in _ALERT_WORDS)

# avisos/erros também aparecem no overlay do canto (DU_OVERLAY_LOGS=0 desliga); o resto não —
# o overlay é só para as mensagens do Archipelago (ponte -> data/ap_messages.jsonl) e avisos
_OVERLAY_LOGS = os.environ.get("DU_OVERLAY_LOGS", "1").lower() not in ("0", "false", "no")

def log(msg):
    line = f"{_stamp()} {msg}"
    if not msg.startswith(_TAGS_GAMEPLAY):
        alert = _is_alert(msg)
        if (alert or not _QUIET_CHECKS
                or (msg.startswith(_TAGS_CMD) and not msg.startswith("[CMD] SetContent"))):
            print(line, flush=True)
        if alert and _OVERLAY_LOGS and not msg.startswith(("[NOTICE]", "[AP]")):  # [AP]: _hud próprio
            _hud(msg, "warn")
    LOG.write(line + "\n"); RAW.write(line + "\n")

def raw(msg):
    RAW.write(f"{_stamp()} {msg}\n")

def _hx(v):                     # u32 pode devolver None (leitura falhou) — nunca rebentar num f-string
    return f"{v:#x}" if v is not None else "?"

# GameEvent type id -> (name, number of 4-byte fields from +0xC worth logging)
EVENT_TYPES = {
    0x49900000: ("PickupSpawned", 3),
    0x49900001: ("PickupCollected", 4),
    0x49900002: ("CharacterDeath", 2),
    0x49900004: ("CarryObject", 4),
    0x49900005: ("MiniGame", 4),
    0x49900006: ("ContextUsed", 1),
    0x49900007: ("EnemySpawn", 3),
    0x49900008: ("PlayerSpawn", 1),
    0x49900009: ("BadgeAwarded", 2),
    0x4990000A: ("WeaponUpgraded", 4),
    0x4990000B: ("ContentStatusChanged", 4),
    0x4990000C: ("LevelCompleted", 2),
    0x49900010: ("CharacterFreezeDeath", 2),
}
QUIET = {"EnemySpawn", "PickupSpawned"}  # very frequent, not interesting yet

# Values learned from play-testing (see NOTES.md)
COLLECTOR_PLAYER = 0x60A00000     # PickupCollected field 0 when a player picked it up
ITEM_COIN = {0x60400000: 1, 0x6040001C: 5}
ITEM_JAR = 0x60400034
STAT_COINS, STAT_KILLS = 0x61A00060, 0x61A00001
MINIGAME_STATE = {0: "started", 3: "finished", 1: "closed"}

class State:
    def __init__(self):
        self.coins = 0
        self.kills = 0
        self.deaths = 0
        self.jars = 0
        self.player_chars = set()     # character objects known to be controlled by players
        self.last_death = None        # (victim, killer) of the latest CharacterDeath
        self.world_names = {}         # contentId -> nome resolvido (categoria 0x414xxxxx)
        self.scenary_end = False      # sub_523E60 correu — o próximo LevelCompleted é fim de cenário
        self.cursor = None            # f1 do último LevelCompleted = posição na cadeia de níveis
        self.level_jars = []          # frascos desde a última conclusão (atribuição no f0)

S = State()

def on_event(dbg, ctx):
    # diálogos: os pontos de despacho habituais (UI de mundos/loja) não correm em gameplay —
    # o post de eventos corre sempre, por isso despacha-se daqui SÓ quando o próximo da fila é
    # um diálogo/pausa (os outros itens continuam pelo caminho de sempre). Log 2026-11-28 20:51:57
    # (enfileirado em nível) -> 20:52:05 (só enviado ao abrir o menu).
    q = _REMOTE["queue"]
    if dbg.build.get("enemy_spawn") and _in_level(dbg)[0]:
        _poll_inbox_traps(dbg)           # traps do Archipelago chegam a meio do nível
    if q and q[0][0] in ("dialog", "pause", "endlevel", "pickup", "enemy", "kill") and try_remote(dbg, ctx):
        return True                 # desviado para a cave; o evento é tratado quando voltar
    ev = ctx.Ecx
    tid = ev and dbg.u32(ev + 8)
    if tid == EV_DIALOGUE_DISMISSED:      # MWEventOnDialogueDismissed (UIControllerSystem sub_652FC0)
        button, dtype = dbg.u32(ev + 0x10), dbg.u32(ev + 0x14)
        log(f"[DIALOG] dialog closed (button {_hx(button)}, type {_hx(dtype)})")
        if _DLG["pause_pending"]:
            _DLG["pause_pending"] = False
            _REMOTE["queue"].append(("pause", False))
        _progress_next()                  # páginas de progresso: a seguinte só depois do OK
        return
    if tid not in EVENT_TYPES:
        if tid is not None:
            # tipos ainda sem nome: despeja os primeiros campos — é assim que se descobrem
            # ids de nível/mundo nos eventos de arranque de nível
            f = [dbg.u32(ev + 0xC + 4 * i) for i in range(6)]
            raw(f"EVENT unknown type {tid:#x} obj={ev:#x} "
                + " ".join(f"{x:#x}" if x is not None else "?" for x in f))
        return
    name, nfields = EVENT_TYPES[tid]
    if name in QUIET:
        return
    f = [dbg.u32(ev + 0xC + 4 * i) for i in range(nfields)]
    raw(f"EVENT {name:<22} " + " ".join(f"{x:#x}" if x is not None else "?" for x in f))

    if name == "CharacterDeath":
        victim, killer = f
        S.last_death = (victim, killer)
        if victim in S.player_chars:
            S.deaths += 1
            log(f"[DEATH] You died! (deaths: {S.deaths})")
            _deathlink_report()
    elif name == "PlayerSpawn":
        # a player respawns right after their character dies: that victim is a player character
        if S.last_death and S.last_death[0] not in S.player_chars:
            S.player_chars.add(S.last_death[0])
            S.deaths += 1
            log(f"[DEATH] You died! (deaths: {S.deaths})")
            _deathlink_report()
        log("[SPAWN] Back in the game")
    elif name == "PickupCollected":
        collector, item, value = f[0], f[2], struct.unpack("<f", struct.pack("<I", f[3]))[0]
        if collector != COLLECTOR_PLAYER:
            return
        if item == ITEM_JAR:
            S.jars += 1
            log(f"[JAR] Picked up a jar! (this level: {S.jars})")
        elif item not in ITEM_COIN:
            log(f"[PICKUP] item {item:#x} value {value:g}")
    elif name == "ContentStatusChanged":
        cid, status = f[0], f[1]
        if _is_jar(cid):
            log(f"[CONTENT] jar {cid:#x} unlocked")
            _record_collectable(cid)
        else:
            log(f"[CONTENT] {cid:#x} changed state ({status})")
    elif name == "MiniGame":
        state, mid = f[1], f[2]
        log(f"[CHALLENGE] {mid:#x} {MINIGAME_STATE.get(state, f'state {state}')}")
    elif name == "LevelCompleted":
        # f1 = nível concluído, f0 = nó anterior (validado 2026-11-10: 0x4140015f = mundo
        # confirmado por hover → a cadeia 015f->0160->0161->0580 dá os ids dos níveis) — CHECKS.md
        log(f"[LEVEL] Level complete! node {f[0]:#010x} -> {f[1]:#010x} | coins={S.coins} "
            f"enemies={S.kills} deaths={S.deaths} jars={S.jars}")
        S.jars = 0
        pos0 = CURSOR_POS.get(f[0])
        if pos0:
            _record_level_check(f[0], pos0)   # nível concluído -> firstTry/secondTry (CHECKS §1)
        if S.level_jars and pos0:
            # frascos do nível que ACABOU (f0 = nó de entrada dele) → atribui; os não
            # resolvidos ficam no pending (cópia durável) — o resolvedor trata deles depois
            for jar, when in S.level_jars:
                _write_collectable(jar, pos0[0], pos0[1], when=when)
        S.level_jars = []
        if pos0 and f[1] not in CURSOR_POS:
            # auto-extensão da cadeia: f1 passa a ser a nova posição — mesmo mundo/cenário,
            # ou aterragem pós-cenário (cenário None → fallback do nibble/calibração)
            CURSOR_POS[f[1]] = (pos0[0], None) if S.scenary_end else pos0
        _resolve_mapped_pendings()   # pendentes: base calibrada primeiro, senão cursor guardado
        S.cursor = f[1]                 # posição na cadeia — daqui sai o mundo dos frascos
        if S.scenary_end:      # a rotina de fim de cenário correu ~60 ms antes deste evento
            S.scenary_end = False
            _record_scenary_check(f[0], f[1])
    elif name == "BadgeAwarded":
        log(f"[BADGE] {f[0]:#x}")
    elif name == "WeaponUpgraded":
        # LEVEL-UP DE COSTUME (MotorFunction_LevelUp) — validado em runtime 2026-11-10:
        #   f1 = uid do costume, f3 = passo 1..3 (= níveis 1->2, 2->3, 3->4) = AS CHECKS,
        #   f2 = potência/award (0x612...), f0 = 0. Ver docs/COSTUMES.md §8.
        uid, power, step = f[1], f[2], f[3]
        if _is_costume(uid):
            log(f"[LEVELUP] {uid:#010x}{_label(uid)} levelled up {step} -> {step + 1} "
                f"(check {step}/3; power {power:#x})")
            _record_costume_check(uid, step)   # -> Check_Costume_<alias>_LevelUp<passo>
        else:
            log(f"[UPGRADE] WeaponUpgraded {f[0]:#x} {uid:#x} {power:#x} {step:#x}")

# breakpoint do PlayerStats::Add (moedas/inimigos): DESLIGADO — disparava em cada moeda e cada
# inimigo (o jogo pára a cada breakpoint → travões) e nenhuma check depende dele; só alimentava
# os contadores da linha [LEVEL] (ficam a 0) e a deteção de mortes pelo crédito do kill (a deteção
# pelo PlayerSpawn continua). True = voltar a ligar.
TRACK_STATS = False

def on_player_stat(dbg, ctx):       # PlayerStats::Add(statId, amount)
    sid, amount = dbg.u32(ctx.Esp + 4), dbg.u32(ctx.Esp + 8)
    raw(f"PSTAT {sid:#010x} +{amount}")
    if sid == STAT_COINS:
        S.coins += amount
        log(f"[COINS] +{amount} (total {S.coins})")
    elif sid == STAT_KILLS:
        S.kills += 1
        if S.last_death:
            S.player_chars.add(S.last_death[1])   # whoever gets kill credit is a player
        log(f"[KILL] Enemy defeated (total {S.kills})")

# --- desbloqueio de mundos (docs/DESBLOQUEIO_MUNDOS.md) ---
# A UI de seleção só processa ids com (id & WORLD_MASK) == WORLD_CAT; os nomes dos mundos não estão
# no .exe, por isso capturamos id+nome quando o jogo os pedir (sub_573080) e cada consulta de estado.
WORLD_MASK, WORLD_CAT = 0x3FF00000, 0x01400000
FORCE_UNLOCK = False  # True = todos os mundos livres (byte mestre); False = desbloqueio por comando
WORLDS = {            # nome no comando -> ids: (tile clicável 0x624, mundo 0x414, níveis) — ver docs
    # O gate/paywall pergunta pelo TILE (0x624xxxxx); tile sem item = bloqueado. É por isto que
    # desbloquear só os ids 0x414 não mudava nada na entrada (o byte mestre cobre também os tiles).
    # CORRECÇÃO 2026-11-11 (teste controlado 5/5 nas logs): os ids 0x414 DOS CINCO MUNDOS ESTAVAM
    # RODADOS — o cartão "X" no carrossel consulta os ids que rotulávamos "Y" (ex.: cartão WALL·E →
    # 0x41400307). A ordem do carrossel NÃO é a ordem crescente dos ids (erro antigo da doc).
    # Os TILES mantêm-se (validados hoje pelas 5 entradas que funcionaram).
    "piratas":  (0x62400002, 0x4140015F, 0x41400427, 0x41400445),
    "alice":    (0x62400006, 0x41400385, 0x41400287, 0x414003AF),
    "lionking": (0x62400007, 0x4140031F, 0x414003D9, 0x41400469),
    "monsters": (0x62400008, 0x414002CD, 0x41400457, 0x414002E1),
    "aladdin":  (0x62400005, 0x41400234, 0x414002E8, 0x414002DE),
    "walle":    (0x62400001, 0x41400307, 0x4140024D, 0x4140026A),
}
UNLOCK_IDS = set()    # ids desbloqueados nesta sessão — preenchidos pelo comando "desbloquear"
# costumes com a COMPRA libertada: ficam BLOQUEADOS com preço e o jogador paga na loja
# (a compra escreve o estado directo em sub_491CA0 — ver docs/COSTUMES.md §5)
PURCHASE_IDS = set()
_reported_seletivo = set()   # para não encher o log (a UI pergunta a ~30 Hz)
_HOVER_SEEN = set()          # pares (id, caller) do hover já logados — 1 linha por par
WORLD_IDS = {               # os 6 mundos (docs/DESBLOQUEIO_MUNDOS.md, tabela "Mundo → níveis")
    0x4140015F, 0x41400234, 0x414002CD, 0x41400307, 0x4140031F, 0x41400385,
}
ID_LABEL = {                # id -> nome legível para os logs (docs, tabela "Mundo → níveis")
    # CORRECÇÃO 2026-11-11: ids 0x414 rotados (o carrossel NÃO segue a ordem crescente dos ids);
    # os tiles 0x624 estão certos (validados por 5 entradas).
    0x4140015F: "piratas", 0x41400427: "piratas/level", 0x41400445: "piratas/level",
    0x41400385: "alice", 0x41400287: "alice/level", 0x414003AF: "alice/level",
    0x4140031F: "lionking", 0x414003D9: "lionking/level", 0x41400469: "lionking/level",
    0x414002CD: "monsters", 0x41400457: "monsters/level", 0x414002E1: "monsters/level",
    0x41400234: "aladdin", 0x414002E8: "aladdin/level", 0x414002DE: "aladdin/level",
    0x41400307: "walle", 0x4140024D: "walle/level", 0x4140026A: "walle/level",
    0x62400002: "piratas/tile", 0x62400006: "alice/tile",
    0x62400007: "lionking/tile", 0x62400008: "monsters/tile",
    0x62400005: "aladdin/tile", 0x62400001: "walle/tile",
    # nomes de costumes confirmados pelo utilizador via `desbloquear` (docs/COSTUMES.md §3)
    0x6160000C: "jack_sparrow", 0x6160008E: "black_beard", 0x6160006B: "quorra",
    0x6160007A: "minnie", 0x6160003E: "alice", 0x61600023: "mad_hatter",
    0x61600013: "barbossa", 0x6160002E: "rafiki", 0x61600081: "goofy",
    0x61600067: "clu_2", 0x6160006E: "cheshire_cat", 0x61600030: "sushi_chef",
    0x61600001: "nemo", 0x61600097: "baloo", 0x61600029: "simba",
    0x6160002F: "scar", 0x6160002A: "timon", 0x6160002B: "sully",
    0x61600003: "stitch", 0x6160000A: "ariel", 0x61600012: "m-o",
    0x6160008F: "gibbs", 0x6160004D: "aladdin", 0x61600022: "jafar",
    0x61600069: "sam", 0x6160007C: "rapunzel", 0x6160007D: "tinkerbell",
    0x61600080: "robin_hood", 0x61600002: "wall-e", 0x61600068: "eve",
    0x6160002C: "celia", 0x61600025: "abu",
    0x6160001D: "iago", 0x61600020: "red_queen", 0x6160006A: "burn-e", 0x6160002D: "mike",
    0x6160008C: "angelica",   # confirmado pelo evento de level-up (uid em f1) — Pirates #1
    0x61600078: "mickey",     # confirmado pelo evento de level-up — Special 1 #1 (preço 100)
    0x61600070: "donald",     # confirmado pelo evento de level-up (2026-11-11) — Special 3 #1 (100)
    0x61600009: "tron",       # confirmado pelo evento de level-up (2026-11-11) — Special 2 #1 (100)
    0x61600028: "pumbaa",     # confirmado pelo evento de level-up (2026-11-11) — Lion King #1 (100)
    0x61600031: "randall",    # confirmado pelo evento de level-up (2026-11-11) — Monsters #1 (100)
    0x61600017: "hal",        # confirmado pelo evento de level-up (2026-11-11) — WALL·E #1 (100)
    0x6160001E: "jasmine",     # confirmado pelo evento de level-up (2026-11-11) — Aladdin #1 (100)
    0x61600026: "white_rabbit",  # deduzido por eliminação (2026-11-11) — Alice #2 (auto-own 100)
    # t-shirts especiais (special1 vermelha / special2 verde / special3 azul) — ids por mapear
}

def _label(cid):
    n = ID_LABEL.get(cid)
    return f" [{n}]" if n else ""

# --- costumes (docs/COSTUMES.md) — categoria 0x616xxxxx ---
# O preço (sub_491DF0) e a UI usam (id & 0x3FF00000) == 0x21600000 para identificar costumes;
# os mesmos sensores [UI] dos mundos (sites 0x51714F/0x5171A8) é que leem o cadeado deles.
COSTUME_MASK, COSTUME_CAT = 0x3FF00000, 0x21600000
COSTUMES = {            # nome no comando -> id (roster completo em docs/COSTUMES.md §3;
    #   espaços -> _ ; personagens iguais a mundos levam _costume — 32 mapeados)
    "jack_sparrow": 0x6160000C, "black_beard": 0x6160008E, "quorra": 0x6160006B,
    "minnie": 0x6160007A, "alice_costume": 0x6160003E, "mad_hatter": 0x61600023,
    "barbossa": 0x61600013, "rafiki": 0x6160002E, "goofy": 0x61600081,
    "clu_2": 0x61600067, "cheshire_cat": 0x6160006E, "sushi_chef": 0x61600030,
    "nemo": 0x61600001, "baloo": 0x61600097, "simba": 0x61600029,
    "scar": 0x6160002F, "timon": 0x6160002A, "sully": 0x6160002B,
    "stitch": 0x61600003, "ariel": 0x6160000A, "m-o": 0x61600012,
    "gibbs": 0x6160008F, "aladdin_costume": 0x6160004D, "jafar": 0x61600022,
    "sam": 0x61600069, "rapunzel": 0x6160007C, "tinkerbell": 0x6160007D,
    "robin_hood": 0x61600080, "wall-e": 0x61600002, "eve": 0x61600068,
    "celia": 0x6160002C, "abu": 0x61600025,
    "iago": 0x6160001D, "red_queen": 0x61600020, "burn-e": 0x6160006A, "mike": 0x6160002D,
    "angelica": 0x6160008C,
    "mickey": 0x61600078,
    "donald": 0x61600070,
    "tron": 0x61600009,
    "pumbaa": 0x61600028,
    "randall": 0x61600031,
    "hal": 0x61600017,
    "jasmine": 0x6160001E,
    "white_rabbit": 0x61600026,   # DEDUZIDO por eliminação (preço-100: 9 − 8 mapeados) — 2026-11-11
}

def _is_costume(cid):
    return cid is not None and cid & COSTUME_MASK == COSTUME_CAT
_snapshot_done = False

# --- bloqueio do desbloqueio de PERSONAGENS pela progressão (ROADMAP 2026-11-11) ---
# A progressão do jogo (fim de cenário → sub_523E60 "Unlocking %s", ContentSetter::Unlock e
# outros Sets vindos do código do jogo) NÃO dá personagens: os DOIS funis por onde o estado é
# escrito são o Set core (0x5DFA20, já é bp) e a escrita directa sub_491CA0 (arg2=2 = destrancar,
# retn 8) — bloqueiam-se só ids 0x616xxxxx. Excepções: a cave do mod (ret dentro da cave = é o AP
# a dar o item), o commit da compra (sub_62E630 — o débito antecede o estado, COSTUMES.md §5) e
# os 9 preço-100 de fábrica (#1 auto-own + White Rabbit — COSTUMES.md §7). Kill-switch: False.
BLOCK_COSTUME_PROGRESS = True
AUTO_OWN_COSTUMES = {0x61600009, 0x61600017, 0x6160001E, 0x61600026, 0x61600028,
                     0x61600031, 0x61600070, 0x61600078, 0x6160008C}

# --- gate de COMPRA (allow-list PURCHASE_IDS — COSTUMES.md §5, 2026-11-11) ---
# Por omissão NÃO se compra personagens: só os ids em PURCHASE_IDS (libertados por
# `desbloquear <costume>` ou por um item do AP). Dois pontos: a UI ("pode-comprar?" a meio →
# o dialogo nem habilita) e o commit ANTES do débito (nunca se perde moedas sem ganhar o costume).
# MUNDOS: compra por moedas BLOQUEADA por completo (GATE_WORLD_PURCHASE) — mundos chegam só por
# comando/`desbloquear` (e depois pelo AP); o commit de mundo (sub_513B90) também antes do débito.
GATE_COSTUME_PURCHASE = True
GATE_WORLD_PURCHASE = True
TILE_CAT = 0x22400000                 # 0x624xxxxx — tiles = o que o gate/paywall/compra usam

def _purchase_denied(uid):
    """Compra negada? personagens = fora de PURCHASE_IDS; mundos/tiles = SEMPRE (só cmd/AP)."""
    if uid is None:
        return False
    cat = uid & 0x3FF00000
    if cat == COSTUME_CAT:
        return (GATE_COSTUME_PURCHASE and uid not in PURCHASE_IDS
                and uid not in AUTO_OWN_COSTUMES)
    if cat in (TILE_CAT, WORLD_CAT):
        return GATE_WORLD_PURCHASE
    return False

def _uid_like(v):
    """Parece um uid de conteúdo (personagem/mundo/tile)? — para puxar o uid aos registos."""
    return v is not None and v & 0x3FF00000 in (COSTUME_CAT, TILE_CAT, WORLD_CAT)

# fim de CENÁRIO -> (mundo, cenário), CHAVE = **f0** do LevelCompleted final (CHECKS.md §7):
# o f1 do final NÃO é um nível — é o nó de aterragem partilhado `0x41400580` (validado 2026-11-11:
# S1 `0161->0580` e S2 `0433->0580` dão o MESMO f1), enquanto o f0 = último nível real (L2) do
# cenário e é único por cenário. Só o fim de cenário dispara sub_523E60 (2/2 nas logs; nunca nos
# níveis intermédios). Acrescentar pares à medida que os restantes mundos/cenários forem jogados.
SCENARIO_END_LEVELS = {0x41400161: ("Pirates", 1),    # S1 L2 (chains 015f->0160->0161->0580)
                       0x41400433: ("Pirates", 2),    # S2 L2 (chains 0427->042d->0433->0580)
                       0x41400439: ("Pirates", 3),    # S3 (AMOSTRA 2026-11-11: 0445->043f->0439->0580)
                       0x4140032b: ("LionKing", 1),    # LK S1 (AMOSTRA 2026-11-12: 031f->0325->032b->0580)
                       0x414003e5: ("LionKing", 2),    # LK S2 (AMOSTRA 2026-11-12: 03d9->03df->03e5->0580)
                       0x4140045d: ("LionKing", 3),    # LK S3 (AMOSTRA 2026-11-12: 0469->0463->045d->0580)
                       0x4140026b: ("Aladdin", 1),     # Aladdin S1 (AMOSTRA 2026-11-28: 0234->0270->026b->0580)
                       0x4140033f: ("Aladdin", 2),     # Aladdin S2 (AMOSTRA 2026-11-28: 02e8->02ee->033f->0580)
                       0x41400338: ("Aladdin", 3),     # Aladdin S3 (AMOSTRA 2026-11-29: 02de->0331->0338->0580)
                       0x41400313: ("Walle", 1),       # Wall-E S1 (AMOSTRA 2026-12-02: 0307->030d->0313->0580)
                       0x41400268: ("Walle", 2),       # Wall-E S2 (AMOSTRA 2026-12-02: 024d->0267->0268->0580)
                       0x41400319: ("Walle", 3),       # Wall-E S3 (AMOSTRA 2026-12-02: 026a->0269->0319->0580)
                       0x4140044b: ("Monsters", 2),    # Monsters S2 (AMOSTRA 2026-12-05: 0457->0451->044b->0580)
                       0x414002e3: ("Monsters", 1),    # Monsters S1 (AMOSTRA 2026-11-29/12-05: 02cd->02d3->02e3->0580)
                       0x41400300: ("Monsters", 3),    # Monsters S3 (AMOSTRA 2026-12-05: 02e1->02f4->0300->0580)
                       0x414003a9: ("Alice", 1),       # Alice S1 (AMOSTRA 2026-12-07 endlevel: 0385->039f->03a9->0580)
                       0x414003bb: ("Alice", 2),       # Alice S2 (AMOSTRA 2026-12-07 endlevel: 03af->03b5->03bb->0580)
                       0x41400278: ("Alice", 3)}       # Alice S3 (AMOSTRA 2026-12-07 endlevel: 0287->027e->0278->0580)
LEVEL_CHAINS = {   # (mundo, cenário) -> [nó de conclusão, ...] por ordem de jogo; o NÍVEL
                   #   = posição+1 (o f0 de fim de cenário é o L3 — CHECKS §4/§7)
    ("lionking", 3): [0x41400469, 0x41400463, 0x4140045D],  # AMOSTRA 2026-11-12 (0469->0463->045d->0580)
    ("lionking", 1): [0x4140031F, 0x41400325, 0x4140032B],  # AMOSTRA 2026-11-12 (031f->0325->032b->0580)
    ("lionking", 2): [0x414003D9, 0x414003DF, 0x414003E5],  # AMOSTRA 2026-11-12 (03d9->03df->03e5->0580)
    ("piratas", 1): [0x4140015F, 0x41400160, 0x41400161],   # provado (015f->0160->0161->0580)
    ("piratas", 2): [0x41400427, 0x4140042D, 0x41400433],   # provado (CURSOR_POS)
    ("piratas", 3): [0x41400445, 0x4140043F, 0x41400439],   # AMOSTRA 2026-11-11 (CURSOR_POS)
    # Aladdin: cadeias completas (AMOSTRA 2026-11-28) — sem isto, um cliente reiniciado a meio do
    #   cenário começa a contar no nó errado (aconteceu no S2: 02ee foi dado como L1)
    ("aladdin", 1): [0x41400234, 0x41400270, 0x4140026B],
    ("aladdin", 2): [0x414002E8, 0x414002EE, 0x4140033F],
    ("aladdin", 3): [0x414002DE, 0x41400331, 0x41400338],   # AMOSTRA 2026-11-29
    ("walle", 1): [0x41400307, 0x4140030D, 0x41400313],     # AMOSTRA 2026-12-02
    ("walle", 2): [0x4140024D, 0x41400267, 0x41400268],     # AMOSTRA 2026-12-02
    ("walle", 3): [0x4140026A, 0x41400269, 0x41400319],     # AMOSTRA 2026-12-02
    ("monsters", 1): [0x414002CD, 0x414002D3, 0x414002E3],  # AMOSTRA 2026-11-29/12-05
    ("monsters", 2): [0x41400457, 0x41400451, 0x4140044B],  # AMOSTRA 2026-12-05
    ("monsters", 3): [0x414002E1, 0x414002F4, 0x41400300],  # AMOSTRA 2026-12-05
    ("alice", 1): [0x41400385, 0x4140039F, 0x414003A9],     # AMOSTRA 2026-12-07 (endlevel)
    ("alice", 2): [0x414003AF, 0x414003B5, 0x414003BB],     # AMOSTRA 2026-12-07 (endlevel)
    ("alice", 3): [0x41400287, 0x4140027E, 0x41400278],     # AMOSTRA 2026-12-07 (endlevel)
}

# --- colectáveis (FRASCOS) → data/collectables.json — CHECKS.md §8 ---
# uid: byte FINAL = LLJJ = (nivel<<4)|frasco (validado 18/18 + amostra de Alice) — isto é estável.
# O meio do uid é uma BASE por (mundo,cenário): Piratas S1/S2/S3 = 64d27/28/29 (nibble 7/8/9),
# Alice S1 = 64d1a (nibble A — AMOSTRA 2026-11-11: o nibble NÃO é global!) → o MUNDO e o CENÁRIO
# saem do CURSOR da cadeia de níveis; o nibble só como fallback calibrado de Piratas (SCEN_FROM_UID).
# Derivação dos outros endereços: base + 0x1000 por cenário (padrão Piratas, assunção verificável).
SCEN_FROM_UID = {7: 1, 8: 2, 9: 3}   # SÓ Piratas (fallback — ex.: nó de aterragem 0580)
CHECK_WORLD_KEY = {                # nome do comando (pt) -> grafia do mundo nas keys do json
    "piratas": "pirates",           #   (exemplos do utilizador: pirates…, wall-e…)
    "walle": "wall-e",
}
WORLD_TOKEN = {            # chave pt (comando) -> token nos NOMES de check (CHECKS §1) e
    "piratas": "Pirates",   #   nas regiões do APWorld — fonte única (tools/gen_ap_data.py)
    "alice": "Alice",
    "lionking": "LionKing",
    "monsters": "Monsters",
    "aladdin": "Aladdin",
    "walle": "Walle",
}

def ap_scenario_base(token, scen):
    """Base do nome de check de cenário (sem o sufixo de try) — CHECKS §7."""
    return f"Check_{token}_Scenary{scen}"

def ap_scenario_name(token, scen, try_):
    """Nome exacto de check de cenário — mod e gen_ap_data usam a MESMA função."""
    return f"{ap_scenario_base(token, scen)}_{try_}"

def ap_level_base(token, scen, level):
    """Base do nome de check de nível (sem o sufixo de try) — CHECKS §1."""
    return f"{ap_scenario_base(token, scen)}_Level{level}"

def ap_level_name(token, scen, level, try_):
    """Nome exacto de check de nível (CHECKS §1)."""
    return f"{ap_level_base(token, scen, level)}_{try_}"

def ap_costume_name(alias, step):
    """Nome exacto de check de level-up de costume (CHECKS §2)."""
    return f"Check_Costume_{alias}_LevelUp{step}"
CURSOR_POS = {   # nó da cadeia -> (mundo, cenário a JOGAR); o NÍVEL vem do uid (LLJJ).
    # ENTRADAS dos 6 mundos = o id do próprio mundo (padrão Piratas: 1ª conclusão f0=015f);
    # a cadeia auto-estende em cada LevelCompleted (f1 novo → mesmo mundo/cenário; com
    # scenary_end → aterragem com cenário None = fallback do uid).
    0x4140015F: ("piratas", 1), 0x41400160: ("piratas", 1), 0x41400161: ("piratas", 1),
    0x41400427: ("piratas", 2), 0x4140042D: ("piratas", 2), 0x41400433: ("piratas", 2),
    0x41400445: ("piratas", 3), 0x4140043F: ("piratas", 3), 0x41400439: ("piratas", 3),  # S3 amostra 2026-11-11
    0x41400580: ("piratas", None),
    0x41400385: ("alice", 1),      # ids corrigidos pela rotação 2026-11-11 (DESBLOQUEIO §4)
    0x4140039F: ("alice", 1),      #   + L1 de Alice dado pela conclusão 14:56 (0385 -> 039f)
    0x414003A9: ("alice", 1),      # S1 amostra 2026-12-07 (0385->039f->03a9->0580)
    0x414003AF: ("alice", 2),      # S2 L1 (frasco 0x64d19011, 2026-12-07; "próximo" no fim do S1)
    0x414003B5: ("alice", 2), 0x414003BB: ("alice", 2),  # S2 amostra 2026-12-07 (03af->03b5->03bb->0580)
    0x41400287: ("alice", 3), 0x4140027E: ("alice", 3), 0x41400278: ("alice", 3),  # S3 amostra 2026-12-07
                                   #   (0287->027e->0278->0580; frasco 0x64d12011 no L1)
    0x4140031F: ("lionking", 1),
    0x41400325: ("lionking", 1), 0x4140032B: ("lionking", 1),  # S1 amostra 2026-11-12 (031f->0325->032b->0580)
    0x414003D9: ("lionking", 2), 0x414003DF: ("lionking", 2), 0x414003E5: ("lionking", 2),  # S2 amostra 2026-11-12
    0x41400469: ("lionking", 3), 0x41400463: ("lionking", 3), 0x4140045D: ("lionking", 3),  # S3 amostra (0469->0463->045d->0580)
    0x414002CD: ("monsters", 1),
    0x414002D3: ("monsters", 1), 0x414002E3: ("monsters", 1),  # S1 amostra 2026-11-29/12-05 (02cd->02d3->02e3->0580)
    0x41400457: ("monsters", 2),   # S2 L1 (frascos 0x64d1c011/12/13, 2026-12-05)
    0x41400451: ("monsters", 2), 0x4140044B: ("monsters", 2),  # S2 amostra 2026-12-05 (0457->0451->044b->0580)
    0x414002E1: ("monsters", 3),   # S3 L1 — por analogia (3.ª entrada de WORLDS, como Aladdin/Wall-E)
    0x414002F4: ("monsters", 3), 0x41400300: ("monsters", 3),  # S3 amostra 2026-12-05 (02e1->02f4->0300->0580)
    0x41400234: ("aladdin", 1),
    0x41400270: ("aladdin", 1), 0x4140026B: ("aladdin", 1),  # S1 L2/L3 (cadeia LEVEL_CHAINS, AMOSTRA 2026-11-28)
    0x414002E8: ("aladdin", 2), 0x414002EE: ("aladdin", 2), 0x4140033F: ("aladdin", 2),  # S2 amostra 2026-11-28 (02e8->02ee->033f->0580)
    0x414002DE: ("aladdin", 3),    # S3 L1 (frasco 0x64d18013, 2026-11-28)
    0x41400331: ("aladdin", 3), 0x41400338: ("aladdin", 3),  # S3 amostra 2026-11-29 (02de->0331->0338->0580)
    0x41400307: ("walle", 1),
    0x4140030D: ("walle", 1), 0x41400313: ("walle", 1),  # S1 amostra 2026-12-02 (0307->030d->0313->0580)
    0x4140024D: ("walle", 2),      # S2 L1 (frascos 0x64d14012/13, 2026-12-02)
    0x41400267: ("walle", 2), 0x41400268: ("walle", 2),  # S2 amostra 2026-12-02 (024d->0267->0268->0580)
    0x4140026A: ("walle", 3),      # S3 L1 — "próximo a desbloquear" no fim do S2 (2026-12-02)
    0x41400269: ("walle", 3), 0x41400319: ("walle", 3),  # S3 amostra 2026-12-02 (026a->0269->0319->0580)
}
JAR_BASE_POS = {   # base do uid (cid & 0xFFFFF000) -> (mundo, cenário) — calibrada por amostra:
    # o UID MANDA (derrota cursors estaleiros); calibra na 1.ª amostra de cada base com o cursor.
    0x64D27000: ("piratas", 1), 0x64D28000: ("piratas", 2), 0x64D29000: ("piratas", 3),
    0x64D12000: ("alice", 3),      # AMOSTRA 2026-12-07 (0x64d12011, S3L1 — nível 0x41400287)
    0x64D19000: ("alice", 2),      # AMOSTRA 2026-12-07 (0x64d19011, S2L1 — nível 0x414003af).
                                   #   Alice: S1 1A, S2 19 — sem padrão +0x1000 (18 = Aladdin S3)
    0x64D1A000: ("alice", 1),      # AMOSTRA 2026-11-11 (0x64d1a011/12/13 — nibble A ≠ 7)
    0x64D1F000: ("lionking", 1),   # AMOSTRA 2026-11-11 (0x64d1f013, S1L1 — nibble F)
    0x64D20000: ("lionking", 2),   # AMOSTRA 2026-11-12 (0x64d20011, S2L1 — base derivada S1+0x1000)
    0x64D21000: ("lionking", 3),   # AMOSTRA 2026-11-12 (0x64d21012, S3L1 C2 — cursor 0580 estaleiro)
    0x64D13000: ("aladdin", 1),    # AMOSTRA 2026-11-11 (0x64d13011/12, S1L1 — nibble 3)
    0x64D17000: ("aladdin", 2),    # AMOSTRA 2026-11-28 (0x64d17011/12/13, S2L1 — nível 0x414002e8)
    0x64D18000: ("aladdin", 3),    # AMOSTRA 2026-11-28 (0x64d18013, S3L1 — nível 0x414002de; antes
                                   #   dado como S2 por engano). Aladdin: S1 13, S2 17, S3 18 — sem padrão +0x1000
    0x64D1B000: ("monsters", 1),   # AMOSTRA 2026-11-11 (0x64d1b012, S1L1 — nibble B)
    0x64D1C000: ("monsters", 2),   # AMOSTRA 2026-12-05 (0x64d1c011/12/13, S2L1 — nível 0x41400457)
    0x64D1D000: ("monsters", 3),   # AMOSTRA 2026-12-05 (0x64d1d013, S3L1 — nível 0x414002e1)
    0x64D16000: ("walle", 1),      # AMOSTRA 2026-11-11 (0x64d16013, S1L1 — nibble 6) — 6/6!
    0x64D14000: ("walle", 2),      # AMOSTRA 2026-12-02 (0x64d14012/13, S2L1 — nível 0x4140024d).
                                   #   Wall-E: S1 16, S2 14 — sem padrão +0x1000 (17/18 = Aladdin)
    0x64D15000: ("walle", 3),      # AMOSTRA 2026-12-02 (0x64d15011/12/13, S3L1 — nível 0x4140026a)
}

def _is_jar(cid):
    """uid de frasco: LLJJ no byte final com LL/JJ em 1..3 (base do uid varia por mundo/cenário)."""
    return (cid is not None and cid & 0xFFF00000 == 0x64D00000
            and 1 <= ((cid >> 4) & 0xF) <= 3 and 1 <= (cid & 0xF) <= 3)

# --- chamada remota (cave) — cria itens em falta e dá dinheiro ---
# sub_4919E0(node, id) é get-or-create: insere o id no mapa e aloca o item com estado 1 (bloqueado);
# só a compra/progressão é que cria conteúdo, por isso escrever bytes não chega para ids novos
# (níveis sem item = bloqueados no gate sub_517320). Cave RWX: pushfd/pushad + chamada + popad/popfd/int3
# — disparada desviando o contexto num BP que já temos (só na thread do debugger, via try_remote);
# a fila é só preenchida pela consola de comandos. Itens da fila: ("set", id, estado) | ("money", n).
CAVE_INT3 = 63                     # offset fixo do int3 (todos os códigos são preeaté aqui com NOPs)
CAVE_SCRATCH = 0x80                # dword onde a cave da carteira guarda o valor ANTES do add
MONEY_CAP, MONEY_DEFAULT = 999999, 10000
WORLD_PRICE_MAX = 9999999          # acima de MONEY_CAP = mundo impossível de comprar com moedas   # semelhante ao debug próprio "Get Rich Quick!" do jogo
_REMOTE = {"queue": [], "resume": None, "cave": None}

def _finish_cave(code, cave):
    if len(code) > CAVE_INT3:
        raise ValueError(f"cave demasiado grande ({len(code)} > {CAVE_INT3})")
    return bytes(code) + b"\x90" * (CAVE_INT3 - len(code)) + b"\xCC"

def _call_rel32(cave, code, target):
    """E8 rel32 relativo ao fim da instrução (code tem de conter já o 0xE8 no fim)."""
    return b"\xE8" + struct.pack("<i", target - (cave + len(code) + 5))

def _cave_set(cave, cid, state, set_addr):
    code = bytearray(b"\x9C\x60")                  # pushfd / pushad
    code += b"\xB9" + struct.pack("<I", cid)        # mov ecx, id       (fastcall 1.º arg)
    code += b"\xB2" + bytes((state & 0xFF,))        # mov dl, estado    (fastcall 2.º arg)
    code += _call_rel32(cave, code, set_addr)
    code += b"\x61\x9D"                             # popad / popfd
    return _finish_cave(code, cave)

def _cave_money(cave, amount, get_addr, set_addr, obj, stat):
    # réplica do debug próprio do jogo "Get Rich Quick!" (sub_4FC970): lê a carteira,
    # soma, faz clamp a [0, cap] e escreve de volta — ver docs/COSTUMES.md §5
    s, o = struct.pack("<I", stat), struct.pack("<I", obj)
    code = bytearray(b"\x9C\x60")                  # pushfd / pushad
    code += b"\x68" + s                             # push statId
    code += b"\xB9" + o                             # mov ecx, obj
    code += _call_rel32(cave, code, get_addr)       # call Get -> eax = valor atual
    code += b"\xA3" + struct.pack("<I", cave + CAVE_SCRATCH)   # mov [scratch], eax (antes)
    code += b"\x05" + struct.pack("<i", amount)     # add eax, n
    code += b"\x3D" + struct.pack("<I", MONEY_CAP)  # cmp eax, cap
    code += b"\x7E\x05"                             # jle (salta o mov do cap)
    code += b"\xB8" + struct.pack("<I", MONEY_CAP)  # mov eax, cap
    code += b"\x85\xC0"                             # test eax, eax
    code += b"\x79\x02"                             # jns (salta o xor)
    code += b"\x31\xC0"                             # xor eax, eax  (piso em 0)
    code += b"\x50"                                 # push eax (valor)
    code += b"\x68" + s                             # push statId
    code += b"\xB9" + o                             # mov ecx, obj
    code += _call_rel32(cave, code, set_addr)       # call Set
    code += b"\x61\x9D"                             # popad / popfd
    return _finish_cave(code, cave)

def _cave_call0(cave, target):
    """chamada __cdecl sem argumentos (ex.: "End Level" do próprio jogo, builds.py end_level)."""
    code = bytearray(b"\x9C\x60")                  # pushfd / pushad
    code += _call_rel32(cave, code, target)
    code += b"\x61\x9D"                             # popad / popfd
    return _finish_cave(code, cave)

# --- diálogo de sistema nativo (UIControllerSystem) — ver builds.py "dlg_event_ctor" ---
# Não cabe nos 63 B da cave: o início salta para CAVE_LONG; o código longo volta ao int3.
CAVE_LONG, CAVE_WSTR, CAVE_TEXT = 0x200, 0x90, 0x400
DLG_TYPE_CUSTOM, DLG_STYLE_OK, PAUSE_REASON = 17, 1, 2
EV_DIALOGUE_DISMISSED = 0x89900015
_DLG = {"pause_pending": False}     # "ola pausa": retomar quando o diálogo for fechado

def _jmp_rel32(src, dst):
    return b"\xE9" + struct.pack("<i", dst - (src + 5))

def _cave_long(cave, body):
    """cave[0..63] = jmp CAVE_LONG ... int3; body (já com pushad/popad) termina com jmp int3."""
    head = _finish_cave(_jmp_rel32(cave, cave + CAVE_LONG), cave)
    code = bytearray(body)
    code += _jmp_rel32(cave + CAVE_LONG + len(code), cave + CAVE_INT3)
    return head + b"\x00" * (CAVE_LONG - len(head)) + bytes(code)

def _cave_dialog(cave, text, pause, b):
    base = cave + CAVE_LONG
    c = bytearray(b"\x9C\x60")                                   # pushfd / pushad
    def call(target):
        c.extend(b"\xE8" + struct.pack("<i", target - (base + len(c) + 5)))
    c += b"\x68" + struct.pack("<I", cave + CAVE_TEXT)           # push L"texto"
    c += b"\xB9" + struct.pack("<I", cave + CAVE_WSTR)           # mov ecx, &EXWString
    call(b["wstr_ctor"])                                         # EXWString(const wchar_t*)
    c += b"\x6A\x00\x6A\x30"                                     # push 0 / push 0x30
    call(b["mem_alloc"])
    c += b"\x83\xC4\x08\x85\xC0"                                 # add esp,8 / test eax,eax
    c += b"\x0F\x84" + b"\0\0\0\0"; jz_at = len(c)               # jz fim
    c += b"\x89\xC6"                                             # mov esi, eax
    c += b"\x6A\x00\x6A\x00"                                     # a7=0, a6=0 (utilizador 0)
    c += b"\x6A" + bytes((DLG_STYLE_OK,))                        # estilo: 1 botão (OK)
    c += b"\x68" + struct.pack("<I", cave + CAVE_WSTR)           # &EXWString
    c += b"\x6A" + bytes((DLG_TYPE_CUSTOM,))                     # tipo de mensagem
    c += b"\x6A\x00\x89\xF1"                                     # sender=0 / mov ecx, esi
    call(b["dlg_event_ctor"])
    c += b"\x6A\x00\x89\xF1"                                     # push 0 / mov ecx, esi
    call(b["event_post"])                                        # post (fila de eventos)
    if pause:
        fn, obj = b["pause_req"]
        c += b"\x6A" + bytes((PAUSE_REASON,)) + b"\x6A\x01"      # push motivo / push 1
        c += b"\xB9" + struct.pack("<I", obj)
        call(fn)
    c[jz_at - 4:jz_at] = struct.pack("<i", len(c) - jz_at)       # fim:
    c += b"\x61\x9D"                                             # popad / popfd
    blob = bytearray(_cave_long(cave, c))
    blob[CAVE_WSTR:CAVE_WSTR + 4] = b"\0\0\0\0"
    wtext = text.encode("utf-16-le") + b"\0\0"
    blob += b"\x00" * (CAVE_TEXT - len(blob)) + wtext
    return bytes(blob)

def _cave_pause(cave, on, b):
    fn, obj = b["pause_req"]
    code = bytearray(b"\x9C\x60")
    code += b"\x6A" + bytes((PAUSE_REASON,)) + b"\x6A" + bytes((1 if on else 0,))
    code += b"\xB9" + struct.pack("<I", obj)
    code += _call_rel32(cave, code, fn)
    code += b"\x61\x9D"
    return _finish_cave(code, cave)

def _on_cave_return(dbg, ctx):
    item = _REMOTE["queue"].pop(0)
    ctx.Eip = _REMOTE["resume"]
    _REMOTE["resume"] = None
    n = len(_REMOTE["queue"])
    if item[0] == "dialog":
        log(f"[DIALOG] native dialog request sent: \"{item[1]}\""
            + (" + pause request" if item[2] else ""))
    elif item[0] == "pause":
        log(f"[DIALOG] {'pause' if item[1] else 'resume'} request sent")
    elif item[0] == "endlevel":
        log('[DEBUG] game "End Level" executed (no effect in the hub/menu)')
    elif item[0] == "kill":
        log(f"[DEATHLINK] killed by DeathLink ({item[1]})")
    elif item[0] == "pickup":
        ok = dbg.u32(_REMOTE["cave"] + CAVE_RES)
        log(f"[TRAP] pickup {item[1]:#010x} x{item[2]} "
            + ("spawned at the player's feet" if ok else "NOT spawned (no character)"))
    elif item[0] == "enemy":
        ent = dbg.u32(_REMOTE["cave"] + CAVE_RES)
        log(f"[TRAP] enemy {item[1]['cls']} " + (f"spawned (entity {ent:#x})" if ent
                                                   else "NOT spawned (the spawner refused)"))
    elif item[0] == "money":
        before = dbg.u32(_REMOTE["cave"] + CAVE_SCRATCH)
        if before is None:
            log(f"[MONEY] +{item[1]} applied (previous value unreadable)")
        else:
            after = max(0, min(before + item[1], MONEY_CAP))
            log(f"[MONEY] wallet {before} -> {after} (+{item[1]}; cap {MONEY_CAP})")
    else:
        cid, state = item[1], item[2]
        log(f"[CMD] SetContentLockedState({cid:#010x}, {state}) executed in the process "
            f"({n} queued)")
    return True

# --- inbox do Archipelago (fase 2 da beta): a ponte (ap/bridge.py) escreve, o mod aplica ---
# Entradas: {"uuid", "cmd": "world"|"costume"|"coins", "name"|"id"|"qty"}. Aplicadas => passam
# para data/inbox.applied.json (uuid já aplicado nunca se repete); só entram os comandos que
# já existem (cmd_unlock / fila da carteira) — sem lógica nova. Janela de duplicação de moedas
# só se o processo morrer entre a fila em memória e a escrita do applied (aceite na beta).
# Caminhos: definidos junto de ROOT (INBOX_PATH / INBOX_DONE_PATH).
_inbox_sig = None            # (mtime_ns, size) — só rele o inbox quando muda
# Moedas só depois de o PERFIL carregar: ao arranque a carteira ainda está a 0 e o load do save
# escreve-lhe por cima — log 2026-11-25 18:14:31 e 2026-11-28 16:42:53 (`carteira 0 -> ...` 3 s
# após `game started`, 10157 moedas perdidas). Sinal de "perfil carregado" = 1.ª leitura do cadeado
# pela UI (on_lock_check, lista de mundos/loja) — em todas as sessões chega 45-70 s após o arranque.
_PROFILE_READY = [False]
SHOW_PROGRESS_ON_MENU = True     # mostra as páginas de progresso ao chegar ao menu (cmd `progress`)
_coins_deferred_logged = [False]

def _mark_profile_ready():
    global _inbox_sig
    if _PROFILE_READY[0]:
        return
    _PROFILE_READY[0] = True
    _inbox_sig = None            # força reler o inbox: pode ter moedas adiadas à espera
    log("[AP] profile loaded (lock UI) — Archipelago coins can now be applied")
    dbg = _HUD.get("dbg")
    if dbg is not None and SHOW_PROGRESS_ON_MENU:
        cmd_progress(dbg, auto=True)      # páginas de checks em falta (mundos / costumes)

def _apply_inbox_entry(dbg, e):
    """Aplica UMA entrada do inbox; devolve mensagem de erro ou None."""
    cmd = e.get("cmd")
    if cmd == "coins":
        try:
            qty = int(e.get("qty"))
        except (TypeError, ValueError):
            return f"invalid qty ({e.get('qty')!r})"
        if not 0 < qty <= 100_000:
            return f"qty out of range 1..100000 ({qty})"
        _REMOTE["queue"].append(("money", qty))
        # desligado (pedido do utilizador): aviso de moedas recebidas — a mensagem do AP já diz
        # "X sent Coins_500 to <tu>"; descomentar para voltar a mostrar
        # log(f"[AP] +{qty} moedas do Archipelago — na fila da carteira")
        # _hud(f"Received: {qty} coins", "item")
        return None
    if cmd == "pickup":                   # Level_Up_Star / Random_PowerUp (só chega cá em jogo)
        what = e.get("name")
        if what == "star":
            cmd_star(dbg, 1)
            _hud_local("Received: Level-up star", "item")
        elif what == "powerup":
            cmd_powerup(dbg)
            _hud_local("Received: Random power-up", "item")
        else:
            return f"unknown pickup ({what!r})"
        return None
    if cmd == "death":                    # DeathLink recebido (ignorado fora de um nível)
        cmd_deathlink_kill(dbg, e.get("source") or "?", e.get("cause") or "", e.get("ts"))
        return None
    if cmd == "trap":                     # ignorado (só log) se não estiveres num nível
        if e.get("name") != "monsters":
            return f"unknown trap ({e.get('name')!r})"
        cmd_trap_monsters(dbg)
        return None
    if cmd in ("world", "costume"):
        name = e.get("name")
        if not name and e.get("id") is not None:
            try:
                name = f"{int(e['id'], 0):#010x}"
            except (TypeError, ValueError):
                return f"invalid id ({e['id']!r})"
        tgt = _parse_target(name) if name else None
        if tgt is None:
            return f"unknown target ({name!r})"
        if cmd == "world" and tgt[0] != "world":
            return f"cmd world but target '{name}' is {tgt[0]}"
        if cmd == "costume" and tgt[0] not in ("costume", "id"):
            return f"cmd costume but target '{name}' is {tgt[0]}"
        cmd_unlock(dbg, name)
        log(f"[AP] inbox {cmd} '{name}' applied")
        _hud_local(f"Received: {'World' if cmd == 'world' else 'Costume'} {_hud_name(name)}", "item")
        return None
    return f"unknown cmd ({cmd!r})"

def _poll_inbox(dbg):
    """Processa data/inbox.json (ponto de entrada: dispatch do try_remote — menu e jogo)."""
    global _inbox_sig
    try:
        st = os.stat(INBOX_PATH)
    except FileNotFoundError:
        return
    sig = (st.st_mtime_ns, st.st_size)
    if sig == _inbox_sig:
        return
    _inbox_sig = sig
    data = _json_read(INBOX_PATH, "INBOX")
    entries = data.get("entries") if isinstance(data, dict) else None
    if not entries:
        return
    done = _json_read(INBOX_DONE_PATH, "INBOX")
    done.setdefault("version", 1)
    applied = done.setdefault("applied", [])
    seen = {a.get("uuid") for a in applied}
    n = 0
    deferred = []                       # moedas à espera do perfil — ficam no inbox.json
    for e in entries:
        if not isinstance(e, dict):
            continue
        if e.get("uuid") in seen:       # nunca aplicar duas vezes o mesmo item
            continue
        if e.get("cmd") == "coins" and not _PROFILE_READY[0]:
            deferred.append(e)
            continue
        if e.get("cmd") == "pickup":         # estrela/powerup: só a meio de um nível (fica no inbox)
            deferred.append(e)
            continue
        err = _apply_inbox_entry(dbg, e)
        rec = dict(e, applied_at=_now())
        if err:
            rec["error"] = err
            log(f"[AP] inbox rejected ({e.get('uuid', '?')}): {err}")
            _hud("Archipelago item rejected (see console)", "warn")
        applied.append(rec)
        n += 1
    if deferred and not _coins_deferred_logged[0]:
        _coins_deferred_logged[0] = True
        log(f"[AP] {len(deferred)} coin entr(ies) deferred until the profile loads "
            f"(kept in inbox.json)")
    if n:
        _json_write(INBOX_DONE_PATH, done)
        _json_write(INBOX_PATH, {"version": 1, "entries": deferred})
        log(f"[AP] inbox: {n} entr(ies) processed -> inbox.applied.json")

def try_remote(dbg, ctx):
    """Se há chamadas pendentes, desvia o contexto para a cave; devolve True se desviou."""
    _poll_inbox(dbg)
    # re-assert das possibilidades (1 Hz): cobre ir DIRETO à loja sem passar pela lista de mundos
    now = time.monotonic()
    if now - _reassert_at[0] >= 1.0:
        _reassert_at[0] = now
        _reassert_purchase_items(dbg)
    if not _REMOTE["queue"] or _REMOTE["resume"] is not None:
        return False
    b = dbg.build
    item = _REMOTE["queue"][0]
    if item[0] == "set":
        set_addr = b.get("set_content_locked")
        if not set_addr or not dbg.u32(MGR_COUNT):     # managers ainda não inicializados
            return False
        build = lambda cave: _cave_set(cave, item[1], item[2], set_addr)
    elif item[0] == "dialog":
        build = lambda cave: _cave_dialog(cave, item[1], item[2], b)
    elif item[0] == "pause":
        build = lambda cave: _cave_pause(cave, item[1], b)
    elif item[0] == "endlevel":
        build = lambda cave: _cave_call0(cave, b["end_level"])
    elif item[0] == "kill":                            # DeathLink: só em jogo, senão descarta
        ok, why = _in_level(dbg)
        if not ok or not b.get("instant_death"):
            _REMOTE["queue"].pop(0)
            log(f"[DEATHLINK] death ignored at execution — {why or 'unavailable in this build'}")
            return False
        _DL["suppress_until"] = time.monotonic() + DEATHLINK_ECHO_S   # esta morte não volta a sair
        build = lambda cave: _cave_call0(cave, b["instant_death"])
    elif item[0] in ("pickup", "enemy"):
        build = _trap_build(dbg, item)
        if build is None:                              # já não estás em jogo: descarta
            _REMOTE["queue"].pop(0)
            return False
    else:                                              # money
        if not b.get("stat_get") or not b.get("wallet_obj"):
            _REMOTE["queue"].pop(0)
            log("[MONEY] wallet addresses unavailable in this build — discarded")
            return False
        build = lambda cave: _cave_money(cave, item[1], b["stat_get"], b["stat_set"],
                                         b["wallet_obj"], b["wallet_stat"])
    if _REMOTE["cave"] is None:
        cave = dbg.alloc_cave()
        if not cave:
            log("[CMD] failed to allocate the cave — remote calls discarded")
            _REMOTE["queue"].clear()
            return False
        _REMOTE["cave"] = cave
        dbg.add_bp(cave + CAVE_INT3, _on_cave_return)
    if not dbg.write(_REMOTE["cave"], build(_REMOTE["cave"])):
        return False
    _REMOTE["resume"] = ctx.Eip
    ctx.Eip = _REMOTE["cave"]
    return True

# --- lookup de item de conteúdo (reproduz sub_5DFA60, ver docs/DESBLOQUEIO_MUNDOS.md) ---
# managers: contador [0xd4d19c], array [0xd4d1a0]; por manager: node = [mgr+0x5C];
# mapa em node+0x0C (contagem [m+8], entradas 8B em [m+0xC], chave=id); itens em [node+0x18]
# (8B, ponteiro em +4); estado = byte [item+0x10]  (0 = desbloqueado)
MGR_COUNT, MGR_ARR = 0xD4D19C, 0xD4D1A0

def _content_items(dbg, cid):
    n, arr = dbg.u32(MGR_COUNT), dbg.u32(MGR_ARR)
    if not n or not arr or n > 64:
        return []
    hits = []
    for i in range(n):
        mgr = dbg.u32(arr + 4 * i)
        node = dbg.u32(mgr + 0x5C) if mgr else None
        if not node:
            continue
        m, cnt, base = node + 0x0C, dbg.u32(node + 0x0C + 8), dbg.u32(node + 0x0C + 0xC)
        if not cnt or not base or cnt > 500000:
            continue
        lo, hi = 0, cnt                     # pesquisa binária igual a sub_492CA0
        while lo < hi:
            mid = (lo + hi) >> 1
            k = dbg.u32(base + 8 * mid)
            if k is None:
                break
            if k < cid:
                lo = mid + 1
            else:
                hi = mid
        if lo >= cnt or dbg.u32(base + 8 * lo) != cid:
            continue
        if lo >= (dbg.u32(node + 0x14) or 0):
            continue
        varr = dbg.u32(node + 0x18)
        item = dbg.u32(varr + 8 * lo + 4) if varr else None
        if item:
            hits.append(item)
    return hits

def _content_complete(dbg, cid):
    """True se o id está em TODOS os managers. A UI lê um manager específico: um Set cedo (durante
    o rebuild do conteúdo) pode ter ido só para outros managers — a sessão 23:39 ficou em limbo
    (o comando via "desbloqueado" mas o cartão lia "no item") — daí contar como faltante."""
    n = dbg.u32(MGR_COUNT)
    n = n if n and n <= 64 else 1          # sem conteúdo carregado: qualquer id conta como faltante
    return len(_content_items(dbg, cid)) >= n

def set_content_state(dbg, ids, state):
    """Escreve *(item+0x10)=state onde o item existe; devolve os ids incompletos (faltam nalgum manager)."""
    missing, tag = [], "[UNLOCK]" if state == 0 else "[LOCK]"
    for cid in sorted(ids):
        if not _content_complete(dbg, cid):
            missing.append(cid)
        for item in _content_items(dbg, cid):
            st = dbg.read(item + 0x10, 1)
            val = st[0] if st else None
            if val != state:
                dbg.write(item + 0x10, bytes((state,)))
                log(f"{tag} item {item:#x} of {cid:#010x}: state {val} -> {state}")
    return missing

_reassert_at = [0.0]                # (monotonic) throttle do re-assert — ver try_remote
_reassert_logged = set()            # loga 1× por uid (o re-assert corre a 1 Hz)

def _reassert_purchase_items(dbg):
    """Re-cria possibilidades de compra que o load posterior descartou (COSTUMES.md §5).

    O Set do `desbloquear`/inbox pode correr ANTES de o conteúdo terminar de carregar e o load
    seguinte descarta o item (log 2026-11-11: `sem item → jack_sparrow` 41 s depois do Set) —
    o MESMO problema para o qual os mundos já têm re-assert em `unlock_items`. Só enfileira
    ids INCOMPLETOS (faltam em algum manager): um costume já existente nunca é re-travado
    (se o jogador o comprou, estado 0 fica intacto)."""
    for cid in PURCHASE_IDS:
        if _content_complete(dbg, cid):
            continue
        if ("set", cid, 1) not in _REMOTE["queue"]:
            _REMOTE["queue"].append(("set", cid, 1))
            if cid not in _reassert_logged:
                _reassert_logged.add(cid)
                log(f"[LOCK] purchase option {cid:#010x}{_label(cid)} incomplete — Set(1) re-queued")

def unlock_items(dbg, snapshot=False, ids=None):
    """Aplica o desbloqueio seletivo (UNLOCK_IDS), ou loga [STATES] com o estado dos ids."""
    if not snapshot:
        for cid in set_content_state(dbg, UNLOCK_IDS, 0) if UNLOCK_IDS else ():
            # arranque: o Set pode ter corrido antes de o conteúdo terminar de carregar e o load
            # posterior descartou os itens — repetir na lista de mundos (conteúdo estável aí)
            if ("set", cid, 0) not in _REMOTE["queue"]:
                _REMOTE["queue"].append(("set", cid, 0))
        _reassert_purchase_items(dbg)   # + possibilidades de compra (AP/inbox) — mesmo momento
        return
    snap = []
    for cid in sorted(ids if ids is not None else WORLD_IDS):
        vals = [dbg.read(item + 0x10, 1) for item in _content_items(dbg, cid)]
        snap += [f"{cid & 0xFFFFF:#x}={st[0] if st else '?'}" for st in vals] or [f"{cid & 0xFFFFF:#x}=?"]
    log("[STATES] " + " ".join(snap))   # "=?" (ou tudo "?") = o conteúdo ainda não carregou / walk falhou

# --- preços (reproduz sub_491DF0 em Python, só com leituras) — docs/COSTUMES.md §4 ---
# Todos os mapas são da mesma família: count [m+8], base [m+0xC], entradas 8B {chave, valor}
# (sub_473B00 / sub_4737E0 / sub_473880 — os três get-or-create no jogo; aqui só leitura).
COSTUME_PRICE_LIST_OFF, COSTUME_PRICE_OFF = 152, 124   # lista da loja: mapa em +152, preço em +124

def _map_get(dbg, map_addr, key):
    """valor da entrada `key` num mapa ordenado do motor, ou None (sem escrita, ao contrário do jogo)."""
    cnt, base = dbg.u32(map_addr + 8), dbg.u32(map_addr + 0xC)
    if not cnt or not base or cnt > 1000000:
        return None
    lo, hi = 0, cnt
    while lo < hi:
        mid = (lo + hi) >> 1
        k = dbg.u32(base + 8 * mid)
        if k is None:
            return None
        if k < key:
            lo = mid + 1
        else:
            hi = mid
    if lo >= cnt or dbg.u32(base + 8 * lo) != key:
        return None
    return dbg.u32(base + 8 * lo + 4)

def price_of(dbg, cid):
    """Preço que o jogo mostra/paywall usa para `cid` (defaults iguais aos de sub_491DF0)."""
    b = dbg.build
    cat = cid & 0x3FF00000
    if cat == COSTUME_CAT:      # 0x616xxxxx — lista da loja (chave 0x60A00000), preço em +124
        if not b.get("price_reg"):
            return None
        container = _map_get(dbg, b["price_reg"], b["price_list_key"])
        entry = _map_get(dbg, container + COSTUME_PRICE_LIST_OFF, cid) if container else None
        p = dbg.u32(entry + COSTUME_PRICE_OFF) if entry else None
        return -999 if p is None else p        # -999 = o jogo não tem preço para o id
    if cat == 0x21700000:       # 0x617xxxxx (níveis) — varrimento do array em D5A740
        cnt, base = dbg.u32(b["price_arr_count"]), dbg.u32(b["price_arr_base"])
        if not cnt or not base or cnt > 100000:
            return 0
        for i in range(cnt):
            v = dbg.u32(base + 8 * i + 4)
            if v and dbg.u32(v + 8) == cid:
                return dbg.u32(v + 92)
        return 0
    if cat == 0x22400000:       # 0x624xxxxx — tiles (preço do mundo), valor+64
        item = _map_get(dbg, b["price_tile_map"], cid)
        return (dbg.u32(item + 64) if item else None) or 0
    return 0

# --- preço dos mundos configurável (comando `preco_mundo`) — DESBLOQUEIO_MUNDOS.md §9 ---
# FONTE ÚNICA: mapa [price_tile_map=D56E04] → entrada do tile (0x624…) → valor em +64.
# sub_491DF0 lê AQUI para a paywall (sub_516A30), para o "pode-comprar" (sub_5187A0) e para o
# débito (sub_62E630/0x513D80) → escrever +64 barra a compra normal de TODOS os mundos de uma vez.
# `desbloquear`/AP ignoram preços (bypass de estado), por isso ficam intactos.
_WORLD_PRICE = {"wanted": None}   # valor pretendido (None = tocar no preço original dos packs)

def _apply_world_price(dbg, value):
    """Escreve `value` no +64 de TODAS as entradas de tile; devolve True se o mapa existia.
    Só loga quando algo muda (idempotente — re-aplica após rebuilds de conteúdo)."""
    m = dbg.build.get("price_tile_map")
    if not m:
        return False
    cnt, base = dbg.u32(m + 8), dbg.u32(m + 0xC)
    if not cnt or not base or cnt > 1000:
        return False                        # mapa ainda não carregou — tenta depois
    changed, n = [], 0
    for i in range(cnt):
        key = dbg.u32(base + 8 * i)
        if key is None:
            break
        if key & 0x3FF00000 != 0x22400000:
            continue
        val = dbg.u32(base + 8 * i + 4)
        if not val:
            continue
        old = dbg.u32(val + 64)
        if old != value:
            dbg.write(val + 64, struct.pack("<I", value))
            changed.append(f"{key & 0xFFFFF:#x}:{old}->{value}")
        n += 1
    if n and changed:
        log(f"[PRICE] tiles updated to {value} ({', '.join(changed)})")
    return n > 0

def _try_world_price(dbg):
    """Retry: aplicação adiada enquanto o mapa de tiles não carrega (ou após rebuild)."""
    if _WORLD_PRICE["wanted"] is not None:
        _apply_world_price(dbg, _WORLD_PRICE["wanted"])

# --- sensor [UI]: o que o widget lê quando decides se o cadeado está aberto ---
# Nos sites "call sub_492CA0" (builds.py: lock_check_sites) a chave (id) está em [esp] e o mapa em ECX
# no momento do bp — resolvemos o estado exatamente como a leitura vai resolver e logamos.
_UISTATE_SEEN = set()
_STATE_TXT = {0: "OPEN", 1: "CLOSED"}

def _state_via_map(dbg, map_ptr, cid):
    """Estado que a leitura da UI vai ver: 0/1, "no item" ou "?" (mapa ainda não pronto)."""
    if not map_ptr:
        return "?"
    cnt, base = dbg.u32(map_ptr + 8), dbg.u32(map_ptr + 0xC)
    if not cnt or not base or cnt > 500000:
        return "?"
    lo, hi = 0, cnt                     # mesma busca de sub_492CA0 (chave dword em [base+8*idx])
    while lo < hi:
        mid = (lo + hi) >> 1
        k = dbg.u32(base + 8 * mid)
        if k is None:
            return "?"
        if k < cid:
            lo = mid + 1
        else:
            hi = mid
    if lo >= cnt or dbg.u32(base + 8 * lo) != cid:
        return "no item"
    item = dbg.u32(base + 8 * lo + 4)
    if not item:
        return "no item"
    st = dbg.read(item + 0x10, 1)
    return st[0] if st else "?"

def on_lock_check(dbg, ctx):           # bp no "call sub_492CA0" do widget/gate
    cid = dbg.u32(ctx.Esp)
    # auto-cura na leitura: o load do conteúdo reconstrói os mapas mesmo depois da lista de mundos
    # (sessão 23:32) e um Set cedo pode ter ido só para managers parciais (sessão 23:39) — se a UI
    # vai ler um id desbloqueado incompleto, re-enfileirar e criar ANTES de a leitura resolver
    if cid is not None and cid in UNLOCK_IDS and not _content_complete(dbg, cid) \
            and ("set", cid, 0) not in _REMOTE["queue"]:
        _REMOTE["queue"].append(("set", cid, 0))
    if cid is not None:
        _mark_profile_ready()          # a UI só lê o cadeado com o perfil já carregado
    if try_remote(dbg, ctx):           # é esta leitura que precisa do item: criar antes de resolver
        return True
    if cid is None:
        return False
    state = _state_via_map(dbg, ctx.Ecx, cid)
    if _is_costume(cid) and state in (0, 1, "no item"):
        _COSTUME_STATE[cid] = state     # último estado visto pela UI — p/ o aviso da loja
    key = (ctx.Eip, cid, state)
    if key in _UISTATE_SEEN:            # a UI repete a ~30 Hz — log só na primeira vez/por mudança
        return False
    _UISTATE_SEEN.add(key)
    txt = _STATE_TXT.get(state, state if isinstance(state, str) else f"state {state}")
    log(f"[UI] {txt} — {cid:#010x}{_label(cid)} (site {ctx.Eip:#x})")
    return False

def _cstr(dbg, ptr, limit=80):
    b = dbg.read(ptr, limit) if ptr else None
    return b.split(b"\x00")[0].decode("utf-8", "replace") if b else "?"

def on_content_name(dbg, ctx):      # __cdecl id -> nome; só nos interessa a categoria dos mundos
    global _snapshot_done
    if try_remote(dbg, ctx):        # despacha Sets remotos em fila (ponto frequente de execução)
        return True
    _try_world_price(dbg)           # world_price pendente (mapa de tiles pode ter acabado de cargar)
    cid = dbg.u32(ctx.Esp + 4)
    if cid is None or cid & WORLD_MASK != WORLD_CAT:
        return False
    # momento da construção da lista de mundos: os itens de conteúdo existem → escrever estados aqui
    unlock_items(dbg)
    if not _snapshot_done:
        _snapshot_done = True
        unlock_items(dbg, snapshot=True)   # valida o lookup (Piratas deve dar 0, Alice ≠ 0)
    # no ponto de retorno (ret já executado, caller ainda não limpou a pilha): [esp] = id, eax = char*
    # o bp de retorno fica permanente, por isso o filtro tem de ser repetido aqui (o mesmo call site
    # serve para TODOS os ids — ver log: um loop de enumeração)
    ret = dbg.u32(ctx.Esp)
    lo, hi = dbg.build["text"]
    if ret is None or not (lo <= ret < hi):
        # entrada por tail-jump: [esp] não é endereço de retorno — armar aqui meteria 0xCC no heap
        raw(f"CONTENT_NAME id={cid:#010x} return outside .text ({_hx(ret)}) — bp ignored")
        return False
    def got_name(d, c):
        gid = d.u32(c.Esp)
        if gid is None or gid & WORLD_MASK != WORLD_CAT or gid in S.world_names:
            return False
        S.world_names[gid] = _cstr(d, c.Eax)
        # caller = endereço de retorno (onde o jogo pede nomes) — lista de seleção?
        log(f"[WORLD] id {gid:#010x} = \"{S.world_names[gid]}\" (caller {c.Eip:#x})")
        return False
    if ret not in dbg.bps:
        log(f"[bp] content_name returns to {ret:#x} (arming return bp)")
    dbg._on_return(ret, got_name)
    return False

def on_selection_query(dbg, ctx):   # GetContentLockedState (fastcall): id em ECX
    if try_remote(dbg, ctx):        # despacha Sets remotos em fila (a UI pergunta a ~30 Hz)
        return True
    _try_world_price(dbg)           # world_price pendente (30 Hz no carrossel — repara rebuilds)
    cid = ctx.Ecx
    if cid is None:
        return False
    caller = dbg.u32(ctx.Esp)        # endereço de retorno: qual o call site (lista de mundos? de níveis?)
    # hover: a UI pergunta o MESMO par (id, caller) a ~30 Hz — loga 1× (o bypass continua a correr
    # em TODAS as chamadas; só o LOG é que fica dedupado — senão o carrossel enche o log)
    key = (cid, caller)
    if key not in _HOVER_SEEN:
        _HOVER_SEEN.add(key)
        raw(f"LOCKQ {cid:#010x} ret={_hx(caller)}")
        if cid & WORLD_MASK == WORLD_CAT:
            log(f"[SELECT] world {cid:#010x}{_label(cid)} (caller {_hx(caller)})")
    if FORCE_UNLOCK or cid in UNLOCK_IDS:
        # saltar a função inteira e devolver 0 = "não bloqueado" (fastcall, sem args na pilha)
        if not FORCE_UNLOCK and cid not in _reported_seletivo:
            _reported_seletivo.add(cid)
            log(f"[UNLOCK] selective unlock of {cid:#010x}")
        lo, hi = dbg.build["text"]
        if caller is None or not (lo <= caller < hi):
            raw(f"BYPASS id={cid:#010x} return outside .text ({_hx(caller)}) — ignored")
            return False
        ret = caller
        ctx.Eax, ctx.Eip, ctx.Esp = 0, ret, ctx.Esp + 4
        return True
    return False

def on_set_content_locked(dbg, ctx):  # SetContentLockedState (fastcall): id em ECX, estado em DL
    cid, state = ctx.Ecx, ctx.Edx & 0xFF
    ret = dbg.u32(ctx.Esp)
    if _progress_block(dbg, cid, state, ret):
        log(f"[BLOCK] progression tried to unlock {cid:#010x}{_label(cid)} via "
            f"SetContentLockedState (caller {_hx(ret)}) — ignored")
        ctx.Eip, ctx.Esp = ret, ctx.Esp + 4    # núcleo é `retn` puro (0x5DFA52)
        return True
    log(f"[UNLOCK] SetContentLockedState({cid:#010x}, {state})")
    return False

def _progress_block(dbg, cid, state, ret):
    """True se este desbloqueio vem da progressão do jogo e tem de ser ignorado.

    Só ids de PERSONAGEM (0x616xxxxx) com estado final 0; deixa passar: quem está fora do .text
    (caller ilegível — não bloquear às cegas), a cave do mod (é assim que o AP dá o item), o commit
    da compra (sub_62E630, débito já feito) e os auto-own de fábrica."""
    if not BLOCK_COSTUME_PROGRESS or state != 0 or not _is_costume(cid) or cid in AUTO_OWN_COSTUMES:
        return False
    lo, hi = dbg.build["text"]
    if ret is None or not (lo <= ret < hi):
        return False
    cave = _REMOTE["cave"]
    if cave is not None and cave <= ret < cave + CAVE_INT3 + 1:
        return False
    pc = dbg.build.get("purchase_commit")
    return not (pc and pc[0] <= ret < pc[1])

def on_content_setter(dbg, ctx):   # sub_491CA0 (thiscall): [esp+4]=uid, [esp+8]=arg2 — `retn 8`
    # funil único das escritas directas de estado: compra (sub_62E630), fim de cenário
    # (sub_523E60), widget e data-driven — sem evento se o estado não muda (só aí vale a pena log)
    uid, arg2 = dbg.u32(ctx.Esp + 4), dbg.u32(ctx.Esp + 8)
    ret = dbg.u32(ctx.Esp)
    if uid is None or arg2 is None:
        return False
    raw(f"SETITEM uid={uid:#010x} arg2={arg2} ret={_hx(ret)}")
    if arg2 == 2 and _progress_block(dbg, uid, 0, ret):
        log(f"[BLOCK] progression tried to unlock {uid:#010x}{_label(uid)} via "
            f"ContentSetter (caller {_hx(ret)}) — ignored")
        ctx.Eip, ctx.Esp = ret, ctx.Esp + 12   # emula o `retn 8` (0x491D38)
        return True
    if arg2 in (1, 2) and (uid, arg2) not in _SETITEM_SEEN:
        _SETITEM_SEEN.add((uid, arg2))         # a UI/widget pode repetir — loga 1× por id/direcção
        log(f"[SETITEM] {uid:#010x}{_label(uid)} "
            f"{'unlocked' if arg2 == 2 else 'locked'} (caller {_hx(ret)})")
    return False

_SETITEM_SEEN = set()

# --- fim de cenário (sub_523E60, build 2024) — CHECKS.md §7 ---
# A rotina imprime "Unlocking %s" (id da tabela [D59AFC], idx [D59AEC], cont [D59AF0]) e corre
# SÓ no fim de cenário (nos logs: 1/1 = conclusão Piratas S1L3; nunca nos níveis 1 e 2).
# O evento LevelCompleted chega ~60 ms DEPOIS — é aí que a check é registada.
SCENARY_IDX, SCENARY_CNT, SCENARY_ARR, SCENARY_CUR_OFF = 0xD59AEC, 0xD59AF0, 0xD59AFC, 0x3C8

def on_scenary_end(dbg, ctx):      # thiscall: ECX = objeto (id actual em this+0x3C8)
    this = ctx.Ecx
    cur = dbg.u32(this + SCENARY_CUR_OFF) if this else None
    idx, cnt = dbg.u32(SCENARY_IDX), dbg.u32(SCENARY_CNT)
    nxt = None
    if idx is not None and cnt is not None and 0 <= idx < cnt - 1:
        nxt = dbg.u32(SCENARY_ARR + 8 * idx)
    S.scenary_end = True
    log(f"[SCENARIO] end of scenario! current id {_hx(cur)} | next to unlock {_hx(nxt)}")
    return False

# --- gate de compra (COSTUMES.md §5) ---
_AFFORD_REPORTED = set()
# --- estado do costume na loja: ao seleccionar um costume mostra "Can buy / Already bought /
# Cannot buy" (log + overlay). O uid seleccionado vem do mesmo bp do "pode-comprar?" (30 Hz) —
# só reage quando a selecção MUDA. Estado (comprado?) = o último que a UI leu (on_lock_check).
SHOW_COSTUME_STATUS = True
_COSTUME_STATE = {}                 # uid -> 0 (aberto) | 1 (fechado) | "no item"
_SHOP_SEL = {"uid": None}

def _live_costume_state(uid):
    """Estado actual do costume nos managers do jogo (0 = desbloqueado/comprado) ou None."""
    dbg = _HUD.get("dbg")
    if dbg is None:
        return None
    for item in _content_items(dbg, uid):
        st = dbg.read(item + 0x10, 1)
        if st:
            return st[0]
    return None

def _costume_status(uid):
    live = _live_costume_state(uid)
    if live is not None:
        _COSTUME_STATE[uid] = live
    if _COSTUME_STATE.get(uid) == 0:
        return "Already bought", "item"
    if uid in PURCHASE_IDS or uid in AUTO_OWN_COSTUMES or not GATE_COSTUME_PURCHASE:
        return "Can buy", "check"
    return "Cannot buy (not received from Archipelago)", "warn"

def _shop_selection(uid, shop_site):
    if not SHOW_COSTUME_STATUS or uid == _SHOP_SEL["uid"]:
        return
    if not _is_costume(uid):
        if shop_site:                   # loja sem selecção (0xFFFFFFFF) — volta a avisar depois
            _SHOP_SEL["uid"] = None
        return
    _SHOP_SEL["uid"] = uid
    txt, kind = _costume_status(uid)
    name = next((n for n, v in COSTUMES.items() if v == uid), None)
    shown = name.replace("_", " ").title() if name else f"{uid:#010x}"
    log(f"[SHOP] {uid:#010x}{_label(uid)} — {txt} (UI state: {_COSTUME_STATE.get(uid, '?')})")
    _hud(f"{shown}: {txt}", kind)

def on_costume_menu(dbg, ctx):        # 0x62EAD4 (mapa/loja): EDI = CostumeInfo mostrado, uid em +8
    try:
        info = ctx.Edi
        uid = dbg.u32(info + 8) if info else None
        _shop_selection(uid if _is_costume(uid) else None, True)
    except Exception as e:
        raw(f"SHOP error {e!r}")
    return False

def on_afford_check(dbg, ctx):      # "pode-comprar?" a MEIO — o uid já vem nos registos do jogo:
    # sub_630370 (loja): EAX = uid em 0x6303ED (0xFFFFFFFF = sem selecção);
    # sub_5187A0 (widget): ECX = uid em 0x5187D1. Sem reproduzir leituras — a versão anterior
    # (entrada + mapa reproduzido) dava uid=? a 30 Hz (stack/chave vazia no render) e nunca bloqueava.
    uid = next((r for r in (ctx.Eax, ctx.Ecx) if _uid_like(r)), None)
    if not GATE_COSTUME_PURCHASE and not GATE_WORLD_PURCHASE:
        return False
    if uid is None or not _purchase_denied(uid):
        return False
    if uid not in _AFFORD_REPORTED:         # este bp dispara a ~30 Hz — loga 1× por uid
        _AFFORD_REPORTED.add(uid)
        extra = " (worlds: commands/AP only)" if uid & 0x3FF00000 in (TILE_CAT, WORLD_CAT) else ""
        log(f"[BLOCK] {uid:#010x}{_label(uid)} outside the allow-list — \"can-buy\" = false{extra}")
    if ctx.Eip == dbg.build.get("afford_check"):         # sub_630370: epílogo com frame pointer
        epi = dbg.build.get("afford_check_epilogue")     #   pop edi/esi/ebx; mov al,bl; … (bl=0 → 0)
        if not epi or ctx.Ebp is None:
            return False
        ctx.Ebx, ctx.Eax, ctx.Eip, ctx.Esp = 0, 0, epi, ctx.Ebp - 0x18
        return True
    epi = dbg.build.get("afford_check_widget_epilogue")  # sub_5187A0: SEM frame pointer — os pops
    if not epi:                                          #   do epílogo já leem os registos guardados
        return False                                     #   a partir do ESP actual (não mexer)
    ctx.Eax, ctx.Eip = 0, epi
    return True

def on_purchase_commit(dbg, ctx):   # 0x62E781: sub_62E630 a meio — preço já lido, DÉBITO por fazer
    # espagueti de refcounts do commit: em 0x62E781 está 1 hold activo (inc 0x62E710/0x62E749,
    # release 0x62E76D) — ao saltar temos de o equilibrar; o resto do epílogo restaura os registos
    ebx = ctx.Ebx
    uid = dbg.u32(ebx + 8) if ebx else None
    if uid is None or not _purchase_denied(uid):
        return False
    ref = dbg.u32(ebx + 4)
    if ref and ref > 1:                 # nunca libertar para 0 aqui (o jogo trataria o free)
        dbg.write(ebx + 4, struct.pack("<I", ref - 1))
    epi = dbg.build.get("purchase_gate_epilogue")
    if not epi or ctx.Ebp is None:
        return False                    # sem epílogo/frame não há skip seguro — a UI já negou
    log(f"[BLOCK] purchase of {uid:#010x}{_label(uid)} denied (outside PURCHASE_IDS) — "
        f"no charge and no costume")
    # epílogo = pop edi/esi/ebx; mov esp,ebp; pop ebp; retn — os pops leem do ESPRENTE e o
    # prologue faz `sub esp,2Ch` ANTES dos pushes → guardados em ebp-0x30 (ebx), -0x34 (esi),
    # -0x38 (edi), logo Esp tem de ser Ebp-0x38. Com Ebp-12 os pops comiam lixo dos locais e o
    # caller rebentava com AV 0xc0000005 (crash de compra de 2026-11-11 — corrigido aqui)
    ctx.Eax, ctx.Eip, ctx.Esp = 0, epi, ctx.Ebp - 0x38
    return True

_WORLD_BLOCKED = set()

def on_world_purchase(dbg, ctx):    # 0x513D4A (sub_513B90): commit do mundo — uid (tile) em EBX,
    # DEPOIS das condições de sucesso e ANTES de sub_491CA0 (unlock, 0x513D4E) e do débito (0x513DC5).
    # Salto para 0x513DD4 = o mesmo alvo dos ramos de recusa do próprio jogo → ESP intacto,
    # sem unlock e sem moedas mexidas. (Mundos: só comandos/AP — GATE_WORLD_PURCHASE.)
    uid = ctx.Ebx
    if not GATE_WORLD_PURCHASE or not _purchase_denied(uid):
        return False
    tgt = dbg.build.get("world_purchase_gate_target")
    if not tgt:
        return False
    if uid not in _WORLD_BLOCKED:
        _WORLD_BLOCKED.add(uid)
        log(f"[BLOCK] world purchase of {uid:#010x}{_label(uid)} denied (commands/AP only) — "
            f"no charge and no unlock")
    ctx.Eip = tgt                         # loc_513DD4: a própria saida de recusa do jogo
    return True

# --- save do mod (data/save.json): persiste os desbloqueios por comando ---
# O ficheiro tem uma secção "unlocked" POR CATEGORIA ("worlds" por agora — no futuro acrescentam-se
# outras chaves, ex. "consumables") e qualquer chave extra é preservada no write. Grava-se a INTENÇÃO
# (que mundos o comando desbloqueou); a aplicação em memória do jogo faz-se no arranque (install).
ROOT = os.path.dirname(HERE)
SAVE_PATH = os.path.join(ROOT, "data", "save.json")
CHECKS_PATH = os.path.join(ROOT, "data", "checks.json")   # json À PARTE do save — CHECKS.md §7
COLLECTABLES_PATH = os.path.join(ROOT, "data", "collectables.json")  # frascos — CHECKS.md §8
INBOX_PATH = os.path.join(ROOT, "data", "inbox.json")                # item AP por aplicar (ponte)
INBOX_DONE_PATH = os.path.join(ROOT, "data", "inbox.applied.json")   # aplicados (uuid não repete)

def _json_read(path, tag):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except ValueError as e:
        log(f"[{tag}] {os.path.basename(path)} invalid ({e}) — ignoring")
        return {}

def _json_write(path, data):
    """Write atómico (tmp + os.replace); chaves não tocadas preservadas pelo _json_read."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def _save_read():
    return _json_read(SAVE_PATH, "SAVE")

def _save_write(data):
    _json_write(SAVE_PATH, data)

def _now():
    return f"{datetime.datetime.now():%Y-%m-%dT%H:%M:%S}"

# --- overlay de avisos (client/overlay.py): checks e itens recebidos, em inglês ---
_HUD = {"dbg": None}

def _hud(text, kind="info"):
    """Mostra `text` no overlay do canto do jogo; nunca deixa um erro do overlay afectar o mod."""
    try:
        dbg = _HUD["dbg"]
        if dbg is None:
            return
        import overlay
        # janela forçada: o dudbg conhece o hwnd; fullscreen (DU_WINDOWED=0): procura-se pelo pid
        hwnd = dbg.hwnd or _HUD.get("hwnd")
        if not hwnd and time.monotonic() >= _HUD.get("next_find", 0):
            _HUD["next_find"] = time.monotonic() + 1.0      # procura pelo pid no máx. 1x/s
            hwnd = overlay.find_game_window(getattr(dbg, "pid", 0))
        if hwnd:
            _HUD["hwnd"] = hwnd
        else:
            # janela do jogo ainda não existe (ex.: "connected as" da ponte ao arranque) — a mensagem
            # fica em espera no overlay e aparece quando a janela for encontrada (antes perdia-se)
            overlay.set_window_finder(lambda: dbg.hwnd or overlay.find_game_window(getattr(dbg, "pid", 0)))
        overlay.notify(hwnd, text, kind)
    except Exception as e:
        raw(f"overlay error: {e!r}")

# avisos LOCAIS do mod ("Check: ...", "Received: World ...") — desligados: no jogo só aparecem as
# mensagens do Archipelago (que já dizem o mesmo: "X sent Y to Z (Check_...)") e avisos.
# True = voltar a mostrá-los (útil a jogar sem a ponte ligada).
HUD_LOCAL_NOTICES = False

def _hud_local(text, kind="info"):
    if HUD_LOCAL_NOTICES:
        _hud(text, kind)

# mensagens do Archipelago -> overlay: a ponte (ap/bridge.py) acrescenta linhas JSON
# {"text", "kind"} a data/ap_messages.jsonl; esta thread lê só as linhas novas (2x/s)
AP_MESSAGES_PATH = os.path.join(os.path.dirname(HERE), "data", "ap_messages.jsonl")

_AP_MSG_START = time.time()     # arranque do mod: mensagens com "ts" até 30 s antes ainda contam

def _ap_messages_loop():
    # 1.ª leitura: do início do ficheiro, mas só as linhas com "ts" recente — a ponte arranca ao
    # mesmo tempo que o jogo e o "connected as" era escrito ANTES de o mod ler o tamanho (perdia-se)
    pos, first = 0, True
    while True:
        time.sleep(0.5)
        try:
            size = os.path.getsize(AP_MESSAGES_PATH)
        except OSError:
            continue
        if size < pos:                                 # a ponte recomeçou o ficheiro
            pos = 0
        if size == pos:
            continue
        try:
            with open(AP_MESSAGES_PATH, "rb") as f:
                f.seek(pos)
                chunk = f.read(size - pos)
        except OSError:
            continue
        end = chunk.rfind(b"\n")                       # só linhas completas
        if end < 0:
            continue
        pos += end + 1
        lines, first = chunk[:end].splitlines(), False if first else None
        for ln in lines:
            try:
                m = json.loads(ln.decode("utf-8"))
                if first is False and not (isinstance(m.get("ts"), (int, float))
                                           and m["ts"] >= _AP_MSG_START - 30):
                    continue                           # mensagem antiga (de outra sessão)
                _hud(m["text"], m.get("kind", "info"))
            except (ValueError, KeyError, TypeError):
                pass

HUD_WORLD_NAMES = {"piratas": "Pirates", "pirates": "Pirates", "alice": "Alice", "lionking": "Lion King",
                   "monsters": "Monsters, Inc.", "aladdin": "Aladdin", "walle": "WALL-E", "wall-e": "WALL-E"}
# nome do collectable de cada mundo (só para o texto do overlay — nomes de checks/json não mudam)
HUD_COLLECTABLE = {"Pirates": "Ship in a Bottle", "Alice": "Drink Me Bottle", "Lion King": "Grub",
                   "Monsters, Inc.": "Fuzzy Dice", "Aladdin": "Gem", "WALL-E": "Combo Meal"}

def _hud_name(name):
    """nome de comando/json -> nome em inglês para o overlay (mundos conhecidos, resto capitalizado)."""
    return HUD_WORLD_NAMES.get(str(name).lower(), str(name).capitalize())

def _hud_check(name):
    """Check_Pirates_Scenary1_Level2_firstTry -> 'Check: Pirates Scenario 1 Level 2 (1st try)'."""
    import re
    t = name[6:] if name.startswith("Check_") else name
    t = t.replace("_firstTry", " (1st try)").replace("_secondTry", " (2nd try)")
    t = t.replace("Costume_", "Costume ").replace("LevelUp", "Level Up ").replace("Scenary", "Scenario ")
    t = re.sub(r"Level(\d)", r"Level \1", t).replace("_", " ")
    t = re.sub(r"^Costume (\w)", lambda m: "Costume " + m.group(1).upper(), t)
    return _hud_local("Check: " + t, "check")

def _record_check(name, meta):
    """Grava UMA check única em data/checks.json (não repetível — ex.: level-up de costume).

    1.ª vez grava com `passed_at`; se já existe, só loga. Devolve o nome gravado ou None."""
    data = _json_read(CHECKS_PATH, "CHECKS")
    data.setdefault("version", 1)
    got = data.setdefault("checks", {})
    if name in got:
        log(f"[CHECK] {name} already recorded — ignored")
        return None
    got[name] = dict(meta, passed_at=_now())
    _json_write(CHECKS_PATH, data)
    log(f"[CHECK] {name} recorded in data/checks.json")
    _hud_check(name)
    return name

def _record_try_check(base, meta):
    """Registo repetível (limite 2): 1.ª conclusão -> `_firstTry`, 2.ª -> `_secondTry`,
    ≥3 ignora — semântica CHECKS §1/§7. `base` = nome sem o sufixo de try."""
    data = _json_read(CHECKS_PATH, "CHECKS")
    data.setdefault("version", 1)
    got = data.setdefault("checks", {})
    for suffix in ("firstTry", "secondTry"):
        name = f"{base}_{suffix}"
        if name not in got:
            got[name] = dict(meta, passed_at=_now())
            _json_write(CHECKS_PATH, data)
            log(f"[CHECK] {name} recorded in data/checks.json")
            _hud_check(name)
            return name
    log(f"[CHECK] {base}: firstTry and secondTry already recorded — ignored")
    return None

def _record_level_check(node, pos):
    """Nível concluído (LevelCompleted): `pos` = (mundo, cenário) do nó f0 do CURSOR.

    O nível = posição do f0 na cadeia do (mundo, cenário) — entradas do mundo = L1 e o f0 de
    fim de cenário = L3 (padrão Piratas validado — CHECKS §4). Aterragem pós-cenário (cenário
    None) não conta: o fim de cenário regista-se à parte, em `_record_scenary_check`."""
    world, scen = pos
    if scen is None or world not in WORLD_TOKEN:
        return
    chain = LEVEL_CHAINS.setdefault((world, scen), [])
    if node not in chain:
        chain.append(node)
    level = chain.index(node) + 1
    if not 1 <= level <= 3:
        log(f"[CHECK] unexpected level (position {level}) in {world} S{scen} — not recorded")
        return
    token = WORLD_TOKEN[world]
    _record_try_check(ap_level_base(token, scen, level),
                      {"world": world, "scen": scen, "level": level, "node": f"{node:#010x}"})

def _record_costume_check(uid, step):
    """Level-up de costume (WeaponUpgraded: f1 = uid, f3 = passo 1..3) -> check de costume."""
    if not 1 <= step <= 3:
        return
    alias = next((n for n, v in COSTUMES.items() if v == uid), None)
    if alias is None:
        data = _json_read(CHECKS_PATH, "CHECKS")
        data.setdefault("version", 1)
        pending = data.setdefault("pending", {})
        key = f"levelup:{uid:#010x}:{step}"
        if key not in pending:
            pending[key] = {"uid": f"{uid:#010x}", "step": step, "first_seen": _now()}
            _json_write(CHECKS_PATH, data)
            log(f"[CHECK] costume level-up without alias (uid {uid:#010x}) — pending in checks.json")
        return
    return _record_check(ap_costume_name(alias, step),
                         {"uid": f"{uid:#010x}", "alias": alias, "step": step})

def _record_scenary_check(f0, f1):
    """Fim de cenário (sinal sub_523E60 + LevelCompleted): regista a check em data/checks.json.

    1.ª vez -> `firstTry`, 2.ª -> `secondTry` (limite de 2, como os níveis — CHECKS.md §7).
    `f0` = último nível real (L2) do cenário = CHAVE do mapa; `f1` = nó de aterragem partilhado
    (0x41400580 em Piratas, qualquer cenário). Par sem mapa em SCENARIO_END_LEVELS → fica em
    `"pending"` com os dois nós — é assim que os pares por descobrir ficam documentados."""
    now = f"{datetime.datetime.now():%Y-%m-%dT%H:%M:%S}"
    data = _json_read(CHECKS_PATH, "CHECKS")
    data.setdefault("version", 1)
    got = data.setdefault("checks", {})
    tgt = SCENARIO_END_LEVELS.get(f0)
    if tgt is None:
        pending = data.setdefault("pending", {})
        key = f"{f0:#010x}"
        if key not in pending:
            pending[key] = {"landing": f"{f1:#010x}", "first_seen": now}
            _json_write(CHECKS_PATH, data)
        log(f"[CHECK] unmapped scenario end (node {f0:#010x} -> {f1:#010x}) — saved in "
            f"checks.json (pending); add the pair to SCENARIO_END_LEVELS")
        return
    world, scen = tgt
    _record_try_check(ap_scenario_base(world, scen),
                      {"last_level": f"{f0:#010x}", "landing": f"{f1:#010x}",
                       "world": world, "scen": scen})

def _record_collectable(cid):
    """Frasco obtido → data/collectables.json (chave <mundo>.scenary<N>.level<L>.colectable<J>).

    Identidade = base do uid (JAR_BASE_POS); sem base conhecida usa a posição do cursor
    (CURSOR_POS) para calibrar. Guarda SEMPRE em S.level_jars → o próximo LevelCompleted
    atribui pelo f0 (nó de entrada do nível) mesmo com o cursor estaleiro."""
    now = f"{datetime.datetime.now():%Y-%m-%dT%H:%M:%S}"
    S.level_jars.append((cid, now))
    pos = CURSOR_POS.get(S.cursor)
    _write_collectable(cid, pos[0] if pos else None, pos[1] if pos else None, when=now)

def _write_collectable(cid, world=None, scen=None, when=None):
    """Escreve a entrada do frasco (ou o pending) em data/collectables.json; idempotente:
    pré-populada com obtido_em null → actualizada; pendente resolvido → removido.

    O UID MANDA: base calibrada (JAR_BASE_POS) vence qualquer posição do cursor (derrota
    cursors estaleiros). Base desconhecida → calibra com a posição, salvo CONFLITO (uid com
    nibble de Piratas noutro mundo/cenário, ou posição Piratas com uid de outro mundo) →
    nesses casos pendente — nunca se escreve ao lado errado. Nível/frasco = byte LLJJ."""
    now = when or f"{datetime.datetime.now():%Y-%m-%dT%H:%M:%S}"
    ll, jj = (cid >> 4) & 0xF, cid & 0xF
    base = cid & 0xFFFFF000
    uid_scen = SCEN_FROM_UID.get((cid >> 12) & 0xF)
    known = JAR_BASE_POS.get(base)
    if known:
        world, scen = known
    elif world and scen and not (
            (uid_scen is not None and (world != "piratas" or scen != uid_scen))
            or (uid_scen is None and world == "piratas")):
        JAR_BASE_POS[base] = (world, scen)       # calibra a base na 1.ª amostra deste mundo
    else:
        world, scen = None, None                 # sem identidade (ou conflito) → pendente
    world_key = CHECK_WORLD_KEY.get(world, world) if world else None
    data = _json_read(COLLECTABLES_PATH, "CHECKS")
    data.setdefault("version", 1)
    pend = data.get("pending", {})
    if world_key and scen and 1 <= ll <= 3 and 1 <= jj <= 3:
        key = f"{world_key}.scenary{scen}.level{ll}.colectable{jj}"
        cur = data.get(key)
        wrote = False
        if cur is None or cur.get("obtido_em") is None:
            data[key] = {"adresso": f"{cid:#010x}", "obtido_em": now}
            wrote = True
        had_pending = pend.pop(f"{cid:#010x}", None) is not None
        derived = 0
        if wrote and scen == 1:
            # amostra do S1 de um mundo novo → deriva os restantes endereços pela estrutura
            # (base + 0x1000 por cenário, padrão Piratas) — CHECKS.md §8
            derived = _derive_skeletons(data, world_key, cid)
        if wrote or had_pending or derived:
            if pend:
                data["pending"] = pend
            else:
                data.pop("pending", None)
            _json_write(COLLECTABLES_PATH, data)
            if wrote:
                log(f"[CHECK] {key} ({cid:#010x}) obtained — data/collectables.json")
                wn = _hud_name(world_key)
                _hud_local(f"Check: {wn} Scenario {scen} Level {ll} - "
                     f"{HUD_COLLECTABLE.get(wn, 'Collectable')} {jj}", "check")
            if derived:
                log(f"[CHECK] +{derived} addresses derived for {world_key} "
                    f"(base {base:#010x} + 0x1000 per scenario, from the S1 sample)")
    else:
        k = f"{cid:#010x}"
        if k not in pend:
            pend[k] = {"ll": ll, "jj": jj, "scenary": scen, "cursor": _hx(S.cursor),
                       "first_seen": now}
            data["pending"] = pend
            _json_write(COLLECTABLES_PATH, data)
            log(f"[CHECK] jar {k} unmapped (world unknown) — pending in collectables.json")

def _resolve_mapped_pendings():
    """Re-tenta pendentes: (a) base do uid já calibrada → resolve mesmo com cursor estaleiro
    (ex.: frascos de Alice guardados com o cursor de Piratas); (b) senão, se o cursor guardado
    está em CURSOR_POS → resolve/calibra. Chamado em cada LevelCompleted."""
    for uid, meta in list(_json_read(COLLECTABLES_PATH, "CHECKS").get("pending", {}).items()):
        try:
            jar = int(str(uid), 16)
        except (TypeError, ValueError):
            continue
        ident = JAR_BASE_POS.get(jar & 0xFFFFF000)
        if ident is None:
            try:
                ident = CURSOR_POS.get(int(str(meta.get("cursor", "")), 16))
            except (TypeError, ValueError):
                continue
        if ident:
            _write_collectable(jar, ident[0], ident[1], when=meta.get("first_seen"))

def _derive_skeletons(data, world_key, cid):
    """Preenche os esqueletos (adresso null) de `world_key` a partir de uma AMOSTRA DO S1:
    uid = base|LLJJ com base = cid & 0xFFFFF000; cenário s = base + (s-1)*0x1000 (padrão
    provado em Piratas: 7→8→9). Devolve quantos endereços foram preenchidos."""
    n = 0
    for s in (1, 2, 3):
        base = (cid & 0xFFFFF000) + (s - 1) * 0x1000
        for ll in (1, 2, 3):
            for jj in (1, 2, 3):
                ent = data.get(f"{world_key}.scenary{s}.level{ll}.colectable{jj}")
                if ent and ent.get("adresso") is None:
                    ent["adresso"] = f"{base | (ll << 4) | jj:#010x}"
                    n += 1
    return n

def saved_worlds():
    w = _save_read().get("unlocked", {}).get("worlds", [])
    return [n for n in w if n in WORLDS] if isinstance(w, list) else []

def saved_costumes():
    """Ids de costume guardados ("0x6160001d" ...) — vem de desbloquear <0xid> em sessões anteriores."""
    c = _save_read().get("unlocked", {}).get("costumes", [])
    out = []
    if isinstance(c, list):
        for s in c:
            try:
                out.append(int(s, 0))
            except (TypeError, ValueError):
                pass
    return [i for i in out if _is_costume(i)]

def save_unlocks():
    """Grava a intenção dos comandos: mundos por nome + costumes por id; preserva o resto do JSON."""
    data = _save_read()
    data.setdefault("version", 1)
    unlocked = data.setdefault("unlocked", {})
    unlocked["worlds"] = sorted(n for n, ids in WORLDS.items() if set(ids) <= UNLOCK_IDS)
    unlocked["costumes"] = sorted(f"{cid:#010x}" for cid in PURCHASE_IDS)
    _save_write(data)

def restore_unlocks(dbg):
    wp = _save_read().get("world_price")   # preço dos mundos configurado (preco_mundo)
    if isinstance(wp, int) and wp > 0:
        _WORLD_PRICE["wanted"] = wp
        if not _apply_world_price(dbg, wp):
            log(f"[PRICE] world_price={wp} queued — applied when the tile map loads")
    worlds, costumes = saved_worlds(), saved_costumes()
    if worlds:
        log("[SAVE] re-applying saved unlocks (worlds): " + ", ".join(worlds))
        for n in worlds:
            cmd_unlock(dbg, n)
    if costumes:
        log("[SAVE] re-applying saved unlocks (costumes): "
            + ", ".join(f"{c:#010x}" for c in costumes))
        for c in costumes:
            cmd_unlock(dbg, f"{c:#010x}")
    _resolve_mapped_pendings()   # frascos pendentes de sessões anteriores cuja base já está mapeada

# --- comandos da consola (desbloqueio dirigido pelo utilizador) ---
# escreve-se na mesma consola onde corre o log; correm noutra thread e só usam
# read/write de memória (WriteProcessMemory é seguro com o jogo a correr)
HELP = ("commands: unlock|lock <world | name | 0xid> | status | costumes | price <id> | "
        "world_price [n] | money [n] | endlevel | star [n] | powerup [list|defId] | "
        "spawnpickup <defId> [n] | spawnenemy [n|random] | trap | die | progress | hello [pause] | notify [check|item|warn|other|player] <text> | help   "
        "(e.g.: unlock pirates, unlock jack_sparrow, world_price 50000)")
# nomes em INGLÊS (principais) -> nome interno do comando; os nomes antigos em português
# (desbloquear, estados, preco, dinheiro, ola, aviso, ajuda...) continuam a funcionar
ALIASES = {"unlock": "desbloquear", "lock": "bloquear", "status": "estados", "help": "ajuda",
           "?": "ajuda", "price": "preco", "world_price": "preco_mundo", "money": "dinheiro",
           "hello": "ola", "notify": "aviso", "progresso": "progress", "skip": "endlevel"}
WORLD_ALIASES = {"pirates": "piratas", "wall-e": "walle", "lion_king": "lionking"}  # nome EN -> chave interna

_WORLDS_EN = [{"piratas": "pirates"}.get(w, w) for w in WORLDS]   # nomes mostrados nas mensagens

def _parse_target(name):
    """nome do comando -> (categoria, ids, rótulo); categoria: 'world' | 'costume' | 'id'."""
    name = WORLD_ALIASES.get(name, name)
    if name in WORLDS:
        return "world", WORLDS[name], name
    if name in COSTUMES:
        v = COSTUMES[name]
        return "costume", (v,) if isinstance(v, int) else tuple(v), name
    try:
        cid = int(name, 0)          # aceita 0x6160001d (hex) ou decimal
    except (TypeError, ValueError):
        return None
    return ("costume" if _is_costume(cid) else "id"), (cid,), f"{cid:#010x}"

def cmd_unlock(dbg, name):
    tgt = _parse_target(name)
    if tgt is None:
        log(f"[CMD] unknown target ({name or 'missing name'}) — worlds: "
            + ", ".join(sorted(_WORLDS_EN)) + " | costumes: name or 0x616xxxxx (e.g.: unlock 0x6160001d)")
        return
    cat, ids, label = tgt
    if cat == "costume":
        # "desbloquear" costume = DESBLOQUEAR A COMPRA (não o costume): o item fica em estado 1
        # (bloqueado, com preço) e o jogador compra na loja com moedas — docs/COSTUMES.md §5.
        # Sem bypass em Get: o fluxo de compra (sub_515F00 case 1) exige Get(id) != 0.
        PURCHASE_IDS.update(ids)
        UNLOCK_IDS.difference_update(ids)
        missing = set_content_state(dbg, ids, 1)
        for cid in missing:                    # sem item: criar já em estado 1 (cartão com preço)
            if ("set", cid, 1) not in _REMOTE["queue"]:
                _REMOTE["queue"].append(("set", cid, 1))
        save_unlocks()
        log(f"[CMD] {label}: purchase released — costume stays LOCKED with a price (pay in the shop)"
            + (f"; {len(missing)} id(s) created in state 1 on the next UI query"
               if missing else "") + "; saved in unlocked.costumes")
        return
    UNLOCK_IDS.update(ids)                     # ativa também o bypass em GetContentLockedState
    _reported_seletivo.difference_update(ids)  # deixa voltar a logar o bypass
    missing = set_content_state(dbg, ids, 0)
    for cid in missing:                        # sem item: só o Set do jogo é que o cria
        if ("set", cid, 0) not in _REMOTE["queue"]:
            _REMOTE["queue"].append(("set", cid, 0))
    save_unlocks()                             # persiste em data/save.json (intenção do comando)
    note = {"world": " (world + levels)", "costume": " (costume)"}.get(
        cat, " (loose id — this session only, not persisted)")
    if missing:
        log(f"[CMD] {label}: {len(missing)} id(s) are not in every manager — "
            f"(re)created with SetContentLockedState(0) on the next UI query{note}")
    else:
        log(f"[CMD] {label} unlocked{note}")

def cmd_lock(dbg, name):
    tgt = _parse_target(name)
    if tgt is None:
        log(f"[CMD] unknown target ({name or 'missing name'}) — worlds: "
            + ", ".join(sorted(_WORLDS_EN)) + " | costumes: name or 0x616xxxxx (e.g.: lock 0x6160001d)")
        return
    cat, ids, label = tgt
    if cat == "costume":                       # bloquear a compra (volta ao estado por omissão)
        PURCHASE_IDS.difference_update(ids)
        UNLOCK_IDS.difference_update(ids)
        missing = set_content_state(dbg, ids, 1)
        for cid in missing:
            if ("set", cid, 1) not in _REMOTE["queue"]:
                _REMOTE["queue"].append(("set", cid, 1))
        save_unlocks()
        log(f"[CMD] {label}: purchase locked again"
            + (f" ({len(missing)} id(s) still to create)" if missing else ""))
        return
    UNLOCK_IDS.difference_update(ids)
    missing = set_content_state(dbg, ids, 1)
    for cid in missing:
        if ("set", cid, 1) not in _REMOTE["queue"]:
            _REMOTE["queue"].append(("set", cid, 1))
    save_unlocks()
    if missing:
        log(f"[CMD] {label}: {len(missing)} id(s) are not in every manager — "
            f"(re)created with SetContentLockedState(1) on the next UI query")
    else:
        log(f"[CMD] {label} locked again")

def _maybe_name(dbg, ptr):
    """Se ptr parecer um ponteiro para string da imagem, devolve-a (pista de nomes internos)."""
    if ptr is None or not (0x401000 <= ptr < 0x10000000):
        return None
    s = _cstr(dbg, ptr, 48)
    if s and s != "?" and all(32 <= ord(c) < 127 for c in s):
        return s
    return None

def cmd_costumes(dbg):
    """Dump da loja por LINHA: cada registo da tabela uid = 2 cartões (prim, aux) — COSTUMES.md §3."""
    b = dbg.build
    if not b.get("uid_map_count"):
        log("[COSTUMES] costume addresses unavailable in this build")
        return
    # (a) tabela uid: registos de 20 B — a CHAVE (+0) NÃO é 0x616; os ids de costume estão em
    #     +0xC (prim, 1.º cartão) e +0x10 (aux, 2.º cartão) = uma linha do grid de 2 colunas
    rows, cnt, base = [], dbg.u32(b["uid_map_count"]), dbg.u32(b["uid_map_base"])
    if cnt and base and cnt < 100000:
        for i in range(cnt):
            rec = base + 20 * i
            if dbg.u32(rec) is None:
                break
            prim, aux = dbg.u32(rec + 0xC), dbg.u32(rec + 0x10)
            if _is_costume(prim) or _is_costume(aux):
                rows.append((i, prim, aux, dbg.u32(rec + 4), dbg.u32(rec + 8)))
    # (b) mapa de preços: lista da loja (chave 0x60A00000) -> mapa em +152
    prices, pcnt = {}, 0
    container = _map_get(dbg, b["price_reg"], b["price_list_key"]) if b.get("price_reg") else None
    if container:
        pm = container + COSTUME_PRICE_LIST_OFF
        pcnt, pbase = dbg.u32(pm + 8), dbg.u32(pm + 0xC)
        if pcnt and pbase and pcnt < 1000000:
            for i in range(pcnt):
                k = dbg.u32(pbase + 8 * i)
                v = dbg.u32(pbase + 8 * i + 4)
                if k is None:
                    break
                if _is_costume(k) and v:
                    prices[k] = dbg.u32(v + COSTUME_PRICE_OFF)
    if not rows and not prices:
        log("[COSTUMES] no costume visible — the shop has not loaded yet (try with the screen open)")
        return

    def st(cid):
        # estado + ENDEREÇO do byte de estado (item+0x10) em cada manager — é ali que os comandos
        # escrevem; endereços valem só para a sessão (mudam no arranque); "no item" = ainda não
        # existe (o `desbloquear <id>` cria-o e passa a haver endereço)
        parts = []
        for item in _content_items(dbg, cid):
            s = dbg.read(item + 0x10, 1)
            txt = _STATE_TXT.get(s[0], str(s[0])) if s else "?"
            parts.append(f"{txt}@{item + 0x10:#x}")
        return " ".join(parts) if parts else "no item"

    rows.sort()
    seen = set()
    for i, prim, aux, r4, r8 in rows:
        seen.update(x for x in (prim, aux) if _is_costume(x))
        extra = ""
        for ptr, tag in ((r4, "+4"), (r8, "+8")):
            s = _maybe_name(dbg, ptr)
            if s:
                extra += f' campo{tag}="{s}"'
                break
        log(f"[COSTUMES] row {i}: {prim:#010x}{_label(prim)} price={prices.get(prim, '?')} "
            f"{st(prim)} | {aux:#010x}{_label(aux)} price={prices.get(aux, '?')} {st(aux)}{extra}")
    for cid in sorted(set(prices) - seen):
        log(f"[COSTUMES] {cid:#010x} price={prices.get(cid)} {st(cid)} (outside the shop rows)")
    log(f"[COSTUMES] total {len(set(prices) | seen)} — rows: {len(rows)}/{cnt or 0} "
        f"(0 = the uid table has not loaded yet), price map: {len(prices)}/{pcnt}")

def cmd_preco(dbg, name):
    tgt = _parse_target(name)
    if tgt is None:
        log(f"[PRICE] unknown target ({name or 'missing id'}) — e.g.: price 0x6160001d")
        return
    ids = tgt[1]
    # mundos: o preço mora no tile (0x624xxxxx), não no id do mundo
    cid = ids[0] if tgt[0] != "world" else next((i for i in ids if i & 0x3FF00000 == 0x22400000),
                                                ids[0])
    p = price_of(dbg, cid)
    extra = " (no price in the table — not buyable with coins)" if p == -999 else ""
    log(f"[PRICE] {cid:#010x} = {p}{extra}")

def cmd_preco_mundo(dbg, arg=None):
    """Mostra/altera o preço de TODOS os mundos (tiles 0x624…, `entry+64` do mapa `D56E04` —
    a fonte única que a paywall, o "pode-comprar" e o débito leem). Persiste em `world_price`
    e re-aplica a cada arranque — a forma de barrar a compra normal de mundos."""
    m = dbg.build.get("price_tile_map")
    tiles = []
    if m:
        cnt, base = dbg.u32(m + 8), dbg.u32(m + 0xC)
        if cnt and base and cnt < 1000:
            for i in range(cnt):
                key = dbg.u32(base + 8 * i)
                if key is None:
                    break
                if key & 0x3FF00000 == 0x22400000:
                    val = dbg.u32(base + 8 * i + 4)
                    tiles.append((key, dbg.u32(val + 64) if val else None))
    if arg is None:
        if not tiles:
            log("[PRICE] tile map has not loaded yet")
            return
        log("[PRICE] tiles: " + " ".join(f"{k & 0xFFFFF:#05x}={_hx(v)}" for k, v in tiles)
            + (f" | world_price={_WORLD_PRICE['wanted']}" if _WORLD_PRICE["wanted"] else ""))
        return
    try:
        n = int(arg, 0)
    except ValueError:
        log(f"[PRICE] invalid value ({arg}) — e.g.: world_price 50000 | world_price (show)")
        return
    if not (0 < n <= WORLD_PRICE_MAX):
        log(f"[PRICE] value out of range (1..{WORLD_PRICE_MAX})")
        return
    _WORLD_PRICE["wanted"] = n
    data = _save_read()
    data["world_price"] = n
    _save_write(data)
    if _apply_world_price(dbg, n):
        log(f"[PRICE] world prices = {n} — saved (world_price) and re-applied on every start"
            f" | check with: price 0x62400006")
    else:
        log(f"[PRICE] {n} saved (world_price) — applied when the tile map loads")

def cmd_ola(dbg, text="Hello!", pause=False):
    """TESTE: abre o diálogo de sistema NATIVO do jogo (UIControllerSystem, 1 botão OK) com
    texto livre; `ola pausa` também envia RequestPauseGame e retoma quando o diálogo fecha."""
    if not dbg.build.get("dlg_event_ctor"):
        log("[DIALOG] dialog addresses unavailable in this build")
        return
    if pause:
        _DLG["pause_pending"] = True
    _REMOTE["queue"].append(("dialog", text, pause))
    log("[DIALOG] dialog queued — shows on the next UI query (menu or game)")

# --- páginas de progresso no diálogo nativo (menu principal) ---
# Ao carregar o perfil (1.ª leitura do cadeado = menu/lista de mundos) mostra 2+ páginas em inglês:
# checks em falta por mundo e checks de costume em falta. Uma página de cada vez: a seguinte só é
# enfileirada quando o jogador fecha a anterior (EV_DIALOGUE_DISMISSED). Fonte: locations.json do
# APWorld + checks.json/collectables.json locais + data/ap_checked.json (escrito pela ponte, inclui
# o que o servidor já marcou). Comando da consola: `progress`.
AP_LOCATIONS_PATH = os.path.join(ROOT, "apworld", "disneyuniverse", "data", "locations.json")
AP_CHECKED_PATH = os.path.join(ROOT, "data", "ap_checked.json")
PROGRESS_PAGE_CHARS = 420           # texto por página de costumes (a caixa é pequena)
_PROGRESS = {"pages": [], "shown": False}

def _done_location_names():
    """Nomes das locations já feitas (local + servidor)."""
    done = set(_json_read(CHECKS_PATH, "CHECKS").get("checks", {}))
    for key, meta in _json_read(COLLECTABLES_PATH, "CHECKS").items():
        parts = key.split(".")
        if not isinstance(meta, dict) or not meta.get("obtido_em") or len(parts) != 4:
            continue
        wk = parts[0]
        pt = next((k for k, v in CHECK_WORLD_KEY.items() if v == wk), wk)
        tok = WORLD_TOKEN.get(pt)
        if tok:
            done.add(f"Check_{tok}_{parts[1].capitalize()}_{parts[2].capitalize()}_"
                     f"{parts[3].capitalize()}")
    srv = _json_read(AP_CHECKED_PATH, "PROGRESS").get("checked_names", [])
    done.update(n for n in srv if isinstance(n, str))
    return done

def _progress_pages():
    locs = _json_read(AP_LOCATIONS_PATH, "PROGRESS").get("locations", [])
    if not locs:
        return []
    done = _done_location_names()
    tok_name = {v: _hud_name(k) for k, v in WORLD_TOKEN.items()}
    lines, left_total = [], 0
    for tok in WORLD_TOKEN.values():
        mine = [e for e in locs if e.get("world") == tok]
        left = [e for e in mine if e["name"] not in done]
        left_total += len(left)
        jars = sum(1 for e in left if e["kind"] == "jar")
        lv = sum(1 for e in left if e["kind"] in ("level", "scenario"))
        lines.append(f"{tok_name.get(tok, tok)}: {len(left)}/{len(mine)} left"
                     + (f" ({lv} levels, {jars} collectables)" if left else " - done!"))
    page1 = "Archipelago - World checks left: " + str(left_total) + "\n\n" + "\n".join(lines)
    cost = {}
    for e in locs:
        if e.get("kind") == "costume":
            c = cost.setdefault(e["alias"], [0, 0])
            c[0] += 1
            c[1] += e["name"] not in done
    left_c = sum(v[1] for v in cost.values())
    total_c = sum(v[0] for v in cost.values())
    pend = sorted((a for a, v in cost.items() if v[1]), key=lambda a: (-cost[a][1], a))
    items = [f"{a.replace('_', ' ').title()}: {cost[a][1]}" for a in pend]
    head = (f"Archipelago - Costume checks left: {left_c}/{total_c} "
            f"({len(pend)} costumes)")
    chunks, cur = [], ""
    for it in items:
        if cur and len(cur) + len(it) + 2 > PROGRESS_PAGE_CHARS:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}, {it}" if cur else it
    if cur:
        chunks.append(cur)
    pages = [page1]
    if not chunks:
        pages.append(head + "\n\nAll costume checks done!")
    for i, ch in enumerate(chunks):
        n = f" [{i + 1}/{len(chunks)}]" if len(chunks) > 1 else ""
        pages.append(head + n + "\n(level-ups left per costume)\n\n" + ch)
    return pages

def _progress_next():
    """Enfileira a próxima página (se houver)."""
    if _PROGRESS["pages"]:
        _REMOTE["queue"].append(("dialog", _PROGRESS["pages"].pop(0), False))

def cmd_progress(dbg, auto=False):
    if not dbg.build.get("dlg_event_ctor"):
        log("[PROGRESS] dialog addresses unavailable in this build")
        return
    if auto and _PROGRESS["shown"]:
        return
    _PROGRESS["shown"] = True
    try:
        pages = _progress_pages()
    except Exception as e:          # nunca deixar isto afectar o arranque
        log(f"[PROGRESS] error while computing ({e!r})")
        return
    if not pages:
        log("[PROGRESS] APWorld locations.json not found — no pages")
        return
    _PROGRESS["pages"] = pages
    log(f"[PROGRESS] {len(pages)} progress page(s) queued")
    _progress_next()

# --- TRAPS / itens em jogo (TESTES: star, powerup, spawnpickup, spawnenemy) — IDA 2026-12-07 ---
# Tudo corre na cave a partir do post de eventos (como o endlevel) e SÓ em jogo: fora de um nível
# (hub/menu ou sem personagem) o pedido é IGNORADO — tanto ao enfileirar como ao executar.
#   pickups: spawn_pickup(defId, n, &pos, &vel, 0.0, 0, 0, 1.5) na posição do jogador (+1 em y);
#            defs lidos do registo pickup_reg (item = [def+0x30]); estrela = 0x48100058 (item
#            0x60400020 = nível da arma -> WeaponUpgraded), powerups = classes DefPickupPowerUp*.
#   inimigos: captura-e-repete. O bp (só observa) em enemy_spawn regista, por nível, cada definição
#            de inimigo distinta ([origem+8]) e o template ([origem+0xC]); `spawnenemy <n>` cria uma
#            origem SpawnableObject igual e chama enemy_spawn no EnemySpawnPosition mais perto do jogador.
HUB_LEVELS = {0x61700006, 0x61700007, 0x6170002A}   # "End Level" do jogo recusa estes (sub_4FC9C0)
CAVE_POS, CAVE_VEL, CAVE_RES = 0x140, 0x150, 0x160  # vec4 posição / vec4 velocidade / resultado
_TRAPS = {"level": None, "types": [], "seen": set()}   # tipos de inimigo vistos neste nível

def _f32(dbg, addr):
    b = dbg.read(addr, 4)
    return struct.unpack("<f", b)[0] if b else None

def _player_char(dbg):
    b = dbg.build
    arr = dbg.u32(b["players_arr"]) if b.get("players_arr") else None
    pl = dbg.u32(arr) if arr else None
    return dbg.u32(pl + 0x30) if pl else None

def _in_level(dbg):
    """(True, None) em jogo; (False, motivo) no hub/menu/carregamento."""
    b = dbg.build
    if not b.get("level_cur"):
        return False, "addresses unavailable in this build"
    lvl = dbg.u32(b["level_cur"])
    if lvl is None or lvl in HUB_LEVELS or (lvl >> 20) != 0x617:
        return False, f"not in a level (current level {_hx(lvl)})"
    if not _player_char(dbg):
        return False, "no player character"
    return True, None

def _pos(dbg, ent):
    o = dbg.build["ent_pos"]
    return tuple(_f32(dbg, ent + o + 4 * i) for i in range(3))

def _rtti(dbg, obj):
    vt = dbg.u32(obj) if obj else None
    col = dbg.u32(vt - 4) if vt and 0x400000 <= vt < 0x1000000 else None
    td = dbg.u32(col + 12) if col else None
    raw = dbg.read(td + 8, 64) if td else None
    return raw.split(b"\0")[0].decode("latin1") if raw else "?"

def _registry(dbg, reg):
    """registo do motor (sub_68A4C0): {id: obj} — array ordenado de 12 B {id, obj, next} + cadeias."""
    base, n = dbg.u32(reg + 0x20), dbg.u32(reg + 0x24)
    out = {}
    if not base or not n or n > 100000:
        return out
    raw = dbg.read(base, n * 12) or b""
    for i in range(len(raw) // 12):
        rid, obj, nxt = struct.unpack_from("<III", raw, i * 12)
        out[rid] = obj
        hops = 0
        while nxt and hops < 4096:
            e = dbg.read(nxt, 12)
            if not e:
                break
            rid, obj, nxt = struct.unpack("<III", e)
            out[rid] = obj
            hops += 1
    return out

def _powerup_defs(dbg):
    vts = set(dbg.build.get("pickup_powerup_vts", ()))
    return sorted(i for i, o in _registry(dbg, dbg.build["pickup_reg"]).items()
                  if (i >> 20) == 0x481 and o and dbg.u32(o) in vts)

def _enemy_spawner(dbg):
    cnt_a, base_a, key = dbg.build["enemy_mgr_table"]
    n, base = dbg.u32(cnt_a), dbg.u32(base_a)
    raw = dbg.read(base, n * 8) if n and base and n < 4096 else None
    for i in range(len(raw or b"") // 8):
        k_, obj = struct.unpack_from("<II", raw, i * 8)
        if k_ == key:
            return obj
    return None

def _nearest_spawn_point(dbg, mgr, pick=1):
    """EnemySpawnPosition perto do jogador -> (índice, ponteiro, distância): o mais perto, ou um
    ao acaso entre os `pick` mais perto (traps com muitos inimigos não nascem todos no mesmo sítio)."""
    n, arr = dbg.u32(mgr + 0xC), dbg.u32(mgr + 0x10)
    me = _pos(dbg, _player_char(dbg))
    if not n or not arr or n > 4096 or None in me:
        return None
    pts = []
    for i in range(n):
        p = dbg.u32(arr + 4 * i)
        q = _pos(dbg, p) if p else (None,)
        if None in q:
            continue
        pts.append((i, p, sum((a - c) ** 2 for a, c in zip(me, q)) ** 0.5))
    if not pts:
        return None
    pts.sort(key=lambda t: t[2])
    import random
    return random.choice(pts[:max(1, pick)])

def on_enemy_spawn(dbg, ctx):
    """bp (só observa) em EnemySpawner::Spawn: guarda cada tipo de inimigo distinto deste nível."""
    origin = dbg.u32(ctx.Esp + 4)
    d = dbg.u32(origin + 8) if origin else None
    node = dbg.u32(origin + 0xC) if origin else None
    if not d or not node:
        return
    lvl = dbg.u32(dbg.build["level_cur"])
    if lvl != _TRAPS["level"]:                    # nível novo: os ponteiros antigos já não valem
        _TRAPS.update(level=lvl, types=[], seen=set())
    if d in _TRAPS["seen"]:
        return
    _TRAPS["seen"].add(d)
    _TRAPS["types"].append({"def": d, "node": node,
                            "cls": f"type {dbg.u32(d + 0xC) or 0:#010x}"})   # id no catálogo 0xD4D210
    n = len(_TRAPS["types"])
    log(f"[TRAP] enemy type #{n} seen in this level: def {d:#x} ({_TRAPS['types'][-1]['cls']}) "
        f"— `spawnenemy {n}` to repeat it")
    pend = _TRAPS.get("pending")
    if pend:                                       # trap à espera do 1.º inimigo deste nível
        _TRAPS["pending"] = None
        if pend[1] == lvl and time.monotonic() < pend[2]:
            _fire_monster_trap(dbg, pend[0])
        else:
            log("[TRAP] pending Trap_Monsters expired (level changed or timed out) — ignored")

def _cave_pickup(cave, defid, count, b):
    base = cave + CAVE_LONG
    c = bytearray(b"\x9C\x60")                                        # pushfd / pushad
    jz = []
    def call(t):
        c.extend(b"\xE8" + struct.pack("<i", t - (base + len(c) + 5)))
    def jz_end():
        c.extend(b"\x0F\x84\0\0\0\0"); jz.append(len(c))
    arr = b["players_arr"]
    c += b"\xA1" + struct.pack("<I", arr)                             # mov eax, [players_arr]
    c += b"\x85\xC0"; jz_end()                                        # test / jz
    c += b"\x8B\x00\x85\xC0"; jz_end()                                # mov eax,[eax] (jogador 0)
    c += b"\x8B\x40\x30\x85\xC0"; jz_end()                            # mov eax,[eax+30h] (personagem)
    o = b["ent_pos"]
    for i in range(3):                                                # pos = [eax+E4..EC]
        c += b"\x8B\x90" + struct.pack("<I", o + 4 * i)               # mov edx,[eax+o]
        c += b"\x89\x15" + struct.pack("<I", cave + CAVE_POS + 4 * i) # mov [pos+i],edx
    c += b"\xD9\x05" + struct.pack("<I", cave + CAVE_POS + 4)         # fld  [pos.y]
    c += b"\xD8\x05" + struct.pack("<I", cave + CAVE_POS + 12)        # fadd [1.0] (pos.w)
    c += b"\xD9\x1D" + struct.pack("<I", cave + CAVE_POS + 4)         # fstp [pos.y]  (+1 acima)
    c += b"\x68" + struct.pack("<f", 1.5)                             # a8: 1.5 (como os do jogo)
    c += b"\x6A\x00\x6A\x00\x6A\x00"                                  # a7=0, a6=0, a5=0.0
    c += b"\x68" + struct.pack("<I", cave + CAVE_VEL)                 # &vel (zeros)
    c += b"\x68" + struct.pack("<I", cave + CAVE_POS)                 # &pos
    c += b"\x68" + struct.pack("<I", count)
    c += b"\x68" + struct.pack("<I", defid)
    call(b["spawn_pickup"])                                           # stdcall (retn 20h)
    c += b"\xC7\x05" + struct.pack("<I", cave + CAVE_RES) + b"\x01\0\0\0"   # resultado = 1
    for at in jz:                                                     # fim:
        c[at - 4:at] = struct.pack("<i", len(c) - at)
    c += b"\x61\x9D"                                                  # popad / popfd
    blob = bytearray(_cave_long(cave, c))
    blob[CAVE_POS:CAVE_POS + 0x24] = struct.pack("<4f4fI", 0, 0, 0, 1.0, 0, 0, 0, 0, 0)
    return bytes(blob)

def _cave_enemy(cave, mgr, d, node, pos_ptr, idx, b):
    base = cave + CAVE_LONG
    c = bytearray(b"\x9C\x60")
    def call(t):
        c.extend(b"\xE8" + struct.pack("<i", t - (base + len(c) + 5)))
    c += b"\x6A\x00\x6A\x10"                                          # push 0 / push 16
    call(b["mem_alloc"])
    c += b"\x83\xC4\x08\x85\xC0"                                      # add esp,8 / test eax,eax
    c += b"\x0F\x84\0\0\0\0"; jz_at = len(c)
    c += b"\x89\xC6"                                                  # mov esi, eax  (origem)
    c += b"\xC7\x06" + struct.pack("<I", b["spawnable_vt"])           # vtable SpawnableObject
    c += b"\xC7\x46\x04" + struct.pack("<I", 1)                       # ref = 1
    c += b"\xC7\x46\x08" + struct.pack("<I", d)                       # +8 def do inimigo
    c += b"\xC7\x46\x0C" + struct.pack("<I", node)                    # +C template capturado
    c += b"\xB8" + struct.pack("<I", d) + b"\xF0\xFF\x40\x04"         # lock inc [def+4] (o dtor liberta)
    c += b"\x68" + struct.pack("<I", idx)                             # a5 índice
    c += b"\x6A\x00"                                                  # a4 = NULL (o jogo escolhe)
    c += b"\x68" + struct.pack("<I", pos_ptr)                         # a3 EnemySpawnPosition
    c += b"\x56"                                                      # a2 origem
    c += b"\xB9" + struct.pack("<I", mgr)                             # this = EnemySpawner
    call(b["enemy_spawn"])                                            # thiscall retn 10h
    c += b"\xA3" + struct.pack("<I", cave + CAVE_RES)                 # resultado = entidade (ou 0)
    c += b"\x6A\x01\x89\xF1\x8B\x06\xFF\x10"                          # origem->dtor(1) (como o jogo)
    c[jz_at - 4:jz_at] = struct.pack("<i", len(c) - jz_at)
    c += b"\x61\x9D"
    blob = bytearray(_cave_long(cave, c))
    blob[CAVE_RES:CAVE_RES + 4] = b"\0\0\0\0"
    return bytes(blob)

def _trap_build(dbg, item):
    """constrói a cave do item da fila, ou devolve None (descartado) se já não estás em jogo."""
    ok, why = _in_level(dbg)
    if not ok:
        log(f"[TRAP] {item[0]} ignored at execution — {why}")
        return None
    b = dbg.build
    if item[0] == "pickup":
        return lambda cave: _cave_pickup(cave, item[1], item[2], b)
    mgr = _enemy_spawner(dbg)
    t = item[1]
    if not mgr or _TRAPS["level"] != dbg.u32(b["level_cur"]):
        log("[TRAP] spawnenemy ignored — the level changed since the capture")
        return None
    sp = _nearest_spawn_point(dbg, mgr, pick=item[2] if len(item) > 2 else 1)
    if not sp:
        log("[TRAP] spawnenemy ignored — no enemy spawn points in this level")
        return None
    log(f"[TRAP] enemy {t['cls']} at spawn point #{sp[0]} ({sp[2]:.1f} u from the player)")
    return lambda cave: _cave_enemy(cave, mgr, t["def"], t["node"], sp[1], sp[0], b)

def _trap_queue(dbg, item, what):
    ok, why = _in_level(dbg)
    if not ok:
        log(f"[TRAP] {what} ignored — {why}")
        return False
    _REMOTE["queue"].append(item)
    log(f"[TRAP] {what} queued — runs on the next game event")
    return True

def cmd_spawnpickup(dbg, defid, count=1, what=None):
    if not dbg.build.get("spawn_pickup"):
        log("[TRAP] pickup spawning unavailable in this build")
        return
    count = max(1, min(int(count), 20))
    return _trap_queue(dbg, ("pickup", defid, count), what or f"pickup {defid:#010x} x{count}")

def cmd_star(dbg, count=1):
    """estrela de level up (item 0x60400020) aos pés do jogador."""
    if dbg.build.get("pickup_star"):
        cmd_spawnpickup(dbg, dbg.build["pickup_star"], count, f"star x{count}")

def cmd_powerup(dbg, arg=None):
    """powerup: sem argumento = um ALEATÓRIO dos powerups do jogo; `list` mostra-os; ou um defId."""
    if not dbg.build.get("pickup_reg"):
        log("[TRAP] pickup registry unavailable in this build")
        return
    defs = _powerup_defs(dbg)
    if not defs:
        log("[TRAP] pickup registry still empty — enter a level first")
        return
    if arg == "list":
        reg = _registry(dbg, dbg.build["pickup_reg"])
        log(f"[TRAP] {len(defs)} powerups: " + ", ".join(
            f"{i:#010x}(item {_hx(dbg.u32(reg[i] + 0x30))})" for i in defs))
        return
    if arg:
        try:
            defid = int(arg, 0)
        except ValueError:
            log(f"[TRAP] invalid defId ({arg}) — e.g.: powerup, powerup list, powerup 0x48100023")
            return
    else:
        import random
        defid = random.choice(defs)
    cmd_spawnpickup(dbg, defid, 1, f"powerup {defid:#010x}")

# Trap_Monsters (Archipelago): MUITOS inimigos de tipos aleatórios DESTE nível, espalhados pelos
# pontos de spawn mais perto do jogador. Fora de um nível = ignorado. Num nível onde ainda não
# nasceu nenhum inimigo (tipos por aprender) fica pendente até ao 1.º inimigo (máx. 60 s, mesmo nível).
TRAP_MONSTERS = 8                  # inimigos por trap
TRAP_PENDING_S = 60

def _fire_monster_trap(dbg, n):
    import random
    types = _TRAPS["types"]
    for _ in range(n):
        _REMOTE["queue"].append(("enemy", random.choice(types), 4))
    log(f"[TRAP] Trap_Monsters: {n} enemies queued ({len(types)} type(s) from this level)")
    _hud("Monster trap!", "warn")

def cmd_trap_monsters(dbg, n=TRAP_MONSTERS):
    if not dbg.build.get("enemy_spawn"):
        log("[TRAP] Trap_Monsters ignored — enemy spawning unavailable in this build")
        return
    ok, why = _in_level(dbg)
    if not ok:
        log(f"[TRAP] Trap_Monsters ignored — {why}")
        return
    lvl = dbg.u32(dbg.build["level_cur"])
    if _TRAPS["level"] != lvl or not _TRAPS["types"]:
        _TRAPS["pending"] = (n, lvl, time.monotonic() + TRAP_PENDING_S)
        log(f"[TRAP] Trap_Monsters: no enemy has spawned in this level yet — "
            f"fires with the first one (up to {TRAP_PENDING_S} s)")
        return
    _fire_monster_trap(dbg, n)

_trap_poll_at = [0.0]

def _poll_inbox_traps(dbg):
    """Em JOGO o inbox normal só é lido pela UI: aqui (1 Hz, do post de eventos) aplicam-se SÓ as
    entradas `trap`; o resto (moedas/mundos/costumes) fica no inbox para o caminho de sempre."""
    now = time.monotonic()
    if now - _trap_poll_at[0] < 1.0:
        return
    _trap_poll_at[0] = now
    data = _json_read(INBOX_PATH, "INBOX") if os.path.exists(INBOX_PATH) else {}
    entries = data.get("entries") if isinstance(data, dict) else None
    if not entries or not any(isinstance(e, dict) and e.get("cmd") in _GAMEPLAY_CMDS for e in entries):
        return
    done = _json_read(INBOX_DONE_PATH, "INBOX")
    done.setdefault("version", 1)
    applied = done.setdefault("applied", [])
    seen = {a.get("uuid") for a in applied}
    rest = []
    for e in entries:
        if not isinstance(e, dict) or e.get("cmd") not in _GAMEPLAY_CMDS:
            rest.append(e)
            continue
        if e.get("uuid") in seen:
            continue
        err = _apply_inbox_entry(dbg, e)
        rec = dict(e, applied_at=_now())
        if err:
            rec["error"] = err
            log(f"[AP] inbox rejected ({e.get('uuid', '?')}): {err}")
        applied.append(rec)
    _json_write(INBOX_DONE_PATH, done)
    _json_write(INBOX_PATH, {"version": 1, "entries": rest})

# --- DeathLink (Archipelago) ---
# Recebido: a ponte escreve {"cmd": "death", "source", "cause", "ts"} no inbox -> "Instant Death" do
# próprio jogo (o jogador renasce normalmente). Só em jogo; fora de um nível, ou se o aviso for velho
# (> DEATHLINK_MAX_AGE_S), é ignorado. Enviado: cada morte do jogador vai para
# data/deathlink_out.jsonl (a ponte lê, envia o Bounce se o slot tiver DeathLink e apaga) — excepto
# a morte que o próprio DeathLink causou (janela DEATHLINK_ECHO_S), para não haver ping-pong.
_GAMEPLAY_CMDS = ("trap", "death", "pickup")   # entradas do inbox aplicadas a meio do nível
DEATHLINK_OUT_PATH = os.path.join(ROOT, "data", "deathlink_out.jsonl")
DEATHLINK_ECHO_S = 10.0
DEATHLINK_MAX_AGE_S = 30.0
DEATHLINK_SEND_GAP_S = 3.0
_DL = {"suppress_until": 0.0, "last_sent": 0.0}

def _deathlink_report():
    now = time.monotonic()
    if now < _DL["suppress_until"]:
        log("[DEATHLINK] this death came from DeathLink — not sent back")
        return
    if now - _DL["last_sent"] < DEATHLINK_SEND_GAP_S:
        return                                   # a mesma morte detectada pelos dois caminhos
    _DL["last_sent"] = now
    try:
        with open(DEATHLINK_OUT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": round(time.time(), 2)}) + "\n")
    except OSError as e:
        log(f"[DEATHLINK] error writing {os.path.basename(DEATHLINK_OUT_PATH)}: {e!r}")

def cmd_deathlink_kill(dbg, source, cause="", ts=None):
    if ts is not None:
        try:
            if time.time() - float(ts) > DEATHLINK_MAX_AGE_S:
                log(f"[DEATHLINK] death from {source} ignored — too old")
                return
        except (TypeError, ValueError):
            pass
    ok, why = _in_level(dbg)
    if not ok:
        log(f"[DEATHLINK] death from {source} ignored — {why}")
        return
    if not dbg.build.get("instant_death"):
        log("[DEATHLINK] death ignored — Instant Death unavailable in this build")
        return
    _REMOTE["queue"].append(("kill", source))
    log(f"[DEATHLINK] {source} died — you die too" + (f" ({cause})" if cause else ""))
    _hud(f"DeathLink: {source} died", "warn")

def cmd_spawnenemy(dbg, arg=None):
    """sem argumento lista os tipos vistos neste nível; `spawnenemy <n>` repete o tipo n."""
    if not dbg.build.get("enemy_spawn"):
        log("[TRAP] enemy spawning unavailable in this build")
        return
    lvl = dbg.u32(dbg.build["level_cur"])
    types = _TRAPS["types"] if _TRAPS["level"] == lvl else []
    if not arg:
        if not types:
            log("[TRAP] no enemy seen spawning in this level yet — wait for them to appear")
        else:
            log("[TRAP] enemy types in this level: " + ", ".join(
                f"#{i + 1} {t['cls']} (def {t['def']:#x})" for i, t in enumerate(types)))
        return
    if arg == "random":                            # trap: um tipo qualquer DESTE nível (sem nomes)
        if not types:
            log("[TRAP] spawnenemy random ignored — no enemies seen spawning in this level yet")
            return
        import random
        arg = str(random.randrange(len(types)) + 1)
    try:
        n = int(arg)
        t = types[n - 1]
        assert n >= 1
    except (ValueError, IndexError, AssertionError):
        log(f"[TRAP] invalid type ({arg}) — `spawnenemy` lists the {len(types)} types of this level")
        return
    _trap_queue(dbg, ("enemy", t), f"enemy #{n} ({t['cls']})")

def cmd_endlevel(dbg):
    """DEBUG/testes: acaba o nível atual pelo comando de debug "End Level" do próprio jogo
    (builds.py end_level) — para amostrar cadeias de níveis sem os jogar. Corre na cave a partir
    do post de eventos (como os diálogos), por isso só dispara em jogo."""
    if not dbg.build.get("end_level"):
        log('[DEBUG] "End Level" unavailable in this build')
        return
    if any(i[0] == "endlevel" for i in _REMOTE["queue"]):
        log("[DEBUG] endlevel already queued")
        return
    _REMOTE["queue"].append(("endlevel",))
    log("[DEBUG] endlevel queued — runs on the next game event")

def cmd_dinheiro(dbg, amount=MONEY_DEFAULT):
    """DEBUG/testes: soma `amount` à carteira (stat 0x60400000) pelo mesmo caminho do
    "Get Rich Quick!" do próprio jogo — só muda o valor e o clamp. Ver docs/COSTUMES.md §5."""
    b = dbg.build
    if not b.get("stat_get"):
        log("[MONEY] wallet addresses unavailable in this build")
        return
    vt = dbg.u32(b["wallet_obj"])
    if not vt or not (0x400000 <= vt < 0x10000000):
        log(f"[MONEY] wallet not initialised yet (vtable={_hx(vt)}) — wait for the menu")
        return
    _REMOTE["queue"].append(("money", int(amount)))
    log(f"[MONEY] +{amount} queued (cap {MONEY_CAP}) — applied on the next UI query "
        f"via A88700/A88650 on [0x{b['wallet_obj']:x}]")

def cmd_estados(dbg):
    ids = set(WORLD_IDS)
    for w in WORLDS.values():
        ids.update(w)                          # mundos + níveis registados
    unlock_items(dbg, snapshot=True, ids=ids)
    livres = [n for n, ids2 in WORLDS.items() if set(ids2) <= UNLOCK_IDS]
    log("[CMD] bypass active on: " + (", ".join(sorted(livres)) or "none")
        + (f" | call queue: {len(_REMOTE['queue'])}" if _REMOTE["queue"] else ""))

def command_loop(dbg):
    for line in sys.stdin:
        try:
            parts = line.split()
            if not parts:
                continue
            cmd = ALIASES.get(parts[0].lower(), parts[0].lower())
            if cmd == "ajuda":
                log("[CMD] " + HELP)
            elif cmd in ("desbloquear", "bloquear"):
                name = parts[1].lower() if len(parts) > 1 else ""
                (cmd_unlock if cmd == "desbloquear" else cmd_lock)(dbg, name)
            elif cmd == "estados":
                cmd_estados(dbg)
            elif cmd == "costumes":
                cmd_costumes(dbg)
            elif cmd == "preco":
                cmd_preco(dbg, parts[1].lower() if len(parts) > 1 else "")
            elif cmd == "preco_mundo":
                cmd_preco_mundo(dbg, parts[1] if len(parts) > 1 else None)
            elif cmd == "dinheiro":
                if len(parts) > 1:
                    try:
                        amount = int(parts[1], 0)
                    except ValueError:
                        log(f"[MONEY] invalid value ({parts[1]}) — e.g.: money 5000 "
                            f"or money (default +{MONEY_DEFAULT})")
                        continue
                else:
                    amount = MONEY_DEFAULT
                cmd_dinheiro(dbg, amount)
            elif cmd == "progress":
                cmd_progress(dbg)
            elif cmd == "endlevel":
                cmd_endlevel(dbg)
            elif cmd in ("star", "estrela"):
                cmd_star(dbg, int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1)
            elif cmd == "powerup":
                cmd_powerup(dbg, parts[1].lower() if len(parts) > 1 else None)
            elif cmd == "spawnpickup":
                if len(parts) < 2:
                    log("[TRAP] usage: spawnpickup <defId> [n] — e.g.: spawnpickup 0x48100058")
                else:
                    cmd_spawnpickup(dbg, int(parts[1], 0),
                                    int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1)
            elif cmd == "spawnenemy":
                cmd_spawnenemy(dbg, parts[1] if len(parts) > 1 else None)
            elif cmd == "trap":          # TESTE: o mesmo que receber Trap_Monsters do Archipelago
                cmd_trap_monsters(dbg)
            elif cmd == "die":           # TESTE: o mesmo que receber um DeathLink (não é reenviado)
                cmd_deathlink_kill(dbg, "console test")
            elif cmd == "ola":
                cmd_ola(dbg, pause=len(parts) > 1 and parts[1].lower() in ("pause", "pausa"))
            elif cmd == "aviso":         # TESTE do overlay: aviso [check|item|warn|other|player] <texto>
                import overlay
                kind = parts[1].lower() if len(parts) > 2 and parts[1].lower() in overlay.COLORS else "info"
                text = " ".join(parts[2:] if kind != "info" or (len(parts) > 2 and parts[1].lower() == "info")
                                else parts[1:]) or "Test notice"
                _hud(text, kind)
                log(f"[NOTICE] ({kind}) {text}"
                    + ("" if _HUD.get("hwnd") else " — game window not found yet"))
            else:
                log(f"[CMD] unknown command ({parts[0]}) — {HELP}")
        except Exception as e:      # a consola não deve morrer com o jogo
            log(f"[CMD] error: {e!r}")

def install(dbg):
    _HUD["dbg"] = dbg               # overlay de avisos (só lê dbg.hwnd)
    b = dbg.build
    # callbacks only observe: return False so the original code runs
    for addr in (b["event_post"], b["event_send"]):
        dbg.add_bp(addr, lambda d, c: on_event(d, c) or False)
    if TRACK_STATS:
        dbg.add_bp(b["stat_add"], lambda d, c: on_player_stat(d, c) or False)
    # investigação de desbloqueio de mundos (endereços por build em builds.py)
    for key, cb in (("content_name", on_content_name),
                    ("selection_query", on_selection_query),
                    ("set_content_locked", on_set_content_locked),
                    ("content_setter", on_content_setter),     # funil de escrita directa (bloqueio)
                    ("scenary_end", on_scenary_end),           # sensor de fim de cenário (checks)
                    ("afford_check", on_afford_check),         # gate de compra: pode-comprar? (loja)
                    ("afford_check_widget", on_afford_check),  #   + widget genérico
                    ("costume_menu_sel", on_costume_menu),     # menu de fantasias: costume destacado
                    ("purchase_gate", on_purchase_commit),     # gate de compra: antes do débito
                    ("world_purchase_gate", on_world_purchase)):  # gate de compra de MUNDOS
        if b.get(key):
            dbg.add_bp(b[key], lambda d, c, f=cb: f(d, c) or False)
    if b.get("enemy_spawn"):                       # traps: aprende os tipos de inimigo do nível
        dbg.add_bp(b["enemy_spawn"], lambda d, c: on_enemy_spawn(d, c) or False)
    for addr in b.get("lock_check_sites", ()):     # leituras diretas do cadeado pela UI
        dbg.add_bp(addr, lambda d, c: on_lock_check(d, c) or False)
    if FORCE_UNLOCK and b.get("unlock_master_byte"):
        # byte mestre: se != 0, GetContentLockedState devolve logo 0 (TUDO desbloqueado).
        # No desbloqueio seletivo não se escreve — senão ficava tudo livre.
        dbg.write(b["unlock_master_byte"], b"\x01")
        dbg.log(f"[UNLOCK] master byte {b['unlock_master_byte']:#x} = 1")
    elif not FORCE_UNLOCK:
        restore_unlocks(dbg)   # data/save.json — mundos desbloqueados por comando (p/ Archipelago)
    log("hooks installed (events" + (" + stats)" if TRACK_STATS else "; stats off)"))

if __name__ == "__main__":
    # DU_WINDOWED=0 (runs\fullscreen_*.bat) => nao forcar janela: o jogo usa o modo proprio (fullscreen)
    # DU_WINDOWED=borderless => "fullscreen" sem bordas (janela do tamanho do ecrã): o overlay funciona
    mode = os.environ.get("DU_WINDOWED", "1").lower()
    borderless = mode in ("borderless", "2")
    windowed = borderless or mode not in ("0", "false", "no")
    d = Debugger(cores=4, windowed=windowed, log=log, borderless=borderless)
    d.on_game_ready = install
    d.launch()
    threading.Thread(target=command_loop, args=(d,), daemon=True).start()
    threading.Thread(target=_ap_messages_loop, daemon=True, name="ap-messages").start()
    log("[CMD] command console active — type 'help' to list the commands")
    d.run()
