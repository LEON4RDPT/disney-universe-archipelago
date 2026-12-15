# Roadmap

Visão geral do trabalho por fazer. Detalhe técnico do desbloqueio de mundos em
[docs/DESBLOQUEIO_MUNDOS.md](docs/DESBLOQUEIO_MUNDOS.md); a história passo a passo em
[docs/COMO_FOI_FEITO.md](docs/COMO_FOI_FEITO.md).

## 🚧 Em falta (próximos passos, 2026-11-29)

- [ ] **Offsets ainda por encontrar (build 2024)**
  - [ ] objeto global do `GameStateManager` e os 4 `ContentManagers`
        ([DESBLOQUEIO_MUNDOS.md §2](docs/DESBLOQUEIO_MUNDOS.md)) — necessários para as flags
        `+0x192`/`+0x193` sem passar pelo byte mestre
  - [ ] **pausa real do jogo**: `RequestPauseGame` (`0xA71780`, evento `0x89900005`) não tem efeito
        no PC (o único ouvinte é um nullsub) — encontrar a pausa do menu (Esc) para avisos sem
        diálogo
  - [ ] escrita do nível de costume ([COSTUMES.md §8](docs/COSTUMES.md), "Falta")
  - [x] pares de fim de cenário dos 6 mundos (`SCENARIO_END_LEVELS`, 18/18), cadeias de níveis
        (`LEVEL_CHAINS`, 18/18) e bases dos frascos (`JAR_BASE_POS`, 18/18) — todos com amostra
        (2026-12-15: `tools/check_coverage.py` = 422/441 locations já vistas no jogo; as 19 em
        falta têm todas um check irmão visto, exceto a conclusão de Alice S2 L1)
  - [ ] mais eventos: badges/fatias, que challenge é, em que nível se está
- [ ] **Traps + filler (spawn no jogo)**
  - [ ] filler hoje = só moedas (`Coins_100…2500`, `Coins_Random`, `Coins_Jackpot`) e `Nada`
        ([CHECKS.md §6](docs/CHECKS.md)) — rever a distribuição e acrescentar filler útil
  - [ ] **traps**: definir a lista (ex.: `Punishment` −500 moedas — o caminho da carteira já
        existe; spawn de inimigos, congelar/atordoar o jogador, etc.), encontrar os offsets de
        cada um e aplicá-los pela fila de code caves, só em gameplay
  - [ ] opções no YAML (percentagem de traps, tipos ativos) no APWorld + itens em
        `tools/gen_ap_data.py`; aviso no overlay quando um trap/filler chega
- [ ] **Gestão de saves por sessão (acabar com o `reset_save.bat` a cada ligação)**
  - [ ] hoje a ponte arquiva o `data/` quando muda a seed/slot (`ensure_session`,
        `data/ap_session.json`), mas o **save do próprio jogo** (`AUTOSAVE_00000000` em
        `Documents\My Games\...`) continua com os desbloqueios/progresso da sessão anterior
  - [x] o `data/save.json` do mod (mundos/costumes desbloqueados) também é arquivado e limpo
        ao mudar de sala (2026-12-15); o `world_price` mantém-se
  - [ ] um save do jogo por (seed, slot): ao arrancar, guardar o autosave atual na pasta da
        sessão anterior e repor (ou criar limpo) o da sessão nova — automático, sem `reset_save`
  - [ ] voltar à mesma sala repõe o save dessa sala; validar com 2 seeds alternadas
        ([SAVEFILE.md](docs/SAVEFILE.md))

## ✅ Feito

- [x] Arranque sem crash (16+ núcleos), janela 1280x720, correr em segundo plano (launchers `runs/*.bat`)
- [x] Feed de eventos em tempo real: mortes, kills, moedas, frascos, challenges, nível concluído
      (desde 2026-11-29 só no `logs/<data_hora>/events.txt` — a consola já não mostra a jogabilidade)
