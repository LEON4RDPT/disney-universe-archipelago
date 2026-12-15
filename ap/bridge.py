"""Ponte Disney Universe <-> servidor Archipelago (beta).

Corre ALÉM do jogo (e do mod), do repo:
    python ap\\bridge.py [host:port | ws://host:port | wss://host:port] [Slot] [password]
    (sem ws:// nem wss://: tenta wss:// primeiro e depois ws://, como o cliente oficial)

Interface por ficheiros (a mesma da beta — o mod não muda):
    data/checks.json + data/collectables.json  ->  LocationChecks (envia checks ao servidor)
    ReceivedItems (servidor)                   ->  data/inbox.json (o mod aplica: mundo/costume/coins)
    meta                                        ->  StatusUpdate CLIENT_GOAL quando a meta cumpre

Protocolo: docs/network protocol.md (RoomInfo -> Connect -> Connected; dupes de LocationChecks
não causam problemas; uuid das entradas = <seed>:ri<indice> é estável entre reconexões — o mod deduplica).

Sessão: data/ap_session.json guarda a seed+slot a que os dados locais pertencem. Ao ligar a uma
sala diferente (outra seed/slot), os ficheiros acima são COPIADOS para data/archive/ e esvaziados
antes de se enviar o que quer que seja — os checks de uma sala nunca vão parar a outra.
"""
import asyncio
import json
import os
import random
import re
import sys
import time
import uuid as uuidlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "client"))
import events  # noqa: E402  (só constantes/builders — fonte única com o mod)

DATA = os.path.join(ROOT, "data")
CHECKS_PATH = os.path.join(DATA, "checks.json")
COLLECT_PATH = os.path.join(DATA, "collectables.json")
INBOX_PATH = os.path.join(DATA, "inbox.json")
INBOX_DONE_PATH = os.path.join(DATA, "inbox.applied.json")
BRIDGE_LOG = os.path.join(events.LOG_DIR, "bridge.txt")   # logs/<data_hora>/ — 1 por execução
SESSION_PATH = os.path.join(DATA, "ap_session.json")   # a que sala/seed pertencem os dados acima
ARCHIVE_DIR = os.path.join(DATA, "archive")             # dados de sessoes anteriores (nunca apagados)
# ficheiros que pertencem a UMA sessao AP (seed + slot) -> estado vazio quando se muda de sessao
SESSION_FILES = {
    CHECKS_PATH: {"version": 1, "checks": {}},
    COLLECT_PATH: {"version": 1},
    INBOX_PATH: {"version": 1, "entries": []},
    INBOX_DONE_PATH: {"version": 1, "applied": []},
}
# save do mod: os desbloqueios (mundos/costumes) sao da sessao; o resto (world_price...) fica
SAVE_PATH = os.path.join(DATA, "save.json")
AP_DATA = os.path.join(ROOT, "apworld", "disneyuniverse", "data")

GAME = "Disney Universe"
AP_VERSION = {"major": 0, "minor": 6, "build": 9, "class": "Version"}
CLIENT_READY, CLIENT_GOAL = 10, 30
DEFAULT_URI = "ws://127.0.0.1:38581"


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _stamp():
    return time.strftime("%H:%M:%S")


# runs\*_archipelago_logs.bat (DU_CONSOLE=checks): a consola só mostra as mensagens do
# Archipelago (PrintJSON, como o cliente normal) e os avisos (alert=True); o bridge.txt grava tudo
QUIET = os.environ.get("DU_CONSOLE", "") == "checks"
DEATHLINK_OUT_PATH = os.path.join(DATA, "deathlink_out.jsonl")  # <- mortes do jogador (events.py escreve)
AP_MESSAGES_PATH = os.path.join(DATA, "ap_messages.jsonl")   # -> overlay do jogo (events.py lê)


