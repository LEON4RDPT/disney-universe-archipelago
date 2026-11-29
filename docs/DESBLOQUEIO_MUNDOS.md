# Disney Universe — desbloqueio/bloqueio de mundos (build 2024)

> **Build de referência: 2024** (`DisneyUPC.exe`, PE `0x65F3ACCA`, image base `0x400000`,
> texto `0x401000–0xB0D4E8`). Todos os endereços abaixo são desta build (regra do projeto: ver `NOTES.md`).
> A build 2011 (`0x4E84AA53`) é só referência histórica.

Estado: **validado em runtime** — o bypass de desbloqueio funciona e remove o "paywall" dos mundos
(testado a 2026-11-06 21:50, sessão navegou Piratas → Alice → restantes mundos).
**Desbloqueio seletivo por comando validado a 2026-11-09 (~23:0x):** `unlock alice` → tile
`0x62400006` + mundo + níveis criados/abertos, paywall desaparece e o mundo entra. A chave que
faltava era o **tile clicável** (ver [secção 4](#4-ids-dos-mundos-mapeados-em-runtime), "Tiles") —
o gate/paywall perguntam pelo tile, não pelo id de conteúdo.

Ver também: [SAVEFILE.md](SAVEFILE.md), [COMO_FOI_FEITO.md](COMO_FOI_FEITO.md), `NOTES.md`.

---

## 1. Resposta rápida: como desbloquear um mundo

O desbloqueio é **dirigido pela consola** (a mesma janela onde corre o log) — `command_loop` em
`client/events.py`. Estão registados os 6 mundos (dicionário `WORLDS`; nomes: `piratas`, `alice`,
`lionking`, `monsters`, `aladdin`, `walle`):

```
unlock alice           # Alice: tile 0x62400006 + mundo 0x41400234 + níveis 0x414002E8, 0x414002DE
lock alice             # volta a pôr o estado bloqueado (1)
status                 # estado dos ids registados ("?" = sem item) + bypass ativo
help                   # lista de comandos (os nomes PT antigos — desbloquear, bloquear, estados, ajuda — também funcionam)
```

`unlock` faz as duas metades do desbloqueio:

1. põe os ids em `UNLOCK_IDS` → o bypass do breakpoint `0x5DFA60` devolve logo `0` (caminho A);
2. escreve `0` em `*(item+0x10)` de cada id → a UI, que lê o estado diretamente do item, também o vê
   (caminho B — é por isto que o bypass só não chegava, ver secção 8).

Ids **sem item** no mapa (ex.: os níveis do Alice — ver secção 8: não é conteúdo por carregar, é
conteúdo por **criar**) não admitem escrita de bytes: o comando põe-os numa fila e chama
`SetContentLockedState(id, 0)` **dentro do processo** (cave com desvio de contexto), que os cria via
`sub_4919E0` (get-or-create). Dispara na próxima consulta da UI (carrossel ou construção da lista);
`[UNLOCK] SetContentLockedState(...)` + `[CMD] … executado no processo` confirmam; `status` mostra
a fila pendente.

Para registar outro mundo, acrescenta uma linha a `WORLDS` com os IDs da tabela
[secção 4](#4-ids-dos-mundos-mapeados-em-runtime) — o mundo **e** os níveis, senão o mundo abre mas
os níveis continuam bloqueados.

**Tudo de uma vez (alternativa de arranque):**

```python
FORCE_UNLOCK = True      # todos os mundos livres
#  -> escreve 1 em 0xD59BAA no arranque + bypass em 0x5DFA60 para todos os ids
```

As escritas são em memória do jogo (o save do próprio jogo não é tocado), mas a **intenção fica
guardada em `data/save.json`** — no arranque (launchers em `runs/`) o mod lê o ficheiro e re-aplica os
mundos (`[SAVE] a re-aplicar desbloqueios guardados: …` + fila de Sets remotos). O JSON guarda por
categoria (`unlocked.worlds`; chaves de outras categorias/campos são preservadas no write) e vem de
fábrica com o **Alice desbloqueado** (base para o lado do Archipelago — `install()` chama
`restore_unlocks()` quando `FORCE_UNLOCK = False`).

> **2026-11-11 — JSONs limpos para a ronda de testes:** `data/save.json` ficou só com a estrutura
> vazia (`unlocked.worlds`/`costumes` = `[]`; o Alice de fábrica e o `world_price` de teste saíram)
> e `data/checks.json` sem checks — repõe-se com `unlock alice` / `world_price n` / ao jogar
> (ver [COSTUMES.md §5](COSTUMES.md), [CHECKS.md §7](CHECKS.md)).

---

## 2. Arquitetura (endereços 2024)

```text
GameStateManager  (objeto global — endereço ainda por confirmar nesta build)
├── +0x192  "Allow Selection Of Locked Content"  getter 0x48D0B0  setter 0x4FBF30 (__thiscall, retn / retn 4)
├── +0x193  "Unlock Selections"                  getter 0x4FBF50  setter 0x4FBF40
├── +0x194  "Unlock all viewer assets"           getter 0x4FBF70  setter 0x4FBF60
└── registo dos comandos de debug: 0x4FCC6F (Allow Selection…), 0x4FCCA9 (Unlock Selections), …

ContentManagers (4 globais — endereços por confirmar; em 2011 eram o array em off_103F048)
│  item de conteúdo: *(item + 16) = estado   →  0 = desbloqueado, ≠0 = bloqueado
├── GetContentLockedState(id)  handler 0x48E9A0 → núcleo 0x5DFA60  (__fastcall: id em ECX, retn)
├── SetContentLockedState(id,s) handler 0x48E9B0 → núcleo 0x5DFA20  (__fastcall: id em ECX, estado em DL)
│     percorre os 4 managers (0xA25B80), resolve o item (0x4919E0(mgr+92)) e escreve *(item+16) = s
└── ContentSetter::Unlock  0x4919A0  (thiscall; this[61] != -1 → nome + jmp para 0x5DFA20 com DL=0)

Nomes: 0x6A6750 __cdecl (id) -> char*   (busca binária; tabela dword_C46574/C46578, default "uid Not Found")
```

### Núcleo `GetContentLockedState` = `0x5DFA60`

```c
if ( byte_D59BAA ) return 0;             // ← BYTE MESTRE: ≠0 → tudo desbloqueado
for (i = 0; i < 4; i++) {
    item = lookup(mgr[i], id);           // não existe → treat como bloqueado
    if ( *(BYTE*)(item + 16) == 0 ) return 0;   // desbloqueado
}
return 1;                                // bloqueado
```

O byte mestre **`0xD59BAA`** tem 59 xrefs no binário — é o interruptor global de "saltar verificações
de conteúdo". Escrito para `1` no arranque do mod (`[UNLOCK] master byte 0xd59baa = 1` no log).

> Diferença face à build 2011: aqui a verificação começa logo no byte mestre; o flag `+0x192` do
> `GameStateManager` (que em 2011 era a primeira checagem de `sub_B14B60`) já não aparece neste núcleo.

---

## 3. Sets alteráveis em debugging

| O quê | Endereço (2024) | Tipo | Como alterar |
|---|---|---|---|
| **Byte mestre "tudo desbloqueado"** | `0xD59BAA` | `byte` global | `dbg.write(0xD59BAA, b"\x01")` — **validado** |
| Estado por conteúdo | heap: `*(item+16)` | `byte` (0=ok) | via `0x5DFA20` (fastcall) ou pela UI |
| Allow Selection Of Locked Content | `GS+0x192` | `byte` | `ecx=GS; call 0x4FBF30` (setter) |
| Unlock Selections | `GS+0x193` | `byte` | `ecx=GS; call 0x4FBF40` |
| Unlock all viewer assets | `GS+0x194` | `byte` | `ecx=GS; call 0x4FBF60` |
| Forçar retorno "desbloqueado" | `0x5DFA60` | código | bypass no breakpoint (EAX=0, EIP=ret) |

Patches alternativos (bytes a escrever, epílogos confirmados por disassembly):

| Alvo | Bytes | Efeito |
|---|---|---|
| `0x48D0B0` (`retn`) | `B0 01 C3` | getter Allow Selection devolve sempre 1 |
| `0x4FBF50` (`retn`) | `B0 01 C3` | getter Unlock Selections devolve sempre 1 |
| `0x5DFA60` (`push ebp…`) | bypass por BP | devolve 0 = desbloqueado (o que o mod faz) |

**Por confirmar:** endereço do objeto global do `GameStateManager` nesta build (necessário para os
flags `+0x192..+0x194`; em 2011 era `0x1043B68`). Ainda não foi preciso porque o byte mestre chega.

---

## 4. IDs dos mundos (mapeados em runtime)

Categoria selecionável: **`(id & 0x3FF00000) == 0x01400000`** → nesta build os mundos são `0x414xxxxx`.

| ID | Mundo | Pack em `data\` | Confiança |
|---|---|---|---|
| `0x4140015f` | Piratas do Caribe | `pirfilelist.000` | confirmado (hover do utilizador) |
| `0x41400385` | **Alice no País das Maravilhas** | `alifilelist.000` | **CORRIGIDO 2026-11-11** (ver nota abaixo) |
| `0x4140031f` | The Lion King | `lkgfilelist.000` | **CORRIGIDO 2026-11-11** |
| `0x414002cd` | Monsters, Inc. | `monfilelist.000` | **CORRIGIDO 2026-11-11** |
| `0x41400234` | Aladdin | `alafilelist.000` | **CORRIGIDO 2026-11-11** |
| `0x41400307` | WALL•E | `walfilelist.000` | **CORRIGIDO 2026-11-11** |
| `0x41400427` | *não é mundo* — nível de Piratas (ver tabela abaixo) | `pirfilelist.000` | confirmada |

> **Correcção de rotação (2026-11-11, teste controlado 5/5):** os ids `0x414` DOS CINCO MUNDOS
> estavam rodados — a hipótese "ordem crescente dos ids = ordem do carrossel" estava **errada**
> (os packs/nomes por nome mantêm-se; só os ids mudam). Prova: em cada teste o utilizador pairava
> no cartão com o nome X no ecrã e a consola imprimia os ids que rotulávamos Y:
> `WALL·E→0x41400307 [monsters]`, `Monsters→0x414002CD [lionking]`, `LionKing→0x4140031F
> [aladdin]`, `Aladdin→0x41400234 [alice]`, `Alice→0x41400385 [walle]` (logs 13:38–13:44, mais
> uma replicação às 23:06 da sessão anterior). As antigas "confirmações" de 234=alice/385=walle
> eram circulares (etiquetas nossas) ou baseadas no **tile**, que está correcto e é o que decide
> a entrada — por isso tudo entrava bem mesmo com os `0x414` trocados. `WORLDS`/`ID_LABEL` em
> `events.py` já corrigidos; o `save.json` guarda **nomes**, portanto o restore automático já
> aplica os ids certos no próximo arranque.

A ordem do carrossel no ecrã é: Piratas → Alice → Lion King → Monsters → Aladdin → WALL•E → (volta)
— **e não corresponde à ordem crescente dos ids** (ver correcção acima).

### Mundo → níveis (derivado da navegação nos logs)

Padrão observado: ao pairar num mundo, a UI pergunta o estado do **mundo** (call site `0x5145A7`) e
~1,3 s depois os dois IDs seguintes — os **níveis** desse mundo — antes de passar ao seguinte.
Cross-check: o utilizador identificou `427`/`445` como Piratas ✓; o ecrã de detalhe (`0x51665A`)
enumerou `287`/`3af` — na altura atribuídos a WALL•E, **corrigido 2026-11-11: `287`/`3af` são os
níveis de ALICE** (a observação era boa, a atribuição é que seguia a ordem errada).

| Mundo | ID do mundo | Níveis observados | Confiança |
|---|---|---|---|
| Piratas do Caribe | `0x4140015f` | `0x41400427`, `0x41400445` | confirmada (utilizador) |
| **Alice** | **`0x41400385`** | **`0x41400287`, `0x414003af`** | corrigido 2026-11-11 |
| The Lion King | `0x4140031f` | `0x414003d9`, `0x41400469` | corrigido 2026-11-11 |
| Monsters, Inc. | `0x414002cd` | `0x41400457`, `0x414002e1` | corrigido 2026-11-11 |
| Aladdin | `0x41400234` | `0x414002e8`, `0x414002de` | corrigido 2026-11-11 |
| WALL•E | `0x41400307` | `0x4140024d`, `0x4140026a` | corrigido 2026-11-11 |

Isto resolve o "7.º ID": `0x41400427` **não é um mundo** — é um nível de Piratas (também aparece na
enumeração `[MUNDO]` porque essa lista não é exclusiva de mundos). Os 6 mundos batem certo com os
6 packs em `data\`.

### Tiles clicáveis (`0x624xxxxx`) — a camada que decide a entrada

O gate `sub_517320` (caminho A) e a paywall `sub_516A30` recebem o id do **tile selecionável**
(`sub_473880(ctx, 1)`, categoria `0x624xxxxx`) — **não** o id de conteúdo `0x414xxxxx`. Um mundo só
é entrável se o **tile existir no mapa** (senão `Get` = "sem item" = bloqueado → paywall), mesmo
que o id `0x414` correspondente diga aberto. Com perfil novo só o tile de Piratas existe.

Ordem confirmada nos logs (paywall de 21:51:30 = navegação documentada Piratas→Alice→…):
`0x62400002` Piratas · **`0x62400006` Alice** · `0x62400007` Lion King · `0x62400008` Monsters ·
`0x62400005` Aladdin · `0x62400001` WALL•E.

Por isso `WORLDS["alice"]` inclui o tile (`0x62400006`): o bypass em `Get` cobre-o logo e o Set
remoto cria-lhe o item. **Prova nos logs (sessão 22:53):** spam de gate/paywall em `0x62400006`
(`sem item`) e **zero** consultas a `0x41400234` — o desbloqueio antigo mexia ids que o gate nem
usava para decidir a entrada (o byte mestre funcionava porque cobre tudo).

> Nota: na sessão de 23:40 o nível foi carregado **sem passar pelo carrossel** (0 linhas `LOCKQ`), por
> isso os logs daquela sessão não dizem que mundo era — daí o dump de campos dos eventos desconhecidos
> (ver secção 5) para capturar o ID do nível no arranque.

Os nomes **não estão no `.exe`**: `0x6A6750` devolve sempre `"uid Not Found"` para IDs de conteúdo
(tabela só tem outros uids). Os nomes vivem nos packs de recursos (`data\*.000`, texto comprimido;
`FILE_POR.000` = português).

---

## 5. Hooks instalados pelo mod (`client/events.py`)

| Chave em `builds.py` | Endereço | Convenção | O que faz |
|---|---|---|---|
| `content_name` | `0x6A6750` | `__cdecl`, id em `[esp+4]` | loga `[MUNDO] id = nome` (só categoria mundo, dedup) |
| `selection_query` | `0x5DFA60` | `__fastcall`, id em `ECX` | loga `[SELECAO] mundo … (caller …)` + `LOCKQ` no bruto, **e faz o bypass de desbloqueio** |
| `set_content_locked` | `0x5DFA20` | `__fastcall`, id em `ECX`, estado em `DL` | loga `[UNLOCK] SetContentLockedState(id, state)` |
| `lock_check_sites` | `0x516EBB`, `0x51714F`, `0x5171A8`, `0x5173C7` | bp no `call sub_492CA0` (chave em `[esp]`, mapa em `ECX`) | loga `[UI] ABERTO/FECHADO/sem item — id [nome]` — **o que o widget lê na hora para decidir o cadeado** (dedup por id+estado) |
| `unlock_master_byte` | `0xD59BAA` | `byte` | escrito a `1` no arranque |

Detalhes aprendidos à custa do log:

- O bp de retorno do `content_name` é **permanente e partilhado por call site** — um mesmo site serve
  um loop com *todos* os ids, por isso o filtro da categoria tem de ser repetido no retorno (senão o
  log enche-se de ids de frascos/challenges) e convém deduplicar.
- `GetContentLockedState` é sondado a ~30 Hz pelo call site `0x5145A7` para o mundo selecionado →
  gerou 1104 linhas `[SELECAO]` numa sessão. Para usar em produção, desligar o log e só bypassar
  (ou só registar mudanças de id).
- A sessão **não** chamou `SetContentLockedState` em momento algum: entrar num mundo não muda o
  estado de desbloqueio por essa via (o estado vem do save).
- `ContentStatusChanged` (evento `0x0B`) continua a ser o sinal para frascos/challenges.

---

## 6. Endereços de apoio (2024)

| Endereço | O que é |
|---:|---|
| `0x4919A0` | `ContentSetter::Unlock` (thiscall, id em `this[61]`) |
| `0x48E9A0` / `0x48E9B0` | handlers `Get…`/`SetContentLockedState` (wrapper → núcleos) |
| `0x5DFA60` / `0x5DFA20` | núcleos Get/Set (`__fastcall(id, estado)`) |
| `0xA25B80` | `getContentManager(i)` dos 4 managers |
| `0x4919E0` | get-or-create do item de conteúdo: insert no mapa (`sub_492CF0`) + aloca com estado 1 |
| `0x6A6750` | id → nome (`__cdecl`, default "uid Not Found") |
| `0x48D0B0`, `0x4FBF50` | getters `+0x192` / `+0x193` |
| `0x4FBF30`, `0x4FBF40` | setters `+0x192` / `+0x193` |
| `0x4FBF60`, `0x4FBF70` | setter/getter `+0x194` |
| `0x5145A7` | call site da UI que pergunta o estado do mundo selecionado (~30 Hz, carrossel) |
| `0x51665A` | segundo call site (ecrã de detalhe/lista de níveis) — observado a consultar o mesmo mundo |
| `0x514520` | `sub_514520(a1,a2,a3,a4)` — fornecedor de texto do cartão; só consulta o estado quando `a4==1` |
| `0x517320` | **gate "posso entrar?"** — caminho A: `sub_5DFA60(id)`; caminho B (widget tipo 2): `item+0x10` **só do manager 0**; **id sem item = bloqueado** (só o byte mestre `0xD59BAA` contorna) |
| `0x516A30` | texto da paywall: se `sub_5DFA60(id) != 0` mostra o preço `sub_491DF0(id)` (2000) e, se carteira `0x60400000` < preço, o aviso "sem moedas" |
| `0x515F00` | máquina de estados do widget de seleção (chama `sub_5DFA60` **e** `sub_5DFA20` — aqui entra a compra/desbloqueio) |
| `0x491DF0` | preço de desbloqueio de um mundo (2000) |
| `0x491CA0` | aplicar estado de conteúdo a partir do widget |
| `0xD59BAA` | byte mestre de desbloqueio |
| `0xB738E8` / `0xB73900` | strings `SetContentLockedState` / `GetContentLockedState` |
| `0xB8CCB0` / `0xB8CCD4` | strings `Allow Selection Of Locked Content` / `Unlock Selections` |

---

## 7. Como esta análise foi feita (reproduzir)

1. **IDA headless via MCP**: a build 2024 abriu limpa em `re\builds\2024\DisneyUPC.exe`
   (`idb_open mode=force_headless, run_auto_analysis=true` → análise pronta em segundos; o IDB da
   build 2011 em `re\dumps` está sem análise e rebenta com análise — ver nota antiga em `NOTES.md`).
2. **Âncoras por strings** (`find_regex` → `xrefs_to`): `ContentSetter:Unlocking %s`, `Set/GetContentLockedState`,
   `Allow Selection Of Locked Content`, `Unlock Selections`.
3. **Sem funções definidas?** → `get_bytes` à procura do prólogo (`56 8B F1`, `55 8B EC`) + `define_func`,
   ou `disasm` direto (funciona mesmo sem função definida).
4. **Getters inlined/inacessíveis**: os `+0x192/+0x193` não têm chamadores diretos nesta build
   (só o xref de registo) → localizados pela string do comando + os `push offset sub_XXXX` do registo.
5. **Validação em runtime**: launcher `runs/*.bat` + hooks; hover por mundo para correlacionar ID↔nome.

Notas do MCP: `limit`/`max_instructions` rejeitam números (chegam como string) → omitir;
`addrs`/`patterns` aceitam só string (um valor por chamada).

---

## 8. Desbloqueio seletivo por comando (validado em runtime 2026-11-09)

**O que já funciona (validado):**
- `FORCE_UNLOCK = True` → byte mestre `0xD59BAA=1` + bypass em `0x5DFA60`: **todos os mundos abertos**
  (validado em runtime; o preço de 2000 continua a aparecer no cartão mas a paywall deixa de bloquear).

**A causa do desbloqueio seletivo NÃO funcionar (prova nos logs):**
com `FORCE_UNLOCK = False`, a consola mostra a paywall do Alice ("This World can be bought for 2000 …")
e o log tem **zero** linhas `LOCKQ 0x41400234` → a UI **não** chama `GetContentLockedState` para os
mundos bloqueados: lê o estado **diretamente** do item (`*(item+0x10)`), como se vê no assembly de
`sub_5DFA60` e no caminho B de `sub_517320`. Por isso o bypass por breakpoint nunca pegava.

**Implementação por comando (em `client/events.py`):**
- `command_loop` — thread que lê a consola: `unlock <mundo>` | `lock <mundo>` | `status` | `help`;
- `_content_items(dbg, cid)` reproduce o lookup do jogo só com leituras: `count=[0xD4D19C]`,
  `array=[0xD4D1A0]` → `node=[mgr+0x5C]` → mapa binário em `node+0x0C` (`cont=[m+8]`, `entradas 8B=[m+0xC]`,
  chave=id) → `item = [[node+0x18] + 8·idx + 4]`;
- `unlock` = `UNLOCK_IDS |= ids` (bypass em `0x5DFA60`, caminho A) + `set_content_state(dbg, ids, 0)`
  (escreve `0` em `[item+0x10]`, caminho B); `lock` = remove do bypass e escreve `1`;
- ids cujos itens **não existem** vão para a fila `_REMOTE["queue"]` e são criados por uma **chamada
  remota a `SetContentLockedState`** (mecanismo abaixo); `status` mostra o tamanho da fila;
- `status` → `unlock_items(snapshot=True, ids=…)` loga `[ESTADOS] 0x15f=1 0x234=0 0x2e8=? …`
  (mundos + níveis registados em `WORLDS`; `?` = id sem item).

**Offsets do lookup confirmados no IDA (build 2024, headless, 2026-11-09):**
`sub_5DFA60` decompilado mostra `v3 = *(mgr+92)` (= `mgr+0x5C`); busca `sub_492CA0(v3+12)` no mapa
(`cont=[m+8]`, base `[m+0xC]`, chave dword em `[base+8·idx]`, devolve -1 se não existir); índice tem de
ser `< *(node+0x14)`; `item = *(*(node+0x18)+8·idx+4)`; estado lido em `*(item+16)` = `item+0x10`.
Ou seja: o walk de `_content_items` está correto — checklist ponto 2 **resolvido**.

**Criação de conteúdo — porquê os níveis "não existem" (IDA, 2026-11-09):**
- `sub_4919E0(node, id)` (invocado pelo núcleo do Set, `sub_5DFA20`) é **get-or-create**: busca
  binária; se a chave falta, **insere** a entrada (`sub_492CF0`) e, sem ponteiro, **aloca o item**
  (`sub_99F130(20)`, vtable `off_B73454`, `+12=id`, **`+16=1` = bloqueado**) — depois o Set grava
  `+16 = estado`. O insert só é chamado pelo Set e pelo ContentSetter (`0x4919A0` + os sites
  `0x491B96…0x491CB6`) → **os níveis só aparecem no mapa quando a compra/progressão chama Set**.
  Não é "conteúdo por carregar" — é conteúdo por **criar**.
- **Gate `sub_517320` ("posso entrar?")**: caminho A → `sub_5DFA60(id)`; caminho B (item do widget
  com tipo 2) → lê `item+0x10` **só do manager 0** (`sub_A25B80(0)`), com o byte mestre a forçar
  "aberto"; **id sem item → bloqueado**. A paywall não é cache: é mesmo o item que não existe.
- Por isso o comando usa duas vias: bytes diretos quando o item existe; **chamada ao Set do jogo**
  quando não existe (ele cria o item nos 4 managers já com o estado pedido).

**Chamada remota (`try_remote` + `dudbg.alloc_cave`):**
cave RWX com `pushad / mov ecx,id / mov dl,state / call 0x5DFA20 / popad / int3`. `try_remote()`
corre no início de `on_selection_query` e `on_content_name` (BPs já existentes): se a fila tem
Sets, reescreve a cave, guarda `ctx.Eip` e desvia para lá; o `int3` final tem BP próprio →
`_on_cave_return` devolve o contexto ao BP original e faz pop da fila. O `call` rebenta no BP já
instalado em `0x5DFA20` → o hook `[UNLOCK] SetContentLockedState` regista a chamada como se fosse
do jogo. Tudo na thread do debugger; um Set em voo de cada vez (`resume != None` bloqueia outro).

**Timing do arranque (bug corrigido 2026-11-09, duplo):** os Sets do `restore_unlocks` corriam ~3 s
após o boot e o load posterior do conteúdo descartava-os; a primeira correção (re-enfileirar na
lista de mundos) também ficou **cedo demais** — sessão 23:32: Sets da lista (23:32:49) e o cartão
ainda `sem item` 3 s depois (23:32:52), com a fila já vazia. Correção final = **auto-cura na
leitura**: `on_lock_check` verifica, antes de resolver, se o id está em `UNLOCK_IDS` mas não tem
item → re-enfileira e faz o Set **naquele mesmo frame** (a re-execução da leitura após o hijack
encontra o item criado). `unlock_items` mantém o pre-warm na lista de mundos.

**Terceiro bug (sessão 23:39): divergência entre managers.** O Set cedo do restore inseriu o tile
`0x62400006` só em managers parciais e o rebuild substituiu o mapa que a UI lê → `_content_items`
(encontrado em **qualquer** manager) continuava a dizer "encontrado": o comando manual logava
"alice desbloqueado" mas o cartão lia `sem item` e o self-heal nunca disparava — enquanto o
Aladdin (Set em momento estável) abria em 17 ms. Correção: `_content_complete()` — um id conta
como faltante se **não estiver em TODOS os managers** (o Set get-or-create repara e converge);
usado por `set_content_state` e pelo self-heal de `on_lock_check`.

**Checklist:**
1. ✅ **validado (2026-11-09):** `unlock alice` → `SetContentLockedState(0x62400006/0x414002de/
   0x414002e8, 0)` no processo → paywall do Alice desaparece e o mundo abre. (O tile foi a peça que
   faltava — logs da sessão 22:53 mostravam gate/paywall só a perguntar por `0x62400006`.)
2. Reserva: se algum cartão insistir com `sem item` depois do Set, rever a origem daquele id
   (pode ser outro tile/lista) com os sensores `[UI]` já instalados.

**Outras notas:**
- O 7.º id `0x41400427` = nível de Piratas (não é mundo); níveis do Alice = `0x414002E8`, `0x414002DE`.
- Preço de mundo: `sub_491DF0(id)` (2000); carteira = stat `0x60400000`; texto de paywall: `sub_516A30`.
- Compra/desbloqueio do widget: `sub_515F00` (chama `sub_5DFA20`).
- Análise IDA: usar **sempre a build 2024** — IDB bom = cópia limpa do `.exe` com
  `idb_open(run_auto_analysis=true)` (o IDB em `re\builds\2024` vem de uma análise parcial:
  não tem funções no módulo `0x514xxx–0x517xxx`).

---

## 9. Preço dos mundos configurável — `world_price` (barrar a compra normal, 2026-11-10)

**Objectivo:** tornar a compra normal de mundos proibitiva (**2000 → 50000**) sem
interceptações — `unlock`/AP **ignoram preços** (dão o mundo por estado), por isso só o
caminho "pagar com moedas" fica barrado.

**Fonte única do preço (provada em runtime):** mapa `[0xD56E04]` → entrada do tile `0x624…` →
**`+64`**. Quem lê: `sub_491DF0` (ramo `0x22400000`) → paywall `sub_516A30`, "pode-comprar"
`sub_5187A0` e o débito do commit (`0x513D80`/`sub_62E630`) — **todos usam o mesmo `+64`**,
logo uma escrita muda paywall + afford + débito de uma vez. (Inserções de entradas:
`sub_493840`/`0x493884`; objectos carregados com o conteúdo.)

| Comando | Efeito |
|---|---|
| `world_price` | mostra os preços actuais de todos os tiles |
| `world_price 50000` | escreve 50000 em todos os tiles, persiste em `data/save.json → world_price` e **re-aplica a cada arranque** (adiado até o mapa carregar; repara rebuilds de conteúdo) |

Validação: `world_price 50000` → `price 0x62400006` passa de 2000 a **50000**; a paywall do
mundo passa a mostrar 50000 (e "sem moedas" sem 50k). Reversão: `world_price 2000`.

Notas:
- Cobre **só a compra por moedas de mundos** — a progressão de níveis/`ContentSetter::Unlock`
  continua para o passo da intercepção (roadmap → "bloquear a progressão por omissão").
- Economia: o filler de moedas (~265k potenciais por run) ainda pode chegar a 50k — se quiseres
  barra total, afinar os pacotes de moedas ou juntar a intercepção.

### Compra de mundos por moedas BLOQUEADA (2026-11-11)

**Decisão: mundos chegam só por comando (`unlock <mundo>`) e, mais tarde, por item do AP —
nunca por moedas.** Implementado em dois pontos (kill-switch `GATE_WORLD_PURCHASE` em `events.py`):

| bp | O que faz |
|---|---|
| `world_purchase_gate` = `0x513D4A` (meio de `sub_513B90`, commit do mundo — uid/tile em **EBX**) | antes do unlock `sub_491CA0` (`0x513D4E`) **e** do débito (`0x513DC5`): salto para `0x513DD4` — a própria saida de recusa do jogo (ESP intacto) → **sem desbloqueio e zero moedas mexidas** |
| afford (`0x5187D1`, partilhado) | "pode-comprar?" do cartão do mundo = falso → o diálogo nem habilita; uid de tile/mundo é sempre negado por `_purchase_denied` |

Logs: `[BLOCK] compra de mundo … (só comandos/AP)` e `[BLOCK] … "pode-comprar" = falso (mundos…)`
(1× por uid). O `world_price` passa a ser barreira dupla (o preço continua a escrever-se, mas a
compra nem chega lá). **Validação pendente:** clicar "buy" num mundo → `[BLOCK]` + carteira intacta.
