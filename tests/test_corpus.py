"""
O corpus não pode derivar do que diz cobrir.

Os fixtures ficam versionados como arquivos de verdade, mas `tools/make_corpus.py`
continua sendo a fonte da verdade sobre o que cada um contem E por que existe.
Sem este teste, alguém edita um fixture a mão para fazer um teste passar e o
motivo documentado vira mentira.

A v1 não tinha corpus: o único fixture do repositório exercitava 3 dos 9 passes
de normalização. Os outros 6 foram escritos para arquivos que nunca entraram no
repositório e não podiam ser re-testados. Três bugs moraram nesses 6 passes.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

import make_corpus

from .conftest import FIXTURES, SINTETICOS


def test_todo_fixture_do_gerador_esta_no_disco():
    faltando = [n for n in make_corpus.conteudo() if not (FIXTURES / n).exists()]
    assert not faltando, (
        f"rode `python tools/make_corpus.py` para gerar: {faltando}")


@pytest.mark.parametrize("nome", sorted(make_corpus.conteudo()))
def test_fixture_no_disco_bate_com_o_gerador(nome):
    esperado = make_corpus.conteudo()[nome]
    real = (FIXTURES / nome).read_text(encoding="utf-8")
    assert real == esperado, (
        f"{nome} foi editado a mão. Mude tools/make_corpus.py e regenere, "
        f"para que o motivo documentado continue verdadeiro.")


@pytest.mark.parametrize("nome", SINTETICOS)
def test_todo_fixture_e_xml_bem_formado(nome):
    ET.parse(FIXTURES / nome)


@pytest.mark.parametrize("nome", sorted(make_corpus.conteudo()))
def test_todo_fixture_diz_por_que_existe(nome):
    """
    Fixture sem motivo escrito é fixture que ninguém sabe se pode apagar.

    Documentar o porque junto da medição é regra deste projeto -- foi o que
    permitiu reconstruir as decisões da v1. Aqui a regra é executável.
    """
    porque = make_corpus.motivos()[nome]
    assert porque and len(porque) > 15, f"{nome} não explica por que existe"
