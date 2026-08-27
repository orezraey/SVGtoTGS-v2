"""
As opções e suas dependências.

As propriedades derivadas existem para que a dependência entre opções viva num
lugar só. Estes testes travam esse contrato: se alguém mover um `if` para a
CLI ou para a janela, uma destas asserções deixa de fazer sentido.
"""

from __future__ import annotations

import pytest

from svgtotgs import ConvertOptions


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

def test_fill_e_shrink_vem_ligados():
    """
    Os dois defaults que mudaram em relação a v1, e por que.

    Medido no logo de teste: sem shrink ele sai com 101,8 KB e o bot REJEITA a
    partir de 64. Sem fill, a tinta ocupa 18% do quadro de 100x100 em que o
    emoji é exibido, e fica ilegível. Um conversor de custom emoji cujo padrão
    entrega arquivo recusado ou ilegível tem o padrão errado.
    """
    o = ConvertOptions()
    assert o.fill is True
    assert o.shrink is True


def test_sangria_vem_desligada():
    """
    Medido em campo: 5% ficou bem pior que 2%, e 2% pior que 0.

    A ideia era disfarçar o vão entre emojis vizinhos. Não funciona -- o vão é
    fundo do chat. O que a sangria faz de fato é alargar o recorte (zoom-out
    em cada peça) e repetir a faixa da emenda nas duas peças vizinhas.
    """
    assert ConvertOptions().bleed == 0.0


# ---------------------------------------------------------------------------
# Propriedades derivadas
# ---------------------------------------------------------------------------

def test_centralizar_exige_sanitize():
    """Sem sanitize não há quadro de 512x512 para centralizar dentro."""
    assert ConvertOptions(center=True, sanitize=False).centered is False
    assert ConvertOptions(center=True, sanitize=True).centered is True


def test_preencher_pressupoe_centralizar():
    assert ConvertOptions(fill=True, center=False).filled is False
    assert ConvertOptions(fill=True, center=True).filled is True


def test_mosaico_pressupoe_centralizar():
    """
    É o enquadramento que da a moldura o aspecto da grade; sem ele as peças
    sairiam retangulares em vez de quadradas -- e emoji do Telegram é quadrado.
    """
    assert ConvertOptions(split="3", center=False).mosaico == ""
    assert ConvertOptions(split="3", center=True).mosaico == "3"


# ---------------------------------------------------------------------------
# Validação
# ---------------------------------------------------------------------------

def test_opcoes_padrao_sao_validas():
    assert ConvertOptions().validar() == []


@pytest.mark.parametrize("kw", [
    {"optimize": 3},
    {"optimize": -1},
    {"fill_margin": -1},
    {"fill_margin": 80},
    {"bleed": 50},
])
def test_valores_fora_de_faixa_sao_recusados(kw):
    assert ConvertOptions(**kw).validar()


def test_split_sem_centralizar_e_erro_e_nao_silencio():
    """
    split vazio é o padrão, então split preenchido é sempre pedido explicito.

    Pedido explicito que não pode ser atendido tem de virar erro -- descarta-lo
    em silêncio pela propriedade `mosaico` deixaria o usuário esperando quatro
    peças e recebendo uma.
    """
    problemas = ConvertOptions(split="4", center=False).validar()
    assert problemas and "split" in problemas[0]


def test_no_center_sozinho_nao_reclama_de_fill():
    """
    fill vem ligado por padrão, então `fill and not centered` costuma ser só
    quem passou --no-center. Reclamar seria exigir que o usuário desligasse uma
    opção que ele nunca ligou.
    """
    assert ConvertOptions(center=False).validar() == []
