"""
As regras do Telegram, num lugar só.

Cada constante aqui custou uma rodada de publicar e olhar no celular. Elas
moram juntas para que nenhuma volte a ser redescoberta por acidente, e cada uma
carrega a medição que a estabeleceu.
"""

from __future__ import annotations

# O bot rejeita o arquivo a partir daqui. Não é "fica lento": é recusa.
LIMITE_BYTES = 64 * 1024

# O TGS TEM de vir 512x512, mesmo sendo para custom emoji.
#
# Reescrever a precomp para 100x100 -- a medida nominal do custom emoji -- faz
# o Telegram exibir "emoji não compatível". Quem reduz para ~100px é o
# cliente. Medido em 2026-08-25, Telegram Desktop (Windows) + Android; a
# tentativa foi revertida.
CANVAS = 512

# O tamanho em que o custom emoji é de fato desenhado no meio do texto.
#
# Não é restrição do formato, é a MÉTRICA DE QUALIDADE do projeto: sempre que
# houver escolha entre fidelidade a 512 e legibilidade a 100, ganha os 100.
EMOJI_PX = 100

# Fora desta faixa o arquivo é rejeitado.
FPS_MIN, FPS_MAX = 30, 60

# Margem de conforto para avisar antes da rejeição.
#
# Medido no logo de teste: a grade de 2, 4 ou 6 peças produz peça de 62,6 KB --
# 1,4 KB do limite. Passar disso sem aviso é entregar um arquivo que o bot vai
# recusar sem explicar por que.
LIMITE_AVISO_BYTES = 60 * 1024

# Folga que o encolhimento persegue, abaixo do limite de rejeição.
#
# Parar de encolher assim que o arquivo "cabe" deixa a peça encostada nos 64 KB
# sem motivo. Medido no mosaico de 3 peças do logo: a peça do meio parava em
# 61,2 KB -- a 2,8 KB da recusa -- guardando 570 grupos de contorno que valem
# 27 KB e rendem ZERO tinta a 100px. A versão anterior do conversor descartava
# aqueles contornos por força bruta e entregava a mesma peça com 33,7 KB.
MARGEM_CONFORTO_BYTES = LIMITE_BYTES - LIMITE_AVISO_BYTES

# O mosaico só funciona em UMA LINHA: emojis vizinhos na mesma linha
# encostam, linhas consecutivas não -- o Telegram as separa pelo
# espaçamento do texto, e o vão é fundo do chat. Por consequência, só
# desenho mais largo que alto ganha tamanho com mosaico.
#
# Acima de quantas peças parar de sugerir.
MAX_PECAS_SUGERIDAS = 12

# Quando uma peça do mosaico esta desperdiçando um lugar no pacote.
#
# A medida é RELATIVA as peças irmãs, não um número absoluto de pixels. Um
# limiar absoluto reprovaria arte de traço fino, que ocupa pouca área e mesmo
# assim é o desenho inteiro -- foi o que aconteceu com o fixture
# arte-de-traco.svg quando isto era "menos de 1000 pixels opacos".
#
# Medido no logo, cuja tinta é 2,3:1: com --split 3 a peça mais fraca tem 32%
# da tinta da mais cheia (2561 contra 8041) e é legítima; com --split 5 uma
# peça fica com ZERO. A fronteira entre os dois casos é larga, e 10% cai bem
# no meio dela.
FRACAO_MIN_PECA_UTIL = 0.10
