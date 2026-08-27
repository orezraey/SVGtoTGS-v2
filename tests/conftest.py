"""
Infraestrutura da suite.

O erro da v1 foi validar experimento publicando no Telegram e olhando no
celular: 11 commits, 3 deles reverts, e nenhum arquivo de teste no repositório.
Cada rodada daquelas custava minutos e não deixava registro. Aqui custa
segundos e deixa.

A conversão do corpus inteiro roda UMA vez por sessão e fica em cache: são
~28 s, e repetir isso por teste tornaria a suite lenta o bastante para as
pessoas pararem de roda-la.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))

from svgtotgs import ConvertOptions, converter      # noqa: E402
from svgtotgs import errors, events                 # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# O logo real. Grande, lento, e o único caso de campo do corpus.
LOGO = "me05-logo.svg"

# Os fixtures sintéticos: um sintoma por arquivo, pequenos e rapidos.
SINTETICOS = sorted(p.name for p in FIXTURES.glob("*.svg") if p.name != LOGO)

TODOS = [LOGO] + SINTETICOS


def pytest_configure(config):
    config.addinivalue_line("markers", "lento: usa o logo real de 300 KB")


# ---------------------------------------------------------------------------
# Ambiente
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def exige_ferramentas():
    """
    Falha a suite inteira, com mensagem útil, se faltar dependência externa.

    Sem isto, a ausência do usvg apareceria como 40 testes vermelhos com
    mensagens diferentes, e ninguém leria a causa.
    """
    faltando = [f for f in errors.conferir_ambiente() if not f.ok]
    if faltando:
        pytest.exit(
            "faltam ferramentas externas:\n"
            + "\n".join(f"  {f.nome}: {f.como_instalar}" for f in faltando),
            returncode=1)


# ---------------------------------------------------------------------------
# Conversão do corpus, uma vez por sessão
# ---------------------------------------------------------------------------

# Enquadramento desligado de propósito nesta rodada. O que ela afere é
# NORMALIZAÇÃO + CONVERSÃO, e o gabarito do resvg sai encostado no canto; ligar
# fill ou center misturaria enquadramento na medida e o diff deixaria de dizer
# se a conversão preservou o desenho. Enquadramento tem testes próprios.
OPCOES_CRUAS = ConvertOptions(
    center=False, fill=False, shrink=False, split="", optimize=0)


def _colher(saida, opts) -> dict:
    """
    Converte o corpus e devolve {nome: Path do TGS}.

    Guarda a peça sempre que ela FOI ESCRITA, mesmo com status de falha. A
    distinção importa: "não converteu" e "converteu e não cabe no limite" são
    perguntas diferentes, e misturar as duas foi o que fez a primeira versão
    deste fixture derrubar os testes de fidelidade por causa de tamanho.
    """
    produzidos, sem_saida = {}, {}
    for ev in converter(FIXTURES, saida, opts):
        if ev.kind != "arquivo":
            continue
        if ev.pecas and ev.pecas[0].caminho.exists():
            produzidos[ev.nome] = ev.pecas[0].caminho
        else:
            sem_saida[ev.nome] = ev.detail
    if sem_saida:
        pytest.fail("fixtures que não produziram arquivo:\n"
                    + "\n".join(f"  {k}: {v}" for k, v in sem_saida.items()))
    return produzidos


@pytest.fixture(scope="session")
def convertidos(tmp_path_factory) -> dict:
    """
    Corpus convertido CRU -- sem enquadramento, sem encolhimento.

    É o material dos testes de fidelidade: aqui se afere normalização e
    conversão, e mais nada. O logo real sai acima de 64 KB nesta rodada, e esta
    correto que saia -- quem tem de resolver isso é o encolhimento, que tem
    testes próprios em `convertidos_padrao`.
    """
    return _colher(tmp_path_factory.mktemp("corpus-cru"), OPCOES_CRUAS)


@pytest.fixture(scope="session")
def convertidos_padrao(tmp_path_factory) -> dict:
    """
    Corpus convertido com as opções PADRÃO -- o que o usuário recebe de fato.

    É o material dos testes de regra dura: o que sai daqui tem de ser
    aceitável pelo bot do Telegram, sem exceção.
    """
    return _colher(tmp_path_factory.mktemp("corpus-padrao"), ConvertOptions())


@pytest.fixture
def converte(tmp_path):
    """
    Converte um fixture com opções a escolher. Devolve (evento, pasta).

    Para os testes que precisam variar opção -- enquadramento, mosaico,
    encolhimento -- e por isso não podem usar o cache da sessão.
    """
    # Cada chamada ganha a própria pasta. Sem isso, duas conversões do mesmo
    # fixture dentro de um teste escrevem no MESMO caminho, a segunda
    # sobrescreve a primeira, e os dois eventos passam a apontar para o mesmo
    # arquivo -- um teste A/B compararia a saída B consigo mesma e passaria ou
    # falharia por motivo nenhum.
    contador = [0]

    def _converte(nome: str, **kw):
        opts = ConvertOptions(**kw)
        contador[0] += 1
        saida = tmp_path / f"saída{contador[0]}"
        eventos = list(converter(FIXTURES / nome, saida, opts))
        arquivos = [e for e in eventos if e.kind == "arquivo"]
        assert len(arquivos) == 1, f"esperava 1 arquivo, vieram {len(arquivos)}"
        return arquivos[0], saida
    return _converte
