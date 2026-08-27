"""
Enquadramento: fazer o desenho ocupar o quadro.

É a alavanca mais forte do projeto, e a medição diz por que. No logo de teste,
com o enquadramento simples a tinta ocupa 64x28 px do quadro de 100x100 em que
o custom emoji é exibido -- 18% da área, ilegível. Recortando a folga vazia do
viewBox: 96x42 px, 40% da área. O mesmo arquivo, os mesmos bytes, o dobro de
desenho visível.

A CAIXA DE TINTA VERDADEIRA
---------------------------
A v1 media a tinta pelo importador do python-lottie, e a caixa vinha inflada:
ela inclui os pontos de controle das curvas de bezier, que ficam FORA do traço
desenhado. A v1 errava para o lado grande de propósito, para não cortar o
desenho; o preço era enquadramento desperdicado.

Aqui a tinta é a extensão dos pixels que de fato aparecem, medida renderizando
com o rlottie -- o renderizador do próprio Telegram. Isso custa uma passagem a
mais (converter -> renderizar -> medir -> reenquadrar -> converter de novo),
porque é um problema de ovo e galinha: precisa do TGS para medir e da medida
para fazer o TGS. O render em si custa ~5 ms; o preço real é a segunda
conversão.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from . import measure, telegram


@dataclass
class Moldura:
    """O novo viewBox, já em inteiros."""
    x: int
    y: int
    w: int
    h: int

    @property
    def aspecto(self) -> float:
        return self.w / self.h if self.h else 0.0

    def como_atributo(self) -> str:
        return f"{self.x} {self.y} {self.w} {self.h}"


def tinta_em_coordenadas_svg(tgs: Path, svg_w: float, svg_h: float,
                             canvas: int = telegram.CANVAS) -> tuple | None:
    """
    Mede a tinta no TGS e devolve a caixa em coordenadas DO SVG.

    O --sanitize escala o desenho por `canvas / max(w, h)` e o âncora em (0, 0)
    -- não centraliza. Verificado com heranca-grupo.svg (300x100, retangulos de
    x=10..280 e y=10..90): a formula preve a tinta em (17.1, 17.1, 477.9,
    153.6) e o render entrega (17, 17, 478, 154).
    """
    t = measure.tinta(measure.render(tgs, canvas))
    if not t.box:
        return None
    fator = max(svg_w, svg_h) / canvas
    x0, y0, x1, y1 = t.box
    return (x0 * fator, y0 * fator, x1 * fator, y1 * fator)


def enquadrar(caixa: tuple, cols: int = 1, rows: int = 1,
              margem_pct: float = 2.0) -> Moldura:
    """
    Molda a caixa de tinta numa moldura com o aspecto da grade.

    A moldura ganha o aspecto `cols:rows` para que CADA PEÇA saia quadrada --
    emoji do Telegram é quadrado, e uma peça retangular seria letterboxada,
    desperdiçando de volta o espaço que o enquadramento acabou de ganhar. Sem
    divisão a grade é 1x1 e isto vira "deixe o quadro quadrado".

    O viewBox sai em INTEIROS: dimensão decimal na precomp faz o bot @Stickers
    recusar o arquivo como "tipo inválido".
    """
    x0, y0, x1, y1 = caixa
    larg, alt = max(1e-6, x1 - x0), max(1e-6, y1 - y0)

    # Respiro em volta do desenho, em % do maior lado da tinta.
    margem = max(larg, alt) * (margem_pct / 100.0)
    x0, y0, x1, y1 = x0 - margem, y0 - margem, x1 + margem, y1 + margem
    # O piso volta depois da margem, e não só antes: com margem_pct=0 uma caixa
    # degenerada (altura zero, que `moldura_do_viewbox` produz num SVG de
    # height="0") reaparecia aqui e a divisão logo abaixo levantava
    # ZeroDivisionError.
    larg, alt = max(1e-6, x1 - x0), max(1e-6, y1 - y0)

    alvo = cols / rows
    if larg / alt < alvo:
        nova_larg, nova_alt = alt * alvo, alt
    else:
        nova_larg, nova_alt = larg, larg / alvo

    # Arredonda a moldura PARA CIMA até um múltiplo da grade. Assim cada peça
    # do mosaico recebe um viewBox inteiro (w/cols e h/rows caem exatos), o que
    # evita duas coisas ao mesmo tempo: a rejeição do bot por dimensão decimal,
    # e vão ou sobreposição entre peças vizinhas -- que numa arte que se
    # remonta no chat apareceria como emenda desalinhada.
    largura = max(cols, math.ceil(nova_larg / cols) * cols)
    altura = max(rows, math.ceil(nova_alt / rows) * rows)

    # Centraliza a tinta dentro da moldura que sobrou.
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    return Moldura(
        x=round(cx - largura / 2.0),
        y=round(cy - altura / 2.0),
        w=largura,
        h=altura,
    )


def moldura_do_viewbox(svg_texto: str, cols: int = 1, rows: int = 1) -> Moldura | None:
    """
    Moldura tirada do próprio viewBox, sem medir tinta.

    É o caminho de quem não pediu --fill: o quadro ganha o aspecto da grade,
    mas a folga vazia continua la.
    """
    vb = ler_viewbox(svg_texto)
    if not vb:
        return None
    x, y, w, h = vb
    return enquadrar((x, y, x + w, y + h), cols, rows, margem_pct=0.0)


# ---------------------------------------------------------------------------
# Leitura e escrita do viewBox
# ---------------------------------------------------------------------------

_SVG_ABERTURA = re.compile(r"<svg\b[^>]*>", re.DOTALL)


def ler_viewbox(svg_texto: str) -> tuple | None:
    """(x, y, w, h) do viewBox, ou deduzido de width/height quando ele falta."""
    abre = _SVG_ABERTURA.search(svg_texto)
    if not abre:
        return None
    tag = abre.group(0)

    m = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', tag)
    if m:
        partes = re.split(r"[\s,]+", m.group(1).strip())
        if len(partes) == 4:
            try:
                return tuple(float(p) for p in partes)
            except ValueError:
                pass

    # O usvg emite width/height e NÃO emite viewBox. Nesse caso o sistema de
    # coordenadas começa em (0, 0) e vai até width x height.
    w = re.search(r'\bwidth\s*=\s*["\']([\d.]+)', tag)
    h = re.search(r'\bheight\s*=\s*["\']([\d.]+)', tag)
    if w and h:
        return (0.0, 0.0, float(w.group(1)), float(h.group(1)))
    return None


def escrever_viewbox(svg_texto: str, moldura: Moldura) -> str:
    """
    Reescreve viewBox e width/height do <svg> raiz, casados entre si.

    Casados é obrigatório: width/height divergentes do viewBox saem com o
    desenho cortado. E os três têm de ser inteiros -- decimal na precomp faz o
    bot recusar o arquivo.
    """
    abre = _SVG_ABERTURA.search(svg_texto)
    if not abre:
        return svg_texto

    tag = abre.group(0)
    fechamento = "/>" if tag.rstrip().endswith("/>") else ">"
    corpo = tag[len("<svg"):-len(fechamento)]

    for atributo in ("viewBox", "width", "height"):
        corpo = re.sub(rf'\s+{atributo}\s*=\s*["\'][^"\']*["\']', "", corpo)

    novo = (f'<svg viewBox="{moldura.como_atributo()}" '
            f'width="{moldura.w}" height="{moldura.h}"{corpo}{fechamento}')
    return svg_texto[:abre.start()] + novo + svg_texto[abre.end():]


def aplicar(svg: Path, moldura: Moldura) -> None:
    """Reescreve o SVG no lugar, com a moldura nova."""
    svg.write_text(escrever_viewbox(svg.read_text(encoding="utf-8"), moldura),
                   encoding="utf-8")
