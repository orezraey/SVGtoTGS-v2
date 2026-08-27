"""
Escreve o corpus de teste -- um arquivo por sintoma.

Por que gerador e não arquivos escritos a mão: o valor de cada fixture esta no
POR QUE ele existe e em COMO se sabe que a renderização saiu certa. Junto num
lugar só, isso vira documentação executável; espalhado em oito arquivos, vira
oito arquivos sem explicação.

Cada fixture obedece a mesma regra: se o passe que ele exercita falhar, o erro
tem de ser ÓBVIO no pixel -- forma some, ou sai preta em vez de colorida. Um
fixture cuja falha da 0,3% de diff não serve para decidir nada.
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "tests" / "fixtures"

# Paleta fixa: cores bem separadas, para que "saiu preto" ou "sumiu" seja
# inconfundível no diff de pixel.
VERMELHO = "#e63946"
AZUL = "#1d3557"
VERDE = "#2a9d8f"
AMARELO = "#e9c46a"
ROXO = "#7209b7"

CORPUS: dict = {}


# ---------------------------------------------------------------------------
# passe 4 -- CSS
# ---------------------------------------------------------------------------
CORPUS["com-css.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">
  <style>
    .quente { fill: %(VERMELHO)s; }
    .fria   { fill: %(AZUL)s; }
    rect.borda { stroke: %(VERDE)s; stroke-width: 6; }
    #destaque { fill: %(AMARELO)s; }
  </style>
  <rect class="quente" x="10" y="10" width="80" height="80"/>
  <rect class="fria borda" x="110" y="10" width="80" height="80"/>
  <circle id="destaque" cx="250" cy="50" r="40"/>
</svg>
""", "passe 4: sem inlinar CSS, as três formas saem pretas ou sem contorno")


# ---------------------------------------------------------------------------
# passe 2 -- <use>
# ---------------------------------------------------------------------------
CORPUS["com-use.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 300 100" width="300" height="100">
  <defs>
    <rect id="o" x="0" y="0" width="60" height="60" fill="%(VERMELHO)s"/>
    <circle id="bolha" cx="30" cy="30" r="30" fill="%(AZUL)s"/>
  </defs>
  <!-- referência normal -->
  <use xlink:href="#bolha" x="10" y="20"/>
  <!-- case mismatch: o id é "o" minusculo, a referência usa "O" maiusculo.
       Vetorizadores produzem isso; sem conserto o elemento fica invisível. -->
  <use xlink:href="#O" x="110" y="20"/>
  <!-- órfão de verdade: não existe alvo. Tem de ser removido sem derrubar
       o parser, não "consertado". -->
  <use xlink:href="#não-existe" x="210" y="20"/>
  <rect x="210" y="20" width="60" height="60" fill="%(VERDE)s"/>
</svg>
""", "passe 2: sem conserto, o quadrado do meio some (case mismatch)")


# ---------------------------------------------------------------------------
# passe 3 -- gradientes
# ---------------------------------------------------------------------------
CORPUS["com-gradiente.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">
  <defs>
    <linearGradient id="lin" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="%(VERMELHO)s"/>
      <stop offset="1" stop-color="%(AMARELO)s"/>
    </linearGradient>
    <radialGradient id="rad" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="%(VERDE)s"/>
      <stop offset="1" stop-color="%(AZUL)s"/>
    </radialGradient>
  </defs>
  <rect x="10" y="10" width="120" height="80" fill="url(#lin)"/>
  <circle cx="220" cy="50" r="40" fill="url(#rad)"/>
</svg>
""", "passe 3: o lottie tem suporte fraco a gradiente; sem resolver, some")


# ---------------------------------------------------------------------------
# passe 6 e a ordem 6 -> 8
# ---------------------------------------------------------------------------
CORPUS["heranca-grupo.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">
  <!-- herdam do grupo: tem de sair VERMELHO, não preto. Este é o fixture
       que prova a ordem herdar-antes-de-preencher: se o passe de fill padrão
       correr primeiro, os dois saem pretos. -->
  <g fill="%(VERMELHO)s">
    <rect x="10" y="10" width="60" height="80"/>
    <rect x="80" y="10" width="60" height="80"/>
    <!-- fill próprio ganha do grupo: sai AZUL -->
    <rect x="150" y="10" width="60" height="80" fill="%(AZUL)s"/>
  </g>
  <!-- fora de qualquer grupo e sem fill: o default do SVG é preto -->
  <rect x="220" y="10" width="60" height="80"/>
</svg>
""", "passe 6 + ordem 6->8: dois vermelhos, um azul, um preto")


# ---------------------------------------------------------------------------
# o caso em que o descarte de contornos apaga a arte
# ---------------------------------------------------------------------------
CORPUS["arte-de-traco.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">
  <!-- O desenho É feito de traço. Descartar grupos só-contorno aqui apaga a
       arte inteira. Medido em campo: 1669 de 2404 formas,
       69%%, saindo como área transparente. -->
  <g fill="none" stroke="%(AZUL)s" stroke-width="8" stroke-linecap="round">
    <path d="M 20 80 L 60 20 L 100 80"/>
    <path d="M 120 20 L 120 80 M 120 50 L 160 50"/>
    <circle cx="220" cy="50" r="35"/>
    <path d="M 260 20 Q 290 50 260 80"/>
  </g>
</svg>
""", "o desenho É o traço: se o descarte de contornos rodar aqui, sobra tela vazia")


