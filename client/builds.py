"""Per-build addresses. Key = PE TimeDateStamp of DisneyUPC.exe.

Everything else in the mod (event layout, type ids, stat ids, D3D9 and affinity fixes) is the same for
all builds; only these code addresses change when the game is recompiled. How each one was found is in
docs/COMO_FOI_FEITO.md ("Suportar outra versão do jogo").
"""

BUILDS = {
    0x4E84AA53: {
        "name": "2011 (SteamGG/RLD)",
        "text": (0x401000, 0xCA5000),
        # EXGameEvent post (queued, `push 0; mov ecx, event; call`) and send (immediate, `mov ecx, event; call`)
        "event_post": 0x508330,
        "event_send": 0x5083C0,
        # PlayerStats::Add(statId, amount), __thiscall
        "stat_add": 0xA5FDD0,
        # focus check: hasFocus = (GetForegroundWindow() == gameHwnd) -> force true
        "focus_patch": (0x95D81E, bytes.fromhex("0f94c0"), bytes.fromhex("b00190")),
    },
    0x65F3ACCA: {
        "name": "2024 (Steam re-release)",
        "app_id": 316260,
        # original entry point behind the SteamStub (.bind) loader, from its header (no encryption, flags 0x6)
        "oep": 0xAAAD28,
        "text": (0x401000, 0xB0D4E8),
        "event_post": 0x747BA0,
        "event_send": 0x747C20,
        "stat_add": 0x4FE6D0,
        # sete byte ptr [0xcc1ac0]  ->  mov byte ptr [0xcc1ac0], 1
        "focus_patch": (0x9E3AAF, bytes.fromhex("0f9405c01acc00"), bytes.fromhex("c605c01acc0001")),
        # content/unlock system — build de referência (docs/DESBLOQUEIO_MUNDOS.md)
        "content_name": 0x6A6750,        # __cdecl (id) -> char* ; busca binária na tabela de nomes
        "selection_query": 0x5DFA60,     # GetContentLockedState, __fastcall: id em ECX
        "set_content_locked": 0x5DFA20,  # SetContentLockedState, __fastcall: id em ECX, estado em DL
        # sites onde o widget lê o estado DIRETAMENTE ao mapa (call sub_492CA0; chave em [esp], mapa em ECX)
        "lock_check_sites": [0x516EBB, 0x51714F, 0x5171A8, 0x5173C7],
        # master switch: se byte [0xd59baa] != 0, GetContentLockedState devolve logo 0 (desbloqueado)
        "unlock_master_byte": 0xD59BAA,
        # GameStateManager global: flags +0x192 Allow Selection Of Locked Content, +0x193 Unlock Selections
        # (getters 0x48D0B0 / 0x4fbf50, setters 0x4fbf30 / 0x4fbf40) — endereço do objeto ainda por confirmar
        # carteira/estatísticas (docs/COSTUMES.md) — usados pelo comando de debug "dinheiro"
        "stat_get": 0xA88700,          # __thiscall set->Get(statId) -> valor (callee limpa: retn 4)
        "stat_set": 0xA88650,          # __thiscall set->Set(statId, valor) (retn 8)
        "wallet_obj": 0xD59B60,        # objeto do jogo onde vive a carteira (os comandos próprios
                                        #   "Get Rich Quick!"/"Get Poor Quick!" usam-no — registo em 0x4FCB50)
        "wallet_stat": 0x60400000,     # statId da carteira (paywall sub_516A30 lê por aqui)
        # preços de desbloqueio (núcleo sub_491DF0) — ver docs/COSTUMES.md
        "price_reg": 0xD56838,         # registo de listas: chave 0x60A00000 -> lista da loja (costumes)
        "price_list_key": 0x60A00000,
        "price_arr_count": 0xD5A740,   # array de preços 0x617xxxxx (count; base em 0xD5A744,
                                        #   entrada: valor+8=id, valor+92=preço)
        "price_arr_base": 0xD5A744,
        "price_tile_map": 0xD56E04,    # mapa de tiles 0x624xxxxx (valor+64 = preço)
        "uid_map_count": 0xD56E68,     # tabela uid -> registro de 20 B {uid, +4, +8, prim@+0xC, aux@+0x10}
        "uid_map_base": 0xD56E6C,      #   (sub_4926C0; os sites [UI] 0x51714F/0x5171A8 leem prim/aux)
        # progressão/fim de cenário (docs/CHECKS.md §7; ROADMAP "bloquear get_costumes")
        "content_setter": 0x491CA0,    # escrita directa de estado (thiscall: uid, arg2; retn 8)
                                        #   arg2=1 tranca, arg2=2 destranca — é o funil das compras E
                                        #   da progressão; bp para BLOQUEAR desbloqueios de personagem
        # comando de debug do próprio jogo "End Level" (registo GameFlow 0x4FCB50) — __cdecl sem args;
        #   não faz nada no hub/menu (nível 0x61700006/07/2A); põe [nível+0x39D]=1 — só TESTES (endlevel)
        "end_level": 0x4FC9C0,
        # comando de debug do jogo "Instant Death" (grupo "Player", registo ~0x5DDBE6): __cdecl sem
        #   args; mata o personagem do jogador 0 (que renasce normalmente) — usado pelo DeathLink
        "instant_death": 0x5DD710,
        # --- traps/itens em jogo (TESTES: star / powerup / spawnpickup / spawnenemy) — IDA 2026-12-07 ---
        "level_cur": 0xD4E698,         # u32 nível actual (sub_A3F770 só o lê); hub/menu = HUB_LEVELS
        "players_arr": 0xD4D1A0,       # [arr][0] = jogador 0 (sub_A25B80); +0x30 = entidade do personagem
        "ent_pos": 0xE4,               #   (sub_A26DE0); posição x,y,z em +0xE4/+0xE8/+0xEC (entidades)
        "spawn_pickup": 0x5CF8B0,      # stdcall(defId, qtd, &pos, &vel, f32, u8, u32, f32) retn 20h —
                                        #   dispara PickupSpawned; defId 0x481xxxxx, item = [def+0x30]
        "pickup_reg": 0xD5C7D8,        # registo defId -> def (sub_68A4C0): +0x20 = {arr 12B {id,obj,next}, n}
        "pickup_star": 0x48100058,     # DefPickupNode, item 0x60400020 (= stat nível da arma) -> level up
        "pickup_powerup_vts": (0xBB97B0, 0xBB96F0, 0xBB9750, 0xBB9690),  # DefPickupPowerUp{,Skull,Fairy,Teeth}Node
        "enemy_spawn": 0x4D7C00,       # EnemySpawner::Spawn thiscall(origem, EnemySpawnPosition, ptr|0, idx) retn 10h
        "enemy_mgr_table": (0xD5DC84, 0xD5DC88, 0x61E00000),  # tabela {id, obj} -> EnemySpawner do nível
                                        #   (+0xC n / +0x10 arr = EnemySpawnPosition, posição em +0xE4)
        "spawnable_vt": 0xBBEA5C,      # SpawnableObject (16 B): +4 ref, +8 def do inimigo (ref), +0xC template;
                                        #   vtable[0] = dtor(1) liberta +8 e o objecto (sub_603340)
        "scenary_end": 0x523E60,       # rotina de fim de cenário ("Unlocking %s" + tabela D59AFC) —
                                        #   só dispara no fim de CENÁRIO (validado 1/1 nos logs)
        "purchase_commit": (0x62E630, 0x62E971),  # sub_62E630 (tamanho 0x341): commit da compra —
                                        #   NUNCA bloquear aqui o ContentSetter (débito antecede)
        # gate de COMPRA de costumes (allow-list PURCHASE_IDS — COSTUMES.md §5):
        "purchase_gate": 0x62E781,     # commit a meio: preço já lido, DÉBITO por fazer — saltar
        "purchase_gate_epilogue": 0x62E96A,  #   para o epílogo (pop edi/esi/ebx; mov esp,ebp; …)
        "afford_check": 0x6303ED,      # meio de sub_630370 ("pode-comprar?" da loja): EAX = uid
                                        #   (0xFFFFFFFF = sem selecção); saltar para 0x6304AB
                                        #   com Ebx=0 (epílogo põe al=0) e Esp=Ebp-0x18
        "afford_check_epilogue": 0x6304AB,
        "costume_menu_sel": 0x62EAD4,  # UIControllerCostumeManager::update (sub_62E980, vtable
                                        #   0xBC3350[7]), logo após sub_630BB0(tile, this+0x42C):
                                        #   EDI = CostumeInfo do costume mostrado no tile (0 = nenhum),
                                        #   uid em [EDI+8] (igual ao commit sub_62E630) — só observar
        "afford_check_widget": 0x5187D1,  # meio de sub_5187A0 (widget genérico): ECX = uid
        "afford_check_widget_epilogue": 0x5187E7,  #   (sem frame pointer — pops comem os
                                        #   registos guardados; ESP fica como está)
        # gate de COMPRA DE MUNDOS por moedas (bloqueada — só comandos/AP):
        "world_purchase_gate": 0x513D4A,  # sub_513B90: uid (tile) em EBX, antes do unlock
                                        #   (0x513D4E) e do débito (0x513DC5)
        "world_purchase_gate_target": 0x513DD4,  #   saida de recusa do próprio jogo (ESP intacto)
        # diálogo de sistema NATIVO (UIControllerSystem) — evento MWEventOnRequestCreateDialogue
        # 0x89900012, tratado por MWSystemManager sub_60D6F0 (usa o texto do evento se não vazio,
        # senão o id de localização). Mesmo caminho do "user message" do jogo (sub_A6B840 case 1).
        "mem_alloc": 0x99F130,         # __cdecl (size, 0) -> ptr
        "wstr_ctor": 0x9A3770,         # EXWString::EXWString(const wchar_t*), thiscall, retn 4
        "dlg_event_ctor": 0xA6C980,    # thiscall (sender, type, EXWString*, style, a6, a7), retn 18h
                                        #   style -> nº de botões dword_B49038 (1 = só "OK")
        "pause_req": (0xA71780, 0xD51DD8),  # thiscall [0xD51DD8]->RequestPause(bool, motivo), retn 8
                                        #   (evento 0x89900005; no PC o único ouvinte é um nullsub)
    },
}
