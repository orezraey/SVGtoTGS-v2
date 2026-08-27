"""
Encolhimento: fazer o TGS caber nos 64 KB.

Duas frentes, em ordem de dano crescente -- e a ORDEM é o ponto. A v1 aplicava
as duas de uma vez sempre que o arquivo passava do limite; aqui cada uma só
entra se a anterior não bastou, porque a segunda custa desenho e a primeira
não. Medido no logo de teste: 101,8 KB -> 70,5 KB só arredondando, e -> 41,9 KB
com o descarte junto. Quando o arredondamento sozinho resolve, o descarte não
precisa acontecer.
"""

from __future__ import annotations

import gzip
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from . import simplify, telegram

# Precisão alvo da geometria, em pixels do canvas final de 512x512.
#
# Arredondar mais fino que isto só engorda o arquivo sem diferença visível --
# e lembrando que o emoji é exibido a 100px, onde 0,1 px de 512 nem existe.
ALVO_PX = 0.1

# Tolerância da redução de geometria, em pixels do tamanho de EXIBIÇÃO.
#
# 0,15 px a 100 foi calibrado medindo: na peça que motivou o passo, ela tira
# 18% dos vértices e muda 3% dos pixels. A 0,3 px o ganho sobe para 25% e o
# dano para 8% -- passa a aparecer.
TOLERANCIA_EXIBICAO_PX = 0.15

# Acima disto a redução é desfeita.
#
# Muito folgado de propósito. Quem controla a agressividade é a ESCALADA, que
# só sobe de nível quando o arquivo não coube -- este limite existe apenas para
# o caso patológico em que a redução destrói o desenho, e não para dosar
# qualidade. Foi calibrado olhando: num logo denso a 0,5 px de tolerância, 20%
# dos pixels mudam e o resultado é indistinguível do original a 100px.
DANO_MAXIMO_SIMPLIFICACAO = 0.50


