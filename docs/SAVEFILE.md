# Disney Universe — formato dos saves

Investigação da versão PC 2011 (`DisneyUPC.exe`, timestamp PE `0x4E84AA53`, image base `0x400000`). O objetivo é documentar o formato e permitir visualizar/editar saves sem alterar os originais.

## Localização e ficheiros observados

Save analisado:

```text
%USERPROFILE%\Documents\My Games\Disney Interactive Studios\Disney Universe\AUTOSAVE_00000000\
├── 56600001.DAT          284780 bytes
├── 56600001.DAT.backup   284780 bytes
├── 96600000.DAT             320 bytes
└── AUTOSAVE_00000000.BIN    832 bytes
```

Os nomes das secções `.DAT` são gerados pelo jogo com o formato `"%s\%.8X.DAT"` (string em `0xD046C0`). O nome é, portanto, um ID hexadecimal de 32 bits, e não um nome arbitrário.

As definições ficam separadas em `%LOCALAPPDATA%\Disney Interactive Studios\Disney Universe\settings.xml` e não fazem parte destes `.DAT`.

## Container `.DAT` — confirmado nos dois ficheiros

Inteiros observados em little-endian. Cabeçalho de 12 bytes:

| Offset | Tipo | Significado |
|---|---|---|
| `0x00` | `u32` | versão; valor `1` nos ficheiros analisados |
| `0x04` | `u32` | tamanho do payload, igual a `tamanho_do_ficheiro - 12` |
| `0x08` | `u32` | repetição do tamanho do payload |
| `0x0C` | bytes | payload |

Valores observados:

| Ficheiro | Campo `0x04`/`0x08` | Tamanho total |
|---|---:|---:|
| `56600001.DAT` | `0x45860` | `0x4586C` / 284780 |
| `96600000.DAT` | `0x134` | `0x140` / 320 |

O payload principal usa `0x5F` (`_`) como byte de preenchimento em grandes regiões. Isto é preenchimento, não compressão nem encriptação.

`96600000.DAT` contém a assinatura ASCII `GSF ` em `0x0C`, logo no início do payload.

## Manifesto `AUTOSAVE_00000000.BIN`

Foram encontradas duas entradas que correspondem exatamente aos nomes e tamanhos dos `.DAT`:

| Offset | Tipo provável | Conteúdo observado |
|---|---|---|
| `0x124` | `u32` | `0x56600001`, ID do primeiro ficheiro |
| `0x128` | `u32` | `0x4586C`, tamanho de `56600001.DAT` |
| `0x12C` | `u32` | `0xE0DB5443`, candidato a checksum do ficheiro |
| `0x134` | `u32` | `0x96600000`, ID do segundo ficheiro |
| `0x138` | `u32` | `0x140`, tamanho de `96600000.DAT` |
| `0x13C` | `u32` | `0xABBABD2C`, candidato a checksum do ficheiro |

O algoritmo está **confirmado como CRC32 padrão** (polinómio refletido `0xEDB88320`, equivalente a `zlib.crc32(data) & 0xFFFFFFFF`):

| Ficheiro | CRC32 calculado | Valor no `.BIN` |
|---|---:|---:|
| `56600001.DAT` | `0xE0DB5443` | `0xE0DB5443` |
| `96600000.DAT` | `0xABBABD2C` | `0xABBABD2C` |
| `56600001.DAT.backup` | `0x9B1304A9` | não registado no manifesto atual |

Depois de editar um `.DAT`, é necessário manter os tamanhos do cabeçalho corretos e atualizar o CRC32 e o tamanho na entrada correspondente do `.BIN`. O `.BIN` também contém a string `steam_autocloud.vdf`; os restantes campos ainda não devem ser alterados.

## Classes e RTTI relacionadas com saves

Classes encontradas no executável:

```text
MWSerialisable
MWSerialiser
MWMemSerialiser
MWSaveSectionI
MWSaveSectionBase
MWPlayerSaveSectionBase
MWPlayerUserProfile
PlayerUserProfile
MWSaveManager
MWSaveManagerI
MWSaveSectionManager
PCSavedGameManager
```

Vtables resolvidas:

| Classe | Vtable | Métodos |
|---|---:|---|
| `MWSerialisable` | `0xDA1EC4` | `0x952370` |
| `PlayerUserProfile` | `0xDA2194` | `0x46F200`, `0x46F0E0`, `0x46F0F0`, `0x8E4D10`, `0x99EC80`, `0x99EC90`, `0x99ECA0`, `0x99ECB0`, `0x99ECC0`, `0x46F1C0`, `0x46F150`, `0x46F110` |
| `MWSerialiser` | `0xDA21C8` | `0x46F3B0`, `0x952350`, `0x952360`, `0x952340` |
| `MWMemSerialiser` | `0xDA2168` | `0x46F3B0`, `0x952350`, `0x952360`, `0x952380` |

`MWMemSerialiser` guarda pelo menos:

| Offset no objeto | Utilização observada |
|---|---|
| `+0x14` | modo/direção da operação; valores comparados com `0` e `1` |
| `+0x18` | flag que controla o processamento |
| `+0x1C` | posição atual no buffer |
| `+0x20` | endereço-base do buffer |

O método `0x952380` calcula `buffer_base + posição_atual`, processa bytes e incrementa a posição. O método `0x952340` soma um tamanho a `+0x1C`, comportamento compatível com um serializador que apenas calcula o tamanho necessário.

## Rotinas importantes