- [x] **Logs e consola (2026-11-29):** a ponte imprime as mensagens do servidor (`PrintJSON` →
      `X sent Y to Z (local)`, nomes via `GetDataPackage`) como o cliente normal do AP; modo
      *archipelago logs* = só isso + avisos; modo *all logs* = debug/offsets sem a jogabilidade;
      logs completos numa pasta nova por execução (`logs/<data_hora>/`)
- [x] **Overlay (2026-11-29):** mensagens do AP que te dizem respeito + avisos de ligação
      (servidor inacessível / recusada / ligado / meta) via `data/ap_messages.jsonl`; deixou de
      copiar cada linha da consola (causava travões); avisos locais `Check:`/`Received:` atrás de
      `HUD_LOCAL_NOTICES`; aviso de moedas recebidas comentado
- [x] **Menos travões (2026-11-29):** breakpoint de `PlayerStats::Add` (moedas/inimigos) desligado
      (`TRACK_STATS = False`) — nenhuma check depende dele
- [x] **Comandos em inglês (2026-11-29):** `unlock`, `lock`, `status`, `costumes`, `price`,
      `world_price`, `money`, `hello [pause]`, `notify`, `help`; mundo `pirates` aceite; os nomes
      PT antigos continuam como aliases
- [x] **Desbloqueio de mundos por comando** — os 6 mundos registados
      (`unlock pirates|alice|lionking|monsters|aladdin|walle`), tile + mundo + níveis,
      **validado em runtime (2026-11-09)**
- [x] **Save persistente do mod** — `data/save.json` com secção por categoria
      (`unlocked.worlds`; chaves extra preservadas), vem com o **Alice** pré-desbloqueado e é
      re-aplicado no arranque pelos launchers `runs/*.bat` — **re-aplicação validada em runtime (2026-11-09)**
      (os três bugs de timing/rebuild estão documentados em docs/DESBLOQUEIO_MUNDOS.md §8)
- [x] Infra de RE: sensores `[UI]` (o que a UI lê para o cadeado), fila de
      `SetContentLockedState` remoto (criação de conteúdo dentro do processo), bypass em
      `GetContentLockedState`
- [x] **Ids dos 5 mundos corrigidos (2026-11-11)** — teste controlado 5/5 provou que os ids
      `0x414` estavam **rodados** (o carrossel NÃO segue a ordem crescente dos ids; os tiles
      estavam certos e é por isso que tudo entrava) — `WORLDS`/`ID_LABEL` corrigidos,
      DESBLOQUEIO_MUNDOS §4 com a prova nas logs
- [x] **Hover sem spam de logs (2026-11-11)** — `[SELECAO]`/`LOCKQ` dedup por (id, caller):
      1 linha por par em vez de ~30/s (o bypass continua a correr em todas as chamadas)

## 🎯 Próxima etapa — desbloqueio de costumes

- [x] **Categoria confirmada em IDA:** costumes = `0x616xxxxx` (`(id & 0x3FF00000) == 0x21600000`,
      prova no rotutor de preços `sub_491DF0`); widget `sub_516FE0` lê **prim** (estado) + **aux**
      (existência) da tabela uid (registos de 20 B) — ver [docs/COSTUMES.md](docs/COSTUMES.md)
- [x] **[docs/COSTUMES.md](docs/COSTUMES.md) criado** com a tabela dos **45 ids + preços**
      (patamares 100/400/500/600 — extraída em runtime pelo comando `costumes`)
- [x] **Comandos:** `costumes`, `price <id>`, `unlock|lock 0x616xxxxx` (bytes + Set
      remoto, mesmo padrão dos mundos) + registo em `data/save.json` (`unlocked.costumes`) —
      **validado em runtime (2026-11-10)**: Set executado no processo e save gravado