@dataclass
class Encolhimento:
    """O que o encolhimento fez. Vira mensagem para o usuário."""
    antes: int = 0
    depois: int = 0
    casas: int = 0
    grupos: int = 0
    contornos_removidos: int = 0
    """Quantos grupos só-contorno saíram DE FATO do arquivo entregue."""

    contornos_testados: int = 0
    """Quantos o descarte teria levado. Difere do acima quando foi desfeito."""

    dano_visual: float | None = None
    """Fração da TINTA que o descarte custou, medida a 100px."""

    vertices_antes: int = 0
    vertices_depois: int = 0
    dano_geometria: float = 0.0
    """Fração dos pixels que a redução de geometria mudou, medida a 100px."""

    descarte_revertido: bool = False
    """
    O descarte foi medido e desfeito por custar desenho demais.

    É a jogada que a versão anterior não podia fazer: sem medir, ela só podia
    apostar sempre ou nunca. Medindo, dá para apostar e voltar atrás.
    """

    coube: bool = True
    passos: list = field(default_factory=list)

    @property
    def economia(self) -> float:
        """Fração dos bytes que saíram."""
        return (self.antes - self.depois) / self.antes if self.antes else 0.0

    @property
    def mexeu(self) -> bool:
        """
        Vale contar ao usuário o que aconteceu aqui.

        O arredondamento roda em todo arquivo, então "mexeu" não pode ser "o
        código rodou" -- senão cada fixture de 0,4 KB ganharia uma linha de
        relatório dizendo que economizou nada. Vale contar quando sobrou
        tamanho de verdade, ou quando desenho foi descartado.
        """
        return (self.contornos_removidos > 0 or self.descarte_revertido
                or self.vertices_antes > 0 or self.economia >= 0.05)

    @property
    def fatia_removida(self) -> float:
        """Que fração dos GRUPOS o descarte levou. Zero quando não descartou."""
        if not (self.contornos_removidos and self.grupos):
            return 0.0
        return self.contornos_removidos / self.grupos

    @property
    def precisa_de_mais_pecas(self) -> bool:
        """
        Não cabe, e não há mais o que cortar sem apagar desenho.

        Quando isto é verdade, a saída honesta é dividir em mais peças ou
        simplificar o desenho -- não existe ajuste de arquivo que resolva.
        """
        return not self.coube

    def mensagem(self) -> str:
        """
        O que foi feito, em português, com o dano medido junto.

        A mensagem TEM de dizer que fatia foi levada -- o descarte de contornos
        é uma aposta sobre a origem do desenho, e quando ela erra o usuário
        precisa poder ligar causa e efeito sem abrir o arquivo.

        Contagem de grupos e perda de tinta são números DIFERENTES, e a
        mensagem cita os dois porque só o par distingue os dois casos:

          me05-logo.svg     70% dos grupos removidos, 0% da tinta perdida
          arte-de-traco.svg 80% dos grupos removidos, 93% da tinta perdida

        No primeiro os contornos eram costura de vetorização por cima de áreas
        já preenchidas, e some tudo sem custo. No segundo eles ERAM o desenho.
        A contagem de grupos, que é o único número que a v1 mostrava, fica
        parecida nos dois -- ela não separa o caso bom do desastre.
        """
        if not self.mexeu:
            return ""
        texto = (f"encolhido {self.antes / 1024:.1f} -> {self.depois / 1024:.1f} KB "
                 f"({', '.join(self.passos)}")
        if self.vertices_antes:
            texto += (f" = {1 - self.vertices_depois / self.vertices_antes:.0%} "
                      f"dos vértices, {self.dano_geometria:.0%} dos pixels")
        if self.contornos_removidos:
            texto += (f", {self.contornos_removidos} grupos só-contorno "
                      f"= {self.fatia_removida:.0%} dos grupos")
            if self.dano_visual is not None:
                texto += f" e {self.dano_visual:.0%} da tinta a 100px"
        elif self.descarte_revertido:
            texto += (f", descarte de {self.contornos_testados} contornos "
                      f"DESFEITO: levaria {self.dano_visual:.0%} da tinta")
        texto += ")"
        if not self.coube:
            texto += " - AINDA acima do limite"
        return texto

    @property
    def apagou_a_arte(self) -> bool:
        """
        O descarte levou o desenho junto, e não só a costura.

        Este é o caso em que a aposta erra feio: num SVG cujo desenho É feito
        de traço, o descarte apaga tudo. Medido em campo, 1669 de 2404 formas
        saindo como área transparente. Não dá para prever pela geometria -- mas
        dá para MEDIR depois, e é o que este sinal faz.
        """
        return self.dano_visual is not None and self.dano_visual >= 0.25


# ---------------------------------------------------------------------------

