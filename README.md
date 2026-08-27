# SVGtoTGS

Turns an SVG into an animated **Telegram custom emoji** (`.tgs`).

**English** · [Português](README.pt-BR.md)

Custom emoji, not sticker. That difference decides everything the program does:
a sticker is displayed large, a custom emoji is drawn at about **100×100 px**,
inline with the text. A detailed logo, framed with generous margins, turns into
an illegible smudge at that size.

> **The success metric is legibility at 100 px, not fidelity at 512.**

![The window, after converting a logo into a single emoji](docs/img/janela-emoji-unico.png)

---

## What it does for you

- **Frames by the real drawing**, not by the viewBox. Empty margin is thrown
  away, and on the test logo the ink goes from 18% to 40% of the display frame
  — at no cost in bytes.
- **Fits inside the 64 KB** the bot demands. When it does not fit, the program
  escalates: it rounds coordinates, drops outline groups that render nothing at
  100 px, reduces geometry — and stops at the first step that was enough.
- **Tells you what that cost.** Every reduction is measured in pixels and
  reported, so a loss is never silent.
- **Shows the result at the size it will actually appear**, before you publish
  anything.
- **Can split one drawing into a row of emoji**, so it shows up much bigger in
  the chat.

> **Heads up:** the window, the progress messages and the code are written in
> **Portuguese** — it is the language of the people this was built for. The
> command-line flags are English; names in the API are mixed.

## Install

You need **Python 3.11 or newer**.

**1.** Clone this repository — the green **Code** button above gives you the
URL — and open a terminal inside the folder it created. Then:

```bash
pip install .
```

