# Como foi feito — e como repetir

Este documento explica, passo a passo, como se chegou ao mod atual: o que se encontrou, porquê, e os comandos para repetir cada passo (por exemplo, numa versão diferente do jogo). Os endereços citados são da versão suportada (`DisneyUPC.exe`, timestamp `0x4E84AA53`); a referência completa está no [NOTES.md](../NOTES.md).

Todos os comandos correm a partir da pasta do projeto. Ferramentas usadas:

| Ferramenta | Para quê |
|---|---|
| Python 3 + `pefile`, `capstone` (`pip install -r requirements.txt`) | ler o `.exe`, desmontar código, scripts do projeto |
| Visualizador de eventos do Windows / `Get-WinEvent` | ver o código e endereço do crash |
| IDA Pro (opcional) | descompilar; as ferramentas em `re/` chegam para tudo o que foi feito |

---

## 1. O jogo crasha ao arrancar

**Sintoma:** abrir o jogo → fecha sozinho, sem mensagem.

**Diagnóstico:** o Windows regista o crash no log "Application":
```powershell
Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000; StartTime=(Get-Date).AddHours(-1)} |
  Where-Object Message -match DisneyUPC | Select-Object -First 2 | Format-List TimeCreated, Message
```
Resultado: `Exception code: 0xc0000005` (acesso inválido à memória) em `Fault offset: 0x003257a6` → endereço `0x400000 + 0x3257a6 = 0x7257a6`, dentro do próprio `DisneyUPC.exe`.

## 2. O código está encriptado no disco

Para ver o que está em `0x7257a6`, primeiro olhou-se para as secções do `.exe`:
```bat
python -I re\pe_info.py "C:\Games\Disney Universe.SteamGG.net\Disney Universe\DisneyUPC.exe"
```
```
b'.text'    0x1000   ...  8.0     <- entropia 8.0 = dados aleatórios = encriptado
b'.rdata'   0x8a5000 ...  4.89    <- texto/constantes normais
b'.kLZQlWb' 0xc50000 ...  7.98    <- secção extra; o entry point (0xc8a530) está aqui
```
O código (`.text`) está encriptado e uma secção extra (o *wrapper*/proteção) desencripta-o ao arrancar. Ou seja: **o código só pode ser lido da memória, com o jogo a correr.** As strings (`.rdata`) estão legíveis no disco.

## 3. Obter o código desencriptado

Como o jogo crasha em segundos, a forma mais fiável foi lançá-lo sob um **debugger mínimo em Python** que, no momento do crash, lê os registos, a pilha e copia a imagem inteira da memória (`0x400000`–`0x108e000`):
```bat
python -I re\crash_debugger.py re\dumps\crash.bin 90
```
O debugger usa a API de debug do Windows (`CreateProcess` com `DEBUG_ONLY_THIS_PROCESS`, `WaitForDebugEvent`, `Wow64GetThreadContext` porque o jogo é 32 bits e o Python 64 bits).

Com o jogo já a funcionar, também se pode copiar a memória sem crash:
```bat
python -I re\dump_running.py re\dumps\live.bin
```
E para abrir no IDA/Ghidra, reconstrói-se um `.exe` a partir do dump:
```bat
python -I re\rebuild_pe.py "C:\...\DisneyUPC.exe" re\dumps\crash.bin re\dumps\DisneyUPC_dump.exe
```
As ferramentas `re\find_strings.py`, `re\disasm.py`, `re\rtti.py` e `re\event_ctors.py` leem o dump `re\dumps\crash.bin` (ou o indicado na variável `DU_DUMP`).

## 4. Causa do crash: demasiadas threads

Na pilha do crash havia texto ASCII. Descodificado, dizia:
```
EXThreadManager2 : Create(Eurosound Main) failed - too many threads
```
O código no sítio do crash:
```bat
python -I re\disasm.py 0x725780 12
```
```
00725780  cmp esi, 0x18          ; tabela de threads tem 24 (0x18) posições
00725783  jl 0x725775
...
0072579e  call 0x9f6942          ; formata a mensagem de erro
007257a6  mov byte ptr [0], 1    ; crash propositado (assert)
```
O motor cria threads de trabalho **por cada núcleo do CPU** e só tem 24 posições. Com 16 threads lógicas + as threads fixas do motor (áudio, ficheiros, …) a tabela enche → crash. Em 2011 ninguém tinha 16 threads.