def encolher(tgs: Path, limite: int = telegram.LIMITE_BYTES,
             manter_contornos: bool = False,
             tolerancia_px: float = TOLERANCIA_EXIBICAO_PX) -> Encolhimento:
    """
    Reescreve o TGS menor, escalonando só até onde precisar.

    Passo 1, o arredondamento, roda SEMPRE -- inclusive num arquivo que já
    cabe. Ele não é concessão: guardar coordenada mais fina que 0,1 px do
    canvas de 512 não muda um pixel, e o emoji ainda vai ser exibido a 100.
    Medido nas peças do logo: 31,6 -> 20,6 KB e 34,7 -> 22,8 KB, com a tinta
    indo de 2561 para 2566 pixels (antialiasing) e as cores idênticas.

    Passo 2, o descarte de contornos, entra quando o passo 1 não alcançou a
    MARGEM DE CONFORTO -- e não quando o arquivo apenas "cabe". Parar em
    "cabe" deixava a peça do meio do mosaico em 61,2 KB, a 2,8 KB da recusa,
    segurando 570 grupos de contorno que valiam 27 KB e rendiam ZERO tinta a
    100px. A versão anterior entregava aquela mesma peça com 33,7 KB.

    E o passo 2 é REVERSÍVEL: o dano é medido depois de aplicado, e se o
    descarte tiver levado o desenho junto ele é desfeito. Essa é a jogada que
    a versão anterior não podia fazer -- sem medir, ela só podia apostar
    sempre ou nunca, e apostar sempre apagava a arte de traço.
    """
    r = Encolhimento(antes=tgs.stat().st_size)
    r.depois = r.antes

    # O alvo fica abaixo do limite de rejeição: um arquivo que sobra 200 bytes
    # é um arquivo que qualquer reconversão futura empurra para fora.
    alvo = max(1, limite - telegram.MARGEM_CONFORTO_BYTES)

    with gzip.open(tgs, "rt", encoding="utf-8") as f:
        anim = json.load(f)

    # Passo 1: arredondar a geometria. Ela responde por ~60% do JSON, e a
    # precisão útil é a do canvas de 512px.
    r.casas = _casas_decimais(anim)
    _arredondar(anim, r.casas)
    r.passos.append(f"{r.casas} casa{'s' if r.casas != 1 else ''}")
    tamanho = _gravar(tgs, anim)
    r.grupos = _contar_grupos(anim)

    # Passo 2: descartar contornos de vetorização. Custa 0% do desenho
    # quando eles são costura, e é desfeito quando não são.
    if tamanho > alvo and not manter_contornos:
        # O arquivo já arredondado, guardado para poder desfazer a aposta.
        arredondado = tgs.read_bytes()
        tinta_antes = _tinta_segura(tgs)

        removidos = _descartar_contornos(anim)
        if removidos:
            r.contornos_testados = removidos
            tamanho_sem_contornos = _gravar(tgs, anim)
            tinta_depois = _tinta_segura(tgs)
            if tinta_antes:
                r.dano_visual = max(0.0, 1.0 - tinta_depois / tinta_antes)

            # Sem medida não se aposta. Descartar contorno é destrutivo, e um
            # render que falhou (tinta_antes == 0) não autoriza o palpite --
            # antes desta guarda, a falha de medição deixava `dano_visual` em
            # None, `apagou_a_arte` em False, e o descarte era MANTIDO às cegas.
            if r.dano_visual is None or r.apagou_a_arte:
                # Desfaz. Um arquivo que o bot recusa é um problema que o
                # usuário VÊ e sabe resolver; um emoji em branco que o bot
                # aceita é um problema que ele não vê -- e que só aparece
                # depois de montar o pacote e olhar no chat.
                anim = _restaurar(tgs, arredondado)
                r.descarte_revertido = True
            else:
                r.contornos_removidos = removidos
                tamanho = tamanho_sem_contornos

    # Passo 3: reduzir a geometria ao que se enxerga no tamanho de EXIBIÇÃO.
    # Vem DEPOIS do descarte porque custa mais desenho, e a ordem foi medida:
    # no logo de teste o descarte de contornos custa 0% dos pixels e leva o
    # arquivo a 36,3 KB, enquanto a redução custa 6% e para em 47,5 KB. Fazer
    # a redução primeiro dispensava o descarte e entregava o arquivo MAIOR e
    # mais danificado -- o pior dos dois mundos.
    if tamanho > alvo:
        arredondado = tgs.read_bytes()
        antes_img = _render_seguro(tgs)
        # Tolerância em unidades do shape: px de exibição -> px do canvas ->
        # unidades. 0,15 px a 100 foi calibrado medindo o dano.
        tol = (tolerancia_px * (telegram.CANVAS / telegram.EMOJI_PX)
               * 100.0 / _escala_do_canvas(anim))
        va, vd = simplify.reduzir_geometria(anim, tol)
        if vd < va:
            r.vertices_antes, r.vertices_depois = va, vd
            tamanho = _gravar(tgs, anim)
            depois_img = _render_seguro(tgs)
            dano = _diferenca(antes_img, depois_img)
            if dano > DANO_MAXIMO_SIMPLIFICACAO:
                anim = _restaurar(tgs, arredondado)
                r.vertices_antes = r.vertices_depois = 0
                tamanho = len(arredondado)
            else:
                r.dano_geometria = dano
                r.passos.append(f"{va - vd} vértices a menos")

    r.depois = tgs.stat().st_size
    r.coube = r.depois <= limite
    return r