| Endereço | Evidência / função |
|---:|---|
| `0x46E7C0` | validade de `PlayerUserProfile`; nesta build retorna sempre `true` |
| `0x46EF30` | restauro dos dados do perfil; chama validação e várias rotinas de restauro |
| `0x46F110` | restauro do save; chama `0x46EF30` com o buffer recebido |
| `0x46F150` | devolve o ponteiro dos dados atuais e o tamanho fixo `0x45860`; chama `0x46EE40` para os reunir |
| `0x46F1C0` | regista `0x45860` como tamanho dos dados de save em `this + 0x10` |
| `0x46F200` | destrutor virtual de `PlayerUserProfile` |
| `0x790E80` | rotina associada a `PCSavedGameManager::InitSaveFolderRoot`, seleção e enumeração de saves |
| `0x794FF0` | rotina associada a escrita de `.DAT` por `EXSaveGameFSM` |
| `0x952340` | avança a posição/tamanho do serializador |
| `0x952350` | método virtual vazio (`ret 4`) |
| `0x952380` | processamento de dados por `MWMemSerialiser` |

Em `0x46EF30`, o restauro do perfil revela partes do layout em memória:

- inicializa `this + 0x147B0` com tamanho `0x30000` através de `0x952570`;
- prepara `this + 0x447B0` com tamanho `0x1000` através de `0x9525D0`;
- copia `0x78` bytes de `this + 0x457B0` para `0x1043C38`;
- passa `this + 0x45828` a `0xA91320`, usando o objeto global `0x10445B0`.

O tamanho do payload de `56600001.DAT`, `0x45860`, coincide com a região final destes campos, reforçando que este ficheiro contém uma serialização direta do `PlayerUserProfile`.

Strings relevantes:

| Endereço | String |
|---:|---|
| `0xD040A0` | `PCSavedGameManager::InitSaveFolderRoot() Unable to open the registry key for saved game locations '%s'` |
| `0xD04108` | `SaveLocation` |
| `0xD042DC` | `EXState_InvokeEnumerate found save '%s'` |
| `0xD04308` | `EXState_InvokeEnumerate '%s' is not a saved game file` |
| `0xD04688` | `EXSaveGameFSM:  Attempting to write data to file '%s'` |
| `0xD046C0` | `%s\%.8X.DAT` |
| `0xD0471C` | `EXSaveGameFSM: Saving game to '%s'` |
| `0xDA212C` | `Save Data Invalid: Ignoring` |
| `0xDA214C` | `Restoring save data` |

## Scripts anteriores encontrados junto ao save

Foram encontrados `reg.py` e `test.py` na pasta do save. Eles indicam investigação anterior sobre:

- registos variáveis a partir de `0x1040` do ficheiro principal;
- uma palavra de 32 bits dividida em `chave = palavra & 0xFFFF` e `etiqueta = palavra >> 16`;
- tipo `0` ocupando 8 bytes e tipo `2` ocupando 12 bytes, com um `u32` de valor;
- terminador/preenchimento `0x5F5F5F5F`;
- comparação do save atual com `.backup` e pesquisa do valor `1054` como `u32`, `u16`, float e big-endian.

Este formato de registos ainda precisa de ser validado contra a rotina de serialização antes de ser usado por um editor.

## Reset para testing — `reset_save.bat` (2026-11-11)

Para testar com perfil NOVO sem perder o save antigo:

```bat
reset_save.bat      (jogo FECHADO — recusa se o DisneyUPC.exe estiver a correr)
```

1. move **todas** as entradas `AUTOSAVE_00000000*` para `<mod>\saves\<timestamp>\` — o principal
   E os backups experimentais (`.*_backup`) — **guardadas, não apagadas** (para repor, move de
   volta para a pasta do jogo);
2. deixa o diretório **só** com o `steam_autocloud.vdf`; sem nenhuma entrada `AUTOSAVE*` o jogo
   arranca como instalação nova e cria e grava o save normalmente;
3. `settings.xml` (janela etc.) **não** é tocado.

> **Porquê varrer tudo (causa do erro, 2026-11-11):** com entradas `AUTOSAVE_00000000.*_backup`
> (ou o principal vazio) no diretório, o enumerador do jogo (`EXState_InvokeEnumerate`) tenta
> carregá-las como slots e falha → *"O arquivo não pode ser carregado… Continuar sem salvar?"* e o
> jogo fica **sem gravação** (mesmo depois de fechar). Pasta vazia no lugar do save = mesmo erro.
> A limpeza válida = **diretório sem nenhuma entrada `AUTOSAVE*`**.
>
> **Não há backup na Steam Cloud** (`userdata\...\316260\` só tem stubs de 1 byte) — o
> `<mod>\saves\<timestamp>\` é o **único** backup; o save original está em
> `saves\20261111_130746\`.

Override para testes do próprio bat: variável de ambiente `DU_SAVE_DIR` (usa a pasta assim apontada
em vez da real). Cuidado com o **Steam Cloud**: se no próximo arranque o save voltar, a cópia da
cloud está em `Steam\userdata\<id>\316260\` e temos de a limpar também.

---

## Estado da investigação

Confirmado:

- localização e nomes dos ficheiros;
- cabeçalho comum de 12 bytes e tamanhos;
- IDs das duas secções;
- classes e várias rotinas de serialização;
- correspondência entre o payload principal e a região de dados de `PlayerUserProfile`.

Por confirmar:

- algoritmo de checksum: **confirmado como CRC32 padrão**, conforme a secção do manifesto;
- função exata que escreve/lê o cabeçalho de 12 bytes;
- significado de cada campo, registo e ID no payload principal;
- significado da secção `0x96600000` e da assinatura `GSF `;
- diferenças entre os formatos das builds 2011 e 2024.

Nenhum save original foi alterado durante esta investigação; as amostras de trabalho foram copiadas para o diretório temporário da sessão.
