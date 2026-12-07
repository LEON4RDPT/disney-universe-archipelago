# Disney Universe — mod Archipelago (PC)

🇬🇧 [English version](README.md)

Mod open source que liga o **Disney Universe** (PC, 2011 / relançamento Steam 2024) ao
[Archipelago](https://archipelago.gg), o randomizer multi-jogo, e corrige alguns problemas do jogo
em PCs modernos.

> **Estado: beta.** Jogável com Archipelago (checks saem, itens entram). É um protótipo em Python
> que controla o jogo por fora; a versão final será uma DLL que se põe na pasta do jogo
> (sem Python) — ver [Roadmap](#roadmap).

> **Projeto de fãs, não oficial.** Sem ligação à Disney, à Eurocom nem ao projeto Archipelago.
> Não inclui ficheiros do jogo — precisas da tua própria cópia.

---

## O que faz

**Correções**
- Acaba com o **crash ao arrancar em PCs com 16+ threads** (a tabela de threads do motor enche).
- **Modo janela** (1280×720, com borda) e o jogo **continua a correr sem foco**.

**Archipelago**
- **441 checks** enviados sozinhos: níveis concluídos (1.ª/2.ª vez), cenários concluídos, todos
  os colecionáveis (Ship in a Bottle, Drink Me Bottle, Grub, Fuzzy Dice, Gem, Combo Meal) e os
  3 level-ups de cada um dos 45 costumes.
- **Itens recebidos** no jogo: os 6 mundos (progressão, sem gastar moedas), costumes passam a
  poder ser comprados na loja e pacotes de moedas entram na carteira.
- **APWorld** (`apworld/disneyuniverse`, 441 locations, 59 itens, opção `goal`) e **ponte**
  (`ap/bridge.py`) que fala com o servidor.
- **Avisos no jogo:** um overlay pequeno no canto da janela mostra as mensagens do Archipelago
  — o que envias (amarelo), o que recebes (verde), checks entre outros jogadores (azul), quem
  entra/sai da sala e metas dos outros (roxo) — e avisos de ligação (servidor inacessível, ligação recusada, ligado), 15 s cada. Para avisos importantes
  usa-se a **caixa de diálogo nativa do próprio jogo** (pausa o jogo até carregares OK).

**Consola** — mensagens do Archipelago como no cliente normal (`X sent Y to Z (local)`), avisos e
comandos de teste para desbloquear mundos/costumes, ver preços, etc. Os launchers *all logs*
mostram também o debug (ids/offsets, checks, desbloqueios). Cada execução guarda os logs completos
em `logs/<data_hora>/`.

---

## Versões do jogo suportadas

O mod verifica o timestamp PE do `DisneyUPC.exe` e recusa versões desconhecidas (endereços
errados crashariam o jogo). Os endereços estão em [`client/builds.py`](client/builds.py).

| Versão | Timestamp PE | Tamanho | Estado |
|---|---|---|---|
| **2024 Steam** (SteamStub) | `0x65F3ACCA` | 9 121 496 B | ✅ **versão de referência** — tudo é feito e testado nela |
| 2011 retail | `0x4E84AA53` | 12 240 896 B | ⚠️ antiga: só correção do crash, modo janela e log de eventos |

Na versão Steam, a Steam tem de estar aberta e com sessão iniciada. O launcher arranca o jogo sem
debugger, neutraliza o anti-debug do SteamStub (`ThreadHideFromDebugger`), espera pelo entry
point original e só então se liga.

---

## Instalação

1. **Requisitos:** Windows 10/11 e o jogo (de preferência a versão Steam).
2. **Mod** — na [página de Releases](../../releases) descarrega `DisneyUniverseAP-<versão>.zip` e
   extrai-o para qualquer pasta. Já traz o seu próprio Python, não é preciso instalar mais nada.
   *(A correr a partir de um clone deste repositório: instala o
   [Python 3.10+](https://www.python.org/downloads/) com "Add python.exe to PATH" marcado e corre
   `pip install -r requirements.txt` na pasta do mod.)*
3. **APWorld do Archipelago** — descarrega `disneyuniverse.apworld` do mesmo release (ou gera-o com
   `python tools/build_release.py`), põe-no na pasta
   `custom_worlds` do Archipelago, cria o YAML do jogador (exemplo em
   [`ap/yamls/example.yaml`](ap/yamls/example.yaml)) e gera/aloja a seed como de costume
   (Archipelago 0.6.x).
4. **Servidor** — copia `runs/server.example.txt` para **`runs/server.txt`** (os launchers fazem-no
   sozinhos no 1.º arranque e abrem-no no Bloco de Notas) e preenche:
   ```ini
   ip=127.0.0.1
   port=38281
   slot=OTeuSlot
   password=
   game_dir=          # vazio = pasta Steam por defeito
   ```
5. **Jogar** — duplo clique num dos launchers da pasta **`runs/`**. Todos arrancam a ponte do
   Archipelago (em segundo plano, na mesma consola) e o jogo; ao fechar o jogo a ponte fecha.

   | Launcher | Janela | Consola |
   |---|---|---|
   | `windowed_all_logs.bat` | janela 1280×720 | debug/offsets + mensagens do Archipelago (sem mortes/inimigos/moedas) |
   | `windowed_archipelago_logs.bat` | janela 1280×720 | só mensagens do Archipelago (`X sent Y to Z`) + avisos |
   | `fullscreen_all_logs.bat` | ecrã inteiro do jogo | debug/offsets + mensagens do Archipelago (sem mortes/inimigos/moedas) |
   | `fullscreen_archipelago_logs.bat` | ecrã inteiro do jogo | só mensagens do Archipelago (`X sent Y to Z`) + avisos |

   Os logs completos (incluindo mortes, moedas, inimigos… que a consola já não mostra) ficam numa
   pasta nova a cada execução: `logs/<data_hora>/` — `events.txt` (mod), `events_raw.txt` (dados
   brutos dos eventos) e `bridge.txt` (ponte do Archipelago). As execuções antigas nunca são
   apagadas. O overlay do canto é garantido nos launchers **em janela**; em ecrã inteiro exclusivo
   o Windows pode desenhar o jogo por cima.
   Abre sempre o jogo por um launcher: fechar a consola fecha o jogo.

O mod e a ponte comunicam por ficheiros JSON em `data/` (criada no 1.º arranque):
`checks.json` / `collectables.json` (checks → servidor), `inbox.json` (itens → jogo) e
`ap_messages.jsonl` (mensagens/avisos do Archipelago → overlay do canto).

---

## Comandos da consola

| Comando | O que faz |
|---|---|
| `unlock <mundo\|costume\|0xid>` / `lock ...` | abre/fecha um mundo (`pirates`, `alice`, `lionking`, `monsters`, `aladdin`, `walle`) ou costume — fica em `data/save.json` |
| `status` | estado dos mundos |
| `costumes` | lista os 45 costumes: id, preço, estado |
| `price <id>` / `world_price [n]` | preço de um item / define o preço dos mundos |
| `money [n]` | **só testes** — dá moedas (por defeito +10000) |
| `hello [pause]` | **teste** — mostra a caixa de diálogo nativa do jogo |
| `notify [check\|item\|warn\|other\|player] <texto>` | **teste** — mostra uma mensagem no overlay do canto |
| `help` | lista de comandos |

Os nomes antigos em português (`desbloquear`, `estados`, `preco`, `dinheiro`, `ola`, `aviso`, `ajuda`...) continuam a funcionar.

---

## Como funciona (resumo)

O mod é um **debugger WOW64 minúsculo em Python** (`client/dudbg.py`) que arranca o jogo (32-bit)
e o altera em memória — nenhum ficheiro do jogo é modificado no disco.

- **Crash:** `GetProcessAffinityMask` é falsificado (4 núcleos) só para chamadas do código do jogo.
- **Janela:** `D3DPRESENT_PARAMETERS` alterado em `IDirect3D9::CreateDevice` / `Reset`.
- **Eventos:** todos os `GameEvent_*` do motor passam por uma função de post/send; um breakpoint
  lá alimenta o log e a deteção de checks. (O breakpoint de `PlayerStats::Add` — moedas/inimigos —
  está desligado por omissão: disparava em cada moeda e causava travões; `TRACK_STATS` em `events.py`.)
- **Agir dentro do jogo** (desbloqueios, moedas, diálogos) usa *code caves*: num breakpoint a
  thread é desviada para uma rotina injetada que chama as funções do próprio jogo e depois volta.

Detalhes: [docs/OVERVIEW.md](docs/OVERVIEW.md) (inglês) e as notas detalhadas em `docs/`
([COMO_FOI_FEITO.md](docs/COMO_FOI_FEITO.md), [CHECKS.md](docs/CHECKS.md),
[COSTUMES.md](docs/COSTUMES.md), [DESBLOQUEIO_MUNDOS.md](docs/DESBLOQUEIO_MUNDOS.md),
[SAVEFILE.md](docs/SAVEFILE.md)) e [NOTES.md](NOTES.md).

---

## Problemas comuns

| Sintoma | Causa / solução |
|---|---|
| `'python' não é reconhecido` | Python não está no PATH. Reinstala marcando "Add python.exe to PATH". |
| `ModuleNotFoundError: No module named 'pefile'` | Falta `pip install -r requirements.txt`. |
| `DisneyUPC.exe not found in ...` | O jogo está noutra pasta → preenche `game_dir` em `runs/server.txt`. |
| `Unsupported DisneyUPC.exe build` | Versão do jogo não suportada → ver tabela acima. |
| O jogo fecha logo ao abrir pelo atalho normal | É o bug original dos 16+ núcleos. Abre por um launcher de `runs/`. |
| A 1.ª morte só aparece no respawn (em `events.txt`) | Normal: o mod só sabe qual é a tua personagem depois de morreres uma vez (o sinal pelos kills está desligado com `TRACK_STATS = False`). |

---

## Ferramentas usadas

- **Python 3** com `pefile`, `capstone` e `websockets`
- **IDA Pro 9** com o decompilador Hex-Rays e o [ida-pro-mcp](https://github.com/mrexodia/ida-pro-mcp)
  (controlar o IDA a partir de um assistente de IA)
- **Claude Code** (engenharia reversa e código assistidos por IA)
- O **RTTI MSVC** do jogo (nomes das classes) e a build sem otimizações (frame pointers em todo o
  lado), que facilitaram muito a análise
- **Archipelago 0.6.9** (desenvolvimento e testes do APWorld)

---

## Roadmap

- ✅ Correção do arranque, modo janela, correr sem foco
- ✅ Deteção de eventos, desbloqueio de mundos/costumes, save persistente do mod
- ✅ Checks do Archipelago, APWorld, ponte, itens recebidos no jogo
- ✅ Avisos no jogo (overlay + diálogo nativo)
- ✅ Mensagens do Archipelago + avisos de estado da ligação na consola e no overlay
- ⬜ **DLL proxy** (`dinput8.dll`) com **assinaturas de bytes** em vez de endereços fixos — sem
  Python, funciona em mais versões
- ⬜ Sequenciamento na lógica do APWorld; mais eventos (badges, que challenge é)

Lista completa: [ROADMAP.md](ROADMAP.md).

---

## Contribuir

Relatórios de bugs, logs e pull requests são bem-vindos — ver [CONTRIBUTING.md](CONTRIBUTING.md).
**Nunca anexes ficheiros do jogo** (executáveis, dumps de memória, bases de dados do IDA).

## Licença

[MIT](LICENSE) © 2026 Leonardo Avram. A licença cobre só o código e a documentação deste projeto;
o Disney Universe e todos os seus conteúdos pertencem aos respetivos donos.
