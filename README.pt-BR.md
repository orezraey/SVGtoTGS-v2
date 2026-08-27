# SVGtoTGS

Converte SVG em **custom emoji animado do Telegram** (`.tgs`).

[English](README.md) · **Português**

Custom emoji, não sticker. A diferença decide tudo o que o programa faz: um
sticker aparece grande, um custom emoji aparece a **~100×100 px** no meio do
texto. Um logo detalhado, enquadrado com folga, vira mancha ilegível nesse
tamanho.

> **A métrica de sucesso é legibilidade a 100 px, não fidelidade a 512.**

![A janela, depois de converter um logo em um emoji só](docs/img/janela-emoji-unico.png)

---

## O que ele faz por você

- **Enquadra pelo desenho de verdade**, não pelo viewBox. A folga vazia vai
  fora, e no logo de teste a tinta sai de 18% para 40% do quadro de exibição —
  sem custar um byte.
- **Faz caber nos 64 KB** que o bot exige. Quando não cabe, o programa escalona:
  arredonda coordenadas, descarta grupos de contorno que não rendem nada a
  100 px, reduz geometria — e para no primeiro passo que bastou.
- **Diz quanto isso custou.** Toda redução é medida em pixels e relatada, então
  perda nenhuma é silenciosa.
- **Mostra o resultado no tamanho em que ele vai aparecer**, antes de você
  publicar qualquer coisa.
- **Divide um desenho numa fileira de emojis**, para ele aparecer bem maior no
  chat.

## Instalação

Você precisa de **Python 3.11 ou mais novo**.

**1.** Clone este repositório — o botão verde **Code** aí em cima dá a URL —
e abra um terminal dentro da pasta que ele criou. Então:

```bash
pip install .
```

