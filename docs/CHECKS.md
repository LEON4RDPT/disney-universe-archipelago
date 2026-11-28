# Disney Universe — CHECKS do Archipelago (níveis e costumes)

> Decisão do utilizador (2026-11-10): convenção de nomes e estrutura das location checks.
> Sinais/estados: [COSTUMES.md](COSTUMES.md) (costumes, compras, nível de costume),
> [DESBLOQUEIO_MUNDOS.md](DESBLOQUEIO_MUNDOS.md) (mundos), [NOTES.md](../NOTES.md) (eventos).

---

## 1. Checks de NÍVEIS de mundo (esquema do utilizador)

**1 mundo = 3 cenários; 1 cenário = 3 níveis → 9 níveis por mundo (54 níveis no total).**
Cada nível passado dá **exactamente 2 checks** — e só pode ser dado **2 vezes**:

```
Check_<Mundo>_Scenary<N>_Level<N>_firstTry     # 1.ª vez que passas o nível
Check_<Mundo>_Scenary<N>_Level<N>_secondTry    # 2.ª vez (limite — depois já não dá)
```

Exemplo real: `Check_Pirates_Scenary1_Level1_firstTry`
(grafia `Scenary` mantida exactamente como definida pelo utilizador).

| Mundo | chave no nome | estado |
|---|---|---|
| Pirates of the Caribbean | `Pirates` | ✅ definido no exemplo |
| Alice in Wonderland | `Alice` | proposto |
| The Lion King | `LionKing` | proposto |
| Monsters, Inc. | `Monsters` | proposto |
| Aladdin | `Aladdin` | proposto |
| WALL•E | `Walle` | proposto (a confirmar grafia) |

**Total de checks de níveis:** 6 mundos × 3 cenários × 3 níveis × 2 tentativas = **108**.

---

## 1b. Checks de COLECTÁVEIS (frascos) — esquema do utilizador

**3 colectáveis por nível, obtidos uma ÚNICA vez** (sem second try) → 9 por cenário,
**27 por mundo**:

```
Check_<Mundo>_Scenary<N>_Level<N>_Colectable<1..3>
```

Exemplo real: `Check_Pirates_Scenary1_Level1_Colectable1`
(grafia `Scenary`/`Colectable` mantidas exactamente como definidas).

- **Total de checks de colectáveis:** 3 × 3 × 3 × 6 = **162**.
- Sinal ✅ validado: `ContentStatusChanged` com id **`0x64d27 LL JJ`** (LL = nível, JJ = frasco)
  — o **uid do jogo já é único por frasco** e o estado é persistente (item de conteúdo) →
  "uma única vez" vem de graça; o nome acima é só a apresentação para o jogador.

> **Actualização (utilizador, 2026-11-11):** frascos em **TODOS os 6 mundos** → **162** (§8);
> Piratas está **provado** (18/18 + S3 estrutural) e Alice ganhou as **3 amostras de S1L1**
> (`0x64d1a011/12/13` — byte `LLJJ` confirmado fora de Piratas); os restantes estão no JSON com
> `adresso: null` até à primeira amostra (derivação automática — ver §8).

---

## 1c. Totais das checks (até agora)

| Categoria | Por | Checks | Estado |
|---|---|---|---|
| Níveis de mundo | 54 níveis × 2 tries | **108** | sinal ✅ + registo ✅ (2026-11-11) |
| Colectáveis | 162 frascos × 1 | **162** | esquema definido — §1b, sinal ✅ |
| Costumes (level-up) | 45 × 3 | **135** ✅ decidido | sinal ✅ + registo ✅ (2026-11-11) |
| Cenários | 6 × 3 × 2 tries | **36** | sinal ✅ + registo ✅ (2026-11-11) — §7 |
| **Total** | | **441 locations** (era 405; cenários entram na beta) | |

---

## 2. Checks de COSTUME (em conjunto com as de nível)

- **3 checks por costume** (level-ups 1→2, 2→3, 3→4) — sinal `[LEVELUP]` já implementado
  (ver [COSTUMES.md §8](COSTUMES.md)).
