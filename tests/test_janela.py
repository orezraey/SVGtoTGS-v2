"""
A janela: o segundo consumidor do core.

O que se afere aqui é que ela continua FINA -- que traduz opção e evento, e
não decide nada sobre conversão. O teste mais importante é o da prévia, porque
ela é a razão de a janela existir: ver o resultado a 100 px substitui publicar
o pacote no Telegram e olhar no celular.
"""

from __future__ import annotations

import time

import pytest

from svgtotgs import measure, telegram
from svgtotgs.options import ConvertOptions

tk = pytest.importorskip("tkinter")


def _rotulo_de(valor: str) -> str:
    """O rótulo que o usuário clica para obter este valor de split."""
    from svgtotgs import gui
    return next(r for r, v in gui.PECAS if v == valor)


@pytest.fixture(scope="session")
def tk_raiz():
    """
    UMA raiz Tk para a sessão inteira.

    Criar e destruir vários `tk.Tk()` no mesmo processo falha de forma
    intermitente -- o interpretador Tcl perde o caminho da biblioteca e o erro
    que aparece é "Can't find a usable tk.tcl", que não tem nada a ver com a
    causa. Uma raiz só, e um Toplevel por teste, evita isso inteiro.
    """
    try:
        raiz = tk.Tk()
    except tk.TclError as e:                     # pragma: no cover
        pytest.skip(f"sem display: {e}")
    raiz.withdraw()
    yield raiz
    raiz.destroy()


@pytest.fixture
def janela(tk_raiz):
    """Uma janela escondida, montada sobre a raiz da sessão."""
    from svgtotgs import gui
    topo = tk.Toplevel(tk_raiz)
    topo.withdraw()
    j = gui.Janela(topo)
    yield j
    topo.destroy()


# ---------------------------------------------------------------------------
# A fronteira
# ---------------------------------------------------------------------------

def test_janela_nasce_com_os_padroes_do_core(janela):
    """
    A janela não pode ter opinião própria sobre padrão.

    Se ela declarar um default diferente do ConvertOptions, o projeto passa a
    ter dois padrões e o usuário recebe resultados diferentes conforme abrir a
    janela ou a CLI.
    """
    padrao = ConvertOptions()
    assert janela.fill.get() == padrao.fill
    assert janela.shrink.get() == padrao.shrink
    assert janela.center.get() == padrao.center
    assert janela.keep_outlines.get() == padrao.keep_outlines


def test_todo_modo_de_divisao_tem_rotulo_visivel(janela):
    """
    Nenhuma opção do menu pode ser uma linha em branco.

    O valor de `split` para "não dividir" é a string vazia, e a primeira
    versão desta janela mandava esse valor direto para o Combobox. No menu
    suspenso ele aparecia como uma linha vazia: o modo mais usado do programa
    -- e o padrão dele -- parecia não existir, e quem tivesse escolhido um
    mosaico não tinha o que clicar para voltar a um emoji só.
    """
    from svgtotgs import gui

    for rotulo, _valor in gui.PECAS:
        assert rotulo.strip(), "opção sem rótulo visível no menu"
        assert len(rotulo.strip()) > 2, f"rótulo cifrado demais: {rotulo!r}"


def test_emoji_unico_e_o_padrao_e_da_para_voltar_a_ele(janela):
    """
    Converter um SVG num emoji só é o modo padrão, e tem de ser alcançável.

    Este teste falha tanto se o padrão deixar de ser emoji único quanto se o
    caminho de volta sumir do menu depois de escolher um mosaico.
    """
    from svgtotgs import gui

    assert janela._opcoes().split == "", "a janela não abre em emoji único"

    janela.pecas.set(_rotulo_de("4"))
    assert janela._opcoes().split == "4"

    janela.pecas.set(_rotulo_de(""))
    assert janela._opcoes().split == "", "não dá para voltar a um emoji só"
    assert janela._opcoes().mosaico == ""


def test_janela_traduz_controles_em_opcoes(janela):
    janela.fill.set(False)
    janela.shrink.set(False)
    janela.pecas.set(_rotulo_de("3"))
    janela.keep_outlines.set(True)

    o = janela._opcoes()
    assert o.fill is False and o.shrink is False
    assert o.split == "3" and o.keep_outlines is True
    assert o.validar() == []


def test_janela_nao_converte_nada_sozinha(janela):
    """
    Nenhuma lógica de conversão pode viver na camada de UI.

    Se um destes nomes aparecer no módulo da janela, a fronteira core/UI foi
    violada -- e a próxima interface vai precisar reimplementar aquilo.
    """
    from svgtotgs import gui
    fonte = __import__("inspect").getsource(gui)
    for proibido in ("subprocess", "gzip.open", "usvg", "lottie_convert"):
        assert proibido not in fonte, (
            f"a janela esta fazendo conversão: encontrei '{proibido}'")


# ---------------------------------------------------------------------------
# A prévia -- a razão de a janela existir
# ---------------------------------------------------------------------------

def test_fileira_encosta_as_pecas(convertidos):
    """
    Emojis vizinhos da MESMA linha encostam, sem vão.

    É a única montagem que o Telegram permite, e portanto a única prévia
    honesta de um mosaico: qualquer espaço desenhado entre as peças estaria
    mostrando algo que o chat não faz.
    """
    pecas = [convertidos["quadrado.svg"]] * 3
    linha = measure.fileira(pecas, telegram.EMOJI_PX)
    assert linha.size == (telegram.EMOJI_PX * 3, telegram.EMOJI_PX)


def test_fileira_sobrevive_a_peca_ilegivel(tmp_path, convertidos):
    """Uma peça quebrada vira vão na prévia, e não derruba a janela."""
    ruim = tmp_path / "ruim.tgs"
    ruim.write_bytes("não é um tgs".encode("utf-8"))
    linha = measure.fileira([convertidos["quadrado.svg"], ruim])
    assert linha.size == (telegram.EMOJI_PX * 2, telegram.EMOJI_PX)
    assert measure.tinta(linha).pixels > 0, "a peça boa tinha de aparecer"


def test_fileira_vazia_nao_quebra():
    assert measure.fileira([]).size == (telegram.EMOJI_PX, telegram.EMOJI_PX)


@pytest.mark.lento
def test_previa_mostra_o_mosaico_montado(janela, tmp_path):
    """
    O ciclo inteiro pela janela: converter em thread, receber eventos, desenhar.

    Este é o teste que prova que a janela cumpre o que prometeu -- o usuário vê
    as três peças montadas, no tamanho de exibição, sem publicar nada.
    """
    from .conftest import FIXTURES

    janela.entrada.set(str(FIXTURES / "me05-logo.svg"))
    janela.saida.set(str(tmp_path))
    janela.pecas.set(_rotulo_de("3"))
    janela._converter()

    limite = time.time() + 300
    while janela.rodando and time.time() < limite:
        janela.raiz.update()
        time.sleep(0.02)
    janela.raiz.update()

    assert not janela.rodando, "a conversão não terminou"
    assert "1 ok" in janela.situacao.cget("text")
    assert janela.resultados, "nada chegou na lista de resultados"

    pecas = next(iter(janela.resultados.values()))
    assert len(pecas) == 3
    # A prévia é escolhida sozinha ao fim do lote: sem isso o usuário teria de
    # clicar para ver o que acabou de pedir.
    assert janela.escolha.get()
    assert janela._imagens, "a prévia não desenhou"
    assert "3 emoji" in janela.medida.cget("text")