- [x] **`money [n]` (SÓ TESTES):** soma à carteira pelo mesmo caminho do debug próprio
      "Get Rich Quick!" do jogo (`A88700`/`A88650` no set `[0xD59B60]`, cap 999999) —
      **validado em runtime:** `carteira 0 -> 10000 -> 15000`
- [ ] Confirmar na UI (manual): abrir o ecrã de costumes depois de `unlock 0x616…` e ver o
      cadeado desaparecer; correr `costumes` **com o ecrã aberto** para popular a tabela uid
      (pares prim/aux — no arranque ela está vazia)
- [ ] Estrutura costume → níveis ("level up"): hipótese **descartada para o aux** — o par é a
      **linha do grid** (2 costumes diferentes, ver COSTUMES.md §3); level-up continua por achar
- [x] **Mapa id→nome dos costumes: 36/36 CARTÕES feitos** por testes `unlock <id>` (2026-11-10,
      tabela completa em COSTUMES.md §3 — ex.: `0c`=Jack Sparrow, `8e`=Blackbeard, `6b`=Quorra,
      `1d`=Iago, `20`=RedQueen) + aliases por nome no comando (espaços→`_`, mundos→`_costume`)
      + convencionalismos `special1/2/3` (t-shirts) ainda sem ids.
- [x] **Roster de costumes 45/45 COMPLETO (2026-11-11)** — os 8 últimos #1 por level-up
      (`8c 78 70 09 28 31 17 1e`) + **White Rabbit `26` deduzido por eliminação** (único
      preço-100 por mapear; confirmar com um level-up/sonda quando se jogar) — COSTUMES.md §3;
      comandos por nome funcionam nos 45.
- [x] **Semântica "desbloquear a COMPRA" (2026-11-10):** `unlock <costume>` já **não dá o
      costume** — regista `PURCHASE_IDS` + item em estado 1 (bloqueado com preço), save em
      `unlocked.costumes`; `lock` remove. Os 9 preço 100 não precisam (default do jogo).
      Descoberta: a compra **não passa** pelo Set core — ver COSTUMES.md §5.
- [ ] **Decisão de design (2026-11-11):** nesta fase **todos os costumes passam a 1000 moedas**
      (preço único, independentemente do patamar original 100/400/500/600); os checks do
      Archipelago **não dão o costume directamente** — desbloqueiam a **possibilidade de compra**
      (o jogador ainda paga as moedas). Liga-se às etapas "bloquear a progressão por omissão"
      (compra normal bloqueada) e "receber items"

## 📍 A seguir — checks de Archipelago *(outro dia)*

- [ ] **Checks com collectables dos mundos** — esquema ✅ **definido (2026-11-10)** em
      [docs/CHECKS.md](docs/CHECKS.md) §1b: `Check_<Mundo>_Scenary<N>_Level<N>_Colectable<1..3>`,
      1× cada → **27/mundo = 162**; codificação validada `0x64d27 LL JJ` (2+3+3 = 8 frascos ✓);
      estado persistente = item de conteúdo ✓
- [ ] **Convenção de checks de NÍVEIS (2026-11-10)** → **[docs/CHECKS.md](docs/CHECKS.md)**:
      `Check_<Mundo>_Scenary<N>_Level<N>_firstTry|secondTry` (2 por nível → **108**; estrutura
      3 cenários × 3 níveis × 6 mundos); sinal `LevelCompleted` passa a logar o par
      `nó A -> B` (Piratas S1 mapeado: `0160/0161/0580`); pendente: estado do `secondTry`.
      **Checks de costume DECIDIDAS: 45 × 3 = 135** (→ 405 locations totais; filler 365 — ver
      CHECKS.md §1c/§6).
