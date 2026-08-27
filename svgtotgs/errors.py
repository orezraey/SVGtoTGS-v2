"""
Erros do core e a checagem das ferramentas externas.

O core depende de duas coisas que não vêm por `pip install` do próprio pacote:
o `usvg` (binário Rust) e o `lottie_convert.py` (script da lottie). Falhar
tarde e com mensagem obscura seria o pior comportamento possível, então a
checagem é explicita e diz exatamente o que rodar.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path


class ErroDeConversao(Exception):
    """Falha esperada e explicável. A UI mostra a mensagem, não o traceback."""


class FerramentaAusente(ErroDeConversao):
    """Uma dependência externa não esta instalada. A mensagem diz como obter."""


@dataclass
class Ferramenta:
    nome: str
    caminho: str | None
    versao: str
    como_instalar: str

    @property
    def ok(self) -> bool:
        return self.caminho is not None

    def exigir(self) -> str:
        if not self.caminho:
            raise FerramentaAusente(
                f"{self.nome} não encontrado.\n  Instale com: {self.como_instalar}")
        return self.caminho


def achar_usvg() -> Ferramenta:
    """
    Localiza o `usvg`, o normalizador de SVG.

    Ele resolve CSS, <use>, herança, transforms e atributos implícitos POR
    ESPECIFICAÇÃO -- é o que substituiu as 543 linhas de regex da v1.
    """
    caminho = shutil.which("usvg")
    versao = ""
    if caminho:
        try:
            p = subprocess.run([caminho, "--version"], capture_output=True,
                               text=True, timeout=20)
            versao = (p.stdout or "").strip()
        except Exception:
            versao = "?"
    return Ferramenta("usvg", caminho, versao, "cargo install usvg")


def achar_lottie_convert() -> Ferramenta:
    """
    Localiza o `lottie_convert.py`, o conversor SVG -> Lottie.

    A lottie 0.7.2 instala os CLIs como scripts soltos em Scripts/ (Windows) ou
    bin/ (POSIX). Não existe `lottie.bin`, então `python -m` NÃO serve -- isso
    custou uma rodada de depuração.
    """
    caminho = shutil.which("lottie_convert.py")
    if not caminho:
        for c in (Path(sys.prefix) / "Scripts" / "lottie_convert.py",
                  Path(sys.prefix) / "bin" / "lottie_convert.py",
                  Path(sysconfig.get_path("scripts")) / "lottie_convert.py"):
            if c.exists():
                caminho = str(c)
                break
    versao = ""
    if caminho:
        try:
            import lottie
            versao = getattr(lottie, "__version__", "") or ""
        except Exception:
            versao = "?"
    return Ferramenta("lottie_convert.py", caminho, versao, "pip install lottie")


def conferir_ambiente() -> list:
    """Todas as ferramentas externas, para a UI mostrar de uma vez."""
    return [achar_usvg(), achar_lottie_convert()]
