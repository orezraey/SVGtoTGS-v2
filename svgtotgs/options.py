"""
As opções de conversão -- metade do contrato do core.

O contrato inteiro é: entra um ConvertOptions, sai um stream de ConvertEvent.
CLI, janela e suite de teste são três consumidores iguais disto. Nenhuma lógica
de conversão pode viver na camada de UI.

As PROPRIEDADES DERIVADAS existem para resolver a dependência entre opções num
lugar só, em vez de espalhar `if` pelas duas pontas. Foi o acerto de arquitetura
da v1 -- ela só o fez tarde, e por isso a janela demorou.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import telegram


@dataclass
class ConvertOptions:
    """
    Opções compartilhadas pela CLI, pela janela e pelos testes.

    Dois defaults mudaram em relação a v1, e a mudança é medida, não gosto --
    ver `fill` e `shrink` abaixo.
    """

    # --- enquadramento ---------------------------------------------------
    sanitize: bool = True
    """Enquadrar em 512x512 e 30-60 fps. Desligar produz saída crua."""

    center: bool = True
    """Centralizar o desenho. Desligado, ele fica colado no topo."""

    fill: bool = True
    """
    Recortar a folga vazia do viewBox para o desenho preencher o quadro.

    PADRÃO LIGADO, ao contrário da v1. Medido no logo de teste: sem `fill` a
    tinta ocupa 64x28 px do quadro de 100x100 em que o emoji é exibido -- 18%
    da área, e ilegível. Com `fill`, 96x42 px, 40% da área, sem custar um byte
    a mais. Um conversor de custom emoji cujo padrão entrega 18% do quadro tem
    o padrão errado.
    """

    fill_margin: float = 2.0
    """Respiro em volta do desenho no modo fill, em % do lado."""

    # --- mosaico ---------------------------------------------------------
    split: str = ""
    """
    Grade do mosaico: "" | "4" | "4x1".

    Resolve sempre para n x 1: linhas consecutivas não encostam no Telegram
    (telegram.MOSAICO_SO_HORIZONTAL).
    """

    cull: bool = True
    """Descartar, em cada peça, a geometria que cai fora dela."""

    bleed: float = 0.0
    """
    Sangria entre as peças, em % do lado.

    PADRÃO 0, e continua exposta só por honestidade. A ideia era disfarçar o
    vão entre emojis vizinhos; ela não funciona, porque o vão é fundo do chat
    e não há o que preencher. O que a sangria faz de fato é alargar o recorte
    (2% levou a escala de 209,84% para 201,57%, ou seja, zoom-out em cada peça)
    e repetir a faixa da emenda nas duas peças vizinhas. Medido em campo: 5%
    ficou bem pior que 2%, e 2% pior que 0. Só ajuda em arte de traço grosso,
    onde a repetição passa despercebida.
    """

    # --- tamanho ---------------------------------------------------------
    shrink: bool = True
    """
    Reduzir o arquivo quando passar de 64 KB.

    PADRÃO LIGADO, ao contrário da v1. Medido: o logo de teste sai com 101,8 KB
    e o bot REJEITA a partir de 64. Um padrão que entrega arquivo recusado não
    é um padrão conservador, é um padrão quebrado.
    """

    simplify: bool = True
    """
    Reduzir a geometria quando nada mais fizer o arquivo caber.

    PADRÃO LIGADO, e só entra em ação depois que o encolhimento falhou -- é o
    último recurso antes de recusar o arquivo. Existe porque o mosaico se
    esgota: num desenho cuja tinta satura a altura do quadro, dividir em mais
    peças não diminui a maior peça, só cria peças em branco. Medido num logo
    de 2,47:1: 3 peças dão 126,6 KB, 4 dão 121,4, 5 dão 126,6.

    É perda deliberada, e o programa relata quanto custou. Em arte vetorizada
    densa o detalhe descartado já não resolvia a 100px; em arte limpa de
    poucas formas, desligue com --no-simplify.
    """

    keep_outlines: bool = False
    """
    Não descartar os paths que só tem traço durante o encolhimento.

    O descarte assume que esses paths são costura de vetorização sobre áreas já
    preenchidas -- no logo de teste eram 754 de 1069 paths com 3,4% de
    diferença visual. Mas num SVG cujo desenho É feito de traço, ele apaga a
    arte inteira: medido, 1669 de 2404 formas (69%) saindo como área
    transparente.

    Foi testado se dá para distinguir os dois casos pela geometria, comparando
    as caixas dos traços com as das áreas preenchidas: dá 100% de sobreposição
    NOS DOIS CASOS. Não há como decidir automaticamente. Por isso a opção
    existe, e por isso a mensagem tem de dizer que fatia foi levada.
    """

    optimize: int = 1
    """
    Nível de otimização do JSON (0, 1, 2).

    Não espere muito: medido no logo de teste, -O 2 leva 101,8 KB para 98,8 KB.
    São 3% contra os 60% que o arredondamento de geometria entrega. Otimizador
    genérico é timido perto do volume de geometria de um logo vetorizado.
    """

    # --- lote e saída ----------------------------------------------------
    recursive: bool = True
    """Varrer subpastas da entrada."""

    flat: bool = False
    """Não preservar subpastas na saída."""

    # ------------------------------------------------------------------
    # Propriedades derivadas: a dependência entre opções mora aqui, e só aqui.
    # ------------------------------------------------------------------

    @property
    def centered(self) -> bool:
        """
        Centralizar só faz sentido junto do sanitize, que é quem enquadra em
        512x512. Sem sanitize o usuário pediu saída crua, sem padding.
        """
        return self.center and self.sanitize

    @property
    def filled(self) -> bool:
        """Preencher o quadro pressupoe centralizar."""
        return self.fill and self.centered

    @property
    def mosaico(self) -> str:
        """
        Dividir também pressupoe centralizar: é o enquadramento que da a
        moldura o aspecto da grade, e sem ele as peças sairiam retangulares em
        vez de quadradas -- que é o formato do emoji.
        """
        return self.split if self.centered else ""

    @property
    def simplificar(self) -> bool:
        """
        Simplificar pressupõe encolher.

        As duas são redução de tamanho COM PERDA, e quem desligou o
        encolhimento pediu saída crua -- receber geometria arredondada depois
        disso seria o programa contrariando o pedido pelas costas.
        """
        return self.simplify and self.shrink

    @property
    def limite_bytes(self) -> int:
        """O limite que vale para esta rodada."""
        return telegram.LIMITE_BYTES

    def validar(self) -> list:
        """
        Problemas nas opções, em português, antes de tocar em disco.

        Devolve lista vazia quando esta tudo bem.
        """
        problemas = []
        if self.optimize not in (0, 1, 2):
            problemas.append(f"optimize deve ser 0, 1 ou 2 (veio {self.optimize})")
        if not 0 <= self.fill_margin < 50:
            problemas.append(
                f"fill_margin deve ficar entre 0 e 50% (veio {self.fill_margin})")
        if not 0 <= self.bleed < 25:
            problemas.append(f"bleed deve ficar entre 0 e 25% (veio {self.bleed})")
        # `split` vazio é o padrão, então um split preenchido é sempre pedido
        # explicito -- e pedido explicito que não pode ser atendido tem de virar
        # erro, não ser descartado em silêncio pela propriedade `mosaico`.
        if self.split and not self.centered:
            problemas.append(
                "split exige centralizar (--no-center e --no-sanitize o desligam); "
                "sem enquadrar, as peças sairiam retangulares em vez de quadradas")
        # `fill` NÃO entra aqui de propósito: ele vem ligado por padrão, então
        # `fill and not centered` costuma ser só quem passou --no-center. A
        # propriedade `filled` já resolve, e reclamar seria exigir que o usuário
        # desligasse uma opção que ele nunca ligou.
        return problemas