- [ ] **Checks de costumes por level-up**:
  - [x] **Sinal encontrado e validado (2026-11-10):** evento `WeaponUpgraded` (`0x4990000A`,
        máquina `MotorFunction_LevelUp`) — `f1` = uid do costume, `f3` = passo 1..3
        (1→2, 2→3, 3→4); log `[LEVELUP] … subiu de nível X -> Y (check X/3)` implementado em
        `events.py` (validado: Angelica `0x6160008c` ao lvl max, 3 eventos) — COSTUMES.md §8
  - [ ] tabela **costume + nível → location check** (uma check por level-up — **45×3 = 135** ✅)
- [x] **Registo das checks de CENÁRIO em `data/checks.json`** (json à parte do save, 2026-11-11):
      `Check_<Mundo>_Scenary<N>_firstTry|secondTry` gravados pelo sinal `sub_523E60` (fim de
      cenário) + `LevelCompleted` — **validado ao vivo 2×**: S1 `secondTry` (12:19) e S2
      `firstTry` (12:51, entrada `0x41400433`); corrigido no mesmo dia a **chave do mapa = f0**
      (o f1 do final é o nó de aterragem partilhado `0x41400580`, não é um nível — o registo do
      S2 saiu como Scenary1 e foi corrigido à mão). Pares novos entram em `pending` — CHECKS.md §7.
- [x] **Registo dos colectáveis (frascos) — `data/collectables.json` (2026-11-11):** JSON com a
      chave `<mundo>.scenary<N>.level<L>.colectable<J>` → `{"adresso": uid, "obtido_em": data}`;
      **pré-populado 162/162 = 6 mundos × 27** (frascos em todos os mundos): Piratas com
      S1+S2 reais (timestamps das logs) + S3 estrutural, e **135 esqueletos** (`adresso: null`)
      p/ alice, lionking, monsters, aladdin, **wall-e** (grafia da key — `CHECK_WORLD_KEY`
      converte `walle`); gravação automática (`ContentStatusChanged`, uid `0x64d2X000|LLJJ` —
      codificação PROVADA só p/ Piratas; outros mundos = **derivação automática**: 1 frasco-do-S1
      de amostra → +26 endereços preenchidos pelo próprio mod (`_derive_skeletons`, testado)),
      mundo do cursor + resolvedor de pendentes por cursor mapeado — CHECKS.md §8.
      Testado em unidade (162, preenchimento de esqueleto, derivador, pendente limpo ✓).
- [x] Registo das RESTANTES checks (2026-11-11): níveis (`_record_try_check`, cadeia por
      mundo → L1/L2/L3) e level-ups de costume (`_record_costume_check`, alias via
      `COSTUMES`) em `data/checks.json`; cenários de outros mundos ficam em `pending` até
      amostrar o f0 (1 fim de cenário por mundo). Ponte construída: `ap/bridge.py`
      (LocationChecks + inbox) — **E2E validada** (31 checks enviados, 29 itens recebidos e
      aplicados no jogo, dedup por uuid, meta `all_worlds`).

## 🔒 A seguir — bloquear a progressão por omissão

- [x] **Alternativa simples implementada (2026-11-10):** `world_price 50000` — preço dos tiles
      (`[D56E04]→+64`, fonte única lida por paywall/afford/débito) → a compra normal de mundos
      exige 50k; persiste em `world_price` + re-aplica no arranque; `unlock`/AP não lêem
      preços ✓ — ver DESBLOQUEIO_MUNDOS.md §9. (Cobre só compras por moedas; níveis e
      `ContentSetter::Unlock` ficam para a intercepção abaixo.)

- [ ] Interceptar `SetContentLockedState` (`0x5DFA20` — já é bp): **deixar passar só os Sets
      vindos da cave do mod** (endereço de retorno = cave) e ignorar os do jogo — a compra com
      moedas, a progressão de níveis e o `ContentSetter::Unlock` deixam de desbloquear qualquer
      coisa