Para saber como o jogo conta os núcleos, procuraram-se as chamadas às APIs do Windows (`GetSystemInfo`, `GetProcessAffinityMask`) — está em `NOTES.md`. O jogo usa **`GetProcessAffinityMask`** em 3 sítios (`0x8e6373`, `0x95d793`, `0x95d8d5`) e conta os bits da máscara.

### Tentativas que não funcionaram
1. **Limitar a afinidade do processo** (`start /affinity F`, ou criar suspenso + `SetProcessAffinityMask`): o jogo **fecha logo** com código 0. A proteção relança/verifica algo e não gosta de afinidade limitada.
2. **Job Object com limite de afinidade** (aplica-se também a processos filhos): mesmo resultado.
3. Variável `NUMBER_OF_PROCESSORS`: o jogo não a usa.

### Solução
Deixar a afinidade real e **mentir só ao código do jogo**: o launcher (`client/dudbg.py`) põe um *breakpoint* em `kernel32!GetProcessAffinityMask`; quando é chamado, vê o endereço de retorno — se a chamada vem do `.text` do jogo, escreve a máscara `0xF` (4 núcleos) nos ponteiros de saída e devolve `TRUE` sem executar a função real. Chamadas da proteção ou do Windows passam normalmente.

## 5. Modo janela

O jogo abria em ecrã inteiro com resolução estranha. As chaves do `settings.xml` (`%LOCALAPPDATA%\Disney Interactive Studios\Disney Universe\settings.xml`, formato `<setting key=".." value=".."/>`) não são óbvias, por isso a correção é feita no Direct3D 9:

1. *Breakpoint* em `d3d9!Direct3DCreate9`; no retorno, `eax` = objeto `IDirect3D9` → `vtable[16]` = `CreateDevice`.
2. Em `CreateDevice` muda-se a estrutura `D3DPRESENT_PARAMETERS` (6.º argumento): `Windowed = TRUE` (offset `0x20`), `FullScreen_RefreshRateInHz = 0` (offset `0x30`).
3. No retorno de `CreateDevice`, lê-se o `IDirect3DDevice9` → `vtable[16]` = `Reset`, e faz-se o mesmo lá (o jogo chama `Reset` ao mudar de resolução).
4. Uma thread do launcher garante que a janela tem borda e 1280x720 (`SetWindowLongW` + `SetWindowPos`) sempre que o jogo a transforma em *popup*. O Direct3D escala a imagem para o tamanho da janela.

## 6. Continuar a correr sem foco

Procurou-se quem chama `GetForegroundWindow`:
```bat
python -I re\disasm.py 0x95d810 8
```
```
0095d810  call dword ptr [GetForegroundWindow]
0095d816  mov ecx, dword ptr [0xf9a610]     ; janela do jogo
0095d81c  cmp eax, ecx
0095d81e  sete al                           ; tem foco = (janela ativa == janela do jogo)
0095d822  mov byte ptr [0xf9a614], al
```
O launcher substitui `sete al` (`0F 94 C0`) por `mov al, 1; nop` (`B0 01 90`), depois de o código estar desencriptado. Minimizar continua a pausar (há uma verificação `IsIconic` logo a seguir).

> **Quando é seguro escrever no código do jogo?** Só depois de a proteção o desencriptar; senão a escrita é destruída ou corrompe a desencriptação. O launcher usa como sinal a **primeira chamada a `GetProcessAffinityMask` vinda do código do jogo** — nesse momento o `.text` já está desencriptado. É aí que aplica o patch de foco e instala os hooks de eventos (`on_game_ready`).

## 7. Encontrar os eventos do jogo

### 7.1 Strings
```bat
python -I re\find_strings.py "death|respawn|collect|unlock"
```
Dá pistas como `"Bailing out of on-death gamestats - %s killed itself!"` (usada por `0xa60af0`) e `"Player Death Coin Percentage"`.

