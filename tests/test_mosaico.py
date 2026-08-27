"""
Mosaico: mais emoji para o mesmo desenho, quando o desenho permite.

O teste central deste arquivo é o de peça vazia. O desperdício do mosaico é
INVISÍVEL no arquivo -- a peça sai valida, do tamanho certo, dentro do limite,
e praticamente em branco. Na v1 o usuário só descobria depois de montar o pack
e olhar no chat. Aqui a peça é renderizada a 100px e contada.
"""

from __future__ import annotations

import pytest

from svgtotgs import measure, mosaic, telegram


# ---------------------------------------------------------------------------
# Sempre uma linha
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("spec", ["2", "3", "4", "7"])
def test_contagem_vira_sempre_uma_linha(spec):
    """
    Emojis vizinhos na mesma linha encostam; linhas consecutivas não.

    O Telegram separa uma linha da outra pelo espaçamento do texto, e o vão é
    fundo do chat -- nenhum ajuste no arquivo alcança isso. Um 2x2 não remonta
    na vertical, por melhor que aproveite o quadro.
    """
    cols, rows = mosaic.resolver_grade(spec, aspecto=3.0)
    assert rows == 1
    assert cols == int(spec)


def test_grade_explicita_e_respeitada():
    """Quem escreve 2x2 sabe o que quer; o programa avisa, não proibe."""
    assert mosaic.resolver_grade("2x2", 3.0) == (2, 2)


@pytest.mark.parametrize("spec", ["", "abc", "0", "-1", "x"])
def test_especificacao_sem_sentido_nao_divide(spec):
    """Melhor converter sem dividir do que falhar o arquivo inteiro."""
    assert mosaic.resolver_grade(spec, 3.0) == (1, 1)


# ---------------------------------------------------------------------------
# Quantas peças
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("aspecto,esperado", [
    (1.0, 1),      # quadrado: mosaico não ajuda
    (0.5, 1),      # mais alto que largo: idem
    (2.29, 3),     # a tinta do logo de teste
    (4.5, 5),      # medido em campo antes deste código existir
    (3.0, 3),
])
def test_melhor_contagem(aspecto, esperado):
    """
    A menor contagem em que o desenho passa a ser limitado pela ALTURA.

    Com n peças a moldura vira n:1. Enquanto o aspecto da tinta for maior que
    n, ela toca as laterais e a altura sobra; quando fica menor ou igual a n, a
    altura satura no quadro -- o máximo de tamanho aparente possível. O menor n
    que satura é ceil(aspecto), e qualquer n acima só gasta emoji.

    Medido no logo (tinta 2,29:1): 1 peça da 42 px de altura, 2 dão 84, 3 dão
    96, e 4, 5 e 6 continuam em 96-97.
    """
    assert mosaic.melhor_contagem(aspecto) == esperado


def test_desenho_quadrado_nao_ganha_com_mosaico():
    """
    Num desenho quadrado, n peças em linha empurram a moldura para n:1 e o
    desenho segue limitado pela altura -- fica do tamanho de um emoji único e
    gasta n. O programa tem de dizer isso, não deixar o usuário descobrir.
    """
    assert mosaic.melhor_contagem(1.0) == 1
    assert mosaic.sugerir_contagem(1.0, atual=4) == 1


def test_sugestao_cala_quando_a_contagem_ja_e_a_melhor():
    assert mosaic.sugerir_contagem(2.29, atual=3) is None


# ---------------------------------------------------------------------------
# As peças, medidas
# ---------------------------------------------------------------------------

@pytest.mark.lento
def test_mosaico_aumenta_a_altura_do_desenho(converte):
    """
    O ganho real do recurso, medido no tamanho de exibição.

    Medido no logo: 42 px de altura com uma peça, 96 px com três. É o dobro de
    tamanho aparente -- e é a única razão de existir do mosaico.
    """
    uma, _ = converte("me05-logo.svg", split="")
    tres, _ = converte("me05-logo.svg", split="3")

    alt_uma = measure.tinta(
        measure.render(uma.pecas[0].caminho, telegram.EMOJI_PX)).altura
    alt_tres = max(
        measure.tinta(measure.render(p.caminho, telegram.EMOJI_PX)).altura
        for p in tres.pecas)

    assert len(tres.pecas) == 3
    assert alt_tres > alt_uma * 1.8, (
        f"o mosaico deveria quase dobrar a altura: {alt_uma} -> {alt_tres}")