def _restaurar(tgs: Path, guardado: bytes) -> dict:
    """
    Desfaz um passo: devolve o ARQUIVO e o dicionário ao estado guardado.

    Devolver os dois é o ponto. Restaurar só o arquivo deixava `anim` em
    memória com a mutação que acabou de ser desfeita, e o passo seguinte
    gravava esse `anim` por cima -- reaplicando em silêncio o descarte que a
    reversão tinha acabado de cancelar.
    """
    tgs.write_bytes(guardado)
    return json.loads(gzip.decompress(guardado).decode("utf-8"))


def _render_seguro(tgs: Path):
    """Renderiza a 100px para comparar. None se o render falhar."""
    try:
        from . import measure
        return measure.render(tgs, telegram.EMOJI_PX)
    except Exception:
        return None


def _diferenca(antes, depois) -> float:
    """Fração dos pixels que mudou entre duas renderizações. 0 se não deu."""
    if antes is None or depois is None:
        return 0.0
    try:
        from . import measure
        return measure.diff(depois, antes).pct_pixels
    except Exception:
        return 0.0


def _tinta_segura(tgs: Path) -> int:
    """
    Quantos pixels opacos o desenho tem a 100px. Zero se o render falhar.

    Conta TINTA, e não fração do quadro que mudou. A diferença decide o
    resultado: um desenho de traço fino ocupa pouca área, então apagá-lo por
    inteiro muda só ~7% dos pixels do quadro -- número que passaria por dano
    aceitável. Contando tinta, o mesmo caso dá 100% de perda, que é a verdade.
    Medido nos fixtures arte-de-traco.svg e me05-logo.svg.

    Medição é diagnóstico, não pré-requisito: um render que quebra não pode
    derrubar um encolhimento que funcionou.
    """
    try:
        from . import measure
        return measure.tinta(measure.render(tgs, telegram.EMOJI_PX)).pixels
    except Exception:
        return 0


def pecas_necessarias(bytes_atual: int, pecas_atual: int,
                      limite: int = telegram.LIMITE_BYTES) -> int:
    """
    Quantas peças bastariam, se nem o encolhimento alcançou.

    Estimativa deliberadamente conservadora: o peso não se divide por igual
    entre as peças -- o miolo denso do desenho cai numa delas. Por isso a conta
    arredonda para cima e ainda soma uma.
    """
    if bytes_atual <= limite:
        return pecas_atual
    return min(telegram.MAX_PECAS_SUGERIDAS,
               math.ceil(bytes_atual / limite) * pecas_atual + 1)


# ---------------------------------------------------------------------------
# Internos
# ---------------------------------------------------------------------------

def _gravar(tgs: Path, anim: dict) -> int:
    bruto = json.dumps(anim, separators=(",", ":")).encode("utf-8")
    with gzip.open(tgs, "wb", compresslevel=9) as f:
        f.write(bruto)
    return tgs.stat().st_size


def _escala_do_canvas(anim: dict) -> float:
    """
    Escala (em %) que leva as coordenadas dos shapes ao canvas final.

    Depois do sanitize a layer raiz é uma precomp cujo scale carrega o ajuste
    para 512x512, e os transforms de grupo abaixo dela são identidade. Sem
    sanitize não há precomp e a escala é 100%.
    """
    try:
        layers = anim.get("layers") or []
        if layers:
            escala = layers[0].get("ks", {}).get("s", {}).get("k")
            if isinstance(escala, list) and escala and escala[0] > 0:
                return float(escala[0])
    except Exception:
        pass
    return 100.0


