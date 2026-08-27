"""
Conversão: SVG normalizado -> TGS, via python-lottie.

O python-lottie continua sendo o motor do projeto, e não só como CLI: o
enquadramento e o mosaico usam a API em processo para medir e descartar
geometria. Foi por isso que trocar de linguagem ficou descartado -- em Go não
existe conversor SVG->Lottie maduro, e escrever um do zero é justamente a
parte dificil (bezier, arcos, transforms).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .errors import ErroDeConversao, achar_lottie_convert

TIMEOUT = 300


def para_tgs(svg: Path, tgs: Path, optimize: int = 1,
             sanitize: bool = True) -> None:
    """
    Converte um SVG já normalizado para TGS.

    `sanitize` é o que deixa o arquivo em 512x512 e 30-60 fps, e não deve ser
    desligado sem motivo: custom emoji são exibidos a ~100px, mas o ARQUIVO tem
    de vir 512x512 -- quem reduz é o cliente. Testado em campo: um TGS
    reescrito para canvas 100x100 aparece como "emoji não compatível".
    """
    script = achar_lottie_convert().exigir()
    tgs.parent.mkdir(parents=True, exist_ok=True)

    # Sempre via interpretador: no Windows a associação da extensão .py não é
    # confiável, e chamar o script direto falha de formas obscuras.
    cmd = [sys.executable, script]
    if sanitize:
        cmd.append("--sanitize")
    if optimize > 0:
        cmd += ["-O", str(optimize)]
    cmd += [str(svg), str(tgs)]

    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=TIMEOUT, shell=False)
    except subprocess.TimeoutExpired:
        raise ErroDeConversao(f"lottie_convert passou de {TIMEOUT}s em {svg.name}")

    if p.returncode != 0:
        motivo = (p.stderr or p.stdout or "").strip().splitlines()
        raise ErroDeConversao(
            f"lottie_convert falhou em {svg.name}: "
            + (" | ".join(motivo[-3:]) if motivo else "sem mensagem"))

    if not tgs.exists():
        raise ErroDeConversao(
            f"lottie_convert saiu com sucesso mas não escreveu {tgs.name}")
