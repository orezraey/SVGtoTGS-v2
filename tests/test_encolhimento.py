"""
Encolhimento: caber nos 64 KB sem mentir sobre o preço.

O descarte de contornos é a única coisa neste projeto que apaga desenho de
propósito. Ele acerta quando os paths só-stroke são costura de vetorização, e
apaga a arte inteira quando o desenho É feito de traço. Não há como distinguir
os dois casos ANTES -- foi testado, e comparar as caixas dos traços com as das
áreas preenchidas dá 100% de sobreposição nos dois. Dá para medir DEPOIS, e é
o que estes testes exigem que aconteça.
"""

from __future__ import annotations

import shutil

import pytest

from svgtotgs import ConvertOptions, converter, measure, shrink, telegram

from .conftest import FIXTURES, LOGO


@pytest.fixture(scope="module")
def logo_cru(tmp_path_factory):
    """O logo convertido sem encolher: 114 KB, o material bruto dos testes."""
    saida = tmp_path_factory.mktemp("logo-cru")
    evs = [e for e in converter(FIXTURES / LOGO, saida,
                                ConvertOptions(center=False, fill=False,
                                               shrink=False, optimize=0))
           if e.kind == "arquivo"]
    return evs[0].pecas[0].caminho


def copia(origem, destino_dir, nome="t.tgs"):
    destino = destino_dir / nome
    shutil.copy(origem, destino)
    return destino


# ---------------------------------------------------------------------------

def test_arredonda_mesmo_no_que_ja_cabe(tmp_path, convertidos):
    """
    O arredondamento não espera o limite -- e não deve esperar.

    Guardar coordenada mais fina que 0,1 px do canvas de 512 não muda um pixel,
    e o emoji ainda vai ser exibido a 100. Medido nas peças do logo:
    31,6 -> 20,6 KB e 34,7 -> 22,8 KB, com as cores idênticas e a tinta indo de
    2561 para 2566 pixels, que é antialiasing. Esperar os 64 KB deixaria 35%
    de gordura num arquivo que vai junto de mais 20 num pacote.
    """
    alvo = copia(convertidos["quadrado.svg"], tmp_path)
    tinta_antes = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels
    cores_antes = measure.cores(alvo)

    r = shrink.encolher(alvo, telegram.LIMITE_BYTES)

    assert r.depois <= r.antes
    assert r.contornos_removidos == 0, "descartou desenho num arquivo que já cabia"
    assert measure.cores(alvo) == cores_antes, "o arredondamento tocou nas cores"
    tinta_depois = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels
    assert abs(tinta_depois - tinta_antes) <= tinta_antes * 0.02, (
        f"o arredondamento mexeu no desenho: {tinta_antes} -> {tinta_depois}")


@pytest.mark.parametrize("antes,depois,contornos,relata", [
    (1000, 999, 0, False),      # economia de 0,1%: não vale uma linha
    (1000, 980, 0, False),      # 2%: ainda não
    (1000, 900, 0, True),       # 10%: vale
    (1000, 999, 5, True),       # pouco byte, mas desenho foi descartado
])
def test_so_relata_encolhimento_que_valeu_a_pena(antes, depois, contornos,
                                                 relata):
    """
    "Mexeu" não pode significar "o código rodou".

    O arredondamento roda em todo arquivo. Se cada um virasse uma linha de
    relatório dizendo que economizou nada, o relatório deixaria de ser lido --
    e junto com ele os avisos que importam.

    Sobre o dataclass, e não sobre um fixture convertido: a versão anterior
    deste teste envolvia as asserções num `if r.economia < 0.05`, e o fixture
    escolhido economizava 5,45% -- a condição nunca era verdadeira e o teste
    passava sem verificar nada.
    """
    r = shrink.Encolhimento(antes=antes, depois=depois,
                            contornos_removidos=contornos, passos=["1 casa"])
    assert r.mexeu is relata
    assert bool(r.mensagem()) is relata


@pytest.mark.lento
def test_escalona_e_para_quando_o_arredondamento_basta(tmp_path, logo_cru):
    """
    Arredondar primeiro, descartar só se preciso.

    A v1 aplicava as duas frentes de uma vez sempre que o arquivo passava do
    limite. Mas o arredondamento não custa desenho e o descarte custa: pagar o
    segundo quando o primeiro resolveu é dano gratuito. Medido: o logo sai de
    114,3 para 75,1 KB só arredondando.
    """
    alvo = copia(logo_cru, tmp_path)
    r = shrink.encolher(alvo, limite=80 * 1024)
    assert r.coube
    assert r.contornos_removidos == 0, (
        "descartou contornos mesmo com o arredondamento tendo bastado")


