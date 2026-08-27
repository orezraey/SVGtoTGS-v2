"""
SVGtoTGS v2 -- conversor de SVG para custom emoji animado do Telegram.

O destino final é CUSTOM EMOJI, não sticker comum. Isso não é detalhe de
nomenclatura: sticker é exibido grande, custom emoji é exibido a ~100x100 px
no meio do texto. Um logo detalhado, enquadrado com folga, vira mancha ilegível
nesse tamanho. A métrica de sucesso deste projeto é legibilidade a 100px, não
fidelidade a 512.

A API pública é o contrato do core:

    from svgtotgs import ConvertOptions, converter

    for ev in converter(entrada, saída, ConvertOptions(split="3")):
        ...

CLI, janela e testes consomem exatamente isto.
"""

from .errors import ErroDeConversao, FerramentaAusente, conferir_ambiente
from .events import ConvertEvent, Peca
from .options import ConvertOptions
from .pipeline import converter, iter_svgs, resolver_caminhos

__version__ = "2.0.0.dev0"

__all__ = [
    "ConvertOptions",
    "ConvertEvent",
    "Peca",
    "ErroDeConversao",
    "FerramentaAusente",
    "conferir_ambiente",
    "converter",
    "iter_svgs",
    "resolver_caminhos",
    "__version__",
]
