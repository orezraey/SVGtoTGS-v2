"""
Enquadramento: a alavanca mais forte do projeto.

O que se afere aqui não é "o viewBox mudou" -- é se o desenho ficou MAIOR no
quadro de 100x100 em que o custom emoji aparece. Essa é a métrica do projeto,
e ela só existe porque o harness renderiza no tamanho de exibição.
"""

from __future__ import annotations

import pytest

from svgtotgs import framing, measure, telegram
from svgtotgs.framing import Moldura


# ---------------------------------------------------------------------------
# O ganho, medido onde importa
# ---------------------------------------------------------------------------

def test_fill_aumenta_o_desenho_no_tamanho_de_exibicao(converte):
    """
    Medido no logo: sem fill a tinta ocupa 28 px de altura no quadro de 100;
    com fill, 42 px. O arquivo não engorda -- é o mesmo desenho, enquadrado.
    """
    sem, _ = converte("me05-logo.svg", fill=False, shrink=True)
    com, _ = converte("me05-logo.svg", fill=True, shrink=True)

    t_sem = measure.tinta(measure.render(sem.pecas[0].caminho, telegram.EMOJI_PX))
    t_com = measure.tinta(measure.render(com.pecas[0].caminho, telegram.EMOJI_PX))

    assert t_com.uso_area > t_sem.uso_area * 1.5, (
        f"fill deveria mais que dobrar a área usada: {t_sem} -> {t_com}")
    assert t_com.uso_largura > 0.9, (
        f"com fill o desenho deveria encostar nas laterais: {t_com}")


def test_fill_nao_corta_o_desenho(converte):
    """
    Recortar folga é útil; recortar tinta é defeito.

    A v1 errava para o lado grande de propósito, porque media a tinta pelo
    importador do lottie e a caixa vinha inflada com os pontos de controle das
    curvas. Medindo pixel, dá para ser justo sem arriscar -- mas só se o
    respiro existir de fato.
    """
    ev, _ = converte("me05-logo.svg", fill=True, fill_margin=2.0)
    img = measure.render(ev.pecas[0].caminho, telegram.CANVAS)
    t = measure.tinta(img)
    assert t.box is not None
    x0, y0, x1, y1 = t.box
    assert x0 >= 1 and y0 >= 1, f"a tinta encostou na borda: {t.box}"
    assert x1 <= telegram.CANVAS - 1 and y1 <= telegram.CANVAS - 1


# ---------------------------------------------------------------------------
# A moldura
# ---------------------------------------------------------------------------

def test_moldura_sai_inteira():
    """Dimensão decimal na precomp faz o bot recusar como "tipo inválido"."""
    m = framing.enquadrar((10.3, 20.7, 130.9, 90.1), 1, 1, margem_pct=2.0)
    for v in (m.x, m.y, m.w, m.h):
        assert isinstance(v, int)


@pytest.mark.parametrize("cols", [1, 2, 3, 4, 5])
def test_moldura_e_divisivel_pela_grade(cols):
    """
    Cada peça precisa de um viewBox inteiro, e sem vão nem sobreposição.

    Se a largura da moldura não for multipla da contagem de peças, w/cols cai
    fracionado: as peças ou deixam um fio de vão entre si, ou se sobrepoem. Num
    desenho que se remonta no chat, os dois aparecem como emenda torta.
    """
    m = framing.enquadrar((10.0, 10.0, 283.7, 91.3), cols, 1, margem_pct=2.0)
    assert m.w % cols == 0, f"{m.w} não divide por {cols}"


@pytest.mark.parametrize("cols,rows", [(1, 1), (3, 1), (5, 1)])
def test_moldura_ganha_o_aspecto_da_grade(cols, rows):
    """
    Para cada peça sair QUADRADA. Peça retangular é letterboxada pelo
    sanitize, devolvendo o espaço que o enquadramento acabou de ganhar.
    """
    m = framing.enquadrar((0.0, 0.0, 200.0, 100.0), cols, rows, margem_pct=0.0)
    assert abs(m.aspecto - cols / rows) < 0.02


def test_moldura_centraliza_a_tinta():
    caixa = (0.0, 0.0, 100.0, 50.0)
    m = framing.enquadrar(caixa, 1, 1, margem_pct=0.0)
    centro_tinta = (caixa[0] + caixa[2]) / 2
    centro_moldura = m.x + m.w / 2
    assert abs(centro_tinta - centro_moldura) <= 1


# ---------------------------------------------------------------------------
# Leitura e escrita do viewBox
# ---------------------------------------------------------------------------

def test_le_viewbox_explicito():
    assert framing.ler_viewbox('<svg viewBox="1 2 30 40" />') == (1.0, 2.0, 30.0, 40.0)


def test_deduz_viewbox_de_width_height():
    """
    O usvg emite width/height e NÃO emite viewBox.

    Sem esta dedução o enquadramento não teria sistema de coordenadas para
    trabalhar em cima da saída do próprio normalizador do projeto.
    """
    assert framing.ler_viewbox('<svg width="732" height="210">') == (0.0, 0.0, 732.0, 210.0)


def test_escrever_casa_viewbox_com_width_e_height():
    """
    width/height divergentes do viewBox saem com o desenho cortado.

    Este é o modo de falha que a v1 documenta como "dimensões divergentes ->
    arquivo cortado", e ele não aparece em erro nenhum: o arquivo converte, o
    bot aceita, e o desenho chega faltando pedaço.
    """
    saida = framing.escrever_viewbox(
        '<svg xmlns="http://www.w3.org/2000/svg" width="732" height="210">'
        '<path d="M0 0"/></svg>',
        Moldura(10, 20, 300, 100))
    assert 'viewBox="10 20 300 100"' in saida
    assert 'width="300"' in saida and 'height="100"' in saida
    assert 'xmlns="http://www.w3.org/2000/svg"' in saida, "perdeu o namespace"
    assert '<path d="M0 0"/>' in saida, "mexeu no corpo do SVG"


def test_escrever_nao_duplica_atributos():
    saida = framing.escrever_viewbox(
        '<svg viewBox="0 0 10 10" width="10" height="10"/>', Moldura(0, 0, 5, 5))
    assert saida.count("viewBox") == 1
    assert saida.count("width=") == 1
    assert saida.count("height=") == 1


# ---------------------------------------------------------------------------
# O mapeamento de coordenadas
# ---------------------------------------------------------------------------

def test_tinta_volta_para_coordenadas_do_svg(converte):
    """
    O --sanitize escala por canvas/max(w,h) e âncora em (0, 0), não centraliza.

    Verificado com heranca-grupo.svg: 300x100, retangulos de x=10..280 e
    y=10..90. A formula preve a tinta em (17.1, 17.1, 477.9, 153.6) no canvas,
    e o render entrega (17, 17, 478, 154). Aqui se afere a volta: do canvas
    para as coordenadas do SVG, onde tem de reencontrar 10..280 e 10..90.
    """
    ev, _ = converte("heranca-grupo.svg", center=False, fill=False, shrink=False)
    caixa = framing.tinta_em_coordenadas_svg(ev.pecas[0].caminho, 300.0, 100.0)
    assert caixa is not None
    x0, y0, x1, y1 = caixa
    assert abs(x0 - 10) < 1.5 and abs(y0 - 10) < 1.5
    assert abs(x1 - 280) < 1.5 and abs(y1 - 90) < 1.5