@pytest.mark.lento
def test_persegue_a_folga_e_nao_so_o_limite(tmp_path, logo_cru):
    """
    Parar em "cabe" deixa o arquivo encostado na rejeição sem motivo.

    Medido antes desta regra existir: a peça do meio de um mosaico de 3 parava
    em 61,2 KB -- a 2,8 KB da recusa -- segurando 570 grupos de contorno que
    valiam 27 KB e rendiam ZERO tinta a 100px. Quando o descarte não custa
    desenho, ele deve acontecer até a folga, não até o limite.
    """
    alvo = copia(logo_cru, tmp_path)
    r = shrink.encolher(alvo, telegram.LIMITE_BYTES)
    folga = telegram.LIMITE_BYTES - telegram.MARGEM_CONFORTO_BYTES
    assert r.depois <= folga, (
        f"parou em {r.depois / 1024:.1f} KB, acima da folga de "
        f"{folga / 1024:.0f} KB")
    # A folga não pode ser comprada com desenho, seja qual for o passo que a
    # conseguiu -- a redução de geometria ou o descarte de contornos.
    assert r.dano_geometria < 0.10, f"a redução custou {r.dano_geometria:.0%}"
    if r.dano_visual is not None:
        assert r.dano_visual < 0.25


@pytest.mark.lento
def test_o_passo_mais_barato_vem_primeiro(tmp_path, logo_cru):
    """
    O descarte de contornos vem ANTES da redução de geometria, e a ordem foi
    medida -- não escolhida por intuição.

    No logo de teste o descarte custa 0% dos pixels e leva o arquivo a 36,3 KB;
    a redução custa 6% e para em 47,5 KB. Com a redução na frente, ela
    dispensava o descarte e entregava o arquivo MAIOR e mais danificado: o pior
    dos dois mundos. Este teste falha se alguém trocar a ordem de novo.
    """
    alvo = copia(logo_cru, tmp_path)
    r = shrink.encolher(alvo, telegram.LIMITE_BYTES)
    assert r.coube
    assert r.contornos_removidos > 0, "o passo barato nem chegou a rodar"
    assert r.vertices_antes == 0, (
        "reduziu geometria depois de o descarte já ter resolvido")
    assert r.dano_visual == 0.0 or r.dano_visual < 0.05


@pytest.mark.lento
def test_escalona_para_o_descarte_quando_o_resto_nao_basta(tmp_path, logo_cru):
    """Com a redução desligada (tolerância 0), o descarte volta a ser preciso."""
    alvo = copia(logo_cru, tmp_path)
    r = shrink.encolher(alvo, telegram.LIMITE_BYTES, tolerancia_px=0)
    assert r.coube
    assert r.contornos_removidos > 0
    assert alvo.stat().st_size < telegram.LIMITE_BYTES


@pytest.mark.lento
def test_keep_outlines_protege_o_traco(tmp_path, logo_cru):
    alvo = copia(logo_cru, tmp_path)
    r = shrink.encolher(alvo, telegram.LIMITE_BYTES, manter_contornos=True,
                        tolerancia_px=0)
    assert r.contornos_removidos == 0
    assert not r.coube, (
        "sem descartar nem reduzir, o logo não cabe -- se coube, o teste "
        "perdeu o sentido")


# ---------------------------------------------------------------------------
# O caso que a v1 não conseguia enxergar
# ---------------------------------------------------------------------------

def test_dano_do_descarte_e_medido_e_nao_estimado(tmp_path, logo_cru):
    """
    Contagem de grupos e perda de tinta são números diferentes, e ambos saem.

    Medido: no logo, 70% dos grupos saem e 0% da tinta se perde -- eles eram
    costura de vetorização sobre áreas já preenchidas. Na arte de traço, 80%
    dos grupos levam 93% da tinta. A v1 só relatava a contagem de grupos, que
    fica parecida nos dois casos e portanto não distingue nenhum.
    """
    alvo = copia(logo_cru, tmp_path)
    r = shrink.encolher(alvo, telegram.LIMITE_BYTES, tolerancia_px=0)
    assert r.dano_visual is not None, "o dano tem de ser medido, não suposto"
    assert r.fatia_removida > 0.5, "no logo, a maioria dos grupos é contorno"
    assert r.dano_visual < 0.25, (
        f"a costura de vetorização não deveria custar tanto: {r.dano_visual:.0%}")
    assert not r.apagou_a_arte

    msg = r.mensagem()
    assert "grupos" in msg and "da tinta" in msg


def test_descarte_que_apagaria_a_arte_e_desfeito(tmp_path, convertidos):
    """
    Num desenho FEITO de traço, o descarte leva tudo -- e é desfeito.

    Esta é a jogada que a versão anterior não podia fazer. Sem medir o dano,
    ela só podia apostar sempre ou nunca; apostando sempre, apagava a arte de
    traço -- medido em campo, 1669 de 2404 formas saindo como área
    transparente, sem que nada no programa avisasse.

    Medindo, dá para apostar e voltar atrás. O limite é forçado para 1 byte só
    para obrigar o descarte a rodar; o que se afere é a REVERSÃO.
    """
    alvo = copia(convertidos["arte-de-traco.svg"], tmp_path)
    antes = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels

    r = shrink.encolher(alvo, limite=1)
    depois = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels

    assert r.contornos_testados > 0, "o descarte nem chegou a ser tentado"
    assert r.apagou_a_arte, f"o dano ({r.dano_visual:.0%}) não foi detectado"
    assert r.descarte_revertido, "mediu o dano e entregou o arquivo apagado"
    assert r.contornos_removidos == 0, "sobrou contorno descartado no arquivo"
    assert depois >= antes * 0.98, (
        f"a arte não voltou depois da reversão: {antes} -> {depois}")
    assert "DESFEITO" in r.mensagem()


