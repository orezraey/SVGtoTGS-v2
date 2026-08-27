"""
A CLI é um consumidor fino do core -- e "fino" é testável.

O que se afere aqui é a tradução: argumento vira opção, evento vira linha. Se
algum destes testes precisar de um SVG de verdade para valer, a CLI ganhou
lógica que devia estar no core.
"""

from __future__ import annotations

import pytest

from svgtotgs import cli

from .conftest import FIXTURES


def opcoes(*argv):
    return cli.opcoes_de(cli.montar_parser().parse_args(["x", *argv]))


# ---------------------------------------------------------------------------
# Tradução de argumentos
# ---------------------------------------------------------------------------

def test_padroes_da_cli_batem_com_os_do_core():
    """
    A CLI não pode ter opinião própria sobre padrão.

    Se ela declarar `default=` diferente do ConvertOptions, passam a existir
    dois padrões no projeto e a janela vai herdar o errado.
    """
    o = opcoes()
    assert o.fill is True and o.shrink is True
    assert o.center is True and o.sanitize is True
    assert o.cull is True and o.bleed == 0.0
    assert o.optimize == 1 and o.recursive is True


@pytest.mark.parametrize("flag,campo", [
    ("--no-fill", "fill"),
    ("--no-shrink", "shrink"),
    ("--no-center", "center"),
    ("--no-sanitize", "sanitize"),
    ("--no-cull", "cull"),
    ("--no-recursive", "recursive"),
])
def test_flags_de_negacao_desligam_o_que_prometem(flag, campo):
    assert getattr(opcoes(flag), campo) is False


def test_flags_afirmativas_ligam_o_que_prometem():
    assert opcoes("--keep-outlines").keep_outlines is True
    assert opcoes("--flat").flat is True


def test_valores_passam_intactos():
    o = opcoes("--split", "3", "--fill-margin", "5", "--seam-bleed", "1.5",
               "-O", "2")
    assert o.split == "3"
    assert o.fill_margin == 5.0
    assert o.bleed == 1.5
    assert o.optimize == 2


def test_optimize_invalido_e_recusado_pelo_parser():
    with pytest.raises(SystemExit):
        opcoes("-O", "7")


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def test_check_relata_o_ambiente(capsys):
    assert cli.main(["--check"]) == 0
    saida = capsys.readouterr().out
    assert "usvg" in saida and "lottie_convert" in saida


def test_sem_entrada_mostra_ajuda(capsys):
    assert cli.main([]) == 2
    assert "usage" in capsys.readouterr().out


def test_entrada_inexistente_sai_com_erro(capsys, tmp_path):
    assert cli.main([str(tmp_path / "nao-existe")]) == 1
    assert "ERRO" in capsys.readouterr().err


def test_converte_e_devolve_zero(capsys, tmp_path):
    codigo = cli.main([str(FIXTURES / "quadrado.svg"), "-o", str(tmp_path)])
    saida = capsys.readouterr().out
    assert codigo == 0
    assert "1 ok, 0 falha(s)" in saida
    assert (tmp_path / "quadrado.tgs").exists()


def test_arquivo_ruim_devolve_codigo_de_falha(capsys, tmp_path):
    ruim = tmp_path / "ruim.svg"
    ruim.write_text("<svg><path d=", encoding="utf-8")
    assert cli.main([str(ruim), "-o", str(tmp_path / "out")]) == 1


def test_quiet_esconde_o_que_deu_certo(capsys, tmp_path):
    cli.main([str(FIXTURES / "quadrado.svg"), "-o", str(tmp_path), "-q"])
    saida = capsys.readouterr().out
    assert "quadrado.svg" not in saida
    assert "1 ok" in saida


@pytest.mark.lento
def test_mosaico_exagerado_sugere_a_contagem_certa(capsys, tmp_path):
    """
    O aviso que a v1 não tinha como dar.

    Com a tinta em 2,3:1, seis peças deixam quatro praticamente vazias. Elas
    passam em toda regra dura do Telegram, e sem este aviso o usuário gasta
    seis lugares do pacote para exibir duas.
    """
    cli.main([str(FIXTURES / "me05-logo.svg"), "-o", str(tmp_path), "--split", "6"])
    saida = capsys.readouterr().out
    assert "quase vazias" in saida
    assert "--split 3" in saida


def test_conversao_simples_nao_reclama_de_peca_vazia(capsys, tmp_path):
    """
    Sem mosaico não há o que comparar, e o programa não tem opinião.

    Um limiar absoluto de tinta reprovava arte de traço fino -- que ocupa pouca
    área e mesmo assim é o desenho inteiro. O fixture arte-de-traco.svg saia
    com "1 de 1 peças saíram quase vazias", que é conselho sem sentido.
    """
    cli.main([str(FIXTURES / "arte-de-traco.svg"), "-o", str(tmp_path)])
    saida = capsys.readouterr().out
    assert "quase vazias" not in saida