**2.** One dependency does not come from pip — `usvg`, the Rust binary that
normalises the SVG. Install [Rust](https://rustup.rs), then:

```bash
cargo install usvg
```

**3.** Check that everything is in place:

```bash
svgtotgs --check
```

```
ferramentas externas:
  ok      usvg                 0.48.1
  ok      lottie_convert.py    0.7.2
```

Tested on Windows 11 with Python 3.13. It should run on Linux and macOS, but
only Windows has been exercised in the field.

## Using it

### The window

```bash
svgtotgs-janela
```

On Windows, double-click **`Converter - Janela.bat`** — you can also drag a
folder or an `.svg` straight onto it.

Pick a folder or a file, press **Converter**, and the result appears at the size
Telegram will draw it. That preview is the point of the window: it renders with
`rlottie`, the very library the Telegram client uses, and in a mosaic it places
the pieces **touching**, exactly as they will sit on one line of chat. Seeing
the seams line up there replaces publishing the pack and squinting at a phone.

It shows two strips: the real size, which is the honest reference, and a
magnification for inspecting detail.

![The same logo split into three pieces](docs/img/janela-mosaico.png)

### The command line

```bash
svgtotgs logos/                    # one emoji per SVG (the default)
svgtotgs logo.svg --split auto     # split into the count the ink asks for
svgtotgs logo.svg --split 3        # three pieces side by side on one line
svgtotgs --check                   # check the external tools
```

Without installing the package: `python -m svgtotgs.cli ...`

The default output folder is `<input>/tgs/`, preserving subfolders.

## Three defaults that may surprise you

All three ship **on**, and the reason is measured, not a matter of taste:

| option | why |
|---|---|
| `--fill` | without it, on the test logo the ink covers **18%** of the 100×100 frame and is illegible. With it, 40%. It costs nothing. |
| `--shrink` | without it, the same logo comes out at **101 KB**, and the Telegram bot rejects anything above 64. |
| `--simplify` | last resort before refusing the file: reduces the geometry to what is visible at 100 px, and **says what that cost**. |

`--no-fill`, `--no-shrink` and `--no-simplify` give you the raw output.

## One emoji, or a row of them

Omitting `--split` produces **a single emoji** per file. That is the default and
the most used mode; in the window it is the first entry of the menu,
*"1 emoji (não dividir)"*.

Splitting makes the drawing appear much bigger. In the two screenshots above,
the same logo goes from **43 px tall** as one emoji to **92 px tall** as three —
on the same 100 px line of chat.

The catch: the pieces only reassemble **horizontally**. Neighbouring emoji on
the same line touch; consecutive lines do not, because the gap between them is
chat background. So the grid is always `n × 1`, and **only a drawing wider than
it is tall gains size** from the feature.

`--split auto` picks the count from the ink's aspect ratio: the smallest one at
which the drawing becomes limited by height, which is the most apparent size you
can get. Beyond that the end pieces come out blank — the program measures this
and warns, telling you which count to use.

Measured on the test logo, whose ink is 2.3:1:

| grid | ink height at 100 px | useful pieces |
|---|---|---|
| 1 piece | 43 px | 1/1 |
| 3 pieces | **92 px** | **3/3** |
| 5 pieces | 92 px | 3/5 — one comes out with **zero** opaque pixels |

## When even the mosaic is not enough

The mosaic runs out. On a drawing whose ink saturates the height of the frame,
splitting into more pieces **does not shrink the largest piece** — the extra
pieces come out blank and the dense middle still falls whole into one of them.
Measured on a 2.47:1 logo: 3 pieces give 126.6 KB, 4 give 121.4, 5 give 126.6.

That is where simplification comes in, and it escalates: it rounds the SVG
coordinates and reduces the vertices to what is visible at 100 px, climbing a
level only while the file still does not fit with room to spare. On that logo it
took the piece from 126.6 KB to **59.0 KB** — visually indistinguishable from
the original at display size.

The program reports the cost: *"geometria arredondada a 0 casas e reduzida a
0.5 px de exibição para caber — 20% dos pixels mudaram a 100px"*. It is
deliberate loss, and you get told about it. Turn it off with `--no-simplify`.

---

*From here on, this file is for whoever is going to touch the code.*

## How it is built

The core/UI boundary is inviolable. **A `ConvertOptions` goes in, a stream of
`ConvertEvent` comes out** — CLI, window and test suite are three equal
consumers of the same generator.

```python
from pathlib import Path
from svgtotgs import ConvertOptions, converter

for ev in converter(Path("logos"), Path("out"), ConvertOptions(split="auto")):
    if ev.kind == "arquivo":
        print(ev.nome, ev.status, ev.detail)
```

| module | role |
|---|---|
| `telegram.py` | the platform's constraints, in one place |
| `normalize.py` | SVG → clean SVG, via `usvg` |
| `convert.py` | clean SVG → TGS, via python-lottie |
| `measure.py` | render, ink box, diff and the hard rules |
| `framing.py` | `--fill` using the true ink box |
| `mosaic.py` | `--split`, per-piece cropping |
| `shrink.py` | fitting into 64 KB, escalating the damage |
| `simplify.py` | reducing geometry when nothing else makes it fit |
| `pipeline.py` | the orchestration and the boundary |
| `cli.py` | translating arguments and events |
| `gui.py` | the window and the 100 px preview |

`cli.py` and `gui.py` are sibling consumers: neither contains conversion logic,
and a test fails if `gui.py` ever starts to.

### Four tools, four roles

| role | who | why |
|---|---|---|
| normaliser | `usvg` | resolves CSS, `<use>`, inheritance and transforms **by specification** |
| converter | `python-lottie` | the only mature SVG→Lottie converter |
| arbiter | `rlottie` | it is the library **Telegram itself** uses to draw |
| reference | `resvg` | draws the source SVG by the spec — that is what lets you say a conversion is *right*, not merely that it differs from another |

Choosing `usvg` came out of measurement over a corpus of 11 fixtures: it ties
with the previous normaliser — 543 lines of regex over the SVG text — on 8 cases
and **wins on 3**, where that one had real bugs in gradients, `<style>` blocks
and inline `style=`.

> Comments in the code mention **"a v1"**: that is the previous version of the
> converter, which is not published. The numbers next to them — 101.8 KB, 754
> outline groups, 18% of the frame — were measured on it, and were written down
> because each one cost a round of publishing to Telegram and looking at a
> phone.

## Tests

```bash
pip install -e ".[dev]"
pytest                    # 239 tests
pytest -m "not lento"     # without the real 300 KB logo
```

The suite renders every output at display size and compares it against the
source SVG drawn by `resvg`. Without that reference render, a harness can only
say that two outputs differ, never which of the two is right.

The corpus has one file **per symptom** — a `<style>` block, `<use>` with a case
mismatch, gradients, group inheritance, art made of strokes, implicit shapes, a
decimal viewBox, and the two aspect ratios that decide whether the mosaic helps
at all. `tools/make_corpus.py` is the source of truth about what each one
contains and why it exists; a test fails if any of them is edited by hand.

```
svgtotgs/          the package
tests/
  fixtures/        the corpus
  test_*.py
tools/
  make_corpus.py   generates the corpus
```

## License

[AGPL-3.0-or-later](LICENSE).

Not an aesthetic choice: `svgtotgs/mosaic.py` **imports python-lottie
in-process** to measure each shape's bounding box, and python-lottie is AGPLv3+.
Importing a strong copyleft library inside the process makes this project a
derivative work. Using it only through a subprocess would allow a permissive
license, but it would cost the mosaic's per-piece cropping.

## Working rules

1. One variable per test round.
2. Every field fact becomes a comment in the code, **with the measurement**.
3. No experiment validated by eye alone. If the harness cannot measure it, it is
   the harness that needs to grow.
4. The core/UI boundary is inviolable.
5. Optimise for 100 px.
