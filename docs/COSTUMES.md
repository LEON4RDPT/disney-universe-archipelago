# Disney Universe — costumes: ids, preços, desbloqueio e compra (build 2024)

> **Build de referência: 2024** (`DisneyUPC.exe`, PE `0x65F3ACCA`, image base `0x400000`).
> Todos os endereços abaixo são desta build (regra do projeto: ver `NOTES.md`).
> Análise feita em **IDA headless via MCP** (`idb_open mode=force_headless`) — ver [secção 9](#9-como-esta-análise-foi-feita).

Estado: **mecânica mapeada em IDA; validação em runtime** — ver [secção 7](#7-validação-em-runtime).

Ver também: [DESBLOQUEIO_MUNDOS.md](DESBLOQUEIO_MUNDOS.md) (o sistema de conteúdo é o mesmo),
`ROADMAP.md`, `NOTES.md`.

---

## 1. Resposta rápida: comandos

A consola é a mesma dos mundos (`command_loop` em `client/events.py`):

```
costumes                          # dump: preço+estado+ENDEREÇO (item+0x10) por par prim/aux
price 0x6160001d                  # preço de um costume (tabela da loja); price 0x62400006 = 2000 (tile)
unlock iago                       # DESBLOQUEIA A COMPRA: o costume fica BLOQUEADO com preço e
                                  # o jogador paga as moedas na loja (grava em unlocked.costumes)
lock iago                         # volta a bloquear a compra
money                             # DEBUG/testes: +10000 de moedas (mesmo efeito do "Get Rich Quick!" do jogo)
money 5000                        # DEBUG/testes: +5000 (clamp [0, 999999] igual ao jogo)
help                              # lista de comandos (os nomes PT antigos — desbloquear, preco, dinheiro… — também funcionam)
```

`unlock <costume>` **não dá o costume** — liberta a **compra**: o item fica em estado 1
(bloqueado, com preço) e o jogador paga as moedas na loja. A intenção fica em `data/save.json` →
`unlocked.costumes` (ids em hex) e é re-aplicada no arranque; os mundos (`unlocked.worlds`)
mantêm o comportamento de dar o mundo. Ids de outras categorias desbloqueiam na sessão mas
**não** persistem (só mundos e costumes têm secção). Os **9 preço 100 não precisam** de nada —
vêm owned de fábrica (decisão do utilizador).

> **Nomes nos comandos:** espaços → `_` (`white_rabbit`, `sushi_chef`, `clu_2`, `burn_e`, …);
> hiféns mantêm-se (`wall-e`, `m-o`). Personagens com o mesmo nome que um mundo usam sufixo
> `_costume` (`alice_costume`, `aladdin_costume` — `alice`/`aladdin` sozinhos são MUNDOS).
> Aliases em `COSTUMES` (events.py): `jack_sparrow`, `black_beard`, `quorra` (confirmados pelo
> jogo); os restantes entram à medida que os ids são mapeados — até lá usa-se o id
> (`unlock 0x6160007a`). Os nomes reais não estão no `.exe` (vêm dos packs `data\*.000`).

---

## 2. Identidade: categoria `0x616xxxxx`

A regra de categoria (máscara de 10 bits) é a mesma de sempre, `id & 0x3FF00000`, e o ramo de
**preços** do jogo é a prova de que `0x616` = costumes — `sub_491DF0` (núcleo do preço) faz:

| `id & 0x3FF00000` | ids reais | o que é | preço vem de |
|---|---|---|---|
| `0x21600000` | **`0x616xxxxx`** | **costumes** | mapa da lista da loja (`[0xD56838]` chave `0x60A00000` → mapa em **+152** → preço em **+124**); sem entrada = **-999** |
| `0x21700000` | `0x617xxxxx` | níveis (ver [secção 6](#6-nomes-e-níveis)) | varrimento do array `[0xD5A740]` (base `[0xD5A744]`): registo com `+8 = id`, `+92 = preço`; default 0 |
| `0x22400000` | `0x624xxxxx` | tiles clicáveis (mundos) | mapa `[0xD56E04]` → valor **+64** (tile do Alice = 2000) |
| outro | `0x414xxxxx` etc. | mundos etc. | 0 (o mundo não tem preço — o **tile** é que tem) |

Evidência adicional:

- Os sensores `[UI]` (sites `0x51714F`/`0x5171A8` do widget) logam ids `0x616xxxxx` aos pares
  quando se abre/roda o ecrã da loja — e **só** aí;
- Nas sessões antigas `0x6160001d`/`0x61600020` apareciam `ABERTO` — eram **compras do save do
  jogo** (o utilizador os chamava "Lago" e "Rainha Vermelha"; depois identificados como
  **Iago** `1d` e **Red Queen** `20`), **não** um "default". Com save novo todos os cartões
  começam `sem item` ✓ (reset validado).

---

## 3. Tabela uid dos pares de costumes

A UI não usa o id diretamente: resolves num registo de **20 bytes** que guarda **dois ids de
costume diferentes** — o widget lê os dois na mesma invocação (par `prim`, `aux`).

> **O par NÃO é uma linha de ecrã nem uma secção** (verificado: a ordem da tabela não segue nem
> os grupos nem o ecrã — ex.: o par `(6b=Quorra/S1, 7a=Minnie/S2)` mistura Special 1 com
> Special 2) — é só a ordem de leitura do widget. O mapeamento é **id a id**.

```
tabela: count [0xD56E68], base [0xD56E6C]   (sub_4926C0(&D56E60, uid) -> índice; 18 registos = 18 pares)
registro (stride 0x14):
  +0x00  chave (NÃO é 0x616 — por isso o dump antigo não a achava)
  +0x04  ?    (por explorar — o `costumes` imprime se for string)
  +0x08  ?    (idem)
  +0x0C  prim — 1.º id do par — site 0x51714F (ESTADO, item+0x10)
  +0x10  aux — 2.º id do par — site 0x5171A8 (EXISTÊNCIA)
```

O widget `sub_516FE0(this, uid)` (0x516FE0–0x5171DC) faz as duas leituras na mesma invocação —
por isso os logs `[UI]` saem sempre em pares `(prim, aux)` a ~1 ms.

**Estrutura (2026-11-10):** a tabela uid tem **18 registos = 18 pares** (36 ids); os outros
**9 ids** (preço 100, nunca lidos pelos sensores `[UI]`) completam os **45 = 9 grupos × 5** do
roster abaixo — confirmado: são os **#1 de cada grupo (auto-own) + White Rabbit** — com
**Angelica (`0x6160008c`) já mapeada**; restam 8 por mapear.

### Roster completo — fonte: utilizador (2026-11-10)

> **Ordem FINAL por grupo (dada pelo utilizador, 2026-11-10)** — os "Random" = **especiais**
> (Special 1/2/3) e a ordem deles é a da lista enviada ✓ (está o #2 = Quorra certo).
> **Os NOMES podem não estar exactos; o que está certo é a lista** (pertência ao grupo + ordem).
> Os nomes exactos vão chegando pelos testes `unlock` e pelos cartões do ecrã — os nomes
> **confirmados pelo jogo** é que valem (Jack Sparrow, Blackbeard, Quorra, Angelica, …).

| Grupo | #1 | #2 | #3 | #4 | #5 (último) |
|---|---|---|---|---|---|
| Pirates of the Caribbean | **Angelica** `0x6160008c` | Barbossa `0x61600013` | Gibbs `0x6160008f` | **Jack Sparrow** `0x6160000c` | **Blackbeard** `0x6160008e` |
| Alice in Wonderland | Cheshire Cat `0x6160006e` | White Rabbit `0x61600026` | **Red Queen** `0x61600020` | Alice `0x6160003e` | Mad Hatter `0x61600023` |
| The Lion King | Pumbaa `0x61600028` | Timon `0x6160002a` | Rafiki `0x6160002e` | Simba `0x61600029` | Scar `0x6160002f` |
| Monsters, Inc. | Randall `0x61600031` | Celia `0x6160002c` | Sushi Chef `0x61600030` | **Mike** `0x6160002d` | Sully `0x6160002b` |
| Aladdin | Jasmine `0x6160001e` | **Iago** `0x6160001d` | Abu `0x61600025` | Aladdin `0x6160004d` | Jafar `0x61600022` |
| Wall-E | Hal `0x61600017` | M-O `0x61600012` | **Burn-E** `0x6160006a` | Wall-E `0x61600002` | EVE `0x61600068` |
| Special 1 (Random #1) | **Mickey** `0x61600078` | **Quorra** `0x6160006b` | Nemo `0x61600001` | Clu 2 `0x61600067` | Robin Hood `0x61600080` |
| Special 2 (Random #2) | Tron `0x61600009` | Baloo `0x61600097` | Sam `0x61600069` | Rapunzel `0x6160007c` | Minnie `0x6160007a` |
| Special 3 (Random #3) | Donald `0x61600070` | Ariel `0x6160000a` | Stitch `0x61600003` | Goofy `0x61600081` | Tinkerbell `0x6160007d` |

**45/45 — ROSTER COMPLETO (2026-11-11)!** — os 36 cartões da loja + **os 9 preço-100**
(Angelica `8c`, Mickey `78`, Donald `70`, Tron `09`, Pumbaa `28`, Randall `31`, Hal `17`,
Jasmine `1e` pelos eventos de level-up; **White Rabbit `26` deduzido por eliminação** — o único
preço-100 por mapear da lista `09,17,1e,26,28,31,70,78,8c`; confirmar com um level-up/sonda
quando se jogar com ele).

Factos/notas:

- **Lote final (2026-11-10):** `0x6160001d` = **Iago** (a grafia "lago" era Iago sem o i ✓),
  `0x61600020` = **Red Queen**, `0x6160006a` = **Burn-E**, `0x6160002d` = **Mike** — o resto
  mantém-se. Os `1d`/`20` eram os dois "comprados" da sessão antiga ("Lago" e "Rainha Vermelha")
  = **Iago + Red Queen** ✓ (ambiguidade resolvida).
- **Lista preço-100 COMPLETA (2026-11-11):** `09, 17, 1e, 26, 28, 31, 70, 78, 8c` — os 8 #1
  mapeados por level-up (Tron `09`, Hal `17`, Jasmine `1e`, Pumbaa `28`, Randall `31`,
  Donald `70`, Mickey `78`, Angelica `8c`) + **White Rabbit `26` por eliminação**
  (`unlock white_rabbit` fica registado como deduzido — vale um level-up/sonda para
  confirmar).
- **#1 vem ATIVADO automático** (observação com o save antigo) — só #2–#5 a desbloquear.
- **T-shirts**: hipótese — uma por secção especial (`special1` vermelha, `special2` verde,
  `special3` azul); Quorra descrita como "especial com tshirt vermelha" → Quorra = special1? —
  ou serão os #1 dos especiais — por confirmar.

**Ordem dos pares — NÃO alinhada:** a ordem da tabela uid não segue nem grupos nem ecrã (ex.: o
par `(6b=Quorra/S1, 7a=Minnie/S2)` mistura Special 1 com Special 2) — o mapeamento é **id a id**.

### Double-check das logs (sessão 2026-11-10, 19:58–20:17)

- **29/29 desbloqueios na ordem exacta** da lista dada ✓ (+ o `quorra` por alias no início).
- Erros inofensivos: `jacksparrow` **sem underscore** (alias certo = `jack_sparrow`), um comando
  vazio, `0x61600012~` (typo — refeito de seguida ✓).
- **Dois comandos NUNCA executados:** `0x6160006a` e `0x6160002d` (saltados entre `2a` e `2b`).
- Jack Sparrow/Blackbeard voltaram a ficar **bloqueados** com o reset do save (a tentativa de
  alias falhou por falta do underscore) — re-desbloquear.

### Nomes = checks

Cada desbloqueio de costume é uma **location check** do Archipelago (decisão 2026-11-10) — ver a
tabela id→nome no [roster](#roster-completo--fonte-utilizador-2026-11-10) acima; comandos por
nome funcionam para os **45 ids** (roster completo: `unlock quorra`,
`unlock white_rabbit`, …).

Pares observados nos logs:

```
(6160001d, 61600020) (6160006b, 6160007a) (6160000c, 6160008e) (6160003e, 61600023)
(61600013, 6160002e) (61600081, 61600067) (6160006e, 61600030) (61600001, 61600097)
(61600029, 6160002f) (6160002a, 6160006a) (6160002d, 6160002b) (61600003, 6160000a)
(61600012, 6160008f) (6160004d, 61600022) (61600069, 6160007c) (6160007d, 61600080)
(61600002, 61600068) (6160002c, 61600025)
```

> A hipótese antiga ("prim/aux = mesmo costume com dois ids") está **desmentida**: `0c` e `8e`
> são costumes diferentes (Jack Sparrow vs Black Beard) vindos do mesmo registo.

---

## 4. Cadeado e preços — o mesmo sistema dos mundos

- Estado = `*(item + 0x10)` no content manager (**0 = desbloqueado**, 1 = bloqueado) — igual aos
  mundos ([DESBLOQUEIO_MUNDOS.md](DESBLOQUEIO_MUNDOS.md) §2).
- O widget lê **direto ao mapa do manager 0** (`sub_A25B80(0)` → `+0x5C` → busca `sub_492CA0`):
  - item encontrado: `item+0x10 == 0` → **2 = aberto**, ≠0 → **1 = fechado**
  - sem item → **0 = sem item** (bloqueado no gate)
  - byte mestre `0xD59BAA ≠ 0` força aberto (todas as vias)
- **Sem item = o conteúdo ainda não existe**: como nos mundos, `sub_4919E0` (get-or-create) só
  corre quando a compra/progressão chama `SetContentLockedState` → o comando usa as duas vias:
  bytes diretos onde o item existe + **Set remoto na cave** onde não existe.

Preços (reprodução em Python só com leituras — `price_of` em `events.py`, com os defaults iguais
aos de `sub_491DF0`):

| comando | validação esperada |
|---|---|
| `price 0x6160001d` | preço real da tabela da loja (ou `-999` se sem entrada) |
| `price 0x62400006` | **2000** (tile do Alice — prova que a replicação está certa) |
| `price 0x41400234` | **0** (mundo direto não tem preço; o tile é que tem) |

---

## 5. Compra, carteira e comandos de dinheiro

**Pode-comprar:** `sub_5187A0(this)` = `gate sub_517320(aberto) || carteira >= preço`
(`sub_491DF0(id)`). O fluxo de compra é `sub_515F00` (máquina de estados do widget) →
confirmação → **commit `sub_62E630`** (débito + `sub_491CA0` — ver [secção
5.1](#o-que-a-compra-faz-por-dentro-ida-2026-11-10--e-onde-bloquear); **não** passa pelo Set
core). A paywall `sub_516A30` mostra o preço e o aviso "sem moedas" se `carteira < preço`.

**Carteira** = stat `0x60400000` dentro do set `unk_D59B60`:

| Função | Endereço | Semântica |
|---|---|---|
| `sub_A88700(set, statId)` | `0xA88700` | `__thiscall` GET → valor em EAX (`retn 4`) |
| `sub_A88650(set, statId, valor)` | `0xA88650` | `__thiscall` SET (`retn 8`) |
| `GameStatSets::Adds32(this, statId, amt)` | `0x4FE6D0` | o hook PSTAT: lê soma escreve nos 3 sets |

### Comandos de debug do próprio jogo (registo em `0x4FCB50`, grupo "GameFlow")

O jogo regista estes comandos de debug (descobertos por xrefs à string `"Unlock Selections"`):

```
End Level (0x4FC9C0) · End Level with random stuff! (0x4FCAE0) · Level Select (0x4FC950)
Set Game Completed · Allow Selection Of Locked Content · Unlock Selections
Allow Drop In/Out · Unlock all viewer assets
Get Rich Quick! (0x4FC970)  = carteira += 10000, clamp 999999   (A88700 -> +2710h -> A88650)
Get Poor Quick! (0x4FC9A0)  = carteira = 0                       (push 0 -> A88650)
```

### Comando nosso: `money` (SÓ TESTES)

`money [n]` corre na **cave** (mecanismo já existente das chamadas remotas) exatamente a mesma
lógica do `Get Rich Quick!`: GET `A88700` → `add eax, n` → clamp `[0, 999999]` → SET `A88650`,
guardando o valor **antes** em `cave+0x80` para o log:

```
[DINHEIRO] +10000 enfileirado (cap 999999) — aplicado na próxima consulta da UI ...
[DINHEIRO] carteira 0 -> 10000 (+10000; cap 999999)
```

A cave tem `pushfd/pushad … popad/popfd/int3` com o int3 em offset fixo **63** (ambos os códigos,
Set e dinheiro, são pré-preenchidos com NOPs até lá — um BP fixo serve os dois).

> Porquê dinheiro? Para **testar a compra de costumes** sem esperar por moedas (e para os preços
> muito mais altos do design do Archipelago — ver roadmap). Comandos normais não mudam a
> progressão: só destravam a *possibilidade* de comprar.

---

### O que a compra faz por dentro (IDA, 2026-11-10) — e onde bloquear

1. **Confirmação** `sub_515F00` case 1: exige `Get(id) != 0` (bloqueado — estado 1 ou sem item),
   `carteira >= preço` (ou flag `byte_D59BAB` = compras grátis) e definição `sub_50F380(id)`
   (mapa ordenado `D5A20C`/`D5A210` — existe para os 45) → diálogo de confirmação.
2. **Commit** `sub_62E630`: **débito PRIMEIRO** `carteira -= preço` (`A88650`, clamp 999999) e só
   **depois** `sub_491CA0(mgr+0x5C, uid, 2)`.
3. **`sub_491CA0(uid, arg2)`** (ContentSetter): get-or-create (`sub_4919E0`) →
   `target = (arg2 == 1)` → **escrita DIRECTA** `item[0x10] = target` + evento
   `ContentStatusChanged` (`0x4990000B`, post em `sub_747BA0` — o nosso hook `event_post`).
   `arg2=1` tranca, `arg2=2` (compra) destranca; `arg2=0` = no-op.

**Descoberta decisiva para o bloqueio futuro:** a compra **NÃO passa** por `SetContentLockedState`
(`0x5DFA20`) — escreve o estado directo, logo a interceptação planeada no roadmap (filtrar os Sets
do jogo) **não bloqueia compras**. E como o **débito antecede** a aplicação do estado, bloquear só
em `sub_491CA0` faria o jogador **perder moedas sem ganhar o costume**. → Bloquear à **entrada**
do fluxo: `sub_62E630` (antes do débito) ou na confirmação (`sub_515F00` case 1), com
**`PURCHASE_IDS` como allow-list** (compra só para os ids com a compra libertada).

Comandos: `unlock <costume>` = regista em `PURCHASE_IDS` + garante item em **estado 1**
(**sem** bypass de Get — a compra exige `Get != 0`); `lock` remove. Os **9 preço 100 não
precisam** de nada (vêm owned de fábrica — decisão do utilizador).

### Gate de compra IMPLEMENTADO (2026-11-11) — allow-list `PURCHASE_IDS`

Por omissão **nada é comprável**: só quem está em `PURCHASE_IDS` (libertado por `desbloquear
<costume>` ou por um item do AP). Dois bps (chaves em `builds.py`):

| bp | O que faz |
|---|---|
| `afford_check` = `0x6303ED` (meio de `sub_630370`, "pode-comprar?" da **loja**) + rede `afford_check_widget` = `0x5187D1` (meio de `sub_5187A0`) | o **uid vem directo dos registos do jogo** (EAX na loja / ECX no widget; `0xFFFFFFFF` = sem selecção) — sem reproduzir leituras; fora da lista → salto para o epílogo com retorno **falso** (`0x6304AB` com `Ebx=0`, `Esp=Ebp-0x18` / `0x5187E7` sem frame pointer) → o botão/dialogo de compra não habilita; log 1× por costume (`_AFFORD_REPORTED`, o bp dispara a ~30 Hz) |
| `purchase_gate` = `0x62E781` (commit `sub_62E630`, preço já lido, **débito em `0x62e79e` por fazer**) | uid fora da lista → salto para o epílogo `0x62E96A` com **`Esp=Ebp-0x38`** (+1 dec ao hold de refcount activo) → **sem débito e sem costume** |

> **Nota (2026-11-11):** a 1.ª versão do afford entrava na função e reproduzia o mapa do widget —
> dava `uid=?` a 30 Hz (stack/chave vazia no render) e **nunca** bloqueava a UI; daí passar aos
> pontos a meio onde o jogo já calculou o uid. O commit era e continua a ser a garantia.

> **Crash corrigido (2026-11-11):** a 1.ª versão saltava com `Esp=Ebp-12` — o prologue faz
> `sub esp,2Ch` ANTES de `push ebx/esi/edi`, logo os registos guardados estão em `ebp-0x30/-0x34/
> -0x38` e os `pop` do epílogo liam locais lixo → AV `0xc0000005` ~5 s depois de comprar (o
> `[BLOCK]` até tinha funcionado). Com `Ebp-0x38` os pops leem os registos certos.

- Logs: `[BLOCK] … "pode-comprar" = falso` / `[BLOCK] compra de … negada — sem débito e sem costume`.
- `PURCHASE_IDS` vem **vazio de fábrica** — 2026-11-11: `data/save.json` limpo para a ronda de
  testes (os 36 ids lá guardados eram leftovers dos testes de mapeamento de nomes — era por isso
  que a Rainha Vermelha aparecia à venda).
- **DECISÃO (2026-11-11): o fim de cenário/mundo NUNCA acrescenta o prémio à buy-list.** A
  progressão pode marcar o costume (`state 1`, card com preço) mas `PURCHASE_IDS` **só** muda por
  comando (`unlock <costume>`) ou por **chamada de fora — o APWorld** (futuro item AP → a
  mesma entrada `cmd_unlock`). Ou seja: personagens chegam ao jogador **só** por item do AP (que
  liberta a compra) ou por compra já libertada — nunca pela conclusão de um cenário.
- Auto-own (`AUTO_OWN_COSTUMES`, os 9 preço-100) não é bloqueado. Kill-switch:
  `GATE_COSTUME_PURCHASE = False`.
- **Validação pendente:** comprar fora da lista → `[BLOCK]` e carteira intacta; `unlock iago`
  (passa à lista) → compra volta a funcionar.

---

## 6. Nomes e níveis

- **Nomes:** `0x6A6750` (id → nome) devolve sempre `"uid Not Found"` para uids de conteúdo — os
  nomes vivem nos packs `data\*.000` (texto comprimido; `FILE_POR.000` = português). Enquanto não
  houver extracção, usa-se o id. Os campos `+4`/`+8` do registro uid podem conter pistas — o dump
  `costumes` imprimi-los se forem strings legíveis.
- **`0x617xxxxx` = níveis:** o global `[0xD4E698]` guarda o nível atual (`sub_A3F770` só o lê) e o
  comando "End Level" compara com `0x61700007`/`0x6170002A`. Têm ramo de preço próprio no
  `sub_491DF0` (array `D5A740`, preço em `+92`) — níveis também são compráveis.
- **Level-up de costume:** **CONFIRMADO** (2026-11-10) — o sinal é o evento `WeaponUpgraded`
  (máquina `MotorFunction_LevelUp`), `f1` = uid do costume, `f3` = passo 1..3 — ver **secção 8**.
  (A hipótese antiga do id `aux` como nível foi desmentida — o par é só a ordem de leitura.)

---

## 7. Validação em runtime (2026-11-10, harness `feed_and_run.py`)

| Teste | Resultado |
|---|---|
| `money` (2×, `+10000` e `+5000`) | ✅ `[DINHEIRO] carteira 0 -> 10000` e `10000 -> 15000` — cave GET/SET disparada; 1.ª tentativa ao arranque recusada corretamente (`vtable=0x0`), retry ao menu funcionou |
| `price 0x62400006` (tile Alice) | ✅ **2000** — a replicação de `sub_491DF0` está certa |
| `price 0x6160001d` (costume) | ✅ **400** — tabela da loja legível |
| `price 0x41400234` (mundo direto) | ✅ **0** — só o tile tem preço |
| `costumes` | ✅ **45 costumes** com preço (mapa da loja completo); tabela uid ainda **0 registos** no arranque (constrói-se com a UI — repetir depois de abrir o ecrã) |
| `unlock 0x61600020` | ✅ enfileirado → `SetContentLockedState(0x61600020, 0)` executado no processo e gravado em `data/save.json` → `unlocked.costumes` |
| `unlock 0x6160000c` / `0x6160008e` / `0x6160006b` | ✅ **2026-11-10 (utilizador, em jogo)**: devolveu **Jack Sparrow** / **Black Beard** / **Quorra** — comandos funcionam e dão os nomes para a tabela (§3) |
| cadeado na UI do ecrã de costumes | ⏳ pendente — exige navegar no jogo (manual) |

### Tabela de preços (45 costumes, extraída em runtime)

| preço | ids (0x616…) | contagem |
|---|---|---|
| **100** | 09, 17, 1e, 26, 28, 31, 70, 78, 8c | 9 |
| **400** | 12, 13, **1d**, 20, 25, 2a, 2c, 2e, 30, 6a, 6e, 8f | 12 |
| **500** | 01, 03, 0a, 67, 69, 6b, 7a, 7c, 7d, 80, 81, 97 | 12 |
| **600** | 02, 0c, 22, 23, 29, 2b, 2d, 2f, 3e, 4d, 68, 8e | 12 |

Observações:

- **Os 18 pares têm SEMPRE o mesmo preço nos dois ids** (ex.: `1d=400`/`20=400`, `0c=600`/`8e=600`)
  — mas os pares **misturam grupos** (Quorra/S1 + Minnie/S2) → o par não é uma "linha de compra"
  nem uma secção: é a ordem de leitura do widget (mapeamento id a id).
- Os **9 ids a 100** (09, 17, 1e, 26, 28, 31, 70, 78, 8c) **nunca aparecem nos pares [UI]** —
  **confirmado**: são os **#1 auto-own de cada grupo + White Rabbit** (Angelica `8c` mapeada via
  evento de level-up); restam 8 por mapear.
- Com save novo **todos** os cartões começam `sem item` — nas sessões antigas `0x6160001d`
  aparecia `ABERTO` porque **vinha do save do jogo** (compras antigas do perfil), não por ser
  "default" (corrigido na secção 2).

---

## 8. Níveis de costume — as 3 checks por costume (1→4) *(✅ implementado, 2026-11-11)*

**Design do utilizador:** cada costume tem níveis **1→4** = **3 level-ups = 3 location checks**
por costume — **DECIDIDO: 45 × 3 = 135 checks de costumes** (todos, incl. os #1), para além das
162 dos frascos e108 dos níveis (totais em [CHECKS.md](CHECKS.md)).
**Nome FINAL (2026-11-11):** `Check_Costume_<alias>_LevelUp<N>` (alias = chave de `COSTUMES`;
N = `WeaponUpgraded.f3` = nível antes do salto) — `_record_costume_check` grava no
`data/checks.json` (uid sem alias → `pending`). Validado em runtime: `angelica` LevelUp1.

### Confirmado em IDA (build 2024)

- **O sinal de level-up é o evento `WeaponUpgraded` (`0x4990000A`)** — o "weapon" do nome é a
  potência do costume; a máquina chama-se **`MotorFunction_LevelUp`** (RTTI): classes
  `LevelUpState_Inactive/Active/Anim`, `MotorTask_LevelUp`, `MotorFunction_LevelUp_Creator`.
- **Fábrica do evento = `sub_46DFC0`** (0x46DFC0–0x46E251, thiscall, 3 args) — só o gatilho
  `sub_578FE0` (virtual de `LevelUpState_Active`, vtable em `0xBA2618`) dispara com flags (1,1);
  faz lookup na **mesma lista da loja** (registo `D56838` → mapa `+152`) e posta via
  `sub_747BA0` (o nosso hook `event_post` ✓ — sai nos logs como `EVENT WeaponUpgraded` e como
  `[LEVELUP]` no formato novo).
- **Campos CONFIRMADOS em runtime (2026-11-10, sessão 21:38–21:49 — Angelica ao lvl max):**
  ```
  21:38:02 EVENT WeaponUpgraded  0x0  0x6160008c  0x612000ea  0x1
  21:43:55 EVENT WeaponUpgraded  0x0  0x6160008c  0x612000ea  0x2
  21:49:56 EVENT WeaponUpgraded  0x0  0x6160008c  0x612000ea  0x3
  ```
  - `f0` = 0; **`f1` = uid do costume** ✓ → **Angelica = `0x6160008c`** (Pirates #1);
    **`f3` = passo 1→2, 2→3, 3→4** ✓ = as **3 checks** por costume (o 3.º evento = lvl max ✓).
  - **Generalizado com o Mickey (2026-11-10):** `0x61600078 subiu de nível 1 -> 2 (check 1/3;
    potência 0x612000ce)` ✓ — mesmo padrão, logo o sinal serve **qualquer costume**;
    **`f2` = potência POR costume** (Angelica `…ea`, Mickey `…ce` — não é constante global).
- **Log do mod implementado** (hook `event_post`): `[LEVELUP] 0x6160008c [angelica] subiu de
  nível 1 -> 2 (check 1/3; potência 0x612000ea)` — é a linha que vira **check** do Archipelago.
- Candidatos a **armazenamento do nível**: tabela `D5FA88`/`D5F988` (4 slots × 0x28 por registo),
  stat **`0x60400021`** (lido em `sub_46DFC0` quando o flag está 1 — família da carteira), e/ou o
  manager `D5F988` (vtable `+0x70`). A escrita exacta fica por localizar.
- Loja/módulo `0x630xxx`: `sub_630370` = "pode comprar?" (wallet ≥ `sub_491DF0(uid)`),
  `sub_630BB0` = lookup do item, `sub_630D90` = gate de estado == 1.

### Próximo passo

Sinal ✓ validado em runtime (linha `[LEVELUP]`). Falta: (1) localizar a **escrita do nível**
(candidatos acima) para a leitura `nivel <costume>`; (2) o **registo das checks** — cada
`[LEVELUP]` = check `(costume, passo)` → **45 × 3 = 135** (ver [CHECKS.md](CHECKS.md));
(3) confirmar se o nível persiste no save do jogo (o uid do evento vem da lista da loja, não do
item de conteúdo).

---

## 9. Como esta análise foi feita (reproduzir)

1. **IDA headless via MCP** (regra do projeto): `idb_open` em `re\builds\2024\DisneyUPC.exe`
   com `mode=force_headless, run_auto_analysis=true`.
2. **Âncoras:** preço = xrefs a `sub_491DF0` (o rotutor de categorias dá a regra `0x216` logo de
   graça); carteira = o `push 60400000h` nos callers de `sub_A88700`; comandos debug = xrefs à
   string `"Unlock Selections"` → `sub_4FCB50`.
3. **Hex-Rays falha** em várias zonas (`0x516xxx`, `0x4FCxxx`, `0x4926C0`) → `disasm` direto e
   `define_func` no procura de prologias (`search_text` com `push\s+ebp$` no range).
4. **Mapas do motor:** três funções get-or-create (`sub_473B00`, `sub_4737E0`, `sub_473880`) são
   todas `count [m+8], base [m+0xC], entradas 8B {chave, valor}` — basta uma leitura binária em
   Python (`_map_get`).
5. Notas MCP: números chegam como string a algumas tools (`max_instructions`, `offset`) → omitir;
   `items` de `define_func` é lista de dicts `{"addr": "0x..."}`.
