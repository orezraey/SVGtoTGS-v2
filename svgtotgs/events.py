"""
Os eventos de progresso -- a outra metade do contrato do core.

O core é um GERADOR: ele produz eventos conforme trabalha, e quem consome
decide o que fazer com eles. A CLI imprime linha, a janela atualiza barra, o
teste faz assert. Nenhum dos três precisa saber como o outro exibe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# Status possíveis de um arquivo.
OK = "ok"
AVISO = "aviso"
FALHA = "falha"


@dataclass
class Peca:
    """Uma peça de saída: o TGS sozinho, ou uma das peças do mosaico."""
    caminho: Path
    bytes: int = 0
    pixels_opacos: int = 0
    """Quanta tinta a peça tem no quadro de 100x100. Zero significa emoji em
    branco -- gasta um lugar no pacote e não mostra nada."""

    imagem_100: object = None
    """
    A peça desenhada a 100px, guardada para não ser redesenhada.

    Fica aqui, e não num cache do pipeline, porque quem mede a peça e quem
    compara níveis da escalada são pontos diferentes do fluxo -- e os dois
    querem exatamente esta imagem.
    """

    util: bool = True
    """
    Falso quando a peça desperdiça um lugar no pacote.

    Só faz sentido no mosaico, e só em comparação com as peças irmãs -- ver
    telegram.FRACAO_MIN_PECA_UTIL. Numa conversão de peça única isto é sempre
    verdadeiro: o desenho é o que é.
    """


@dataclass
class ConvertEvent:
    """
    Um passo do progresso. `kind` diz como ler o resto:

      "inicio"  -> a rodada começou; olhe `total`
      "arquivo" -> um SVG terminou; olhe status/detail/peças
      "fim"     -> a rodada acabou; olhe ok/falhou/total
    """
    kind: str

    # --- comuns ----------------------------------------------------------
    index: int = 0
    total: int = 0
    nome: str = ""

    # --- kind == "arquivo" -----------------------------------------------
    status: str = OK
    detail: str = ""
    """Frase pronta para exibir. Quando o encolhimento descartou contornos, ela
    TEM de dizer que fatia do desenho foi levada -- ver ConvertOptions.keep_outlines."""

    notas: list = field(default_factory=list)
    """
    O que aconteceu, para quem quiser saber. NÃO muda o status.

    Encolher um arquivo com sucesso é informação, não alerta: se cada
    encolhimento pintasse a linha de amarelo, o amarelo pararia de significar
    alguma coisa e o usuário deixaria de olhar quando ele importasse.
    """

    avisos: list = field(default_factory=list)
    """O que exige atenção. Levanta o status para AVISO."""

    pecas: list = field(default_factory=list)
    sugestao: str = ""
    """Recomendação acionável, quando a medição encontra uma melhor: outra
    contagem de peças, ou o alerta de que o arquivo passou perto do limite."""

    nivel_simplificacao: tuple | None = None
    """
    Casas decimais a que a geometria foi arredondada, ou None se não precisou.

    Só sai de None quando o arquivo não coube de nenhum outro jeito: é o
    último recurso antes de recusar, e o programa relata o custo junto.
    """

    # --- kind == "fim" ---------------------------------------------------
    ok: int = 0
    falhou: int = 0

    # ------------------------------------------------------------------
    @property
    def maior_peca(self) -> int:
        """Bytes da maior peça -- é ela que decide se o Telegram aceita."""
        return max((p.bytes for p in self.pecas), default=0)

    @property
    def pecas_inuteis(self) -> list:
        return [p for p in self.pecas if not p.util]

    @property
    def acima_do_limite(self) -> bool:
        from . import telegram
        return self.maior_peca >= telegram.LIMITE_BYTES


def inicio(total: int) -> ConvertEvent:
    return ConvertEvent("inicio", total=total)


def fim(ok: int, falhou: int, total: int) -> ConvertEvent:
    return ConvertEvent("fim", ok=ok, falhou=falhou, total=total)
