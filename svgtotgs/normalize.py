"""
Normalização: SVG de entrada -> SVG que o python-lottie entende.

Este módulo é de uma linha útil, e isso é o ponto. A v1 fazia o mesmo
trabalho com 543 linhas em 15 funções -- nove passes de regex sobre o TEXTO do
SVG, com ordem obrigatória entre eles, cada bug novo virando mais um passe
encaixado na posição certa da corrente.

O que aqueles nove passes eram, coletivamente: cascata de CSS, herança de
fill/stroke, resolução de <use>, atributos implícitos, transforms, gradientes.
Ou seja, a v1 estava reimplementando a mão o front-end de um renderizador SVG.
O `usvg` já é esse front-end, escrito por quem escreve renderizador.

Medido no corpus de 11 fixtures (spike do Marco 0, 2026-08-27): o usvg empata
com os nove passes em 8 fixtures e GANHA em 3 -- gradiente, bloco <style> e
style= inline, onde a v1 tinha bugs reais. Nenhum fixture em que a v1 fosse
melhor. Nenhum remendo necessário depois do usvg.

O que ele CUSTA: 12,5 KB a mais no logo de teste, porque emite 3,47 casas
decimais em media contra 1,91 da v1. A geometria é idêntica -- mesma contagem
de shapes, fills e strokes -- só esta escrita com mais digitos. Depois do
arredondamento do shrink, a diferença cai para +3,0 KB sobre 42 KB.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .errors import ErroDeConversao, achar_usvg

TIMEOUT = 120


def normalizar(origem: Path, destino: Path) -> None:
    """
    Escreve em `destino` a versão simplificada de `origem`.

    Levanta ErroDeConversao com a mensagem do usvg quando o SVG é inválido --
    o que é uma resposta melhor que a da v1, cujos regexes aceitavam entrada
    quebrada e só falhavam la na frente, dentro do importador do lottie.
    """
    usvg = achar_usvg().exigir()
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        p = subprocess.run([usvg, str(origem), str(destino)],
                           capture_output=True, text=True,
                           timeout=TIMEOUT, shell=False)
    except subprocess.TimeoutExpired:
        raise ErroDeConversao(f"usvg passou de {TIMEOUT}s em {origem.name}")

    if p.returncode != 0:
        motivo = (p.stderr or p.stdout or "").strip().splitlines()
        raise ErroDeConversao(
            f"usvg recusou {origem.name}: "
            + (" | ".join(motivo[-2:]) if motivo else "sem mensagem"))

    if not destino.exists() or destino.stat().st_size == 0:
        raise ErroDeConversao(
            f"usvg saiu com sucesso mas não escreveu {destino.name}")