# ---------------------------------------------------------------------------
# passe 9 -- atributos implícitos
# ---------------------------------------------------------------------------
CORPUS["formas-implicitas.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">
  <!-- cx/cy ausentes: o default do SVG é 0. O importador do lottie le sem
       default e quebra a conversão inteira com KeyError. -->
  <circle r="40" fill="%(VERMELHO)s"/>
  <ellipse rx="50" ry="30" fill="%(AZUL)s" transform="translate(150 50)"/>
  <!-- x/y ausentes: default 0 -->
  <rect width="60" height="40" fill="%(VERDE)s" transform="translate(230 30)"/>
  <line x1="10" y1="95" x2="290" y2="95" stroke="%(ROXO)s" stroke-width="6"/>
</svg>
""", "passe 9: sem os defaults, o importador levanta KeyError")


# ---------------------------------------------------------------------------
# o aspecto decide se o mosaico ajuda
# ---------------------------------------------------------------------------
CORPUS["quadrado.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">
  <!-- ~1:1. Mosaico NÃO deve ajudar aqui: n peças em linha
       empurram a moldura para n:1 e o desenho segue preso pela altura. -->
  <rect x="20" y="20" width="160" height="160" fill="%(AZUL)s"/>
  <circle cx="100" cy="100" r="55" fill="%(AMARELO)s"/>
  <rect x="80" y="80" width="40" height="40" fill="%(VERMELHO)s"/>
</svg>
""", "aspecto 1:1 -- mosaico não deve render tamanho nenhum")


CORPUS["largo.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 450 100" width="450" height="100">
  <!-- 4,5:1. Encaixa quase exato em 5 peças numa linha. -->
  <rect x="0" y="20" width="450" height="60" fill="%(AZUL)s"/>
  <circle cx="50"  cy="50" r="25" fill="%(VERMELHO)s"/>
  <circle cx="140" cy="50" r="25" fill="%(AMARELO)s"/>
  <circle cx="230" cy="50" r="25" fill="%(VERDE)s"/>
  <circle cx="320" cy="50" r="25" fill="%(ROXO)s"/>
  <circle cx="410" cy="50" r="25" fill="%(AMARELO)s"/>
</svg>
""", "aspecto 4,5:1 -- mosaico de 5 peças deve render tamanho")


# ---------------------------------------------------------------------------
# style="..." inline (passe 5) + valores que quebram o parser (passe 7)
# ---------------------------------------------------------------------------
CORPUS["style-inline.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">
  <rect x="10" y="10" width="80" height="80" style="fill: %(VERMELHO)s"/>
  <rect x="110" y="10" width="80" height="80"
        style="fill:%(AZUL)s;stroke:%(VERDE)s;stroke-width:6"/>
  <!-- passe 7: fill="None" (com N maiusculo, saída de ferramenta Python) e
       raio em porcentagem. Ambos quebram ou pintam errado sem normalizar. -->
  <rect x="210" y="10" width="80" height="80" fill="None" stroke="%(ROXO)s"
        stroke-width="6" rx="10%%" ry="10%%"/>
</svg>
""", "passes 5 e 7: style inline, fill=None, raio em %")


# ---------------------------------------------------------------------------
# viewBox decimal isolado (passe 1)
# ---------------------------------------------------------------------------
CORPUS["viewbox-decimal.svg"] = ("""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0.00 0.00 301.37 100.82" width="301.37pt" height="100.82pt">
  <!-- Dimensão decimal na precomp faz o @Stickers rejeitar o
       TGS como "tipo inválido". Isolado aqui para que o assert pegue o
       sintoma sem depender do logo de 300 KB. -->
  <rect x="10" y="10" width="120" height="80" fill="%(VERMELHO)s"/>
  <circle cx="230" cy="50" r="40" fill="%(AZUL)s"/>
</svg>
""", "viewBox decimal e width/height em pt: o bot recusa dimensão fracionaria")


def conteudo() -> dict:
    """
    {nome: texto do SVG}, sem tocar em disco.

    Existe para o teste de deriva: os fixtures ficam versionados como arquivos
    de verdade, mas este gerador continua sendo a fonte da verdade sobre o que
    cada um deve conter. O teste compara os dois e falha se alguém editar um
    fixture a mão sem atualizar o motivo aqui.
    """
    cores = dict(VERMELHO=VERMELHO, AZUL=AZUL, VERDE=VERDE,
                 AMARELO=AMARELO, ROXO=ROXO)
    return {nome: gabarito % cores for nome, (gabarito, _) in CORPUS.items()}


def motivos() -> dict:
    """{nome: por que este fixture existe}."""
    return {nome: porque for nome, (_, porque) in CORPUS.items()}


def main() -> int:
    DESTINO.mkdir(exist_ok=True)
    textos = conteudo()
    for nome, porque in motivos().items():
        (DESTINO / nome).write_text(textos[nome], encoding="utf-8")
        print(f"  {nome:24s} {porque}")
    print(f"\n{len(CORPUS)} fixtures em {DESTINO}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