### 7.2 RTTI (nomes das classes C++)
O jogo foi compilado com MSVC e **mantém RTTI**: para cada classe com funções virtuais existe uma string `.?AVNomeDaClasse@@`. A partir dela chega-se à *vtable*:

```
string ".?AVX@@"  (TypeDescriptor+8)
   ↑ referenciada por CompleteObjectLocator (+0xC)
        ↑ referenciado por vtable[-1]
```
```bat
python -I re\rtti.py --list "GameEvent_"
python -I re\rtti.py GameEvent_CharacterDeath
```
A lista revelou **o sistema de eventos do motor**: `GameEvent_CharacterDeath`, `GameEvent_PickupCollected`, `GameEvent_PlayerSpawn`, `GameEvent_MiniGame`, `GameEvent_LevelCompleted`, `GameEvent_ContentStatusChanged`, … (13 no total).

### 7.3 Construtores dos eventos
Cada evento é criado pelo seu construtor, que escreve a vtable no objeto (`mov dword ptr [eax], vtable`). Encontrando quem escreve a vtable, temos o construtor, e os argumentos do construtor são os dados do evento:
```bat
python -I re\event_ctors.py
```
```
GameEvent_CharacterDeath    ctor 0xbfd330  args 3
GameEvent_PickupCollected   ctor 0xbfd450  args 5
GameEvent_PlayerSpawn       ctor 0xbfd400  args 2
...
```
O código não está otimizado (usa sempre `push ebp; mov ebp, esp`), o que torna fácil encontrar o início das funções e ler os argumentos.

`client/events.py` põe um *breakpoint* em cada construtor e lê os argumentos da pilha (`[esp+4]`, `[esp+8]`, …). Também se fez hook de `0xa5fdd0` (soma uma estatística ao jogador: `(statId, quantidade)`) — hoje está **desligado por omissão** (`TRACK_STATS = False`): disparava em cada moeda e inimigo, e cada breakpoint pára o jogo um instante (travões); nenhuma check depende dele.

## 8. Interpretar os eventos (play-testing)

Com os hooks a gravar tudo em bruto (na altura em `client/events_raw.log`; hoje `logs/<data_hora>/events_raw.txt`), jogou-se um nível fazendo uma coisa de cada vez e cruzaram-se os tempos:

| Ação | O que apareceu |
|---|---|
| Apanhar moedas | `PickupCollected 0x60a00000 0 0x60400000 1.0` + stat `0x61a00060 +1` (`0x6040001c` = moeda de 5) |
| Matar inimigo | `CharacterDeath vítima=X killer=<tua personagem>` + stat `0x61a00001 +1` |
| Morrer | `CharacterDeath vítima=<tua personagem>` e ~70 ms depois `PlayerSpawn` |
| Apanhar frasco | `PickupCollected ... 0x60400034` + `ContentStatusChanged 0x64d27011` (cada frasco tem ID próprio: `0x64d27011`, `0x64d27012`, `0x64d27023`, …) |
| Challenge | `MiniGame obj 0 0x64f00000` (começou), depois estados `3` e `1` |
| Fim do nível | `LevelCompleted` |

Para saber que tipo de objeto é um endereço que aparece nos eventos (com o jogo a correr):
```bat
python -I re\rtti_live.py 0x629c240
```
```
0x629c240 .?AVPlayer@@
```

### Como se deteta "morreste"
O evento de morte não diz diretamente se a vítima é um jogador. A regra usada em `events.py`:
- quem recebe crédito de uma kill (stat `0x61a00001`) é uma personagem de jogador (só com `TRACK_STATS = True`);
- a vítima de uma morte seguida de `PlayerSpawn` é uma personagem de jogador;
- uma morte cuja vítima é uma personagem de jogador conhecida → `[MORTE]`.

---

## Adicionar um evento novo

