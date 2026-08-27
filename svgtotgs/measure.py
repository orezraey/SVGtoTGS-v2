"""
Medição: renderizar TGS e afirmar coisas sobre o resultado.

Este módulo não é só ferramenta de teste. Ele participa da conversão, porque a
caixa de tinta VERDADEIRA -- a extensão dos pixels que de fato aparecem -- só
existe depois de renderizar. A v1 media a tinta pelo importador do python-lottie
e a caixa vinha inflada: ela inclui os pontos de controle das curvas de bezier,
que ficam fora do traço desenhado. A v1 errava para o lado grande de propósito,
para não cortar o desenho; o preço era enquadramento desperdicado.

Dois renderizadores, com papeis distintos:

  rlottie  -- desenha o TGS. É a biblioteca que o próprio cliente do Telegram
              usa, então renderizar com ela não é prévia aproximada: é o que
              o usuário vai ver.
  resvg    -- desenha o SVG de origem. É o GABARITO, a leitura de
              especificação contra a qual se afere se a conversão preservou o
              desenho. Sem gabarito um harness só consegue dizer que duas
              saídas diferem, nunca qual das duas esta certa.

Limite honesto: render pega regressão VISUAL, não as regras de aceitação do
bot. "Emoji não compatível" não se detecta por pixel -- por isso `conferir()`
existe em separado, e é assert, não imagem.
"""

from __future__ import annotations

import gzip
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from . import telegram

# Piso de opacidade para contar como tinta. Descarta o halo de antialiasing
# quase transparente da borda, que não é tinta que se enxergue mas empurraria
# a caixa alguns pixels para fora.
ALPHA_MIN = 8


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def render(tgs: Path, size: int = telegram.CANVAS, frame: int = 0) -> Image.Image:
    """Desenha um frame do TGS em `size` x `size`, RGBA. ~5 ms a 512."""
    from rlottie_python import LottieAnimation

    # `with`: a própria biblioteca oferece o protocolo, e ele libera o handle
    # nativo de forma determinística. Um try/finally com `del` dependeria do
    # refcount do CPython disparar o __del__ na hora certa.
    with LottieAnimation.from_tgs(str(tgs)) as anim:
        return anim.render_pillow_frame(frame_num=frame, width=size, height=size)


