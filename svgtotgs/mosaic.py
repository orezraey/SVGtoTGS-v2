"""
Mosaico: dividir o desenho em peças que se encaixam lado a lado no chat.

SEMPRE EM UMA LINHA
-------------------
Emojis vizinhos na mesma linha encostam; linhas consecutivas não. O Telegram
separa uma linha da outra pelo espaçamento do texto, e o vão é fundo do chat
-- nenhum ajuste no arquivo alcança isso. Um 2x2 não remonta na vertical, por
melhor que aproveite o quadro. Por isso toda grade aqui é n x 1.

A consequência decide quando o recurso vale a pena: só desenho MAIS LARGO QUE
ALTO ganha tamanho com mosaico. Num desenho quadrado, n peças em linha empurram
a moldura para n:1 e o desenho segue limitado pela altura -- fica do tamanho de
um emoji único e gasta n.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from . import telegram

_TAGS = "path|polygon|polyline|circle|rect|ellipse"
_ELEM = re.compile(
    rf"<(?P<tag>{_TAGS})\b(?P<attrs>[^>]*?)(?:/>|>(?P<body>.*?)</(?P=tag)>)",
    re.DOTALL)
_ID = re.compile(r'\bid="([^"]*)"')
_VIEWBOX = re.compile(r'viewBox\s*=\s*["\']([^"\']+)["\']')


# ---------------------------------------------------------------------------
# Quantas peças
# ---------------------------------------------------------------------------

def melhor_contagem(aspecto: float) -> int:
    """
    A menor contagem de peças em que o desenho passa a ser limitado pela ALTURA.

    Derivação: com n peças a moldura vira n:1. Enquanto o aspecto da tinta for
    maior que n, ela toca as laterais e a altura sobra; quando o aspecto fica
    menor ou igual a n, a altura satura no quadro -- que é o máximo de tamanho
    aparente possível. O menor n que satura é ceil(aspecto), e qualquer n
    acima disso não ganha altura nenhuma, só gasta emoji.

    Confere com os dois pontos conhecidos:
      * logo de teste, tinta 2,29:1 -> 3 peças. Medido: 1 peça da 42 px de
        altura, 2 dão 84, 3 dão 96, e 4, 5 e 6 continuam em 96-97. A partir da
        quarta as pontas saem em branco -- em 4 peças, duas ficam com 41 e 30
        pixels opacos; em 5, uma fica com ZERO.
      * medido em campo antes deste código existir: um logo 4,5:1 "encaixa
        quase exato em 5 peças". ceil(4,5) = 5.
    """
    if aspecto <= 1.0:
        return 1
    return min(telegram.MAX_PECAS_SUGERIDAS, math.ceil(aspecto - 1e-9))


def resolver_grade(spec: str, aspecto: float) -> tuple:
    """
    Traduz a opção de divisão em (cols, rows).

      ""     -> (1, 1), não divide
      "4"    -> quantidade; sai (4, 1)
      "4x1"  -> grade explicita
      "auto" -> a contagem que melhor_contagem() calcula pelo aspecto da tinta

    Especificação sem sentido volta (1, 1): a conversão segue em vez de falhar.
    """
    spec = (spec or "").strip().lower()
    if not spec:
        return 1, 1
    if spec == "auto":
        return melhor_contagem(aspecto), 1

    m = re.fullmatch(r"(\d+)\s*[x*]\s*(\d+)", spec)
    if m:
        c, r = int(m.group(1)), int(m.group(2))
        return (c, r) if c >= 1 and r >= 1 else (1, 1)
    if spec.isdigit() and int(spec) >= 1:
        # Sempre uma linha -- ver a docstring do módulo.
        return max(1, int(spec)), 1
    return 1, 1


def sugerir_contagem(aspecto: float, atual: int) -> int | None:
    """
    Contagem melhor que a atual, ou None quando a atual já é a melhor.

    Existe porque o desperdício do mosaico é invisível no arquivo: as peças
    das pontas saem validas, do tamanho certo e praticamente vazias. Sem aviso,
    o usuário só descobre depois de montar o pack e olhar no chat.
    """
    ideal = melhor_contagem(aspecto)
    return ideal if ideal != atual else None


# ---------------------------------------------------------------------------
# Recorte por peça
# ---------------------------------------------------------------------------

def maior_traco(svg_texto: str) -> float:
    """
    Maior stroke-width declarado.

    O traço pinta METADE da espessura para fora da caixa geométrica do path,
    então essa medida define a folga do descarte: sem ela, uma forma logo além
    da borda da peça teria o traço cortado no meio.
    """
    larguras = [float(v) for v in
                re.findall(r'stroke-width\s*[:=]\s*"?([\d.]+)', svg_texto)]
    return max(larguras) if larguras else 0.0


def marcar_desenhaveis(svg_texto: str) -> tuple:
    """
    Garante um id em cada elemento desenhável, para casa-los com o lottie.

    O importador do lottie copia o id do elemento para o nome do shape, e é
    esse nome que liga cada caixa medida de volta ao trecho de texto do SVG.
    Ids existentes nunca são reescritos: podem estar referenciados por <use>,
    gradientes ou clip-paths.

    Retorna (texto, ambíguos). `ambiguos` traz os ids repetidos -- esses
    elementos jamais serão descartados, porque a medida não os distingue.
    """
    vistos, ambiguos = set(), set()
    contador = [0]

    def marca(m):
        inteiro = m.group(0)
        fim = inteiro.index(">") + 1
        cabeca, resto = inteiro[:fim], inteiro[fim:]
        m_id = _ID.search(cabeca)
        if m_id:
            ident = m_id.group(1)
            if ident in vistos:
                ambiguos.add(ident)
            vistos.add(ident)
            return inteiro
        ident = f"_p{contador[0]}"
        contador[0] += 1
        vistos.add(ident)
        auto = cabeca.rstrip().endswith("/>")
        corpo = cabeca.rstrip()[:-2] if auto else cabeca.rstrip()[:-1]
        return corpo.rstrip() + f' id="{ident}"' + ("/>" if auto else ">") + resto

    return _ELEM.sub(marca, svg_texto), ambiguos


def caixas_por_forma(svg: Path) -> dict:
    """
    Caixa de cada elemento desenhável, em unidades do próprio SVG.

    Usa o importador do python-lottie EM PROCESSO -- é este uso, e o do
    enquadramento, que sustentam a decisão de manter o projeto em Python.

    Conferido na v1 sobre o logo de teste: a união das 1069 caixas bate casa
    decimal a casa decimal com a caixa única do arquivo inteiro, ou seja, os
    transforms de grupos ancestrais já vêm aplicados.

    Retorna {id: (x1, y1, x2, y2)}; vazio se a medição não for possível.
    """
    try:
        from lottie.parsers.svg.importer import parse_svg_file
    except ImportError:
        return {}

    caixas = {}

    def visita(shape):
        nome = getattr(shape, "name", None)
        if nome:
            try:
                bb = shape.bounding_box(0)
                if bb.x1 is not None and bb.x2 > bb.x1 and bb.y2 > bb.y1:
                    caixas[str(nome)] = (bb.x1, bb.y1, bb.x2, bb.y2)
            except Exception:
                pass    # shape que o lottie não sabe medir: fica sem caixa
        for filho in getattr(shape, "shapes", []) or []:
            visita(filho)

    try:
        anim = parse_svg_file(str(svg))
        for layer in anim.layers:
            for shape in getattr(layer, "shapes", []):
                visita(shape)
    except Exception:
        return {}
    return caixas


def descartar_fora(svg_texto: str, caixas: dict, ambiguos: set,
                   rect: tuple, margem: float = 1.0) -> tuple:
    """
    Remove os desenháveis que não encostam no retangulo da peça.

    Sem isto cada peça carrega a geometria do logo INTEIRO -- o corte do
    mosaico é visual (o canvas descarta o excedente), não geométrico. Na v1
    isso dava 101 KB por peça, acima dos 64 KB do Telegram.

    Descarta apenas o que tem caixa medida e comprovadamente fora: elemento sem
    medida, ou de id repetido, permanece. Errar para o lado de manter custa
    bytes; errar para o lado de remover apaga desenho.
    """
    x1, y1, x2, y2 = rect
    x1, y1, x2, y2 = x1 - margem, y1 - margem, x2 + margem, y2 + margem
    removidos = [0]

    def filtra(m):
        inteiro = m.group(0)
        cabeca = inteiro[:inteiro.index(">") + 1]
        m_id = _ID.search(cabeca)
        if not m_id:
            return inteiro
        ident = m_id.group(1)
        if ident in ambiguos or ident not in caixas:
            return inteiro
        bx1, by1, bx2, by2 = caixas[ident]
        if bx2 < x1 or bx1 > x2 or by2 < y1 or by1 > y2:
            removidos[0] += 1
            return ""
        return inteiro

    return _ELEM.sub(filtra, svg_texto), removidos[0]


# ---------------------------------------------------------------------------
# A divisão
# ---------------------------------------------------------------------------

def nome_da_peca(stem: str, row: int, col: int, cols: int, rows: int) -> str:
    """
    Nome da peça, em ordem de leitura quando ordenado alfabeticamente.

    O publicador monta o pack a partir da listagem ordenada, e a ordem em que
    as peças entram no pack é a ordem em que o usuário vai encosta-las no
    chat. Zero a esquerda mantem r10 depois de r09.
    """
    return f"{stem}_r{row + 1:0{len(str(rows))}d}c{col + 1:0{len(str(cols))}d}"


def dividir(svg: Path, pasta: Path, stem: str, cols: int, rows: int,
            cull: bool = True, bleed: float = 0.0) -> list:
    """
    Fatia um SVG já enquadrado em cols x rows peças quadradas.

    Cada peça é o mesmo SVG com o viewBox deslocado para o seu retangulo: o
    importador traduz esse offset e o renderizador do Telegram corta o que
    passa do canvas.

    `bleed` alarga o recorte para a faixa da emenda cair nas DUAS peças
    vizinhas. Vem desligada. A ideia era disfarçar o vão que o Telegram põe
    entre emojis adjacentes; medimos que ela não faz isso, porque o vão é
    fundo do chat. O que ela produz de fato é conteúdo REPETIDO dos dois lados
    da emenda, que em desenho de detalhe fino aparece como desalinhamento, e um
    zoom-out em cada peça (2% levou a escala de 209,84% para 201,57%). Em
    campo: 5% saiu bem pior que 2%, e 2% pior que 0.

    Retorna [(row, col, caminho, descartados)] em ordem de leitura.
    """
    texto = svg.read_text(encoding="utf-8")
    vb = _ler_viewbox(texto)
    if vb is None:
        return []
    mx, my, w, h = vb
    tw, th = w / cols, h / rows

    # Sangria igual nos QUATRO lados, não só nos que tem vizinho: com folga
    # apenas interna, a peça do meio de um 3x1 sairia mais larga que alta, o
    # sanitize a encaixaria em letterbox e sobraria justamente a faixa
    # transparente que a sangria existe para evitar.
    sangria = tw * bleed / 100.0 if bleed > 0 else 0.0

    # Meia espessura do traço mais grosso, com um pingo de folga.
    margem = max(1.0, maior_traco(texto) / 2.0 + 0.5)

    caixas, ambiguos = {}, set()
    if cull:
        marcado, ambiguos = marcar_desenhaveis(texto)
        if marcado != texto:
            svg.write_text(marcado, encoding="utf-8")
            texto = marcado
        caixas = caixas_por_forma(svg)

    m_raiz = re.search(r"<svg\b[^>]*>", texto)
    if not m_raiz:
        return []
    raiz = m_raiz.group(0)

    pecas = []
    for r in range(rows):
        for c in range(cols):
            x = mx + c * tw - sangria
            y = my + r * th - sangria
            pw, ph = tw + 2 * sangria, th + 2 * sangria
            peca = texto.replace(raiz, _com_viewbox(raiz, x, y, pw, ph), 1)

            descartados = 0
            if cull and caixas:
                peca, descartados = descartar_fora(
                    peca, caixas, ambiguos, (x, y, x + pw, y + ph), margem)

            destino = pasta / f"{nome_da_peca(stem, r, c, cols, rows)}.svg"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(peca, encoding="utf-8")
            pecas.append((r, c, destino, descartados))
    return pecas


def _ler_viewbox(texto: str):
    m = _VIEWBOX.search(texto)
    if m:
        partes = re.split(r"[\s,]+", m.group(1).strip())
        if len(partes) == 4:
            try:
                return tuple(float(p) for p in partes)
            except ValueError:
                pass
    return None


def _com_viewbox(raiz: str, x, y, w, h) -> str:
    """
    Reescreve o <svg> raiz com o viewBox da peça e width/height casados.

    Casados é obrigatório -- width/height divergentes do viewBox saem com o
    desenho cortado. Quando o enquadramento fez a moldura divisível pela grade,
    estes valores já caem inteiros.
    """
    def num(v: float) -> str:
        return str(int(v)) if float(v).is_integer() else f"{v:.4f}"

    nova = _VIEWBOX.sub(
        f'viewBox="{num(x)} {num(y)} {num(w)} {num(h)}"', raiz, count=1)
    nova = re.sub(r'\bwidth\s*=\s*"[\d.]+"', f'width="{num(w)}"', nova, count=1)
    nova = re.sub(r'\bheight\s*=\s*"[\d.]+"', f'height="{num(h)}"', nova, count=1)
    if "width=" not in nova:
        nova = nova[:-1].rstrip() + f' width="{num(w)}" height="{num(h)}">'
    return nova
