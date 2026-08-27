"""
Simplificação: reduzir a geometria quando nada mais faz o arquivo caber.

Existe porque o mosaico se esgota. Num desenho cuja tinta satura a altura do
quadro -- 2,47:1 no logo que motivou este módulo -- dividir em mais peças não
diminui a maior peça: a partir daí as peças extras saem em branco e o miolo
denso continua caindo inteiro numa delas. Medido: 3 peças dão 126,6 KB, 4 dão
121,4, 5 dão 126,6, 6 dão 121,4. Não há contagem que resolva.

O QUE ELA FAZ, E POR QUE NO SVG
-------------------------------
Arredonda as coordenadas do path data ANTES da conversão. Fazer isso no SVG, e
não no Lottie depois, muda o resultado: arredondar no SVG faz pontos vizinhos
COINCIDIREM, e o importador colapsa os segmentos que sobraram. Arredondar
depois só encurta números.

Medido na peça central do logo (126,6 KB de partida):
    no Lottie, grade de 0,4 px do canvas .......  117,3 KB  (-7%)
    no SVG, 1 casa decimal .....................  122,9 KB  (-3%)
    no SVG, 0 casas ............................   78,5 KB  (-38%)

O CUSTO É REAL, E O PROGRAMA DIZ QUAL É
---------------------------------------
Isto é perda deliberada, não conserto. A 0 casas o desenho muda 9% dos pixels
no tamanho de exibição, e o SVGO -- que é o que os otimizadores online rodam --
chega a 31% para ganhar mais. Em arte vetorizada densa isso é invisível a olho
nu, porque o detalhe descartado já não resolvia a 100px; em arte limpa de
poucas formas, não é. Por isso a escalada só entra quando o arquivo não coube
de outro jeito, para no primeiro nível que resolver, e relata o dano medido.
"""

from __future__ import annotations

import re

# A escalada, do mais conservador ao mais agressivo. Cada nível é um par
# (casas decimais no path data do SVG, tolerância em pixels de EXIBIÇÃO).
#
# O primeiro é "não simplificar nada", e a maioria dos arquivos para nele. Os
# seguintes só entram quando o anterior não fez caber, e a escalada para no
# primeiro que resolver -- ninguém paga dano que não precisava pagar.
#
# Medido no logo que motivou o módulo (peça de 95,7 KB sem simplificar):
#     (1, 0.15) .....  não coube
#     (0, 0.15) .....  75,9 KB, ainda não coube
#     (0, 0.30) .....  64,0 KB, no limite
#     (0, 0.50) .....  59,0 KB, coube -- 20% dos pixels mudaram, e a olho nu
#                      o desenho é indistinguível do original a 100px
NIVEIS = (
    (None, None),
    (1, 0.15),
    (0, 0.15),
    (0, 0.30),
    (0, 0.50),
)

# Só o atributo `d` dos paths. viewBox, width e height ficam de fora: eles
# precisam continuar inteiros e casados entre si, e quem cuida disso é o
# enquadramento.
_ATRIBUTO_D = re.compile(r'\bd="([^"]*)"')

