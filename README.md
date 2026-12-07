# Campo Minado Probabilístico

**Disciplina:** Introdução à Inteligência Artificial (IMD3001)  
**Semestre:** 2026.2  
**Professor:** Prof. Dr. André Fonseca  
**Turma:** T02

## Integrantes do Grupo
* Gildo Cordeiro Duarte (20190146782)
* Pedro Victor Arruda Câmara Vilela Cid (20220043414)
* Fábio Augusto Vieira de Sales Vila (20240010214)
* Francisco Willem Romao Moreira (20220036966)

## Descrição do Projeto
Agente que joga Campo Minado automaticamente, pelo terminal. A cada jogada o agente
transforma os números revelados em restrições, deduz as células que são certamente
seguras ou certamente minas e, quando a lógica não basta, calcula a probabilidade de
cada célula fechada conter uma mina, escolhendo a de menor risco.

O projeto compara agentes de complexidade crescente (aleatório, lógico e probabilístico)
e mede seu desempenho em diferentes dificuldades. Implementado em Python, com interface
de linha de comando.

A modelagem PEAS e a arquitetura do agente estão em [`docs/PEAS.md`](docs/PEAS.md).

## Guia de Instalação e Execução

### 1. Instalação das Dependências
Certifique-se de ter o **Python 3.10+** instalado. A única dependência é o
[`rich`](https://github.com/Textualize/rich), que desenha o tabuleiro e os painéis no
terminal; ele é instalado automaticamente no último passo.

```bash
git clone https://github.com/gildo-cordeiro/campo-minado.git
cd campo-minado
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

O `pip install -e .` instala o pacote em modo editável: as mudanças no código valem na hora,
sem reinstalar. Ele também cria o comando `minesweeper`, um atalho para `python -m minesweeper`.

Para rodar os experimentos (benchmark e gráficos) é preciso também o
[`matplotlib`](https://matplotlib.org/), que só serve para desenhar os gráficos e por isso
é opcional:

```bash
pip install -e ".[experiments]"
```

### 2. Como Executar
Ative o ambiente virtual antes de rodar (`source .venv/bin/activate`). A instalação só
precisa ser feita uma vez; nas próximas sessões basta ativar o venv.

```bash
# Escolher tudo pelo menu: modo, agente, dificuldade, probabilidades e ritmo do agente
# (digite o número da opção)
python -m minesweeper

# Jogar como humano (digite '?' no jogo para ver os comandos)
python -m minesweeper --mode human --difficulty easy

# Comparar sua partida com a de um agente no mesmo tabuleiro
python -m minesweeper --mode versus --agent prob --difficulty easy --seed 42

# Caçar minas contra um agente no mesmo tabuleiro
python -m minesweeper --mode hunt --agent logic --difficulty easy
python -m minesweeper --mode hunt --agent prob --difficulty easy

# Assistir um agente jogar (o nome vem do atributo `name` do agente)
python -m minesweeper --mode agent --agent logic --difficulty easy --seed 42
python -m minesweeper --mode agent --agent prob --difficulty hard

# Mostrar o P(mina) de cada célula fechada sobre o tabuleiro
python -m minesweeper --mode agent --agent prob --show-prob --seed 42

# Assistir o agente jogada por jogada, avançando com Enter
python -m minesweeper --mode agent --agent logic --step --seed 42

# Ver todas as opções
python -m minesweeper --help
```

Com o pacote instalado, também dá pra usar o comando curto `minesweeper`, que aceita as
mesmas opções:

```bash
minesweeper --mode human --difficulty easy
```

**Como jogar:** as células têm nome no estilo xadrez, com a letra da coluna e o número
da linha (o tabuleiro mostra os dois). Digite `C4` para abrir a célula C4 e `!C4` para
colocar ou tirar a bandeira. `p` liga e desliga as probabilidades (dica), `?` mostra a
ajuda e `q` sai.

No modo `versus`, você joga uma partida normal e depois o agente joga uma cópia
com a mesma seed e a mesma primeira célula aberta. A comparação considera, nesta
ordem, vitória, menor número de chutes e menor número de jogadas; se os critérios
forem iguais, há empate.

No modo `hunt`, pessoa e agente disputam no mesmo tabuleiro. Encontrar uma mina
vale 1 ponto e mantém a vez; abrir uma célula segura passa a vez. A partida termina
quando alguém alcança mais da metade das minas (6 pontos no nível easy) ou quando
todas são encontradas; se ninguém alcançar a maioria, há empate. O agente lógico
abre minas provadas por dedução e evita células provadamente seguras quando não
encontra uma mina; o probabilístico abre a célula com maior P(mina).

Sem argumentos (`python -m minesweeper`), o jogo pergunta o modo, o agente, a dificuldade,
se mostra as probabilidades e, no modo agente, se as jogadas avançam sozinhas ou com Enter.
O que for passado por argumento não é perguntado.

A tela é atualizada no lugar a cada jogada:

* **Tabuleiro** à esquerda, com a seed no título e as minas restantes e jogadas embaixo;
* **Log de Jogadas** (modo humano) ou **Log de Raciocínio do Agente** (modo agente) à direita;
* **Legenda** com os símbolos e o placar da sessão.

Com as probabilidades ligadas (`--show-prob` ou `p` no jogo), cada célula fechada mostra
a chance de ter mina em porcentagem, do verde (baixa) ao vermelho (alta); `0` é segura com
certeza e `M` é mina com certeza. O cálculo é o mesmo do agente probabilístico (contagem
de mundos possíveis) e vale para qualquer modo e agente.

No modo agente, cada jogada no log diz se foi **certeza** ou **chute**, e ao fim aparece o
resumo da partida (jogadas, chutes, fração aberta e tempo por jogada). `--delay` controla o
intervalo entre as jogadas, em segundos (padrão: 0.4), e `--step` troca o intervalo por
Enter. Ao fim de cada partida dá pra jogar de novo e trocar as configurações.

### 3. Como Rodar os Experimentos
O benchmark faz cada agente jogar as mesmas seeds (0, 1, 2, ...) nos três níveis. Precisa do
`matplotlib` (`pip install -e ".[experiments]"`).

```bash
# Benchmark completo: 500 partidas por agente e nível (leva alguns minutos)
python experiments/benchmark.py

# Rodada rápida, ou só alguns níveis e agentes
python experiments/benchmark.py --games 50
python experiments/benchmark.py --levels easy medium --agents logic prob

# Refazer a tabela e os gráficos a partir do CSV já gerado, sem jogar de novo
python experiments/benchmark.py --plot-only

# Ver todas as opções
python experiments/benchmark.py --help
```

Cada partida vira uma linha em `experiments/results/benchmark.csv`. A tabela de resultados
aparece no terminal em Markdown e os gráficos são salvos em `assets/`.

## Estrutura dos Arquivos

* `src/minesweeper/environment/`: tabuleiro, regras do jogo e percepções do agente.
* `src/minesweeper/agents/`: implementações dos agentes.
  * `random_agent.py`: agente aleatório, linha de base (`random`).
  * `logic_agent.py`: agente lógico (`logic`).
  * `probabilistic_agent.py`: agente probabilístico (`prob`).
* `src/minesweeper/inference/`: raciocínio sobre o tabuleiro visível, usado pelos agentes.
  * `constraints.py`: restrições dos números e divisão em componentes independentes.
  * `rules.py`: regra local (forward chaining).
  * `propositional.py`: base de conhecimento em CNF e DPLL por refutação.
  * `probability.py`: P(mina) de cada célula por contagem de mundos possíveis.
* `src/minesweeper/cli/`: interface de terminal.
  * `app.py`: a interface completa (argumentos, configuração, tela, turnos e placar).
  * `render.py`: desenha o tabuleiro.
  * `commands.py` e `coords.py`: interpretam o que o jogador digita (`C4`, `!C4`).
  * `registry.py`: encontra os agentes pelo nome.
* `experiments/`: benchmark dos agentes.
  * `benchmark.py`: roda as partidas, salva o CSV, monta a tabela e desenha os gráficos.
  * `results/`: CSV gerado pelo benchmark (não vai para o git).
* `docs/`: modelagem PEAS e documentação.
* `assets/`: gráficos de resultados, gerados por `experiments/benchmark.py`.
* `pyproject.toml`: metadados do pacote, dependências e o comando `minesweeper`.

## Resultados e Demonstração

### Como foi medido
Cada agente jogou **500 partidas por nível**, com as seeds 0 a 499 (as mesmas para todos), com
`python experiments/benchmark.py`. A taxa de vitória traz o intervalo de confiança de 95%
(Wilson). Os resultados completos, partida a partida, ficam em
`experiments/results/benchmark.csv` (gerado, fora do git).

| Nível | Agente | Partidas | Taxa de vitória (IC 95%) | Células abertas (média) | Chutes por partida | Tempo por jogada |
|---|---|---:|---:|---:|---:|---:|
| easy | `random` | 500 | 0.0% (0.0%–0.8%) | 63.4% | 3.16 | 0.04 ms |
| easy | `logic` | 500 | 92.4% (89.7%–94.4%) | 99.4% | 0.21 | 0.41 ms |
| easy | `prob` | 500 | 95.8% (93.7%–97.2%) | 99.7% | 0.12 | 0.11 ms |
| medium | `random` | 500 | 0.0% (0.0%–0.8%) | 27.8% | 2.46 | 0.11 ms |
| medium | `logic` | 500 | 76.8% (72.9%–80.3%) | 96.4% | 0.58 | 1.29 ms |
| medium | `prob` | 500 | 85.6% (82.3%–88.4%) | 99.1% | 0.45 | 0.23 ms |
| hard | `random` | 500 | 0.0% (0.0%–0.8%) | 10.5% | 2.41 | 0.20 ms |
| hard | `logic` | 500 | 32.0% (28.1%–36.2%) | 83.3% | 1.87 | 2.54 ms |
| hard | `prob` | 500 | 49.0% (44.6%–53.4%) | 93.6% | 2.61 | 0.67 ms |

"Células abertas" é a média da fração das células seguras abertas até o fim da partida
(100% é vitória). "Tempo por jogada" é o tempo gasto só dentro de `choose_action`, somado
em todas as partidas e dividido pelo total de jogadas.

![Taxa de vitória por nível](assets/taxa_vitoria.png)

![Chutes por partida](assets/chutes_por_partida.png)

![Células seguras abertas](assets/celulas_abertas.png)

![Tempo de decisão por jogada](assets/tempo_por_jogada.png)

### O que os números mostram
* **O agente aleatório nunca venceu** (0 em 1.500 partidas). Ele perde em poucas jogadas, e a
  fração aberta cai com o tamanho do tabuleiro (63,4% no easy contra 10,5% no hard).
* **O agente probabilístico vence mais que o lógico nos três níveis**: 95,8% contra 92,4% no
  easy, 85,6% contra 76,8% no medium e 49,0% contra 32,0% no hard. No medium e no hard os
  intervalos de confiança não se sobrepõem. No easy eles se tocam um pouco, então ali a
  diferença não está bem estabelecida. A vantagem cresce com a dificuldade, que é onde sobram
  mais situações em que nenhuma célula é certa.
* **Nos níveis easy e medium, os dois agentes chutam menos de uma vez por partida.** No hard
  o lógico chuta 1,87 vezes por partida e o probabilístico 2,61. Os chutes por partida
  dependem de até onde a partida chega: o probabilístico chega mais longe (93,6% das células
  abertas contra 83,3%) e por isso tem mais ocasiões de chutar. Esse número sozinho não mede a
  qualidade do chute.
* **O tempo de decisão é de frações de milissegundo por jogada** e não atrapalha em nenhum
  nível. O lógico é mais lento que o probabilístico (2,54 ms contra 0,67 ms no hard). Pela
  leitura do código, uma explicação provável é que o probabilístico reaproveita as certezas de
  um mesmo cálculo para várias jogadas, enquanto o lógico recomeça a dedução a cada jogada.
  Isso não foi medido.

### Limitações
* **A mesma seed não dá o mesmo tabuleiro para o agente aleatório.** O tabuleiro só é sorteado
  na primeira jogada e depende dela. O lógico e o probabilístico abrem o centro, então jogam
  tabuleiros idênticos entre si; o aleatório abre uma célula qualquer e joga outro tabuleiro
  (conferimos: em 50 seeds, só 1 coincidiu). A comparação com o aleatório é válida como linha
  de base, mas não é partida a partida.
* **"Chute" não é a mesma coisa nos dois agentes.** O lógico chuta uma célula fechada ao
  acaso; o probabilístico abre a de menor P(mina). Por isso o número de chutes não deve ser
  lido sem a taxa de vitória.
* **O benchmark não registra se o cálculo de probabilidades bateu o limite de nós.** Nesse
  caso o resultado é uma estimativa (`exact=False`) e o agente não confia nas certezas dele,
  mas o CSV não mostra quantas vezes isso ocorreu.
* **Precisão:** com 500 partidas, a taxa de vitória tem margem de cerca de 4 pontos
  percentuais para cima e para baixo no pior caso. O tempo por jogada depende da máquina e
  deve ser lido só como ordem de grandeza.
* A suíte cobre cenários selecionados do modo caça às minas e da inferência probabilística.
  Execute-a com `python -m unittest discover -s tests -v`.

### Melhorias possíveis
* Registrar no CSV se o cálculo foi exato e quantos nós foram explorados.
* Fazer o agente aleatório abrir o centro na primeira jogada, para os três agentes jogarem
  exatamente o mesmo tabuleiro.
* Trocar o chute ao acaso do agente lógico por uma escolha melhor, para isolar quanto do ganho
  do probabilístico vem só da escolha do chute.

## Referências

* RUSSELL, S.; NORVIG, P. *Artificial Intelligence: A Modern Approach*, 4ª ed. https://aima.cs.berkeley.edu/
* UC Berkeley. CS188: Introduction to Artificial Intelligence. https://inst.eecs.berkeley.edu/~cs188/
* Template do projeto: https://github.com/oandrefonseca/project_template
