"""
CLI: um consumidor fino do core, e nada além disso.

Tudo aqui é traduzir argumento em ConvertOptions e evento em linha de texto.
Se alguma decisão de conversão aparecer neste arquivo, a fronteira core/UI
foi violada -- e a janela vai precisar reimplementa-la.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, events, telegram
from .errors import ErroDeConversao, conferir_ambiente
from .options import ConvertOptions
from .pipeline import converter, resolver_caminhos

DESCRICAO = """\
Converte SVG em custom emoji animado do Telegram (TGS).

O destino é CUSTOM EMOJI, exibido a ~100x100 px no meio do texto -- não
sticker, que aparece grande. Por isso os padrões vêm otimizados para caber e
para ser legível nesse tamanho:

  --fill      LIGADO   sem ele, no logo de teste a tinta ocupa 18% do quadro
  --shrink    LIGADO   sem ele, o mesmo logo sai com 101 KB e o bot rejeita
  --simplify  LIGADO   último recurso: reduz a geometria em vez de recusar o
                       arquivo, e diz quanto isso custou

Use --no-fill / --no-shrink / --no-simplify para a saída crua.
"""

EPILOGO = """\
exemplos:
  svgtotgs logos/                    um emoji por SVG (o padrão)
  svgtotgs logo.svg --split auto     divide na contagem que a tinta pedir
  svgtotgs logo.svg --split 3        três peças lado a lado numa linha
  svgtotgs --check                   confere as ferramentas externas

