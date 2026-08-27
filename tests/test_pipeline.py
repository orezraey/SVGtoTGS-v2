"""
A fronteira core/UI: descoberta de arquivos, caminhos e o stream de eventos.

O contrato é que CLI, janela e testes consumam o MESMO gerador. Estes testes
são o terceiro consumidor exercendo esse direito.
"""

from __future__ import annotations

import pytest

from svgtotgs import ConvertOptions, converter, iter_svgs, resolver_caminhos
from svgtotgs import events
from svgtotgs.errors import ErroDeConversao
from svgtotgs.pipeline import destino_de

from .conftest import FIXTURES


# ---------------------------------------------------------------------------
# Descoberta
# ---------------------------------------------------------------------------

def test_acha_svgs_da_pasta():
    achados = iter_svgs(FIXTURES)
    assert achados
    assert all(p.suffix == ".svg" for p in achados)
    assert achados == sorted(achados), "a ordem tem de ser estável"


def test_aceita_arquivo_unico():
    assert iter_svgs(FIXTURES / "quadrado.svg") == [FIXTURES / "quadrado.svg"]


def test_ignora_arquivo_que_nao_e_svg(tmp_path):
    (tmp_path / "leiame.txt").write_text("nada", encoding="utf-8")
    assert iter_svgs(tmp_path) == []


def test_no_recursive_nao_desce(tmp_path):
    (tmp_path / "raiz.svg").write_text("<svg/>", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "fundo.svg").write_text("<svg/>", encoding="utf-8")

    assert len(iter_svgs(tmp_path, recursive=True)) == 2
    assert len(iter_svgs(tmp_path, recursive=False)) == 1


# ---------------------------------------------------------------------------
# Caminhos
# ---------------------------------------------------------------------------

def test_saida_padrao_e_subpasta_tgs(tmp_path):
    _entrada, saida, erro = resolver_caminhos(tmp_path)
    assert not erro
    assert saida == tmp_path / "tgs"


def test_saida_de_arquivo_unico_fica_ao_lado(tmp_path):
    svg = tmp_path / "um.svg"
    svg.write_text("<svg/>", encoding="utf-8")
    _entrada, saida, erro = resolver_caminhos(svg)
    assert not erro and saida == tmp_path / "tgs"


def test_entrada_inexistente_da_erro_e_nao_excecao(tmp_path):
    _e, _s, erro = resolver_caminhos(tmp_path / "nao-existe")
    assert erro


def test_preserva_subpastas_por_padrao(tmp_path):
    entrada = tmp_path / "in"
    (entrada / "marcas").mkdir(parents=True)
    svg = entrada / "marcas" / "x.svg"
    svg.write_text("<svg/>", encoding="utf-8")
    saida = tmp_path / "out"

    assert destino_de(svg, entrada, saida, flat=False) == saida / "marcas"
    assert destino_de(svg, entrada, saida, flat=True) == saida


# ---------------------------------------------------------------------------
# O stream
# ---------------------------------------------------------------------------

def test_stream_abre_com_inicio_e_fecha_com_fim(tmp_path):
    evs = list(converter(FIXTURES / "quadrado.svg", tmp_path / "out",
                         ConvertOptions(fill=False, shrink=False)))
    assert evs[0].kind == "inicio"
    assert evs[-1].kind == "fim"
    assert [e.kind for e in evs[1:-1]] == ["arquivo"]


def test_fim_fecha_a_conta(tmp_path):
    evs = list(converter(FIXTURES, tmp_path / "out",
                         ConvertOptions(fill=False, shrink=False)))
    fim = evs[-1]
    arquivos = [e for e in evs if e.kind == "arquivo"]
    assert fim.ok + fim.falhou == fim.total == len(arquivos)


def test_indices_sao_sequenciais(tmp_path):
    evs = [e for e in converter(FIXTURES, tmp_path / "out",
                                ConvertOptions(fill=False, shrink=False))
           if e.kind == "arquivo"]
    assert [e.index for e in evs] == list(range(1, len(evs) + 1))


def test_svg_invalido_vira_evento_de_falha_nao_excecao(tmp_path):
    """
    O core nunca levanta por causa de UM arquivo ruim.

    Levantar obrigaria os três consumidores a repetir o mesmo try/except, e um
    lote de 200 logos não pode parar porque o de número 37 esta corrompido.
    """
    ruim = tmp_path / "ruim.svg"
    ruim.write_text("<svg><path d=", encoding="utf-8")
    evs = list(converter(ruim, tmp_path / "out", ConvertOptions()))
    arquivo = [e for e in evs if e.kind == "arquivo"][0]
    assert arquivo.status == events.FALHA
    assert arquivo.detail, "a falha tem de vir com motivo legível"
    assert evs[-1].falhou == 1


def test_opcoes_invalidas_levantam_antes_de_tocar_em_disco(tmp_path):
    """Erro de configuração é diferente de erro de arquivo: este levanta."""
    saida = tmp_path / "out"
    with pytest.raises(ErroDeConversao):
        list(converter(FIXTURES, saida, ConvertOptions(optimize=9)))
    assert not saida.exists()


def test_pasta_vazia_nao_quebra(tmp_path):
    vazia = tmp_path / "vazia"
    vazia.mkdir()
    evs = list(converter(vazia, tmp_path / "out", ConvertOptions()))
    assert evs[0].total == 0
    assert evs[-1].kind == "fim" and evs[-1].total == 0