# Um token do path data: comando de uma letra, ou número completo.
#
# O número tem de casar INTEIRO -- com sinal, com a forma de ponto inicial
# (`.5`) e com o expoente (`2.5e2`). Uma regex que casasse só a mantissa
# quebrava de duas formas: `2.5e2` (250) virava `2e2` (200), porque o expoente
# ficava de fora do arredondamento; e em path compacto `M10.5.5` ela casava só
# `10.5`, e o resultado grudava no `.5` seguinte, transformando duas
# coordenadas em uma.
_TOKEN = re.compile(
    r"[MmZzLlHhVvCcSsQqTtAa]"
    r"|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def quantizar(svg_texto: str, casas: int) -> str:
    """
    Arredonda os números do path data para `casas` decimais.

    Zero casas é o que os otimizadores online usam. Números que caem em inteiro
    são escritos sem o ponto -- `12.0` vira `12` --, que é de onde vem boa parte
    do ganho: o texto encolhe e os pontos coincidentes viram repetição, que o
    gzip come.

    Reescreve o path data token a token, separando tudo por espaço. Sai um
    pouco mais verboso que o path compacto, e vale a pena: separador explícito
    é o que garante que dois números arredondados nunca se fundam num terceiro.
    """
    return _ATRIBUTO_D.sub(
        lambda m: 'd="' + _reescrever(m.group(1), casas) + '"', svg_texto)


def _reescrever(dados: str, casas: int) -> str:
    saida = []
    for m in _TOKEN.finditer(dados):
        token = m.group(0)
        if token[-1].isalpha():
            saida.append(token)
            continue
        try:
            v = round(float(token), casas)
        except ValueError:                       # token que não é número
            saida.append(token)
            continue
        if casas <= 0 or v == int(v):
            saida.append(str(int(v)))
        else:
            # Formatação fixa, e não %g: %g devolve notação científica para
            # magnitudes extremas, e reintroduziria o problema que o
            # tokenizador acabou de resolver.
            saida.append(f"{v:.{casas}f}".rstrip("0").rstrip("."))
    return " ".join(saida)


# ---------------------------------------------------------------------------
# Redução no Lottie: barata, porque não exige reconverter
# ---------------------------------------------------------------------------

def reduzir_geometria(anim: dict, tolerancia: float) -> tuple:
    """
    Achata curvas quase retas e remove vértices que não mudam nada.

    Duas coisas, na ordem:

      1. Ponto de controle cujo desvio da reta é menor que a tolerância vira
         [0, 0]. Além de encurtar o número, isso cria repetição -- e milhares
         de [0,0] idênticos são o que o gzip come melhor. Medido na peça que
         motivou este módulo: 46% dos pontos de controle já eram zero, e o
         achatamento levou a 73%.
      2. Nos trechos que ficaram RETOS dos dois lados, Ramer-Douglas-Peucker
         descarta os vértices que caem sobre a reta. Só ali: num trecho
         curvo, remover vértice muda a curva.

    `tolerancia` vem em unidades do shape. Quem chama converte a partir do
    tamanho de EXIBIÇÃO -- o que importa é o que se vê a 100px, não a 512.

    Devolve (vértices antes, vértices depois).
    """
    antes = depois = 0

    def visita(no):
        nonlocal antes, depois
        if isinstance(no, dict):
            if no.get("ty") == "sh":
                k = (no.get("ks") or {}).get("k")
                if isinstance(k, dict):
                    a, d = _reduzir_forma(k, tolerancia)
                    antes += a
                    depois += d
            for x in no.values():
                visita(x)
        elif isinstance(no, list):
            for x in no:
                visita(x)

    visita(anim)
    return antes, depois


def _reduzir_forma(k: dict, tol: float) -> tuple:
    v, entra, sai = k.get("v"), k.get("i"), k.get("o")
    if not (isinstance(v, list) and isinstance(entra, list)
            and isinstance(sai, list) and len(v) == len(entra) == len(sai)):
        return 0, 0
    if len(v) <= 3:
        return len(v), len(v)

    for pontos in (entra, sai):
        for i, par in enumerate(pontos):
            if abs(par[0]) <= tol and abs(par[1]) <= tol:
                pontos[i] = [0, 0]

    candidatos = [i for i in range(len(v))
                  if entra[i] == [0, 0] and sai[i] == [0, 0]]
    if len(candidatos) < 3:
        return len(v), len(v)

    fora = set(candidatos) - _rdp(v, candidatos, tol)
    if not fora:
        return len(v), len(v)

    antes = len(v)
    k["v"] = [p for i, p in enumerate(v) if i not in fora]
    k["i"] = [p for i, p in enumerate(entra) if i not in fora]
    k["o"] = [p for i, p in enumerate(sai) if i not in fora]
    return antes, len(k["v"])


def _rdp(pontos: list, indices: list, eps: float) -> set:
    """Ramer-Douglas-Peucker sobre os índices candidatos, iterativo."""
    if len(indices) < 3:
        return set(indices)

    def distancia(p, a, b):
        (x, y), (x1, y1), (x2, y2) = p, a, b
        dx, dy = x2 - x1, y2 - y1
        if dx == 0 and dy == 0:
            return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        return ((x - (x1 + t * dx)) ** 2 + (y - (y1 + t * dy)) ** 2) ** 0.5

    manter = {indices[0], indices[-1]}
    pilha = [(0, len(indices) - 1)]
    while pilha:
        i, j = pilha.pop()
        if j - i < 2:
            continue
        pior, maior = None, eps
        for n in range(i + 1, j):
            d = distancia(pontos[indices[n]], pontos[indices[i]], pontos[indices[j]])
            if d > maior:
                maior, pior = d, n
        if pior is not None:
            manter.add(indices[pior])
            pilha += [(i, pior), (pior, j)]
    return manter


def descricao(nivel: tuple) -> str:
    """Como contar ao usuário o que foi feito."""
    casas, tol = nivel
    if casas is None:
        return "sem simplificar"
    return (f"geometria arredondada a {casas} casa"
            f"{'s' if casas != 1 else ''} e reduzida a {tol:g} px de exibição")
