"""Ponte Disney Universe <-> servidor Archipelago (beta).

Corre ALÉM do jogo (e do mod), do repo:
    python ap\\bridge.py [ws://127.0.0.1:38581] [Slot] [password]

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
BRIDGE_LOG = os.path.join(DATA, "bridge.log")
SESSION_PATH = os.path.join(DATA, "ap_session.json")   # a que sala/seed pertencem os dados acima
ARCHIVE_DIR = os.path.join(DATA, "archive")             # dados de sessoes anteriores (nunca apagados)
# ficheiros que pertencem a UMA sessao AP (seed + slot) -> estado vazio quando se muda de sessao
SESSION_FILES = {
    CHECKS_PATH: {"version": 1, "checks": {}},
    COLLECT_PATH: {"version": 1},
    INBOX_PATH: {"version": 1, "entries": []},
    INBOX_DONE_PATH: {"version": 1, "applied": []},
}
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


def log(msg):
    line = f"{_stamp()} [PONTE] {msg}"
    print(line, flush=True)
    try:
        with open(BRIDGE_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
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


def local_checks():
    """Ids das locations ja obtidas no mod (checks.json + frascos com obtido_em)."""
    ids = set()
    for name in _load(CHECKS_PATH).get("checks", {}):
        lid = NAME_TO_ID.get(name)
        if lid is not None:
            ids.add(lid)
        else:
            log(f"AVISO: check '{name}' nao existe nas locations do AP (ignorada)")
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
    return dest


def ensure_session(seed_name, slot, server_checked):
    """Liga os dados locais a (seed, slot). Sessao diferente -> arquiva e comeca do zero.

    Devolve True se os dados locais podem ser usados (enviar checks) nesta sessao.
    """
    if not seed_name:
        log("AVISO: o servidor nao enviou seed_name — nao consigo confirmar a sessao; "
            "checks locais NAO enviados")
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
            log(f"sessao marcada: seed {seed_name} / slot '{slot}' (dados locais ja coincidem)")
        else:
            why = (f"seed {old.get('seed_name')} / slot '{old.get('slot')}'" if old
                   else "sessao desconhecida (dados de antes desta versao da ponte)")
            dest = archive_session_data(old)
            log(f"NOVA SESSAO AP (seed {seed_name} / slot '{slot}') — os dados locais eram de "
                f"{why}: {len(local)} check(s) NAO enviados para esta sala; guardados em "
                f"{os.path.relpath(dest, ROOT)}")
    else:
        log(f"sessao marcada: seed {seed_name} / slot '{slot}'")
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
        log(f"AVISO: item {item_id} desconhecido (ignorado)")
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
        self.goal_sent = False
        self.connected = False
        self.seed_name = ""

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
                raise RuntimeError(f"ligacao recusada: {', '.join(p.get('errors', []))}")
            elif cmd == "Connected":
                self.checked = set(p.get("checked_locations", []))
                # ANTES de qualquer envio: os dados locais sao desta sala? (senao arquiva)
                self.connected = ensure_session(self.seed_name, self.slot, self.checked)
                sd = p.get("slot_data") or {}
                self.goal = int(sd.get("goal", 0))
                await self.send({"cmd": "StatusUpdate", "status": CLIENT_READY})
                if not self.connected:
                    continue
                log(f"ligado como '{self.slot}' (slot {p.get('slot')}) — meta "
                    f"{'all_worlds' if self.goal == 0 else 'all_checks'}; "
                    f"{len(self.checked)}/{TOTAL_LOCATIONS} ja feitos")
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
                    log(f"{n} item(ns) recebido(s) -> data/inbox.json: "
                        + ", ".join(e["item"] for e in entries))
                await self.check_goal()
            elif cmd in ("PrintJSON", "LocationInfo", "Bounce", "Retrieved"):
                pass

    async def flush_checks(self):
        if not self.connected:
            return
        news = sorted(local_checks() - self.checked - self.sent)
        if not news:
            return
        await self.send({"cmd": "LocationChecks", "locations": news})
        self.sent.update(news)
        names = [n for n, i in NAME_TO_ID.items() if i in set(news)]
        log(f"{len(news)} check(s) enviada(s): " + ", ".join(sorted(names)[:5])
            + (" ..." if len(names) > 5 else ""))
        await self.check_goal()

    async def check_goal(self):
        if self.goal_sent:
            return
        done = None
        if self.goal == 0:
            done = len(self.received_worlds) >= 6
        else:
            done = len(self.checked | self.sent) >= TOTAL_LOCATIONS
        if done:
            await self.send({"cmd": "StatusUpdate", "status": CLIENT_GOAL})
            self.goal_sent = True
            log("META CUMPRIDA — StatusUpdate(CLIENT_GOAL) enviado")


async def run(uri, slot, password):
    import websockets
    while True:
        try:
            async with websockets.connect(uri, max_size=None) as ws:
                log(f"a ligar a {uri} ...")
                b = Bridge(ws, slot, password)
                last_poll = 0.0
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        if time.monotonic() - last_poll >= 1.0:
                            last_poll = time.monotonic()
                            await b.flush_checks()
                        continue
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        data = [data]
                    await b.handle(data)
        except (OSError, RuntimeError) as e:
            log(f"ligacao caiu ({e}) — a repetir em 5 s")
        except Exception as e:                        # nunca morrer por um pacote estranho
            log(f"erro: {type(e).__name__}: {e} — a repetir em 5 s")
        await asyncio.sleep(5)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    uri = argv[0] if len(argv) > 0 else DEFAULT_URI
    slot = argv[1] if len(argv) > 1 else "BetaTester"
    password = argv[2] if len(argv) > 2 else ""
    log(f"ponte Disney Universe — {TOTAL_LOCATIONS} locations, destino {uri}")
    try:
        asyncio.run(run(uri, slot, password))
    except KeyboardInterrupt:
        log("ponte terminada")


if __name__ == "__main__":
    main()