- **DECIDIDO (2026-11-10): 45 × 3 = 135** — TODOS os costumes contam (inclui os #1, que também
  sobem de nível — provado com Angelica e Mickey).
- **Nome FINAL (2026-11-11):** `Check_Costume_<alias>_LevelUp<N>` — alias = chave do dict
  `COSTUMES` (ex.: `jack_sparrow`), N = 1..3 = nível ANTES do salto = `WeaponUpgraded.f3`.
  **Já emitido pelo mod** (registo único em `data/checks.json`); validado em runtime
  (`Check_Costume_angelica_LevelUp1`, 2026-11-11).

---

## 3. Sinais validados (logs reais, 2026-11-10)

| O quê | Evento (tipo) | Campos | Validação |
|---|---|---|---|
| Nível concluído | `LevelCompleted` (`0x4990000C`) | par `f0 -> f1`: **f1 = nível concluído**, f0 = nó anterior (`0x4140015f` = mundo, confirmado por hover) | 3 conclusões reais (21:39, 21:47, 21:53) |
| Frasco | `ContentStatusChanged` (`0x4990000B`) id **`0x64d27 LL JJ`** | **LL = nº do nível** (01, 02, 03), **JJ = frasco** (01..03) | ✅ 2+3+3 = os **8 frascos** da sessão |
| Level-up de costume | `WeaponUpgraded` (`0x4990000A`) | `f1` = uid, `f3` = passo 1..3 | ✅ Angelica + Mickey |
| Compra de costume | `ContentStatusChanged` (`0x4990000B`) via `sub_491CA0` | id + estado | ✅ validado ("FUNCIONOU") |

O log do mod já imprime tudo isto: `[NIVEL] … nó A -> B`, `[FRASCO]`, `[LEVELUP] …`.

---

## 4. Mapeamento de níveis (em curso)

**Piratas — cenários 1 e 2** (cadeias de conclusões, sessões 21:39–21:53 e 2026-11-11 12:40–12:51):

| Cenário | Nível | uid (`0x414…`) | origem |
|---|---|---|---|
| S1 | L1 | `0x41400160` | conclusão 21:39 (`015f -> 0160`) |
| S1 | L2 | `0x41400161` | conclusão 21:47 (`0160 -> 0161`) |
| S1 | L3 | *(não reportado)* | final 21:53 (`0161 -> 0580`) |
| S2 | entrada | `0x41400427` | card desbloqueado pelo fim do S1 (`[CENARIO] próximo`) |
| S2 | L1 | `0x4140042d` | conclusão 12:40 (`0427 -> 042d`) |
| S2 | L2 | `0x41400433` | conclusão 12:45 (`042d -> 0433`) |
| S2 | L3 | *(não reportado)* | final 12:51 (`0433 -> 0580`) |