- [x] **Gate de compra de costumes com allow-list `PURCHASE_IDS` (IMPLEMENTADO 2026-11-11):**
      "pode-comprar?" a meio (`0x6303ED` loja, uid directo de EAX/ECX + rede `0x5187D1`) força
      falso + commit `sub_62E630` bloqueado em `0x62E781` **antes do débito** (epílogo `0x62E96A`,
      `Esp=Ebp-0x38`) — nunca se perde moedas sem ganhar o costume. **Validado ao vivo:** compras
      da Quorra e do Iago negadas com `[BLOCK] … sem débito` ✓ e **sem crash** ✓ (o 1.º skip usava
      `Esp=Ebp-12` → AV `0xc0000005`; corrigido). Afford em 2 iterações: entrada+mapa reproduzido
      deu `uid=?` → pontos a meio com o uid do jogo. Kill-switch `GATE_COSTUME_PURCHASE` —
      COSTUMES.md §5. Falta confirmar: botão/dialogo já não habilita (linha `[BLOCK] … (UI)`).
- [x] **Compra de MUNDOS por moedas BLOQUEADA (2026-11-11):** mundos só por `unlock` (e
      depois AP) — afford do cartão negado (`0x5187D1`, `_purchase_denied` cobre tiles/mundos) +
      commit `sub_513B90` cortado em `0x513D4A` **antes** do unlock (`0x513D4E`) e do débito
      (`0x513DC5`), saltando para a saída de recusa do próprio jogo → **zero dinheiro mexido**;
      kill-switch `GATE_WORLD_PURCHASE` — DESBLOQUEIO_MUNDOS §9. **Validação em runtime pendente.**
- [ ] **Bloquear os "get_costumes" de fim de cenário (bloqueio IMPLEMENTADO 2026-11-11):** os dois
      funis de escrita de estado estão fechados para `0x616xxxxx` — bp novo em `sub_491CA0`
      (arg2=2 bloqueado, salvo commit da compra `sub_62E630` e auto-own preço-100) + filtro no Set
      core existente (só a cave do mod passa = AP dá o item); kill-switch `BLOCK_COSTUME_PROGRESS`;
      sinal/sensor `[CENARIO]` em `sub_523E60`. **Falta validação em runtime:** passar um cenário
      sem desbloquear personagens → `[BLOCK] …` no log, compras/auto-own intactos e compras a
      persistir num reinício (senão estreitar o bloqueio ao chamador `sub_523E60`) — detalhe em
      [docs/CHECKS.md §7](docs/CHECKS.md#7-registo-em-datachecksjson--checks-de-cenário-2026-11-11).
- [ ] Validar: comprar um mundo com moedas não abre; terminar um nível não desbloqueia o seguinte;
      **só** `unlock <x>` (ou um item do Archipelago) muda o estado
- [ ] Sincronizar com `data/save.json`: estado default = bloqueado, desbloqueios = comandos/AP

## 🔌 Depois (visão geral)

- [x] **APWorld (BETA PRONTA, 2026-11-11):** `apworld/disneyuniverse` — 441 locations
      (108 níveis + 162 frascos + 135 costumes + 36 cenários), 59 itens (6 mundos
      progression + 45 possibilidades useful + filler de moedas), lógica plana por mundo,
      `goal` option, 10/10 testes em Archipelago 0.6.9 (source em `Desktop\Archipelago`,
      world ligado por junction) + geração smoke validada. Tabelas por `tools/gen_ap_data.py`.
- [x] **Receber items (beta):** inbox `data/inbox.json` (mundos sem gastar moedas,
      possibilidades de compra, moedas) + re-assert das possibilidades contra o "load que
      descarta o Set" (`_reassert_purchase_items`, 1 Hz + lista de mundos) — validado:
      compra de costume a funcionar com carteira cheia e estado persistente entre arranques.
- [ ] **DLL proxy** (`dinput8.dll`) com consola própria e **assinaturas de bytes** em vez de
      endereços fixos → sem Python, funciona em mais versões
- [ ] Identificar mais eventos (badges/fatias, que nível é, que challenge é)