**2.** Uma dependência não vem por pip — o `usvg`, binário Rust que normaliza o
SVG. Instale o [Rust](https://rustup.rs) e depois:

```bash
cargo install usvg
```

**3.** Confira se está tudo no lugar:

```bash
svgtotgs --check
```

```
ferramentas externas:
  ok      usvg                 0.48.1
  ok      lottie_convert.py    0.7.2
```

Testado em Windows 11 com Python 3.13. Deve rodar em Linux e macOS, mas só o
Windows foi exercitado em campo.

## Uso

### A janela

```bash
svgtotgs-janela
```

No Windows, dois cliques em **`Converter - Janela.bat`** — dá também para
arrastar uma pasta ou um `.svg` para cima dele.

Escolha uma pasta ou um arquivo, aperte **Converter**, e o resultado aparece no
tamanho em que o Telegram vai desenhá-lo. Essa prévia é a razão de a janela
existir: ela desenha com o `rlottie`, a mesma biblioteca que o cliente do
Telegram usa, e no mosaico põe as peças **encostadas**, como elas vão aparecer
numa linha do chat. Ver as emendas casarem ali evita publicar o pacote só para
descobrir que não casam.

Ela mostra duas faixas: o tamanho real, que é a referência honesta, e uma
ampliação para inspecionar detalhe.

![O mesmo logo dividido em três peças](docs/img/janela-mosaico.png)

### A linha de comando

```bash
svgtotgs logos/                    # um emoji por SVG (o padrão)
svgtotgs logo.svg --split auto     # divide na contagem que a tinta pedir
svgtotgs logo.svg --split 3        # três peças lado a lado numa linha
svgtotgs --check                   # confere as ferramentas externas
```

Sem instalar o pacote: `python -m svgtotgs.cli ...`

A saída padrão é `<entrada>/tgs/`, preservando subpastas.

## Três padrões que talvez surpreendam

Os três vêm **ligados**, e a razão é medida, não gosto:

| opção | por quê |
|---|---|
| `--fill` | sem ele, no logo de teste a tinta ocupa **18%** do quadro de 100×100 e fica ilegível. Com ele, 40%. Não custa um byte. |
| `--shrink` | sem ele, o mesmo logo sai com **101 KB**, e o bot do Telegram rejeita a partir de 64. |
| `--simplify` | último recurso antes de recusar o arquivo: reduz a geometria ao que se enxerga a 100 px, e **diz quanto isso custou**. |

`--no-fill`, `--no-shrink` e `--no-simplify` devolvem a saída crua.

## Um emoji, ou uma fileira deles

Omitir `--split` produz **um emoji só** por arquivo. É o padrão e o modo mais
usado; na janela é a primeira entrada do menu, *"1 emoji (não dividir)"*.

Dividir faz o desenho aparecer bem maior. Nas duas capturas acima, o mesmo logo
vai de **43 px de altura** como um emoji para **92 px** como três — na mesma
linha de 100 px do chat.

O porém: as peças só remontam na **horizontal**. Emojis vizinhos da mesma linha
encostam; linhas consecutivas não, porque o vão entre elas é fundo do chat. Por
isso a grade é sempre `n × 1`, e **só desenho mais largo que alto ganha tamanho**
com o recurso.

`--split auto` escolhe a contagem pelo aspecto da tinta: a menor em que o
desenho passa a ser limitado pela altura, que é o máximo de tamanho aparente
possível. Acima disso as peças das pontas saem em branco — o programa mede e
avisa quando isso acontece, dizendo qual contagem usar.

Medido no logo de teste, cuja tinta é 2,3:1:

| grade | altura da tinta a 100 px | peças úteis |
|---|---|---|
| 1 peça | 43 px | 1/1 |
| 3 peças | **92 px** | **3/3** |
| 5 peças | 92 px | 3/5 — uma sai com **zero** pixels opacos |

## Quando nem o mosaico resolve

O mosaico se esgota. Num desenho cuja tinta satura a altura do quadro, dividir
em mais peças **não diminui a maior peça** — as peças extras saem em branco e o
miolo denso continua caindo inteiro numa delas. Medido num logo de 2,47:1:
3 peças dão 126,6 KB, 4 dão 121,4, 5 dão 126,6.

Aí entra a simplificação, e ela escalona: arredonda as coordenadas do SVG e
reduz os vértices ao que se enxerga a 100 px, subindo de nível só enquanto o
arquivo não couber com folga. Naquele logo, ela levou a peça de 126,6 KB para
**59,0 KB** — visualmente indistinguível do original no tamanho de exibição.

O programa relata o custo: *"geometria arredondada a 0 casas e reduzida a
0.5 px de exibição para caber — 20% dos pixels mudaram a 100px"*. É perda
deliberada, e você fica sabendo. Desligue com `--no-simplify`.

---

*Daqui para baixo, este arquivo é para quem vai mexer no código.*

## Como ele é feito

A fronteira core/UI é inviolável. **Entra um `ConvertOptions`, sai um stream de
`ConvertEvent`** — CLI, janela e suíte de teste são três consumidores iguais do
mesmo gerador.

```python
from pathlib import Path
from svgtotgs import ConvertOptions, converter

for ev in converter(Path("logos"), Path("saida"), ConvertOptions(split="auto")):
    if ev.kind == "arquivo":
        print(ev.nome, ev.status, ev.detail)
```

| módulo | papel |
|---|---|
| `telegram.py` | as restrições da plataforma, num lugar só |
| `normalize.py` | SVG → SVG limpo, via `usvg` |
| `convert.py` | SVG limpo → TGS, via python-lottie |
| `measure.py` | render, caixa de tinta, diff e as regras duras |
| `framing.py` | `--fill` com a caixa de tinta verdadeira |
| `mosaic.py` | `--split`, recorte por peça |
| `shrink.py` | caber nos 64 KB, escalonando o dano |
| `simplify.py` | reduzir a geometria quando nada mais faz caber |
| `pipeline.py` | a orquestração e a fronteira |
| `cli.py` | tradução de argumento e evento |
| `gui.py` | a janela e a prévia a 100 px |

`cli.py` e `gui.py` são consumidores irmãos: nenhum dos dois contém lógica de
conversão, e um teste falha se `gui.py` passar a conter.

### Quatro ferramentas, quatro papéis

| papel | quem | por quê |
|---|---|---|
| normalizador | `usvg` | resolve CSS, `<use>`, herança e transforms **por especificação** |
| conversor | `python-lottie` | o único conversor SVG→Lottie maduro |
| árbitro | `rlottie` | é a biblioteca que o **próprio Telegram** usa para desenhar |
| gabarito | `resvg` | desenha o SVG de origem pela espec — é o que permite dizer que uma conversão está *certa*, não só que difere de outra |

A escolha do `usvg` saiu de medição sobre um corpus de 11 fixtures: ele empata
com o normalizador anterior — 543 linhas de regex sobre o texto do SVG — em 8
casos e **ganha em 3**, onde aquele tinha bugs reais em gradiente, bloco
`<style>` e `style=` inline.

> Comentários no código citam **"a v1"**: é essa versão anterior do conversor,
> que não está publicada. Os números que aparecem junto — 101,8 KB, 754 grupos
> de contorno, 18% do quadro — foram medidos nela, e ficaram registrados porque
> cada um custou uma rodada de publicar no Telegram e olhar no celular.

## Testes

```bash
pip install -e ".[dev]"
pytest                    # 239 testes
pytest -m "not lento"     # sem o logo real de 300 KB
```

A suíte renderiza cada saída no tamanho de exibição e a compara com o SVG de
origem desenhado pelo `resvg`. Sem esse gabarito um harness só consegue dizer
que duas saídas diferem, nunca qual das duas está certa.

O corpus tem um arquivo **por sintoma** — bloco `<style>`, `<use>` com case
mismatch, gradiente, herança de grupo, arte de traço, formas implícitas,
viewBox decimal, e os dois aspectos que decidem se o mosaico ajuda.
`tools/make_corpus.py` é a fonte da verdade sobre o que cada um contém e por
que existe; um teste falha se algum deles for editado à mão.

```
svgtotgs/          o pacote
tests/
  fixtures/        o corpus
  test_*.py
tools/
  make_corpus.py   gera o corpus
```

## Licença

[AGPL-3.0-or-later](LICENSE).

Não é escolha estética: `svgtotgs/mosaic.py` **importa o python-lottie em
processo** para medir a caixa de cada forma, e o python-lottie é AGPLv3+.
Importar uma biblioteca copyleft forte dentro do processo faz deste projeto
trabalho derivado. Usá-lo apenas por subprocesso permitiria uma licença
permissiva, mas custaria o recorte por peça do mosaico.

## Regras de trabalho

1. Uma variável por rodada de teste.
2. Todo fato de campo vira comentário no código, **com a medição junto**.
3. Nenhum experimento validado só no olho. Se o harness não consegue medir, o
   harness é que precisa crescer.
4. A fronteira core/UI é inviolável.
5. Otimize para 100 px.