sobre o mosaico: as peças só remontam na HORIZONTAL. Emojis vizinhos na mesma
linha encostam; linhas consecutivas não, porque o vão entre elas é fundo do
chat. Por isso a grade é sempre n x 1, e só desenho mais largo que alto ganha
tamanho com o recurso.
"""


def montar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="svgtotgs", description=DESCRICAO, epilog=EPILOGO,
        formatter_class=argparse.RawDescriptionHelpFormatter)

    p.add_argument("entrada", nargs="?", metavar="ENTRADA",
                   help="pasta com .svg, ou um arquivo .svg")
    p.add_argument("-o", "--output-dir", metavar="PASTA",
                   help="pasta de saída (padrão: <entrada>/tgs)")
    p.add_argument("--check", action="store_true",
                   help="confere as ferramentas externas e sai")
    p.add_argument("--version", action="version", version=f"svgtotgs {__version__}")

    g = p.add_argument_group("enquadramento")
    g.add_argument("--no-fill", action="store_true",
                   help="não recortar a folga vazia do viewBox. Medido no logo "
                        "de teste: a tinta cai de 40%% para 18%% do quadro")
    g.add_argument("--fill-margin", type=float, default=2.0, metavar="PCT",
                   help="respiro em volta do desenho, em %% do lado (padrão: 2)")
    g.add_argument("--no-center", action="store_true",
                   help="manter o desenho colado no topo")
    g.add_argument("--no-sanitize", action="store_true",
                   help="não ajustar para 512x512 / 30-60 fps (saída crua)")

    g = p.add_argument_group("mosaico")
    g.add_argument("--split", default="", metavar="N",
                   help="divide em N peças que se encaixam lado a lado numa "
                        "linha do chat, deixando o emoji aparecer bem maior. "
                        "OMITIR produz um emoji só, que é o padrão. "
                        "'auto' escolhe a contagem pelo aspecto da tinta. "
                        "Grade explicita ('3x1') também é aceita, mas com "
                        "mais de uma linha o mosaico não remonta")
    g.add_argument("--no-cull", action="store_true",
                   help="manter em cada peça a geometria que cai fora dela "
                        "(peças bem maiores; serve para depurar)")
    g.add_argument("--seam-bleed", type=float, default=0.0, metavar="PCT",
                   help="sangria entre as peças, em %% do lado (padrão: 0). "
                        "Não fecha o vão entre emojis -- aquilo é fundo do "
                        "chat -- e repete a faixa da emenda nas duas peças. "
                        "Medido em campo: 5%% pior que 2%%, e 2%% pior que 0")

    g = p.add_argument_group("tamanho")
    g.add_argument("--no-shrink", action="store_true",
                   help="não reduzir o arquivo. O limite do Telegram é 64 KB "
                        "e o bot rejeita acima disso")
    g.add_argument("--no-simplify", action="store_true",
                   help="não reduzir a geometria quando nada mais fizer caber. "
                        "A redução é o último recurso antes de recusar o "
                        "arquivo, e o programa relata quanto ela custou")
    g.add_argument("--keep-outlines", action="store_true",
                   help="no encolhimento, não descartar os grupos só-contorno. "
                        "O descarte supõe que eles são costura de vetorização; "
                        "num desenho FEITO de traço ele apaga a arte")
    g.add_argument("-O", "--optimize", type=int, choices=[0, 1, 2], default=1,
                   help="otimização do JSON (padrão: 1)")

    g = p.add_argument_group("lote")
    g.add_argument("--flat", action="store_true",
                   help="não preservar subpastas na saída")
    g.add_argument("--no-recursive", action="store_true",
                   help="converter apenas os SVGs na raiz da entrada")
    g.add_argument("-q", "--quiet", action="store_true",
                   help="só o resumo e os problemas")
    return p


def opcoes_de(args) -> ConvertOptions:
    """Traduz argumentos em opções. A única coisa que esta camada decide."""
    return ConvertOptions(
        sanitize=not args.no_sanitize,
        center=not args.no_center,
        fill=not args.no_fill,
        fill_margin=args.fill_margin,
        split=args.split,
        cull=not args.no_cull,
        bleed=args.seam_bleed,
        shrink=not args.no_shrink,
        simplify=not args.no_simplify,
        keep_outlines=args.keep_outlines,
        optimize=args.optimize,
        recursive=not args.no_recursive,
        flat=args.flat,
    )


# ---------------------------------------------------------------------------
# Saída
# ---------------------------------------------------------------------------

MARCA = {events.OK: "ok  ", events.AVISO: "!   ", events.FALHA: "FALHA"}


def mostrar_ambiente() -> int:
    print("ferramentas externas:")
    faltando = 0
    for f in conferir_ambiente():
        if f.ok:
            print(f"  ok      {f.nome:20s} {f.versao}")
        else:
            faltando += 1
            print(f"  AUSENTE {f.nome:20s} instale com: {f.como_instalar}")
    if faltando:
        print(f"\n{faltando} ferramenta(s) faltando.")
    return 1 if faltando else 0


def imprimir(ev, quiet: bool) -> None:
    if ev.kind == "inicio":
        if not quiet:
            print(f"{ev.total} arquivo(s)\n")
        return

    if ev.kind == "fim":
        print(f"\n{ev.ok} ok, {ev.falhou} falha(s), {ev.total} no total")
        return

    interessante = ev.status != events.OK or ev.sugestao
    if quiet and not interessante:
        return

    pecas = f" [{len(ev.pecas)} peças]" if len(ev.pecas) > 1 else ""
    print(f"[{ev.index:>3}/{ev.total}] {MARCA[ev.status]} {ev.nome}{pecas}"
          f"  ->  {ev.detail}")

    recuo = " " * 13
    if not quiet:
        for nota in ev.notas:
            print(f"{recuo}{nota}")
    for aviso in ev.avisos:
        print(f"{recuo}! {aviso}")
    if ev.sugestao:
        print(f"{recuo}-> {ev.sugestao}")


def main(argv: list | None = None) -> int:
    # O console do Windows nem sempre aceita não-ASCII; sem isto uma única
    # acentuação numa mensagem derruba o programa com UnicodeEncodeError.
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8", errors="replace")

    args = montar_parser().parse_args(argv)

    if args.check:
        return mostrar_ambiente()
    if not args.entrada:
        montar_parser().print_help()
        return 2

    entrada, saida, erro = resolver_caminhos(Path(args.entrada), args.output_dir)
    if erro:
        print(f"[ERRO] {erro}", file=sys.stderr)
        return 1

    ausentes = [f for f in conferir_ambiente() if not f.ok]
    if ausentes:
        print("[ERRO] faltam ferramentas externas:", file=sys.stderr)
        for f in ausentes:
            print(f"  {f.nome}: {f.como_instalar}", file=sys.stderr)
        return 1

    try:
        ultimo = None
        for ev in converter(entrada, saida, opcoes_de(args)):
            imprimir(ev, args.quiet)
            ultimo = ev
    except ErroDeConversao as e:
        print(f"[ERRO] {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrompido", file=sys.stderr)
        return 130

    if ultimo and ultimo.kind == "fim":
        print(f"saída: {saida}")
        if ultimo.total == 0:
            print("nenhum .svg encontrado")
        return 1 if ultimo.falhou else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
