"""
Fidelidade: a conversão preservou o desenho?

O gabarito é o mesmo SVG desenhado pelo resvg, que le a especificação. Sem
gabarito um harness só consegue dizer que duas saídas diferem, nunca qual das
duas esta certa -- e "diferem" não decide nada.

Os testes com nome de bug no fim do arquivo são os mais valiosos da suite: cada
um trava um defeito real, medido, que a v1 tinha e ninguém sabia, porque o
fixture que o revelava não existia.
"""

from __future__ import annotations

import pytest

from svgtotgs import measure, telegram

from .conftest import FIXTURES, LOGO, TODOS


def hex_para_lottie(h: str) -> tuple:
    """'#e9c46a' -> (0.9137, 0.7686, 0.4157), como o lottie guarda."""
    h = h.lstrip("#")
    return tuple(round(int(h[i:i + 2], 16) / 255.0, 4) for i in (0, 2, 4))


def tem_cor(tgs, hexa: str, tolerancia: float = 0.02) -> bool:
    alvo = hex_para_lottie(hexa)
    return any(
        all(abs(c[i] - alvo[i]) <= tolerancia for i in range(3))
        for c in measure.cores(tgs))


# ---------------------------------------------------------------------------
# Fidelidade geral
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nome", TODOS)
def test_fiel_ao_gabarito(convertidos, nome):
    """
    Cada TGS tem de bater com o SVG de origem desenhado pelo resvg.

    A tolerância de 3% é calibrada: uma conversão fiel bate o gabarito com
    0,6% a 0,9% de pixels diferentes -- esse é o piso de antialiasing entre
    dois renderizadores distintos. Os bugs que a v1 tinha rendiam 8% a 14%.
    """
    gabarito = measure.render_svg(FIXTURES / nome, telegram.CANVAS)
    saida = measure.render(convertidos[nome], telegram.CANVAS)
    d = measure.diff(saida, gabarito)
    assert d.pct_pixels <= measure.TOLERANCIA_FIEL, f"{nome}: {d}"


@pytest.mark.parametrize("nome", TODOS)
def test_desenha_alguma_coisa(convertidos, nome):
    """
    Rede de segurança contra a pior falha possível: TGS válido e vazio.

    Um arquivo que passa em todas as regras duras e não desenha nada seria
    aceito pelo Telegram e apareceria como emoji em branco.
    """
    t = measure.tinta(measure.render(convertidos[nome], telegram.CANVAS))
    assert t.box is not None, f"{nome}: não desenhou nada"
    assert t.uso_area > 0.01, f"{nome}: desenhou quase nada ({t})"


# ---------------------------------------------------------------------------
# Regressões de bugs reais da v1, medidos no spike do Marco 0
# ---------------------------------------------------------------------------

def test_gradiente_sobrevive(convertidos):
    """
    BUG DA V1: gradiente virava cor sólida media -- 14,2% de infidelidade.

    A v1 tinha um passe inteiro (o 3 de 9) para resolver fill="url(#id)" numa
    cor media, justificado por "o lottie tem suporte fraco e o elemento sai
    transparente". Não é verdade quando o SVG chega normalizado: o MESMO
    python-lottie entrega o gradiente linear e o radial intactos.

    Este teste falha se alguém reintroduzir aquele passe achando que ajuda.
    """
    tgs = convertidos["com-gradiente.svg"]
    gabarito = measure.render_svg(FIXTURES / "com-gradiente.svg")
    assert measure.fiel(measure.render(tgs), gabarito)

    # Cor sólida media do gradiente vermelho->amarelo seria ~#e8a558. Se ela
    # aparecer, alguém achatou o gradiente.
    assert not tem_cor(tgs, "#e8a558", tolerancia=0.03), (
        "gradiente foi achatado para a cor media")


def test_seletor_de_id_do_css_e_aplicado(convertidos):
    """
    BUG DA V1: seletor #id era ignorado, e o elemento saia PRETO.

    O regex de CSS da v1 tinha o ponto fixo no padrão (`\\.([A-Za-z0-9_-]+)`),
    então só casava classe; e o regex de elemento exigia class="..." para
    sequer olhar. Um `#destaque { fill: #e9c46a }` passava batido, o elemento
    chegava sem fill no passe 8 e era pintado de #000.
    """
    tgs = convertidos["com-css.svg"]
    assert tem_cor(tgs, "#e9c46a"), (
        "o circulo do seletor #destaque não ficou amarelo")


def test_stroke_width_do_css_sobrevive(convertidos):
    """
    BUG DA V1: stroke-width era descartado em silêncio, nos passes 4 E 5.

    As duas funções de inline (parse_css_rules:1072 e
    inline_element_styles:171) tinham a MESMA lista branca de cinco
    propriedades -- fill, stroke, opacity, fill-opacity, stroke-opacity -- e
    stroke-width não estava em nenhuma das duas. A cor do traço passava, a
    espessura não, e a borda saia com 1 px em vez de 6.

    Duas copias da mesma lista com o mesmo furo é a assinatura da arquitetura
    por string. O teste afere pelo pixel: com 1 px de borda em vez de 6, o
    desenho diverge do gabarito bem além da tolerância.
    """
    for nome in ("com-css.svg", "style-inline.svg"):
        gabarito = measure.render_svg(FIXTURES / nome)
        d = measure.diff(measure.render(convertidos[nome]), gabarito)
        assert d.pct_pixels <= measure.TOLERANCIA_FIEL, (
            f"{nome}: espessura de traço provavelmente perdida ({d})")


def test_arte_de_traco_nao_e_apagada(convertidos):
    """
    Um SVG cujo desenho É feito de traço tem de sobreviver a conversão.

    O descarte de contornos do encolhimento assume que paths só-stroke são
    costura de vetorização sobre áreas já preenchidas. Num desenho de traço ele
    apaga a arte: medido em campo, 1669 de 2404 formas (69%) saindo como área
    transparente. Aqui o shrink esta desligado, então o teste garante que a
    CONVERSÃO preserva; o descarte tem teste próprio.
    """
    t = measure.tinta(measure.render(convertidos["arte-de-traco.svg"]))
    assert t.pixels > 5000, f"a arte de traço quase sumiu: {t}"


def test_formas_implicitas_nao_quebram_o_importador(convertidos):
    """
    <circle> sem cx/cy, <ellipse> sem cx/cy, <rect> sem x/y.

    O default do SVG é 0, mas o importador do python-lottie lia esses
    atributos sem default e derrubava a conversão inteira com KeyError. A v1
    tinha um passe (o 9) só para escrever os implícitos; o usvg já os escreve.
    Se este fixture converte, o passe não precisa voltar a existir.
    """
    assert "formas-implicitas.svg" in convertidos


@pytest.mark.lento
def test_logo_real_preserva_as_cores(convertidos):
    """
    O logo de campo tem 165 cores hex. Nenhuma pode se perder na normalização.

    Medido no spike: 165 de 165 sobrevivem tanto pela v1 quanto pelo usvg. Se
    esse número cair, alguma normalização começou a achatar cor.
    """
    do_svg = len(set(
        m.lower() for m in __import__("re").findall(
            r"#[0-9a-fA-F]{6}\b",
            (FIXTURES / LOGO).read_text(encoding="utf-8", errors="replace"))))
    do_tgs = len(measure.cores(convertidos[LOGO]))
    assert do_tgs >= do_svg, f"cores: {do_tgs} no TGS contra {do_svg} no SVG"