@pytest.mark.lento
def test_todas_as_pecas_tem_desenho_na_contagem_certa(converte):
    ev, _ = converte("me05-logo.svg", split="3")
    vazias = [p.caminho.name for p in ev.pecas if not p.util]
    assert not vazias, f"peças em branco com a contagem certa: {vazias}"


@pytest.mark.lento
def test_pecas_demais_produzem_emoji_em_branco_e_o_programa_avisa(converte):
    """
    O caso que a v1 não conseguia enxergar.

    Medido: com a tinta em 2,29:1, --split 5 produz uma peça com ZERO pixels
    opacos e outra quase vazia. Elas passam em toda regra dura do Telegram --
    tamanho certo, canvas certo, dentro do limite -- e o usuário gasta cinco
    lugares do pacote para exibir três.
    """
    ev, _ = converte("me05-logo.svg", split="6")
    assert ev.pecas_inuteis, "seis peças para uma tinta 2,3:1 tinham de sobrar"
    assert ev.sugestao and "--split" in ev.sugestao, (
        "o programa tem de dizer qual contagem usar, não só que esta ruim")


@pytest.mark.lento
def test_pecas_sao_nomeadas_em_ordem_de_leitura(converte):
    """
    O publicador monta o pack a partir da listagem ordenada, e a ordem em que
    as peças entram é a ordem em que o usuário vai encosta-las no chat. Nome
    fora de ordem = mosaico embaralhado.
    """
    ev, _ = converte("me05-logo.svg", split="3")
    nomes = [p.caminho.stem for p in ev.pecas]
    assert nomes == sorted(nomes)
    assert nomes == ["me05-logo_r1c1", "me05-logo_r1c2", "me05-logo_r1c3"]


@pytest.mark.lento
def test_cull_derruba_o_tamanho_das_pecas(converte):
    """
    Sem descartar, cada peça carrega a geometria do logo INTEIRO.

    O corte do mosaico é visual -- o canvas descarta o excedente -- não
    geométrico. Na v1 isso dava 101 KB por peça, acima dos 64 KB do Telegram.
    """
    # shrink desligado de propósito: com ele ligado a comparação se inverte por
    # um motivo enganoso. Sem descartar, as peças passam dos 64 KB, o
    # encolhimento escala até jogar fora 70% dos grupos, e o arquivo sai MENOR
    # que o da peça recortada -- menor e com muito menos desenho. Uma variável
    # por rodada.
    com, _ = converte("me05-logo.svg", split="3", cull=True, shrink=False)
    sem, _ = converte("me05-logo.svg", split="3", cull=False, shrink=False)

    # A comparação é sobre o TOTAL, não sobre a maior peça. A peça do meio
    # contem o miolo denso do logo, que esta dentro dela e portanto não há o
    # que descartar: ela cai só 20%. As peças das pontas caem ~70%, e são elas
    # que o descarte existe para salvar. Medido: 114,3 -> 35,5 KB numa ponta.
    total_com = sum(p.bytes for p in com.pecas)
    total_sem = sum(p.bytes for p in sem.pecas)
    assert total_com < total_sem * 0.6, (
        f"o descarte deveria cortar bem mais: {total_com} vs {total_sem}")
    ponta = min(p.bytes for p in com.pecas)
    ponta_sem = min(p.bytes for p in sem.pecas)
    assert ponta < ponta_sem * 0.5, "as peças das pontas mal encolheram"


def test_nome_da_peca_ordena_com_dois_digitos():
    """Zero a esquerda mantem c10 depois de c09."""
    nomes = [mosaic.nome_da_peca("x", 0, c, 12, 1) for c in range(12)]
    assert nomes == sorted(nomes)


# ---------------------------------------------------------------------------
# Sangria
# ---------------------------------------------------------------------------

def test_maior_traco_encontra_a_espessura():
    """
    O traço pinta METADE da espessura para fora da caixa geométrica do path.

    Essa medida define a folga do descarte: sem ela, uma forma logo além da
    borda da peça teria o traço cortado no meio.
    """
    assert mosaic.maior_traco('<path stroke-width="8"/><path stroke-width="2"/>') == 8.0
    assert mosaic.maior_traco('<path style="stroke-width:6"/>') == 6.0
    assert mosaic.maior_traco("<path/>") == 0.0