1. Procura pistas: `re\find_strings.py`, `re\rtti.py --list <regex>`.
2. Encontra a função e os argumentos: `re\disasm.py <endereço> 60 --func`.
3. Em `client/events.py`, acrescenta ao dicionário `EVENT_CTORS` (para eventos `GameEvent_*`) ou um `dbg.add_bp(endereço, callback)` em `install()`. O callback recebe o contexto: `ctx.Ecx` = `this`, argumentos em `dbg.u32(ctx.Esp + 4*N)`. Deve devolver `False` (só observar).
4. Joga e compara `logs/<data_hora>/events_raw.txt` (pasta nova a cada execução) com o que fizeste. As linhas de jogabilidade (mortes, moedas…) não aparecem na consola, mas ficam sempre nesse ficheiro.

## Suportar outra versão do jogo (como se fez para a versão Steam 2024)

A versão Steam (`0x65F3ACCA`) foi **recompilada**: o código é outro (otimizado, os construtores dos eventos foram "inlined"), por isso nenhuma assinatura de bytes da versão 2011 serve (`re\sigmatch.py` encontrou 0 correspondências). Mas o `.text` **não está encriptado** no disco (entropia 6.49; a proteção é a `.bind` da Steam), por isso analisa-se o ficheiro diretamente, sem dump.

O que **não muda** entre versões, e por isso o mod usa:
- os objetos de evento têm o mesmo formato: `+0x8` = ID do tipo (`0x499000NN`), campos a partir de `+0xC`;
- todos os eventos passam por duas funções: *post* (em fila) e *send* (imediato), com o evento em `ecx`;
- os IDs das stats (`0x61a00001` kills, `0x61a00060` moedas), dos itens e dos frascos;
- as correções de núcleos (hook no Windows) e de janela (hook no Direct3D).

O que **muda** e é preciso encontrar (fica em `client/builds.py`): endereços de *post*, *send*, *stat add*, o patch de foco e o intervalo do `.text`. Encontra-se tudo automaticamente:
```bat
python -I re\find_build_addrs.py "<pasta do jogo>\DisneyUPC.exe"                        & rem código não encriptado
python -I re\find_build_addrs.py "<pasta do jogo>\DisneyUPC.exe" re\dumps\outra.bin      & rem código encriptado: precisa de dump
```
Âncoras usadas: RTTI → sítios que escrevem a vtable de cada `GameEvent_*` → primeira chamada com o evento pronto (a função usada por mais tipos de evento diferentes é o *post*); `push 0x61a00001` → *stat add*; `call [GetForegroundWindow]` → `sete` do foco. O *send* só é usado por 2 tipos (mortes), por isso pode não aparecer como candidato: confirma-se à mão vendo a chamada depois de escrever a vtable de `GameEvent_CharacterDeath` (`re\rtti.py` + `re\disasm.py`). O resultado das duas versões conhecidas bate com o que se encontrou à mão.

Para o mod instalar os hooks, o jogo tem de chamar `GetProcessAffinityMask` a partir do `.text` (é o sinal de que o código está pronto) — confirmado nas duas versões.

## Repetir para outra versão do jogo (método manual)

Se outro `.exe` tiver um timestamp diferente, os endereços mudam. Para o suportar:

1. Confirma se o código também está encriptado: `re\pe_info.py <exe>`.
2. Obtém um dump: `set DU_GAME_DIR=<pasta>` e `python -I re\crash_debugger.py re\dumps\outra.bin 90` (se essa versão não crashar, o dump é feito no fim do tempo).
3. Aponta as ferramentas para esse dump: `set DU_DUMP=re\dumps\outra.bin`.
4. Reencontra cada endereço da tabela do `NOTES.md` pelos mesmos caminhos:
   - eventos: `re\event_ctors.py` (funciona sozinho em qualquer versão com RTTI);
   - foco: `re\disasm.py` perto da chamada a `GetForegroundWindow`;
   - stats: `re\find_strings.py "Bailing out of on-death"` → função → chamadas a `0x61a00001`.
5. Atualiza os endereços em `client/` e o `SUPPORTED_BUILD` em `client/dudbg.py`.

A solução definitiva (roadmap) é a DLL com **assinaturas de bytes**: em vez de endereços, procura padrões de bytes únicos de cada função, o que funciona automaticamente em versões cujo código seja igual.