def render_svg(svg: Path, size: int = telegram.CANVAS,
               alinhar: str = "canto") -> Image.Image:
    """
    Desenha o SVG de origem -- o gabarito.

    Reproduz o enquadramento do --sanitize do python-lottie: escala para o maior
    lado caber em `size` e ENCOSTA NO CANTO (0, 0). Encostar, e não centralizar,
    foi medido: com um SVG 300x100 o TGS põe a tinta em y 17..154 e um gabarito
    centralizado a poria em y 187..324 -- 43% de diff que era só enquadramento,
    zero de conteúdo. Centralizar é trabalho do enquadramento, não do sanitize.

    `alinhar="centro"` existe para aferir saída já centralizada.
    """
    import resvg_py

    w, h = dimensoes_svg(svg)
    escala = size / max(w, h)
    lw, lh = max(1, round(w * escala)), max(1, round(h * escala))
    # dpi=96 explicito: o resvg-py 0.5.0 tem `dpi=0.0` como PADRÃO da
    # assinatura, e com isso qualquer SVG que declare width/height em unidade
    # física (pt, mm, in) vira tamanho zero e a chamada morre com
    # "SVG has an invalid size". 96 é o default da especificação; com ele o
    # fixture viewbox-decimal.svg (width="301.37pt") rende os 512x171 certos.
    png = resvg_py.svg_to_bytes(svg_path=str(svg), width=lw, height=lh, dpi=96.0)
    desenho = Image.open(io.BytesIO(bytes(png))).convert("RGBA")

    tela = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canto = (0, 0) if alinhar == "canto" else ((size - lw) // 2, (size - lh) // 2)
    tela.paste(desenho, canto)
    return tela


def dimensoes_svg(svg: Path) -> tuple:
    """Largura e altura do sistema de coordenadas: viewBox manda, senão w/h."""
    cabeca = svg.read_text(encoding="utf-8", errors="replace")[:4000]
    m = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', cabeca)
    if m:
        p = re.split(r"[\s,]+", m.group(1).strip())
        if len(p) == 4:
            try:
                return float(p[2]), float(p[3])
            except ValueError:
                pass
    w = re.search(r'\bwidth\s*=\s*["\']([\d.]+)', cabeca)
    h = re.search(r'\bheight\s*=\s*["\']([\d.]+)', cabeca)
    if w and h:
        return float(w.group(1)), float(h.group(1))
    return float(telegram.CANVAS), float(telegram.CANVAS)


def fileira(tgs: list, size: int = telegram.EMOJI_PX, frame: int = 0) -> Image.Image:
    """
    As peças lado a lado, encostadas, como o Telegram as exibe numa linha.

    Emojis vizinhos na MESMA linha encostam sem vão -- é a única montagem que
    o Telegram permite, e portanto a única prévia honesta de um mosaico. Sem
    isto, conferir se as emendas casam custa publicar o pacote e olhar no
    celular, que foi exatamente o ciclo de validação que a v1 nunca conseguiu
    encurtar.

    Fica no core, e não na janela, porque é render e medida -- e porque assim a
    suite consegue afirmar coisas sobre a montagem.
    """
    if not tgs:
        return Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tela = Image.new("RGBA", (size * len(tgs), size), (0, 0, 0, 0))
    for i, caminho in enumerate(tgs):
        try:
            tela.alpha_composite(render(caminho, size, frame), (i * size, 0))
        except Exception:
            pass    # peça que não renderiza aparece como vão, não derruba a prévia
    return tela


# ---------------------------------------------------------------------------
# Tinta
# ---------------------------------------------------------------------------

@dataclass
class Tinta:
    """A extensão dos pixels que de fato aparecem."""
    box: tuple | None
    canvas: int
    pixels: int = 0

    @property
    def largura(self) -> int:
        return 0 if not self.box else self.box[2] - self.box[0]

    @property
    def altura(self) -> int:
        return 0 if not self.box else self.box[3] - self.box[1]

    @property
    def uso_largura(self) -> float:
        return self.largura / self.canvas if self.canvas else 0.0

    @property
    def uso_altura(self) -> float:
        return self.altura / self.canvas if self.canvas else 0.0

    @property
    def uso_area(self) -> float:
        return self.uso_largura * self.uso_altura

    @property
    def aspecto(self) -> float:
        """Largura sobre altura. É este número que decide a grade do mosaico."""
        return (self.largura / self.altura) if self.altura else 0.0

    def __str__(self) -> str:
        if not self.box:
            return "vazia"
        return (f"{self.largura}x{self.altura}px "
                f"({self.uso_largura:.0%} x {self.uso_altura:.0%} do quadro)")


def tinta(img: Image.Image, alpha_min: int = ALPHA_MIN) -> Tinta:
    """Caixa da tinta medida em PÍXEIS, não em geometria (ver docstring do módulo)."""
    a = np.array(img.convert("RGBA"))[:, :, 3]
    opacos = a >= alpha_min
    ys, xs = np.nonzero(opacos)
    if len(xs) == 0:
        return Tinta(None, img.width, 0)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return Tinta(box, img.width, int(opacos.sum()))


# ---------------------------------------------------------------------------
# Diferença
# ---------------------------------------------------------------------------

@dataclass
class Diff:
    """Quanto duas renderizações diferem."""
    erro_medio: float
    pct_pixels: float
    tamanho: int

    def __str__(self) -> str:
        return f"{self.pct_pixels:.1%} dos pixels / erro medio {self.erro_medio:.3f}"


# Piso de antialiasing: uma conversão FIEL bate o gabarito com 0,6% a 0,9% de
# pixels diferentes. Medido no corpus em quadrado, largo e herança-grupo. Acima
# de 3% o desenho mudou de verdade.
TOLERANCIA_FIEL = 0.03


def diff(a: Image.Image, b: Image.Image, tolerancia: int = 8) -> Diff:
    """
    Compara duas renderizações do MESMO tamanho, com alpha junto.

    O alpha entra de propósito: uma forma que sumiu vira área transparente, e é
    exatamente esse o dano que o descarte de contornos causa quando erra.
    """
    if a.size != b.size:
        raise ValueError(f"tamanhos diferentes: {a.size} vs {b.size}")
    x = np.array(a.convert("RGBA"), dtype=np.int16)
    y = np.array(b.convert("RGBA"), dtype=np.int16)
    d = np.abs(x - y)
    return Diff(
        erro_medio=float(d.mean()) / 255.0,
        pct_pixels=float((d.max(axis=2) > tolerancia).mean()),
        tamanho=a.width,
    )


def fiel(a: Image.Image, b: Image.Image,
         tolerancia: float = TOLERANCIA_FIEL) -> bool:
    return diff(a, b).pct_pixels <= tolerancia


# ---------------------------------------------------------------------------
# Regras duras do Telegram
# ---------------------------------------------------------------------------

@dataclass
class Laudo:
    """Aceitação do bot. Nada disto precisa de renderizador -- é assert."""
    bytes: int = 0
    canvas: tuple = (0, 0)
    fps: float = 0.0
    frames: int = 0
    dims_decimais: list = field(default_factory=list)
    falhas: list = field(default_factory=list)
    avisos: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.falhas


def conferir(tgs: Path) -> Laudo:
    """
    Confere o TGS contra as regras do Telegram.

    Cada falha aqui custou, na v1, uma rodada de publicar e olhar no celular.
    Aqui custa milissegundos.
    """
    laudo = Laudo()
    laudo.bytes = tgs.stat().st_size
    if laudo.bytes >= telegram.LIMITE_BYTES:
        laudo.falhas.append(
            f"{laudo.bytes / 1024:.1f} KB, o bot rejeita a partir de 64 KB")
    elif laudo.bytes >= telegram.LIMITE_AVISO_BYTES:
        laudo.avisos.append(
            f"{laudo.bytes / 1024:.1f} KB, a "
            f"{(telegram.LIMITE_BYTES - laudo.bytes) / 1024:.1f} KB da rejeição")

    with gzip.open(tgs, "rt", encoding="utf-8") as f:
        anim = json.load(f)

    laudo.canvas = (anim.get("w"), anim.get("h"))
    if laudo.canvas != (telegram.CANVAS, telegram.CANVAS):
        # Canvas 100x100 rende "emoji não compatível" no cliente: quem reduz
        # para o tamanho de exibição é o Telegram, o arquivo vem 512.
        laudo.falhas.append(f"canvas {laudo.canvas}, o Telegram exige (512, 512)")

    laudo.fps = float(anim.get("fr") or 0)
    if not (telegram.FPS_MIN <= laudo.fps <= telegram.FPS_MAX):
        laudo.falhas.append(f"fps {laudo.fps} fora de {telegram.FPS_MIN}-{telegram.FPS_MAX}")

    laudo.frames = int(anim.get("op") or 0) - int(anim.get("ip") or 0)

    # Dimensão decimal na precomp faz o @Stickers rejeitar o arquivo como "tipo
    # inválido". A v1 tinha um passe de regex preventivo para isso; aqui é
    # assert, porque o --sanitize já arredonda -- e se um dia parar de
    # arredondar, quem avisa é este teste, não o bot.
    _decimais(anim, "raiz", laudo.dims_decimais)
    if laudo.dims_decimais:
        laudo.falhas.append(
            f"dimensões decimais ({len(laudo.dims_decimais)}): "
            f"{', '.join(laudo.dims_decimais[:3])}")

    return laudo


def _decimais(no, caminho: str, achados: list) -> None:
    if isinstance(no, dict):
        for chave in ("w", "h"):
            v = no.get(chave)
            if isinstance(v, float) and not v.is_integer():
                achados.append(f"{caminho}.{chave}={v}")
        for k, v in no.items():
            _decimais(v, f"{caminho}.{k}", achados)
    elif isinstance(no, list):
        for i, v in enumerate(no):
            _decimais(v, f"{caminho}[{i}]", achados)


def cores(tgs: Path) -> set:
    """
    Cores solidas declaradas no lottie (fl = fill, st = stroke).

    Conta no JSON e não nos pixels: pixel tem cor de antialiasing misturada, e o
    número não significaria nada.
    """
    with gzip.open(tgs, "rt", encoding="utf-8") as f:
        anim = json.load(f)
    achadas = set()

    def visita(no):
        if isinstance(no, dict):
            if no.get("ty") in ("fl", "st"):
                k = (no.get("c") or {}).get("k")
                if isinstance(k, list) and len(k) >= 3 and all(
                        isinstance(v, (int, float)) for v in k[:3]):
                    achadas.add(tuple(round(float(v), 4) for v in k[:3]))
            for v in no.values():
                visita(v)
        elif isinstance(no, list):
            for v in no:
                visita(v)

    visita(anim)
    return achadas