def _casas_decimais(anim: dict) -> int:
    """
    Quantas casas guardar, calculadas a partir da escala DO ARQUIVO.

    Um número fixo de decimais destruiria um icone de viewBox pequeno, onde
    cada unidade de coordenada vale muitos pixels no canvas final.
    """
    escala = _escala_do_canvas(anim)
    passo = ALVO_PX * 100.0 / escala
    return max(0, round(-math.log10(passo))) if passo > 0 else 2


def _arredondar(anim: dict, casas: int) -> int:
    """
    Arredonda vértices e pontos de controle. Devolve quantos paths tocou.

    Mexe SÓ na geometria: cores no lottie são floats de 0 a 1, e arredonda-las
    junto estoura a paleta -- um gradiente vira faixas chapadas.
    """
    tocados = 0

    def visita(no):
        nonlocal tocados
        if isinstance(no, dict):
            if no.get("ty") == "sh":
                dados = no.get("ks", {}).get("k")
                for forma in ([dados] if isinstance(dados, dict) else []):
                    for campo in ("v", "i", "o"):
                        pontos = forma.get(campo)
                        if isinstance(pontos, list):
                            forma[campo] = [[round(c, casas) for c in par]
                                            for par in pontos]
                            tocados += 1
            for valor in no.values():
                visita(valor)
        elif isinstance(no, list):
            for valor in no:
                visita(valor)

    visita(anim)
    return tocados


def _contar_grupos(anim: dict) -> int:
    """Quantos grupos de forma existem. Serve para medir o peso do descarte."""
    total = 0

    def visita(no):
        nonlocal total
        if isinstance(no, dict):
            if no.get("ty") == "gr":
                total += 1
            for valor in no.values():
                visita(valor)
        elif isinstance(no, list):
            for valor in no:
                visita(valor)

    visita(anim)
    return total


def _descartar_contornos(anim: dict) -> int:
    """
    Descarta grupos que são só fio de contorno: tem stroke e nenhum fill.

    Vetorizadores automáticos emitem esses paths para costurar as bordas entre
    regiões de cor. Respondem por boa parte do arquivo e quase nada do que se
    enxerga: no logo de teste eram 754 de 1069 paths, com 3,4% de diferença
    visual.

    CUIDADO -- isto é uma APOSTA sobre a origem do desenho, e erra feio quando
    o traço não é costura e sim a arte. Num SVG cujo grupo raiz declara
    fill="none" e onde cada path só tem stroke, este passo apaga o desenho
    inteiro: medido, 1669 de 2404 formas, 69%, saindo como área transparente.

    Foi testado se dá para distinguir os dois casos pela geometria, comparando
    as caixas dos traços com as das áreas preenchidas: dá 100% de sobreposição
    NOS DOIS CASOS. Não há como decidir automaticamente. Por isso quem chama
    pode desligar (keep_outlines), e por isso a mensagem diz a fatia levada.
    """
    removidos = 0

    def eh_contorno(grupo: dict) -> bool:
        itens = grupo.get("it", [])
        return (any(i.get("ty") == "st" for i in itens)
                and not any(i.get("ty") == "fl" for i in itens))

    def filtra(lista):
        nonlocal removidos
        saida = []
        for item in lista:
            if isinstance(item, dict) and item.get("ty") == "gr":
                if eh_contorno(item):
                    removidos += 1
                    continue
                item["it"] = filtra(item.get("it", []))
            saida.append(item)
        return saida

    def visita(no):
        if isinstance(no, dict):
            for chave in ("shapes", "it"):
                if isinstance(no.get(chave), list):
                    no[chave] = filtra(no[chave])
            for valor in no.values():
                visita(valor)
        elif isinstance(no, list):
            for valor in no:
                visita(valor)

    visita(anim)
    return removidos
