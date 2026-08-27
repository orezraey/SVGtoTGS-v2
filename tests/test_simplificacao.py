"""
Simplificação: o último recurso, e o que ele custa.

Todo teste aqui defende a mesma regra: a simplificação é PERDA DELIBERADA, e
por isso só pode acontecer quando o arquivo não coube de outro jeito, deve
parar no primeiro nível que resolver, e tem de dizer o preço.
"""

from __future__ import annotations

import gzip
import json

import pytest

from svgtotgs import ConvertOptions, measure, shrink, simplify, telegram


# ---------------------------------------------------------------------------
# Quantização do path data
# ---------------------------------------------------------------------------

def test_quantizar_mexe_so_no_path_data():
    """
    viewBox, width e height não podem ser tocados.

    Eles precisam continuar inteiros e casados entre si -- width/height
    divergentes do viewBox saem com o desenho cortado, e decimal na precomp faz
    o bot recusar. Quem cuida deles é o enquadramento.
    """
    svg = ('<svg viewBox="0 0 301.37 100.82" width="301.37" height="100.82">'
           '<path d="M 10.567 20.432 L 30.891 40.118"/></svg>')
    saida = simplify.quantizar(svg, 0)
    assert 'viewBox="0 0 301.37 100.82"' in saida
    assert 'width="301.37"' in saida
    assert 'd="M 11 20 L 31 40"' in saida


def test_quantizar_escreve_inteiro_sem_ponto():
    """
    `12.0` vira `12`, e é daí que vem boa parte do ganho.

    O texto encolhe, e os pontos que passam a coincidir viram repetição --
    que é o que o gzip come melhor.
    """
    assert 'd="M 12 5"' in simplify.quantizar('<path d="M 12.04 4.98"/>', 0)


@pytest.mark.parametrize("casas", [0, 1, 2])
def test_quantizar_nao_quebra_o_svg(casas):
    import xml.etree.ElementTree as ET
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
           '<path d="M 1.234 5.678 C 9.1 2.3 4.5 6.7 8.9 1.2 Z"/></svg>')
    ET.fromstring(simplify.quantizar(svg, casas))


# ---------------------------------------------------------------------------
# A escalada
# ---------------------------------------------------------------------------

def test_escalada_comeca_sem_simplificar_nada():
    """
    O primeiro nível é "não mexer", e a maioria dos arquivos para nele.

    Se a escalada começasse simplificando, todo arquivo pagaria perda -- até os
    que cabiam folgados.
    """
    assert simplify.NIVEIS[0] == (None, None)


def test_escalada_vai_do_conservador_ao_agressivo():
    casas = [c for c, _ in simplify.NIVEIS[1:]]
    tols = [t for _, t in simplify.NIVEIS[1:]]
    assert casas == sorted(casas, reverse=True), "as casas têm de diminuir"
    assert tols == sorted(tols), "a tolerância tem de aumentar"


def test_simplificar_pressupoe_encolher():
    """
    Quem desligou o encolhimento pediu saída crua.

    Receber geometria arredondada depois disso seria o programa contrariando
    o pedido pelas costas.
    """
    assert ConvertOptions(simplify=True, shrink=False).simplificar is False
    assert ConvertOptions(simplify=True, shrink=True).simplificar is True


def test_corpus_inteiro_passa_sem_ser_simplificado(convertidos_padrao):
    """
    Nenhum fixture do corpus deve precisar de simplificação.

    Se algum passar a precisar, ou o corpus mudou ou o conversor regrediu --
    e nos dois casos alguém tem de olhar.
    """
    grandes = [n for n, p in convertidos_padrao.items()
               if p.stat().st_size >= telegram.LIMITE_AVISO_BYTES]
    assert not grandes, f"passaram perto do limite sem precisar: {grandes}"


# ---------------------------------------------------------------------------
# Redução de geometria no Lottie
# ---------------------------------------------------------------------------

@pytest.mark.lento
def test_reduzir_geometria_tira_vertices_sem_mudar_o_desenho(tmp_path,
                                                            convertidos):
    """
    A tolerância é em pixels de EXIBIÇÃO, não do canvas.

    O que decide é o que se vê a 100px. Medido no logo: a 0,15 px saem 18% dos
    vértices e mudam 3% dos pixels; a 0,3 px saem 25% e mudam 8%.
    """
    import shutil
    alvo = tmp_path / "t.tgs"
    shutil.copy(convertidos["me05-logo.svg"], alvo)
    antes = measure.render(alvo, telegram.EMOJI_PX)

    anim = json.load(gzip.open(alvo, "rt", encoding="utf-8"))
    tol = (0.15 * (telegram.CANVAS / telegram.EMOJI_PX) * 100.0
           / shrink._escala_do_canvas(anim))
    va, vd = simplify.reduzir_geometria(anim, tol)
    shrink._gravar(alvo, anim)

    assert vd < va, "não tirou vértice nenhum"
    d = measure.diff(measure.render(alvo, telegram.EMOJI_PX), antes)
    assert d.pct_pixels < 0.10, f"mudou demais para a tolerância pedida: {d}"


def test_reduzir_geometria_nao_toca_em_forma_pequena():
    """
    Forma de três vértices ou menos fica intacta.

    Um triângulo não tem vértice redundante para remover, e mexer nele só
    poderia estragar.
    """
    anim = {"ty": "sh", "ks": {"k": {
        "v": [[0, 0], [10, 0], [5, 9]],
        "i": [[0, 0], [0, 0], [0, 0]],
        "o": [[0, 0], [0, 0], [0, 0]]}}}
    antes = json.dumps(anim)
    va, vd = simplify.reduzir_geometria(anim, 100.0)
    assert va == vd == 3
    assert json.dumps(anim) == antes


def test_descricao_conta_o_que_foi_feito():
    assert simplify.descricao((None, None)) == "sem simplificar"
    texto = simplify.descricao((0, 0.5))
    assert "0 casas" in texto and "0.5 px" in texto
