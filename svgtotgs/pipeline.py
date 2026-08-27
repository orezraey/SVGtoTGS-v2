"""
Orquestração: entra um ConvertOptions, sai um stream de ConvertEvent.

Esta é a fronteira core/UI, e ela é inviolável. A CLI, a janela e a suite de
teste são três consumidores IGUAIS deste gerador. Nenhuma lógica de conversão
pode migrar para a camada de UI -- foi por por a fronteira tarde que a janela
da v1 demorou tanto.

A ORDEM DENTRO DE UM ARQUIVO
----------------------------
Ela não é arbitraria, e cada passo depende do anterior:

  normalizar -> sondar (converter uma vez só para MEDIR a tinta)
             -> escolher a grade pelo aspecto DA TINTA
             -> enquadrar com o aspecto da grade
             -> dividir em peças
             -> converter cada peça -> encolher -> conferir

A sondagem existe por um ovo e galinha: a caixa de tinta verdadeira só aparece
depois de renderizar, e renderizar exige o TGS. Escolher a grade pelo viewBox
em vez da tinta rendia mosaico ruim -- no logo de teste o viewBox é 3,5:1 mas
a tinta é 2,3:1, e a grade escolhida a partir do viewBox jogava o
preenchimento nas pontas.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Iterator

from . import (convert, events, framing, measure, mosaic, normalize, shrink,
               simplify, telegram)
from .errors import ErroDeConversao
from .events import ConvertEvent, Peca
from .options import ConvertOptions


# ---------------------------------------------------------------------------
# Descoberta de arquivos
# ---------------------------------------------------------------------------

def iter_svgs(raiz: Path, recursive: bool = True) -> list:
    """Os SVGs da entrada, em ordem estável. Aceita pasta ou arquivo único."""
    if raiz.is_file():
        return [raiz] if raiz.suffix.lower() == ".svg" else []
    padrao = "**/*.svg" if recursive else "*.svg"
    return sorted(p for p in raiz.glob(padrao) if p.is_file())


def resolver_caminhos(entrada: Path, saida: Path | None = None) -> tuple:
    """
    Normaliza (entrada, saída). A saída padrão é <entrada>/tgs.

    Devolve (entrada, saída, erro). Com erro preenchido, os outros não valem.
    """
    entrada = Path(entrada).expanduser()
    if not entrada.exists():
        return entrada, Path(), f"não existe: {entrada}"
    if saida:
        return entrada, Path(saida).expanduser(), ""
    base = entrada.parent if entrada.is_file() else entrada
    return entrada, base / "tgs", ""


def destino_de(svg: Path, entrada: Path, saida: Path, flat: bool) -> Path:
    """Onde o TGS deste SVG deve cair, preservando subpastas quando pedido."""
    if flat or entrada.is_file():
        return saida
    try:
        return saida / svg.parent.relative_to(entrada)
    except ValueError:
        return saida


# ---------------------------------------------------------------------------
# Um arquivo
# ---------------------------------------------------------------------------

def converter_um(svg: Path, pasta_saida: Path, opts: ConvertOptions) -> ConvertEvent:
    """
    Converte um SVG, simplificando a geometria só se for preciso.

    A escalada custa caro -- cada nível refaz a conversão inteira --, então ela
    só roda quando a tentativa anterior falhou POR TAMANHO. Falha de outra
    natureza (SVG quebrado, ferramenta ausente) não melhora com simplificação,
    e repetir seria só perder tempo.
    """
    # Desligada, sobra só o primeiro nivel -- que e "nao simplificar nada".
    niveis = simplify.NIVEIS if opts.simplificar else simplify.NIVEIS[:1]
    antes = None
    ev = None

    for nivel in niveis:
        if ev is not None:
            # As peças da tentativa anterior saem antes da próxima escrever.
            # A grade vem de ceil(aspecto) sobre a tinta MEDIDA, e a
            # quantização desloca essa medida: num desenho de aspecto perto de
            # um inteiro a contagem cai de 4 para 3, e a peça _r1c4 do nível
            # anterior ficaria no disco -- fora de `ev.pecas`, mas dentro da
            # pasta que o publicador varre.
            for antiga in ev.pecas:
                antiga.caminho.unlink(missing_ok=True)
        ev = _tentativa(svg, pasta_saida, opts, nivel)

        # Sobe de nível enquanto sobrar peça sem FOLGA -- não só enquanto
        # houver peça acima do limite. Parar no "cabe" deixava o arquivo em
        # 64,0 KB, a zero da recusa, quando o nível seguinte entregava 59,0.
        # Falha que não é de tamanho não melhora com simplificação: para.
        aperto = ev.maior_peca >= telegram.LIMITE_AVISO_BYTES
        if not aperto or (ev.status == events.FALHA and not ev.acima_do_limite):
            break
        if nivel[0] is None:
            # Guarda como o desenho estava ANTES de simplificar, para poder
            # dizer depois quanto a simplificação custou.
            antes = _render_das_pecas(ev)

    if ev is not None and ev.nivel_simplificacao and ev.nivel_simplificacao[0] is not None:
        dano = _dano_da_simplificacao(antes, ev)
        coube = ev.status != events.FALHA or not ev.acima_do_limite
        ev.notas.append(
            simplify.descricao(ev.nivel_simplificacao)
            + (" para caber" if coube else " e AINDA não coube")
            + (f" -- {dano:.0%} dos pixels mudaram a 100px" if dano else ""))
    return ev


def _render_das_pecas(ev: ConvertEvent) -> dict:
    """
    {nome da peça: imagem a 100px}, aproveitando o render que `_produzir` fez.

    A peça já foi desenhada uma vez para contar tinta; desenhar de novo seria
    pagar duas vezes pelo mesmo pixel, e a escalada chega a repetir isso em
    cinco níveis.
    """
    return {p.caminho.stem: p.imagem_100 for p in ev.pecas
            if p.imagem_100 is not None}


def _dano_da_simplificacao(antes: dict | None, ev: ConvertEvent) -> float:
    """Maior diferença entre as peças de antes e as de agora, a 100px."""
    if not antes:
        return 0.0
    pior = 0.0
    for p in ev.pecas:
        anterior = antes.get(p.caminho.stem)
        if anterior is None:
            continue
        agora = p.imagem_100
        if agora is None:
            continue
        try:
            pior = max(pior, measure.diff(agora, anterior).pct_pixels)
        except Exception:
            pass
    return pior


def _tentativa(svg: Path, pasta_saida: Path, opts: ConvertOptions,
               nivel: tuple) -> ConvertEvent:
    """
    Uma passada completa. Nunca levanta: a falha vira evento com status falha.

    Levantar obrigaria os três consumidores a repetir o mesmo try/except, e um
    lote de 200 logos não pode parar porque o de número 37 esta corrompido.
    """
    ev = ConvertEvent("arquivo", nome=svg.name)
    ev.nivel_simplificacao = nivel
    casas, tolerancia = nivel
    try:
        with tempfile.TemporaryDirectory(prefix="svgtotgs-") as tmp:
            trabalho = Path(tmp)
            limpo = trabalho / "limpo.svg"
            normalize.normalizar(svg, limpo)

            if casas is not None:
                # Antes de medir e enquadrar: arredondar aqui faz pontos
                # vizinhos coincidirem e o importador colapsa os segmentos que
                # sobram. Arredondar depois, no Lottie, só encurtaria números.
                limpo.write_text(
                    simplify.quantizar(limpo.read_text(encoding="utf-8"), casas),
                    encoding="utf-8")

            tinta, aspecto = _sondar(limpo, trabalho, opts)
            cols, rows = mosaic.resolver_grade(opts.mosaico, aspecto)
            _enquadrar(limpo, tinta, cols, rows, opts)
            fontes = _fatiar(limpo, trabalho, svg.stem, cols, rows, opts)

            for nome, fonte in fontes:
                ev.pecas.append(_produzir(fonte, pasta_saida / f"{nome}.tgs",
                                          opts, ev, tolerancia))

        _avaliar(ev, aspecto, cols * rows, opts)
    except ErroDeConversao as e:
        ev.status = events.FALHA
        ev.detail = str(e)
    except Exception as e:                       # pragma: no cover
        ev.status = events.FALHA
        ev.detail = f"erro inesperado: {type(e).__name__}: {e}"
    return ev


def _sondar(limpo: Path, trabalho: Path, opts: ConvertOptions) -> tuple:
    """
    Converte uma vez só para MEDIR a tinta. Devolve (caixa_em_coords_svg, aspecto).

    Só roda quando alguém vai usar a medida -- enquadrar ou dividir. Custa uma
    conversão inteira (~1,3 s no logo de 300 KB), e não há atalho: a caixa de
    tinta verdadeira é a extensão dos pixels que o rlottie desenha, e para
    isso precisa existir um TGS.

    Sem medida, o aspecto sai do viewBox. É pior -- no logo de teste o viewBox
    é 3,5:1 e a tinta é 2,3:1 -- mas é o que há quando ninguém pediu nada
    que dependa da tinta.
    """
    vb = framing.ler_viewbox(limpo.read_text(encoding="utf-8"))
    aspecto_vb = (vb[2] / vb[3]) if vb and vb[3] else 1.0

    if not (opts.filled or opts.mosaico):
        return None, aspecto_vb

    sonda = trabalho / "sonda.tgs"
    convert.para_tgs(limpo, sonda, optimize=0, sanitize=opts.sanitize)
    caixa = framing.tinta_em_coordenadas_svg(sonda, vb[2], vb[3]) if vb else None
    if not caixa:
        return None, aspecto_vb

    larg, alt = caixa[2] - caixa[0], caixa[3] - caixa[1]
    return caixa, (larg / alt if alt else aspecto_vb)


def _enquadrar(limpo: Path, tinta, cols: int, rows: int,
               opts: ConvertOptions) -> None:
    """
    Reescreve o viewBox: recortando a folga (com fill) ou só ajustando o aspecto.

    A moldura ganha o aspecto da grade para que cada peça saia QUADRADA -- emoji
    do Telegram é quadrado, e peça retangular seria letterboxada, devolvendo o
    espaço que o enquadramento acabou de ganhar.
    """
    if not opts.centered:
        return
    texto = limpo.read_text(encoding="utf-8")
    if opts.filled and tinta:
        moldura = framing.enquadrar(tinta, cols, rows, opts.fill_margin)
    else:
        moldura = framing.moldura_do_viewbox(texto, cols, rows)
    if moldura:
        framing.aplicar(limpo, moldura)


def _fatiar(limpo: Path, trabalho: Path, stem: str, cols: int, rows: int,
            opts: ConvertOptions) -> list:
    """[(nome, caminho do SVG)] -- uma entrada, ou uma por peça do mosaico."""
    if cols * rows <= 1:
        return [(stem, limpo)]
    partes = mosaic.dividir(limpo, trabalho, stem, cols, rows,
                            opts.cull, opts.bleed)
    if not partes:
        return [(stem, limpo)]
    return [(caminho.stem, caminho) for _r, _c, caminho, _n in partes]


def _produzir(fonte: Path, tgs: Path, opts: ConvertOptions,
              ev: ConvertEvent, tolerancia: float | None) -> Peca:
    """Converte, encolhe e mede uma peça."""
    convert.para_tgs(fonte, tgs, opts.optimize, opts.sanitize)

    if opts.shrink:
        r = shrink.encolher(
            tgs, opts.limite_bytes, opts.keep_outlines,
            tolerancia if tolerancia is not None
            else shrink.TOLERANCIA_EXIBICAO_PX)
        if r.mexeu:
            ev.notas.append(f"{tgs.stem}: {r.mensagem()}")

        if r.descarte_revertido:
            # O descarte de contornos é uma aposta sobre a origem do desenho.
            # Aqui ela foi feita, medida e desfeita -- e o usuário precisa
            # saber, porque o arquivo pode ter ficado grande por causa disso.
            ev.avisos.append(
                f"{tgs.stem}: o desenho é feito de traço, então descartar os "
                f"contornos levaria {r.dano_visual:.0%} da tinta -- nada foi "
                f"descartado, e o arquivo ficou maior por isso")

        if not r.coube:
            ev.sugestao = ev.sugestao or (
                f"não cabe nos {opts.limite_bytes // 1024} KB sem apagar "
                f"desenho; divida em "
                f"{shrink.pecas_necessarias(r.depois, 1, opts.limite_bytes)} "
                f"peças (--split) ou simplifique o desenho")

    peca = Peca(caminho=tgs, bytes=tgs.stat().st_size)
    try:
        peca.imagem_100 = measure.render(tgs, telegram.EMOJI_PX)
        # Tinta medida a 100px, e não a 512, de propósito: uma peça com detalhe
        # fino demais para aparecer no tamanho de exibição é uma peça que o
        # usuário recebe em branco, por mais cheia que pareça a 512.
        peca.pixels_opacos = measure.tinta(peca.imagem_100).pixels
    except Exception:
        peca.pixels_opacos = -1     # medição é diagnóstico, não pré-requisito
    return peca


def _marcar_pecas_inuteis(ev: ConvertEvent) -> None:
    """
    Decide quais peças do mosaico estão desperdiçando lugar no pacote.

    Só roda com mais de uma peça, e compara cada uma com a IRMÃ MAIS CHEIA. Um
    limiar absoluto reprovaria arte de traço fino, que ocupa pouca área e mesmo
    assim é o desenho inteiro. E numa conversão de peça única não há o que
    comparar: o desenho é o que é, e o programa não tem opinião sobre isso.
    """
    if len(ev.pecas) < 2:
        return
    cheia = max((p.pixels_opacos for p in ev.pecas), default=0)
    if cheia <= 0:
        return
    for p in ev.pecas:
        if p.pixels_opacos >= 0:
            p.util = p.pixels_opacos >= cheia * telegram.FRACAO_MIN_PECA_UTIL


def _avaliar(ev: ConvertEvent, aspecto: float, pecas: int,
             opts: ConvertOptions) -> None:
    """Traduz as peças produzidas em status, detalhe e sugestão."""
    _marcar_pecas_inuteis(ev)
    for peca in ev.pecas:
        laudo = measure.conferir(peca.caminho)
        if not laudo.ok:
            ev.status = events.FALHA
            ev.detail = f"{peca.caminho.stem}: {'; '.join(laudo.falhas)}"
            return
        ev.avisos.extend(f"{peca.caminho.stem}: {a}" for a in laudo.avisos)

    maior = ev.maior_peca
    ev.detail = (f"{maior / 1024:.1f} KB"
                 + (f" na maior de {pecas} peças" if pecas > 1 else ""))

    inuteis = ev.pecas_inuteis
    if inuteis:
        # O desperdício do mosaico é invisível no arquivo: a peça sai valida,
        # do tamanho certo e praticamente vazia. Sem este aviso, o usuário só
        # descobre depois de montar o pack e olhar no chat.
        ev.status = events.AVISO
        ideal = mosaic.melhor_contagem(aspecto)
        ev.sugestao = (
            f"{len(inuteis)} de {pecas} peças saíram quase vazias; "
            f"a tinta é {aspecto:.1f}:1 e cabe em {ideal} "
            f"peça{'s' if ideal > 1 else ''} (--split {ideal})")
    elif opts.mosaico:
        melhor = mosaic.sugerir_contagem(aspecto, pecas)
        if melhor:
            ev.status = events.AVISO
            ev.sugestao = (f"a tinta é {aspecto:.1f}:1; --split {melhor} "
                           f"aproveitaria melhor o quadro")

    if ev.avisos and ev.status == events.OK:
        ev.status = events.AVISO


# ---------------------------------------------------------------------------
# A pasta inteira
# ---------------------------------------------------------------------------

def converter(entrada: Path, saida: Path,
              opts: ConvertOptions | None = None) -> Iterator[ConvertEvent]:
    """
    O core. Consome opções, produz progresso.

    Gerador de propósito: a janela precisa desenhar a barra ANTES de o lote
    acabar, e uma função que só devolve no fim não permite isso.
    """
    opts = opts or ConvertOptions()
    problemas = opts.validar()
    if problemas:
        raise ErroDeConversao("opções invalidas: " + "; ".join(problemas))

    alvos = iter_svgs(entrada, opts.recursive)
    yield events.inicio(len(alvos))

    ok = falhou = 0
    for i, svg in enumerate(alvos, 1):
        pasta = destino_de(svg, entrada, saida, opts.flat)
        pasta.mkdir(parents=True, exist_ok=True)
        ev = converter_um(svg, pasta, opts)
        ev.index, ev.total = i, len(alvos)
        if ev.status == events.FALHA:
            falhou += 1
        else:
            ok += 1
        yield ev

    yield events.fim(ok, falhou, len(alvos))