def _bridge_log_write(line):
    try:
        os.makedirs(os.path.dirname(BRIDGE_LOG), exist_ok=True)
        with open(BRIDGE_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def log(msg, alert=False):
    line = f"{_stamp()} [BRIDGE] {msg}"
    if alert or not QUIET:
        print(line, flush=True)
    _bridge_log_write(line)


def ap_print(text):
    """Mensagem do servidor (PrintJSON já em texto) — sempre na consola, em qualquer modo."""
    line = f"{_stamp()} {text}"
    print(line, flush=True)
    _bridge_log_write(line)


def to_game(text, kind="info"):
    """Mostra `text` no overlay do jogo (o mod lê data/ap_messages.jsonl)."""
    try:
        with open(AP_MESSAGES_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps({"text": text, "kind": kind, "ts": round(time.time(), 2)},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass


LOC = _load(os.path.join(AP_DATA, "locations.json")).get("locations", [])
ITEMS = _load(os.path.join(AP_DATA, "items.json")).get("items", [])
NAME_TO_ID = {e["name"]: e["id"] for e in LOC}
ID_TO_ITEM = {e["id"]: e for e in ITEMS}
# token do AP -> chave do mundo no collectables.json (wall-e, piratas, ...) via eventos do mod
TOKEN_TO_JSON_KEY = {tok: events.CHECK_WORLD_KEY.get(pt, pt)
                     for pt, tok in events.WORLD_TOKEN.items()}
JSON_KEY_TO_TOKEN = {v: k for k, v in TOKEN_TO_JSON_KEY.items()}
JAR_TO_ID = {(e["world"], e["scen"], e["level"], e["jar"]): e["id"]
             for e in LOC if e["kind"] == "jar"}
TOTAL_LOCATIONS = len(LOC)
WORLD_ITEM_IDS = {e["id"] for e in ITEMS if e["kind"] == "world"}


AP_CHECKED_PATH = os.path.join(DATA, "ap_checked.json")   # p/ o mod: páginas de progresso no menu


def write_server_checked(ids):
    """Nomes das locations já marcadas no servidor -> data/ap_checked.json (lido pelo mod)."""
    names = sorted(n for n, i in NAME_TO_ID.items() if i in ids)
    _write_json(AP_CHECKED_PATH, {"version": 1, "checked_names": names,
                                  "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})


def local_checks():
    """Ids das locations ja obtidas no mod (checks.json + frascos com obtido_em)."""
    ids = set()
    for name in _load(CHECKS_PATH).get("checks", {}):
        lid = NAME_TO_ID.get(name)
        if lid is not None:
            ids.add(lid)
        else:
            log(f"WARNING: check '{name}' is not an AP location (ignored)")
    cj = _load(COLLECT_PATH)
    jars = cj.get("collectables", cj) if isinstance(cj, dict) else {}
    for key, meta in jars.items():
        if not isinstance(meta, dict) or not meta.get("obtido_em"):
            continue                                   # so frascos realmente obtidos
        parts = key.split(".")
        if len(parts) != 4:
            continue
        world_key, scen_s, level_s, jar_s = parts
        token = JSON_KEY_TO_TOKEN.get(world_key)
        if token is None:
            continue
        try:
            scen = int(scen_s.replace("scenary", ""))
            level = int(level_s.replace("level", ""))
            jar = int(jar_s.replace("colectable", ""))
        except ValueError:
            continue
        lid = JAR_TO_ID.get((token, scen, level, jar))
        if lid is not None:
            ids.add(lid)
    return ids


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _has_session_data():
    """Ha progresso local (checks, frascos ou itens aplicados) de alguma sessao?"""
    if _load(CHECKS_PATH).get("checks") or _load(INBOX_DONE_PATH).get("applied"):
        return True
    if any(_load(SAVE_PATH).get("unlocked", {}).values()):   # mundos/costumes desbloqueados
        return True
    return any(isinstance(v, dict) for v in _load(COLLECT_PATH).values())


def archive_session_data(old):
    """Guarda os ficheiros da sessao antiga em data/archive/<ts>_<seed>/ e deixa-os vazios.

    NAO apaga nada: os checks ja enviados ficam no servidor da sala antiga e uma copia local fica
    no arquivo (para repor: copiar os ficheiros de volta para data/ com o jogo e a ponte fechados).
    """
    tag = "".join(c if c.isalnum() or c in "-_" else "_"
                  for c in str((old or {}).get("seed_name") or "sem_sessao"))[:40]
    dest = os.path.join(ARCHIVE_DIR, f"{time.strftime('%Y%m%d_%H%M%S')}_{tag}")
    os.makedirs(dest, exist_ok=True)
    if old:
        _write_json(os.path.join(dest, "ap_session.json"), old)
    for path, empty in SESSION_FILES.items():
        if os.path.exists(path):
            with open(path, "rb") as src, open(os.path.join(dest, os.path.basename(path)), "wb") as dst:
                dst.write(src.read())                   # copia primeiro; so depois esvazia
        _write_json(path, empty)
    save = _load(SAVE_PATH)
    if save.get("unlocked"):                            # desbloqueios da sala antiga -> arquivo
        _write_json(os.path.join(dest, "save.json"), save)
        save["unlocked"] = {}                           # os itens desta sala voltam pelo servidor
        _write_json(SAVE_PATH, save)
    return dest


def ensure_session(seed_name, slot, server_checked):
    """Liga os dados locais a (seed, slot). Sessao diferente -> arquiva e comeca do zero.

    Devolve True se os dados locais podem ser usados (enviar checks) nesta sessao.
    """
    if not seed_name:
        log("WARNING: the server did not send seed_name — cannot confirm the session; "
            "local checks NOT sent", alert=True)
        return False
    cur = {"seed_name": seed_name, "slot": slot}
    old = _load(SESSION_PATH) or None
    if old and old.get("seed_name") == seed_name and old.get("slot") == slot:
        return True                                     # mesma sala: tudo normal
    if _has_session_data():
        local = local_checks()
        if old is None and local <= set(server_checked):
            # 1a. vez com esta versao da ponte e os checks locais ja estao todos nesta sala:
            # os dados sao desta sessao -> so marca a sessao, nao mexe em nada
            log(f"session recorded: seed {seed_name} / slot '{slot}' (local data already matches)")
        else:
            why = (f"seed {old.get('seed_name')} / slot '{old.get('slot')}'" if old
                   else "unknown session (data from before this bridge version)")
            dest = archive_session_data(old)
            log(f"NEW AP SESSION (seed {seed_name} / slot '{slot}') — local data belonged to "
                f"{why}: {len(local)} check(s) NOT sent to this room; saved in "
                f"{os.path.relpath(dest, ROOT)}", alert=True)
    else:
        log(f"session recorded: seed {seed_name} / slot '{slot}'")
    _write_json(SESSION_PATH, dict(cur, bound_at=time.strftime("%Y-%m-%dT%H:%M:%S")))
    return True


def item_to_entry(abs_index, item_id, seed_name=""):
    """ReceivedItems -> entrada do inbox do mod (None = nada a aplicar, ex.: Nada).

    uuid = <seed>:ri<indice>: estavel entre reconexoes da MESMA sala, mas diferente entre salas
    (antes era so ri<indice>, e os ri0.. ja aplicados numa sala bloqueavam os itens da seguinte).
    """
    uid = f"{seed_name}:ri{abs_index}" if seed_name else f"ri{abs_index}"
    meta = ID_TO_ITEM.get(item_id)
    if meta is None:
        log(f"WARNING: unknown item {item_id} (ignored)", alert=True)
        return None
    kind = meta["kind"]
    if kind == "world":
        return {"uuid": uid, "cmd": "world", "name": meta["param"],
                "item": meta["name"]}
    if kind == "costume":
        return {"uuid": uid, "cmd": "costume", "name": meta["param"],
                "item": meta["name"]}
    if kind == "coins":
        qty = meta.get("qty")
        if qty is None:
            lo, hi = meta.get("random", [100, 2500])
            qty = random.randint(lo, hi)
        return {"uuid": uid, "cmd": "coins", "qty": qty, "item": meta["name"]}
    if kind == "pickup":                    # estrela / powerup: o mod espera por um nivel
        return {"uuid": uid, "cmd": "pickup", "name": meta["param"], "item": meta["name"]}
    if kind == "trap":                      # o mod ignora-o se nao estiveres num nivel
        return {"uuid": uid, "cmd": "trap", "name": meta["param"], "item": meta["name"]}
    return None


def append_inbox(entries):
    """Junta entradas ao data/inbox.json (uuid ja aplicado ou ja presente nunca repete)."""
    if not entries:
        return 0
    inbox = _load(INBOX_PATH)
    if not isinstance(inbox, dict):
        inbox = {"version": 1, "entries": []}
    have = inbox.setdefault("entries", [])
    applied = {a.get("uuid") for a in _load(INBOX_DONE_PATH).get("applied", [])}
    known = {e.get("uuid") for e in have if isinstance(e, dict)}
    fresh = [e for e in entries if e["uuid"] not in applied and e["uuid"] not in known]
    if not fresh:
        return 0
    have.extend(fresh)
    tmp = INBOX_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(inbox, f, indent=2, ensure_ascii=False)
    os.replace(tmp, INBOX_PATH)
    return len(fresh)


class Bridge:
    def __init__(self, ws, slot, password=""):
        self.ws = ws
        self.slot = slot
        self.password = password
        self.checked = set()          # o servidor ja sabe
        self.sent = set()             # ja enviamos
        self.received_worlds = set()  # tokens de mundo recebidos (meta all_worlds)
        self.goal = 0
        self.goal_locations = None    # set de ids (seeds novas) ou None (seeds antigas: `goal`)
        self.goal_sent = False
        self.death_link = False       # slot_data death_link (opcao do yaml)
        self.connected = False
        self.seed_name = ""
        # para pôr as PrintJSON em texto ("X sent Y to Z (local)") como o cliente normal do AP
        self.my_slot = None
        self.team = 0
        self.players = {}             # (team, slot) -> alias
        self.slot_game = {}           # slot -> jogo
        self.item_names = {GAME: {e["id"]: e["name"] for e in ITEMS}}       # jogo -> {id: nome}
        self.loc_names = {GAME: {e["id"]: e["name"] for e in LOC}}
        self.dp_pending = False       # à espera do DataPackage: as PrintJSON ficam em fila
        self.pending_prints = []

    async def send(self, packet):
        await self.ws.send(json.dumps([packet]))

    async def on_connect(self):
        await self.send({
            "cmd": "Connect",
            "password": self.password,
            "game": GAME,
            "name": self.slot,
            "uuid": str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, f"disneyuniverse:{self.slot}")),
            "version": AP_VERSION,
            "items_handling": 0b111,   # outros mundos + proprio + start inventory
            "tags": [],
            "slot_data": True,
        })

    async def handle(self, packets):
        for p in packets:
            cmd = p.get("cmd")
            if cmd == "RoomInfo":
                self.seed_name = str(p.get("seed_name") or "")
                await self.on_connect()
            elif cmd == "ConnectionRefused":
                raise RuntimeError(f"connection refused: {', '.join(p.get('errors', []))}")
            elif cmd == "Connected":
                self.my_slot = p.get("slot")
                self.team = p.get("team", 0)
                await self.on_players(p)
                self.checked = set(p.get("checked_locations", []))
                # ANTES de qualquer envio: os dados locais sao desta sala? (senao arquiva)
                self.connected = ensure_session(self.seed_name, self.slot, self.checked)
                sd = p.get("slot_data") or {}
                self.goal = int(sd.get("goal", 0))
                # seeds novas: lista explícita dos checks da meta (secondTry [+ costumes])
                gl = sd.get("goal_locations")
                self.goal_locations = set(gl) if gl is not None else None
                self.death_link = bool(sd.get("death_link"))
                if self.death_link:
                    await self.send({"cmd": "ConnectUpdate", "tags": ["DeathLink"]})
                    log("DeathLink on — your deaths are shared with the other DeathLink players")
                _drain_deathlink_out()           # mortes de antes de ligar nao contam
                await self.send({"cmd": "StatusUpdate", "status": CLIENT_READY})
                if not self.connected:
                    continue
                log(f"connected as '{self.slot}' (slot {p.get('slot')}) — goal "
                    f"{self.goal_desc(sd)}; "
                    f"{len(self.checked)}/{TOTAL_LOCATIONS} already done", alert=True)
                to_game(f"Archipelago: connected as {self.slot}", "item")
                write_server_checked(self.checked)
                _conn_warned[0] = False
                await self.flush_checks()
            elif cmd == "ReceivedItems":
                entries = []
                for i, it in enumerate(p.get("items", [])):
                    entry = item_to_entry(p["index"] + i, it["item"], self.seed_name)
                    if entry is None:
                        continue
                    entries.append(entry)
                    if entry["cmd"] == "world":
                        self.received_worlds.add(entry["name"])
                n = append_inbox(entries)
                if n:
                    log(f"{n} item(s) received -> data/inbox.json: "
                        + ", ".join(e["item"] for e in entries))
                await self.check_goal()
            elif cmd == "Bounced":
                await self.on_bounced(p)
            elif cmd == "RoomUpdate":
                if "players" in p:
                    await self.on_players(p)
                if p.get("checked_locations") and self.connected:
                    self.checked.update(p["checked_locations"])
                    write_server_checked(self.checked | self.sent)
            elif cmd == "DataPackage":
                for game, pkg in ((p.get("data") or {}).get("games") or {}).items():
                    self.item_names[game] = {v: k for k, v in
                                             (pkg.get("item_name_to_id") or {}).items()}
                    self.loc_names[game] = {v: k for k, v in
                                            (pkg.get("location_name_to_id") or {}).items()}
                self.dp_pending = False
                for q in self.pending_prints:
                    self.on_print(q)
                self.pending_prints = []
            elif cmd == "PrintJSON":
                if self.dp_pending:
                    self.pending_prints.append(p)
                else:
                    self.on_print(p)
            elif cmd in ("LocationInfo", "Bounce", "Retrieved"):
                pass

    async def on_players(self, p):
        """Connected/RoomUpdate: nomes dos jogadores + jogos; pede os nomes de itens/locais."""
        for pl in p.get("players") or []:
            self.players[(pl.get("team", 0), pl.get("slot"))] = pl.get("alias") or pl.get("name")
        for slot, info in (p.get("slot_info") or {}).items():
            try:
                self.slot_game[int(slot)] = info.get("game")
            except (TypeError, ValueError):
                pass
        missing = sorted({g for g in self.slot_game.values()
                          if g and g not in self.item_names})
        if missing and not self.dp_pending:
            self.dp_pending = True
            await self.send({"cmd": "GetDataPackage", "games": missing})

    def _name(self, part):
        t, txt = part.get("type", "text"), str(part.get("text", ""))
        try:
            if t == "player_id":
                return self.players.get((self.team, int(txt)), f"Player {txt}")
            if t in ("item_id", "location_id"):
                game = self.slot_game.get(part.get("player"))
                names = (self.item_names if t == "item_id" else self.loc_names).get(game, {})
                return names.get(int(txt), f"{'Item' if t == 'item_id' else 'Location'} {txt}")
        except (TypeError, ValueError):
            pass
        return txt

    def on_print(self, p):
        """PrintJSON -> texto na consola; os que me dizem respeito também no overlay do jogo."""
        text = "".join(self._name(part) for part in p.get("data") or []).strip()
        if not text:
            return
        ap_print(text)
        kind = p.get("type")
        if kind in ("ItemSend", "ItemCheat", "Hint"):
            receiver = p.get("receiving")
            sender = (p.get("item") or {}).get("player")
            if receiver == self.my_slot:
                to_game(text, "item")           # recebi (verde)
            elif sender == self.my_slot:
                to_game(text, "check")          # enviei (amarelo)
            elif kind != "Hint":
                to_game(text, "other")          # checks entre outros jogadores (azul)
        elif kind in ("Join", "Part"):
            # entrou / saiu da sala (roxo); no overlay sem a cauda "Client(0.6.9), [tags]."
            to_game(re.sub(r"\s*Client\([^)]*\).*$", "", text), "player")
        elif kind in ("Goal", "Release", "Collect"):
            # meta / release / collect: a minha = branco; a dos outros = anúncio (roxo)
            to_game(text, "info" if p.get("slot") == self.my_slot else "player")
        elif kind == "Countdown":
            to_game(text, "info")

    async def on_bounced(self, p):
        """DeathLink recebido -> inbox {"cmd": "death"} (o mod so mata se estiveres num nivel)."""
        if not self.death_link or "DeathLink" not in (p.get("tags") or []):
            return
        d = p.get("data") or {}
        source = str(d.get("source") or "?")
        if source == self.slot:                  # o nosso proprio Bounce a voltar
            return
        cause = str(d.get("cause") or "")
        ts = d.get("time") or time.time()
        log(f"DeathLink from {source}" + (f": {cause}" if cause else ""), alert=True)
        append_inbox([{"uuid": f"deathlink:{source}:{ts}", "cmd": "death", "source": source,
                       "cause": cause, "ts": time.time(), "item": "DeathLink"}])

    async def flush_deaths(self):
        """Mortes do jogador (data/deathlink_out.jsonl) -> Bounce DeathLink."""
        for ts in _drain_deathlink_out():
            if not self.death_link or time.time() - ts > 30:
                continue
            await self.send({"cmd": "Bounce", "tags": ["DeathLink"],
                             "data": {"time": ts, "source": self.slot,
                                      "cause": f"{self.slot} died in Disney Universe."}})
            log("DeathLink sent — you died", alert=True)

    async def flush_checks(self):
        if not self.connected:
            return
        news = sorted(local_checks() - self.checked - self.sent)
        if not news:
            return
        await self.send({"cmd": "LocationChecks", "locations": news})
        self.sent.update(news)
        write_server_checked(self.checked | self.sent)
        names = [n for n, i in NAME_TO_ID.items() if i in set(news)]
        log(f"{len(news)} check(s) sent: " + ", ".join(sorted(names)[:5])
            + (" ..." if len(names) > 5 else ""))
        await self.check_goal()

    def goal_desc(self, sd):
        if self.goal_locations is not None:
            return (f"second try everywhere{' + costumes' if sd.get('costumes_in_goal') else ''}"
                    f" ({len(self.goal_locations)} checks)")
        return 'all_worlds' if self.goal == 0 else 'all_checks'

    async def check_goal(self):
        if self.goal_sent:
            return
        done = None
        if self.goal_locations is not None:
            done = self.goal_locations <= (self.checked | self.sent)
        elif self.goal == 0:
            done = len(self.received_worlds) >= 6
        else:
            done = len(self.checked | self.sent) >= TOTAL_LOCATIONS
        if done:
            await self.send({"cmd": "StatusUpdate", "status": CLIENT_GOAL})
            self.goal_sent = True
            log("GOAL COMPLETE — StatusUpdate(CLIENT_GOAL) sent", alert=True)
            to_game("Archipelago: goal complete!", "item")


def uri_candidates(uri):
    """Endereço -> lista de URIs a tentar. Com esquema (ws:// ou wss://) usa-se tal e qual;
    sem esquema tenta-se wss:// primeiro (salas do archipelago.gg) e depois ws:// (servidor
    local), como o cliente oficial do Archipelago."""
    uri = uri.strip()
    if "://" in uri:
        return [uri]
    return ["wss://" + uri, "ws://" + uri]


async def _open_ws(websockets, candidates):
    """Abre o 1.º URI que aceitar a ligação; se todos falharem sobe o último erro."""
    last = None
    for i, target in enumerate(candidates):
        try:
            return await websockets.connect(target, max_size=None), target
        except Exception as e:                        # SSL recusado, handshake, OSError...
            last = e
            if i + 1 < len(candidates):
                log(f"{target} failed ({type(e).__name__}: {e}) — trying {candidates[i + 1]}")
    raise last


async def run(uri, slot, password):
    import websockets
    candidates = uri_candidates(uri)
    while True:
        try:
            ws, target = await _open_ws(websockets, candidates)
            candidates = [target]                     # esquema que funcionou: usado nas reconexões
            try:                                      # (o protocolo legacy não tem async with)
                log(f"connecting to {target} ...")
                b = Bridge(ws, slot, password)
                last_poll = 0.0
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        if time.monotonic() - last_poll >= 1.0:
                            last_poll = time.monotonic()
                            await b.flush_checks()
                            if b.connected:
                                await b.flush_deaths()
                        continue
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        data = [data]
                    await b.handle(data)
            finally:
                await ws.close()
        except (OSError, RuntimeError) as e:
            log(f"connection lost ({e}) — retrying in 5 s", alert=True)
            _game_conn_failed(e)
        except Exception as e:                        # nunca morrer por um pacote estranho
            log(f"error: {type(e).__name__}: {e} — retrying in 5 s", alert=True)
            _game_conn_failed(e)
        await asyncio.sleep(5)


def _drain_deathlink_out():
    """Le e apaga data/deathlink_out.jsonl (rename primeiro: o mod pode estar a escrever)."""
    if not os.path.exists(DEATHLINK_OUT_PATH):
        return []
    tmp = DEATHLINK_OUT_PATH + ".reading"
    try:
        os.replace(DEATHLINK_OUT_PATH, tmp)
        with open(tmp, encoding="utf-8") as f:
            lines = f.read().splitlines()
        os.remove(tmp)
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(float(json.loads(ln)["ts"]))
        except (ValueError, KeyError, TypeError):
            pass
    return out


_conn_warned = [False]   # overlay: 1 aviso por queda (a consola repete a cada tentativa)


def _game_conn_failed(e):
    if not _conn_warned[0]:
        _conn_warned[0] = True
        what = "connection refused" if isinstance(e, RuntimeError) else "can't reach server"
        to_game(f"Archipelago: {what} — retrying...", "warn")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    uri = argv[0] if len(argv) > 0 else DEFAULT_URI
    slot = argv[1] if len(argv) > 1 else "BetaTester"
    password = argv[2] if len(argv) > 2 else ""
    log(f"Disney Universe bridge — {TOTAL_LOCATIONS} locations, target {uri}", alert=True)
    try:                                              # overlay: so mensagens desta sessao
        open(AP_MESSAGES_PATH, "w", encoding="utf-8").close()
    except OSError:
        pass
    try:
        asyncio.run(run(uri, slot, password))
    except KeyboardInterrupt:
        log("bridge stopped")


if __name__ == "__main__":
    main()
