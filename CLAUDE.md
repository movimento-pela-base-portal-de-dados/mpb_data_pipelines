# CLAUDE.md

## Constantes

- Toda constante (nomes, valores padrão, timeouts, intervalos, URLs, identificadores) fica no arquivo `constants.py` do próprio diretório/pacote onde é usada.
- Não declare constantes soltas em módulos de lógica; importe-as de `constants.py`.
- Se o diretório ainda não tiver `constants.py`, crie um ao adicionar a primeira constante.
- Constantes compartilhadas por vários pacotes ficam no `constants.py` do diretório que os contém.