def test_reversao_sobrevive_ao_passo_seguinte(tmp_path, convertidos, monkeypatch):
    """
    Desfazer o descarte tem de desfazer no ARQUIVO e no dicionário em memória.

    O passo 3 opera sobre o mesmo `anim` que o passo 2 mutou. Restaurando só o
    arquivo, o passo 3 gravava aquele `anim` mutilado por cima e reaplicava em
    silêncio o descarte que a reversão tinha acabado de cancelar -- entregando
    justamente o emoji em branco que a reversão existe para impedir.

    O fixture real tem formas de <=3 vértices, que a redução pula, então o
    passo 3 não chegava a gravar. Aqui a redução é forçada a mexer, para o
    caminho ser exercitado de verdade.
    """
    alvo = copia(convertidos["arte-de-traco.svg"], tmp_path)
    antes = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels

    # Redução que sempre "remove" um vértice, para o passo 3 gravar o `anim`.
    def sempre_reduz(anim, tolerancia):
        return 100, 99
    monkeypatch.setattr(shrink.simplify, "reduzir_geometria", sempre_reduz)

    r = shrink.encolher(alvo, limite=1)
    depois = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels

    assert r.descarte_revertido
    assert depois >= antes * 0.98, (
        f"o passo seguinte regravou o descarte revertido: {antes} -> {depois}")


def test_sem_medida_o_descarte_nao_e_apostado(tmp_path, convertidos, monkeypatch):
    """
    Render que falha não autoriza a aposta destrutiva.

    Antes desta guarda, `_tinta_segura` devolvendo 0 deixava `dano_visual` em
    None, `apagou_a_arte` em False, e o descarte de 70-80% dos grupos era
    MANTIDO sem nunca ter sido medido.
    """
    alvo = copia(convertidos["arte-de-traco.svg"], tmp_path)
    antes = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels
    monkeypatch.setattr(shrink, "_tinta_segura", lambda tgs: 0)

    r = shrink.encolher(alvo, limite=1)

    assert r.contornos_testados > 0, "o descarte nem chegou a ser tentado"
    assert r.dano_visual is None, "o teste não simulou a falha de medição"
    assert r.descarte_revertido, "manteve o descarte sem ter medido o dano"
    assert r.contornos_removidos == 0
    depois = measure.tinta(measure.render(alvo, telegram.EMOJI_PX)).pixels
    assert depois >= antes * 0.98


def test_arquivo_recusado_e_melhor_que_emoji_em_branco(tmp_path, convertidos):
    """
    Quando não dá para caber sem apagar desenho, o arquivo sai grande.

    É deliberado. Um arquivo que o bot recusa é um problema que o usuário VÊ e
    sabe resolver; um emoji em branco que o bot aceita é um problema que ele
    não vê -- e que só aparece depois de montar o pacote e olhar no chat.
    """
    alvo = copia(convertidos["arte-de-traco.svg"], tmp_path)
    r = shrink.encolher(alvo, limite=1)
    assert not r.coube
    assert r.precisa_de_mais_pecas


def test_arredondamento_nao_toca_nas_cores(tmp_path, logo_cru):
    """
    Cores no lottie são floats de 0 a 1; arredonda-las junto estoura a paleta.

    Com 1 casa decimal, #e63946 e #e9c46a colapsariam para a mesma cor e um
    gradiente viraria faixas chapadas.
    """
    alvo = copia(logo_cru, tmp_path)
    antes = measure.cores(alvo)
    shrink.encolher(alvo, telegram.LIMITE_BYTES, manter_contornos=True,
                    tolerancia_px=0)
    assert measure.cores(alvo) == antes


# ---------------------------------------------------------------------------

def test_sugestao_de_pecas_nao_mente():
    """
    A sugestão é conservadora de propósito.

    O peso não se divide por igual entre as peças: o miolo denso do desenho cai
    numa delas. Prometer "2 peças resolvem" com base em divisão simples é a
    espécie de sugestão que faz o usuário gastar uma rodada para descobrir que
    não resolvia.
    """
    limite = telegram.LIMITE_BYTES
    assert shrink.pecas_necessarias(limite - 1, 1, limite) == 1
    assert shrink.pecas_necessarias(limite * 2, 1, limite) > 2
    assert (shrink.pecas_necessarias(limite * 9, 1, limite)
            <= telegram.MAX_PECAS_SUGERIDAS)
