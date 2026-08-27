"""
As regras duras: o que faz o bot @Stickers recusar o arquivo.

Nada aqui precisa de renderizador -- é assert. E cada assert corresponde a uma
rejeição que, na v1, só era descoberta publicando e olhando no celular.
"""

from __future__ import annotations

import pytest

from svgtotgs import measure, telegram

from .conftest import TODOS


@pytest.mark.parametrize("nome", TODOS)
def test_passa_nas_regras(convertidos_padrao, nome):
    """Todo TGS do corpus tem de ser aceitável pelo Telegram."""
    laudo = measure.conferir(convertidos_padrao[nome])
    assert laudo.ok, f"{nome}: {'; '.join(laudo.falhas)}"


@pytest.mark.parametrize("nome", TODOS)
def test_canvas_512(convertidos_padrao, nome):
    """
    512x512, sempre -- inclusive para custom emoji.

    Reescrever a precomp para 100x100, a medida nominal do custom emoji, faz o
    Telegram exibir "emoji não compatível". Quem reduz para ~100px é o
    cliente. Medido em campo em 2026-08-25 e revertido; este teste existe para
    que ninguém tente de novo.
    """
    laudo = measure.conferir(convertidos_padrao[nome])
    assert laudo.canvas == (telegram.CANVAS, telegram.CANVAS)


@pytest.mark.parametrize("nome", TODOS)
def test_fps_na_faixa(convertidos_padrao, nome):
    laudo = measure.conferir(convertidos_padrao[nome])
    assert telegram.FPS_MIN <= laudo.fps <= telegram.FPS_MAX


@pytest.mark.parametrize("nome", TODOS)
def test_dimensoes_inteiras(convertidos_padrao, nome):
    """
    Dimensão decimal na precomp faz o bot recusar como "tipo inválido".

    O fixture viewbox-decimal.svg existe só para este assert: ele tem
    viewBox="0.00 0.00 301.37 100.82" e width/height em pt, que o usvg converte
    para 401.82666 x 134.42667 -- decimal. Quem arredonda é o --sanitize, e
    este teste é a garantia de que ele continua fazendo isso.
    """
    laudo = measure.conferir(convertidos_padrao[nome])
    assert not laudo.dims_decimais, f"{nome}: {laudo.dims_decimais[:5]}"


@pytest.mark.parametrize("nome", TODOS)
def test_cabe_no_limite(convertidos_padrao, nome):
    tamanho = convertidos_padrao[nome].stat().st_size
    assert tamanho < telegram.LIMITE_BYTES, (
        f"{nome}: {tamanho / 1024:.1f} KB, o bot rejeita a partir de 64 KB")


def test_aviso_de_margem_dispara_antes_da_rejeicao(tmp_path):
    """
    A faixa de aviso tem de ficar ABAIXO do limite, senão não avisa nada.

    Medido: a grade de 2, 4 ou 6 peças do logo produz peça de 62,6 KB -- 1,4 KB
    da rejeição. Sem esta faixa o usuário só descobre publicando.
    """
    assert telegram.LIMITE_AVISO_BYTES < telegram.LIMITE_BYTES
