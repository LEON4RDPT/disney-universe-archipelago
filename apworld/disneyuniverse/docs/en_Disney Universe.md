# Disney Universe — Info do jogo

Disney Universe é um jogo de plataformas da Disney: **6 mundos** (Pirates of the Caribbean,
Alice in Wonderland, The Lion King, Monsters Inc., Aladdin e WALL•E), cada um com
**3 cenários × 3 níveis**, frascos de colecção por nível e uma loja onde se desbloqueiam
**45 personagens/costumes** com moedas ganhas a jogar.

## No Archipelago

- **Checks (locations):** 441 no total — conclusões de nível (`firstTry`/`secondTry`),
  frascos por nível, conclusões de cenário e level-ups dos 45 costumes (3 por costume).
- **Itens:** os **6 mundos** são a progressão (só é possível jogar num mundo depois de receber
  `World_<Mundo>`); os **costumes** chegam como possibilidade de compra (compra-se na loja com
  moedas); o resto é **preenchido com moedas** (filler que aumenta a carteira).
- **Lógica (beta):** plana por mundo — recebido o mundo, tudo dentro dele está acessível em
  termos de lógica (sequência de cenários/níveis fica a cargo do jogo).

> Beta: este jogo não é oficialmente submetido ao Archipelago; corre via pasta/world custom.