> **Correcção (2026-11-11):** o `f1` do **final** de cenário **não é o L3** — é o nó de aterragem
> **partilhado `0x41400580`** (aparece nos dois finais!), por isso o uid real dos L3 continua por
> reportar; a identidade do cenário sai do **`f0`** (L2) — ver [§7](#7-registo-em-datachecksjson--checks-de-cenário-2026-11-11).
> O **card do S2 (`0x41400427`) só existe/fica acessível após o S1** — encaixa com o hover antigo
> que mostrava `0427`/`0445` = cards de cenário de Piratas (S2/S3 já abertos no save antigo).

**Em aberto:**
- Reconciliar com os ids que o hover mostrou como "níveis de Piratas" (`0x41400427`/`0x41400445`
  em DESBLOQUEIO_MUNDOS.md) — prováveis **cartões de seleção** ≠ instâncias de nível; confirmar
  quando abrirmos o seletor com os sensores novos.
- A família `0x617xxxxx` (preço próprio no `sub_491DF0`, nível actual `[0xD4E698]`) continua sem
  papel claro — candidata a "níveis" de outra camada (ou ao estado de conclusão).
- Restantes mundos/cenários: cada conclusão passa a logar o par (`[NIVEL] nó A -> B`) — basta
  jogar/complete-los para o mapa completo (54 níveis).

---

## 5. Registo e estado das checks (✅ implementado, 2026-11-11)

- **DECIDIDO (opção a): contar no mod + persistir** — `data/checks.json` guarda o estado
  (`firstTry`/`secondTry` por nome, com `passed_at` + meta); nada de procurar no jogo.
  Helpers: `_record_try_check` (nível/cenário, limite 2) e `_record_check` (único, costumes).
- **Ponte AP construída:** `ap/bridge.py` lê `checks.json` + `collectables.json` e envia
  `LocationChecks` ao servidor; itens recebidos entram por `data/inbox.json` (o mod aplica).
- Tabela final de locations: **[§1c](#1c-totais-das-checks-até-agora)** — 441 (níveis 108 +
  colectáveis 162 + costumes 135 + cenários 36).

---

## 6. Pool de ITENS (receber) e FILLER — esquema do utilizador (2026-11-10)

**Regra:** pool = nº de locations; a progressão tem de caber toda dentro. Números finais:

| | contagem |
|---|---|
| Locations (receber) | 108 níveis + 162 colectáveis + **135** costumes = **405** |
| **Progressão (a dar)** | **40** = 5 mundos + 35 costumes |
| **Filler** | 405 − 40 = **365** |

**Filler escolhido — moedas + Nada (com infra já validada):**

| Item | efeito | qty (distribuição exemplo) |
|---|---|---|
| `Coins_100` / `_250` / `_500` / `_1000` / `_2500` | `carteira += N` via `A88650` (caminho do `dinheiro`) | 85 / 85 / 75 / 60 / 30 = **335** |
| `Coins_Random` | rola 100–2500 ao receber | **10** |
| `Coins_Jackpot` | +10 000 (cap 999999) | **5** |
| `Nada` | Nothing (padrão AP) | **15** |
| **Total** | | **365** ✓ |

> **Beta (2026-11-11):** com **441 locations**, o APWorld (`apworld/disneyuniverse`) usa os 51
> itens de base (6 `World_*` + 45 `Costume_*`) e preenche os **390 de filler** com esta mesma
> distribuição (sobra em rodízio pelas moedas). Nomes/ids: `apworld/…/data/items.json`
> gerado por `tools/gen_ap_data.py`.

Opcionais/futuro: traps AP do servidor; `Punishment` (−500 moedas, piso 0 — caminho já existe);
mensagens/easter-egg locais.

Atribuição: os **40 de progressão entram todos** no pool; os **365 de filler** são sorteados no
resto até igualar as 405 locations (mecânica padrão APWorld) — nunca falta item para receber.

---

## 7. Registo em `data/checks.json` + checks de CENÁRIO (2026-11-11)

**Check nova, além das de §1/§1b/§2** — passar um cenário dá **2 checks** (mesmo limite dos níveis):

```
Check_<Mundo>_Scenary<N>_firstTry     # 1.ª vez que passas o cenário
Check_<Mundo>_Scenary<N>_secondTry    # 2.ª vez (limite — depois já não dá)
```

Exemplo real: `Check_Pirates_Scenary1_firstTry` (grafia `Scenary` mantida). **Incluídos no
total de 441** (decisão beta 2026-11-11) — registo por `_record_try_check` em `data/checks.json`
(pendente de f0 desconhecido enquanto os outros mundos não são jogados).

**Gravação automática** no json à parte `data/checks.json` (separado de `save.json` — é a forma de
documentar as checks à medida que acontecem; write atómico, chaves extra preservadas):

```json
{
  "version": 1,
  "checks": {
    "Check_Pirates_Scenary2_firstTry": {
      "last_level": "0x41400433",
      "landing": "0x41400580",
      "passed_at": "2026-11-11T12:51:44"
    }
  },
  "pending": { "0x41400xxx": { "landing": "…", "first_seen": "…" } }
}
```

- **Semântica do `LevelCompleted` no fim de cenário (corrigido 2026-11-11, 2/2 validado):** o `f1`
  do final **NÃO é um nível** — é o nó de aterragem **partilhado** `0x41400580` (S1: `0161->0580`,
  S2: `0433->0580` — o mesmo f1 nos dois!); logo a chave do mapa é o **`f0`** = último nível real
  (L2) do cenário, único por cenário. Nos níveis intermédios `f1` continua a ser o nível concluído.
- **Mapa:** `SCENARIO_END_LEVELS` em `events.py` — `0x41400161 -> (Pirates, 1)`,
  `0x41400433 -> (Pirates, 2)`, `0x41400439 -> (Pirates, 3)`, `0x4140032b -> (LionKing, 1)`,
  `0x414003e5 -> (LionKing, 2)`, `0x4140045d -> (LionKing, 3)`, `0x4140026b -> (Aladdin, 1)`
  (LK S1: `031f->0325->032b->0580`, LK S2: `03d9->03df->03e5->0580`, LK S3: `0469->0463->045d->0580`,
  2026-11-12; Aladdin S1: `0234->0270->026b->0580`, 2026-11-28); cada cenário novo acrescenta o par. Sem par, `f0` fica em
  `"pending"` (com o `landing`) — é assim que os pares por descobrir ficam documentados.
- **Estado do ficheiro:** S1 `firstTry`/`secondTry` (21:53:22, 12:19:50) e o initial S2 foram
  registados ao vivo; após a limpeza de testes (2026-11-11) o ficheiro tem **`Check_Pirates_
  Scenary2_firstTry`** — o registo de 12:51:44 saiu como *Scenary1* (chave antiga no f1) e foi
  **corrigido à mão** para S2; a próxima conclusão de S1 grava `firstTry`, a de S2 `secondTry`.
- **Sinal (validado nas logs, 2/2):** a rotina **`sub_523E60`** (build 2024 — imprime
  `"Unlocking %s"` e destranca o id da tabela `[D59AFC]`, idx `[D59AEC]`, cont `[D59AF0]`; id actual
  em `this+0x3C8` = **o personagem-prémio do cenário** — S1 `0x61600020` RedQueen, S2 `0x6160006b`
  Quorra — e `próximo` = **o card do cenário seguinte** — `0x41400427` = S2, `0x41400445` = S3)
  dispara **só no fim de cenário** (2/2; **0×** nos níveis intermédios). O bp loga
  `[CENARIO] …` e levanta a flag; o `LevelCompleted` chega ~60 ms depois e é aí que a check é
  escrita.

### Bloqueio do desbloqueio de personagens pela progressão (mesma data)

Para os personagens só chegarem por **item do AP** ou **compra**, o mod fecha os **dois funis** onde
o estado é escrito (`BLOCK_COSTUME_PROGRESS = True` em `events.py`; kill-switch no topo):

| Funil | Deixa passar | Bloqueia |
|---|---|---|
| Set core `0x5DFA20` (bp já existente) | Sets da **cave do mod** (ret dentro da cave = AP a dar o item) | Sets do jogo com estado 0 em `0x616xxxxx` |
| `sub_491CA0` (bp novo; `arg2=2` = destrancar, `retn 8`) | commit da compra `sub_62E630` (range em `builds.py`) e os 9 auto-own preço-100 (`AUTO_OWN_COSTUMES`) | progressão: fim de cenário (`sub_523E60`), `ContentSetter::Unlock`, acções data-driven |

- Sensor: `[BLOCK] progressão tentou desbloquear …` = ignorado; `[SETITEM] <id> … (caller …)` = o
  que a progressão/compra tentou escrever (1× por id+direcção; tudo também em `SETITEM …` no bruto).
- **Validação pendente (runtime):** passar um cenário sem desbloquear personagens e ver `[BLOCK]`;
  confirmar compra e auto-own #1 intactos **e que compras persistem num reinício** — se não
  persistirem, estreitar o bloqueio ao chamador `sub_523E60`.

---

## 8. Colectáveis (frascos) → `data/collectables.json` (2026-11-11)

> **Todos os 6 mundos têm frascos → 162 colectáveis** (6 × 3 cenários × 3 níveis × 3).
> Piratas = **validado de ponta a ponta**; os outros 5 = esqueletos com `adresso: null` até haver
> o **primeiro frasco de amostra** de cada mundo (a codificação só está provada para Piratas).

Formato pedido — chave pontuada minúscula + endereço + quando foi obtido:

```json
{
  "version": 1,
  "pirates.scenary1.level1.colectable1": { "adresso": "0x64d27011", "obtido_em": "2026-11-10T21:36:36" },
  "alice.scenary1.level1.colectable1":   { "adresso": null, "obtido_em": null }
}
```

- **Pré-populado COMPLETO 162/162** — Piratas: S1+S2 com **timestamps reais** das logs
  (18 provados) + S3 estrutural (`0x64d29xxx`); **135 esqueletos** (alice, lionking, monsters,
  aladdin, wall-e) com `adresso: null`.
- **Codificação (validada 21/21):** o **byte final = `LLJJ` = `(nível<<4)|frasco`** — provado em
  Piratas (18) e Alice (3). O resto do uid é uma **base por (mundo, cenário)**: Piratas S1/S2/S3 =
  `64d27/28/29` (nibble 7/8/9), **Alice S1 = `64d1a`** — as amostras de 2026-11-11 (`0x64d1a011/12/13`,
  confirmadas como S1L1) **desmentiram o nibble-global**. Identidade do frasco = `JAR_BASE_POS`
  (base → mundo+cenário, calibrada por amostra): **o UID manda sobre o cursor** (derrota cursors
  estaleiros — os pendentes de Alice guardaram o cursor de Piratas e mesmo assim resolveram);
  `CURSOR_POS` só calibra bases novas, com regra de conflito (conflito → `pending`, nunca
  escrita errada). O filtro `_is_jar` valida só o `LLJJ` (1..3/1..3) — qualquer base passa.
- **Outros mundos — derivação AUTOMÁTICA por amostra:** apanha **1 frasco do cenário 1** num nível
  de cada mundo (uid sai no log) → o próprio registo calibra a base (cursor bom na altura) e
  preenche os **outros 26 endereços** desse mundo (base + `(s-1)*0x1000` por cenário — padrão
  Piratas, assunção verificável) e loga `[CHECK] +26 endereços derivados …`; as datas continuam
  `null` até apanhares cada frasco. Sem cursor válido → `pending` com o uid; quando o mundo for
  mapeado (uma linha em `CURSOR_POS`) resolve e deriva sozinho.
  **Contra-exemplo (2026-11-28):** Aladdin S1 = `0x64d13`, S2 = `0x64d17`, S3 = `0x64d18` (sem padrão
  `+0x1000`). O `0x64d17` colidia com o S2 derivado de Wall-E → Wall-E S2/S3 voltaram a `adresso: null`
  (por amostrar). (O `0x64d18` chegou a estar como Aladdin S2 por engano — era do S3, nível `0x414002de`.)
  As bases derivadas dos outros mundos são **só palpites** até haver amostra.
- **Gravação automática:** identidade do frasco pela base do uid (`JAR_BASE_POS`) com o cursor
  (`CURSOR_POS`) só para calibrar; frascos sem identidade (arranque/mundo novo) → `pending` +
  `S.boot_jars`, resolvidos no próximo `LevelCompleted` — a resolução usa PRIMEIRO a base já
  calibrada (por isso os pendentes de Alice resolvem mesmo com o cursor de Piratas). Re-gets não
  duplicam (fica sempre a **1.ª** data); esqueletos com `adresso: null` são preenchidos com o
  uid real + data na primeira recolha.
- Grafias das keys (exemplos do utilizador): `pirates` e `wall-e` (hífen) — `CHECK_WORLD_KEY`
  converte os nomes de comando `piratas`/`walle`; os outros 4 são iguais nos dois lados.
- **Não é preciso testar um a um** — grava à medida que jogares; para a tabela do APWorld só falta
  (a) 1 frasco de amostra por mundo e (b) jogar o S3 de Piratas para as datas.
