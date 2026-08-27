"""
A janela: o segundo consumidor do core, e nada mais que isso.

Ela não converte nada. Monta um ConvertOptions, consome o stream de
ConvertEvent e desenha. Se aparecer decisão de conversão aqui, a fronteira
core/UI foi violada -- e foi por por essa fronteira tarde que a janela da v1
demorou tanto a existir.

O ITEM DE MAIOR VALOR É A PRÉVIA A 100 px
------------------------------------------
Custom emoji é exibido a ~100x100 px no meio do texto, e é nesse tamanho que
o resultado presta ou não presta. Na v1, descobrir isso custava publicar o
pacote no Telegram e olhar no celular -- foi esse ciclo que produziu 3 reverts
em 11 commits. Aqui a prévia desenha com o rlottie, que é a biblioteca do
próprio cliente do Telegram, e no mosaico põe as peças encostadas como elas vão
aparecer numa linha do chat.
"""

from __future__ import annotations

import queue
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, events, measure, telegram
from .errors import ErroDeConversao, conferir_ambiente
from .options import ConvertOptions
from .pipeline import converter, resolver_caminhos

# Teto da ampliação da prévia.
#
# A 100 px de verdade o desenho é pequeno demais para julgar detalhe numa tela
# de computador, então a prévia mostra as DUAS coisas: a faixa em tamanho real,
# que é a referência honesta, e uma ampliação para inspecionar. O fator real
# se ajusta a largura disponível -- um mosaico de 6 peças tem 600 px de fileira
# e não cabe ampliado por 4.
ZOOM_MAX = 4

# Largura suposta do painel de prévia antes de ele ser mapeado na tela.
LARGURA_PREVIA = 700

FUNDO_XADREZ = ("#e8e8e8", "#f8f8f8")

# Rótulo visível -> valor de ConvertOptions.split.
#
# O "não dividir" PRECISA de rótulo próprio. Na primeira versão desta janela
# ele era a string vazia, e no menu suspenso isso aparecia como uma linha em
# branco: o modo mais usado do programa -- e o padrão dele -- parecia não
# existir, e quem quisesse voltar para um emoji só não tinha o que clicar.
PECAS = (
    ("1 emoji (não dividir)", ""),
    ("Automático", "auto"),
    ("2 emojis", "2"),
    ("3 emojis", "3"),
    ("4 emojis", "4"),
    ("5 emojis", "5"),
    ("6 emojis", "6"),
)


class Janela:
    def __init__(self, raiz: tk.Tk):
        self.raiz = raiz
        raiz.title(f"SVG para custom emoji do Telegram - v{__version__}")
        raiz.minsize(940, 620)

        self.fila = queue.Queue()
        self.rodando = False
        self.resultados = {}        # nome exibido -> [Path das peças]
        self._imagens = []          # referências vivas; sem isso o Tk descarta

        self._construir()
        self._conferir_ambiente()

    # ------------------------------------------------------------------
    # Montagem
    # ------------------------------------------------------------------

    def _construir(self) -> None:
        self.raiz.columnconfigure(0, weight=0)
        self.raiz.columnconfigure(1, weight=1)
        self.raiz.rowconfigure(0, weight=1)

        esquerda = ttk.Frame(self.raiz, padding=12)
        esquerda.grid(row=0, column=0, sticky="ns")
        direita = ttk.Frame(self.raiz, padding=(0, 12, 12, 12))
        direita.grid(row=0, column=1, sticky="nsew")
        direita.rowconfigure(1, weight=1)
        direita.columnconfigure(0, weight=1)

        self._montar_entrada(esquerda)
        self._montar_opcoes(esquerda)
        self._montar_acao(esquerda)
        self._montar_previa(direita)
        self._montar_registro(direita)

    def _montar_entrada(self, pai) -> None:
        caixa = ttk.LabelFrame(pai, text="Entrada e saída", padding=8)
        caixa.pack(fill="x")

        self.entrada = tk.StringVar()
        self.saida = tk.StringVar()

        ttk.Entry(caixa, textvariable=self.entrada, width=34).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        ttk.Button(caixa, text="Pasta...", command=self._pedir_pasta).grid(
            row=1, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(caixa, text="Arquivo...", command=self._pedir_arquivo).grid(
            row=1, column=1, sticky="ew")

        ttk.Label(caixa, text="Saída (vazio = <entrada>/tgs)").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(8, 2))
        ttk.Entry(caixa, textvariable=self.saida, width=34).grid(
            row=3, column=0, columnspan=2, sticky="ew")
        ttk.Button(caixa, text="Escolher...", command=self._pedir_saida).grid(
            row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        caixa.columnconfigure(0, weight=1)
        caixa.columnconfigure(1, weight=1)

    def _montar_opcoes(self, pai) -> None:
        padrao = ConvertOptions()

        caixa = ttk.LabelFrame(pai, text="Enquadramento", padding=8)
        caixa.pack(fill="x", pady=(10, 0))
        self.fill = tk.BooleanVar(value=padrao.fill)
        ttk.Checkbutton(
            caixa, variable=self.fill,
            text="Preencher o quadro (recomendado)").pack(anchor="w")
        ttk.Label(caixa, foreground="#666", wraplength=260, justify="left",
                  text="Sem isto, no logo de teste a tinta ocupa 18% do quadro "
                       "de 100x100 e fica ilegível. Com isto, 40%.").pack(
            anchor="w", pady=(0, 6))

        self.center = tk.BooleanVar(value=padrao.center)
        ttk.Checkbutton(caixa, variable=self.center,
                        text="Centralizar").pack(anchor="w")

        caixa = ttk.LabelFrame(pai, text="Divisão em peças", padding=8)
        caixa.pack(fill="x", pady=(10, 0))
        self.pecas = tk.StringVar(value=PECAS[0][0])
        linha = ttk.Frame(caixa)
        linha.pack(fill="x")
        ttk.Label(linha, text="Sair como:").pack(side="left")
        ttk.Combobox(linha, textvariable=self.pecas, width=20,
                     values=[rotulo for rotulo, _ in PECAS],
                     state="readonly").pack(side="left", padx=6)
        ttk.Label(caixa, foreground="#666", wraplength=260, justify="left",
                  text="Um emoji só é o padrão. Dividir faz o desenho aparecer "
                       "maior, mas as peças só remontam na HORIZONTAL: linhas "
                       "consecutivas não encostam no chat.").pack(
            anchor="w", pady=(4, 0))

        caixa = ttk.LabelFrame(pai, text="Tamanho", padding=8)
        caixa.pack(fill="x", pady=(10, 0))
        self.shrink = tk.BooleanVar(value=padrao.shrink)
        ttk.Checkbutton(caixa, variable=self.shrink,
                        text="Reduzir para caber nos 64 KB").pack(anchor="w")
        self.simplify = tk.BooleanVar(value=padrao.simplify)
        ttk.Checkbutton(
            caixa, variable=self.simplify,
            text="Simplificar se não couber").pack(anchor="w")
        ttk.Label(caixa, foreground="#666", wraplength=260, justify="left",
                  text="Último recurso antes de recusar o arquivo: reduz a "
                       "geometria ao que se enxerga a 100px. O progresso diz "
                       "quanto custou.").pack(anchor="w", pady=(0, 6))

        self.keep_outlines = tk.BooleanVar(value=padrao.keep_outlines)
        ttk.Checkbutton(
            caixa, variable=self.keep_outlines,
            text="Preservar os traços").pack(anchor="w")
        ttk.Label(caixa, foreground="#666", wraplength=260, justify="left",
                  text="Marque quando o desenho FOR feito de traço: o descarte "
                       "supõe que traço solto é costura de vetorização e "
                       "apagaria a arte.").pack(anchor="w")

    def _montar_acao(self, pai) -> None:
        self.botao = ttk.Button(pai, text="Converter", command=self._converter)
        self.botao.pack(fill="x", pady=(14, 6))
        self.barra = ttk.Progressbar(pai, mode="determinate")
        self.barra.pack(fill="x")
        self.situacao = ttk.Label(pai, text="", foreground="#444")
        self.situacao.pack(anchor="w", pady=(6, 0))

    def _montar_previa(self, pai) -> None:
        caixa = ttk.LabelFrame(
            pai, text="Prévia no tamanho real de exibição (100 px)", padding=8)
        caixa.grid(row=0, column=0, sticky="ew")
        caixa.columnconfigure(1, weight=1)

        self.escolha = tk.StringVar()
        self.seletor = ttk.Combobox(caixa, textvariable=self.escolha,
                                    state="readonly", width=30)
        self.seletor.grid(row=0, column=0, sticky="w")
        self.seletor.bind("<<ComboboxSelected>>", lambda _e: self._desenhar_previa())

        self.medida = ttk.Label(caixa, text="", foreground="#666")
        self.medida.grid(row=0, column=1, sticky="w", padx=10)

        self.tela = tk.Canvas(caixa, height=100 * 3 + 60,
                              background="#ffffff", highlightthickness=0)
        self.tela.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        # A prévia acompanha a largura real do painel. Sem isto ela usaria a
        # largura suposta para sempre: a primeira prévia é desenhada logo que
        # o lote termina, quando o widget ainda pode não ter sido medido, e
        # redimensionar a janela depois não mudaria nada.
        self._zoom_atual = 0
        self.tela.bind("<Configure>", self._ao_redimensionar)

    def _montar_registro(self, pai) -> None:
        caixa = ttk.LabelFrame(pai, text="Progresso", padding=8)
        caixa.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        caixa.rowconfigure(0, weight=1)
        caixa.columnconfigure(0, weight=1)

        self.registro = tk.Text(caixa, wrap="word", height=10,
                                font=("Consolas", 9), background="#fbfbfb")
        self.registro.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(caixa, command=self.registro.yview)
        barra.grid(row=0, column=1, sticky="ns")
        self.registro.configure(yscrollcommand=barra.set, state="disabled")

        self.registro.tag_configure("ok", foreground="#1f7d72")
        self.registro.tag_configure("aviso", foreground="#a97a16")
        self.registro.tag_configure("falha", foreground="#c62f3c")
        self.registro.tag_configure("nota", foreground="#777")
        self.registro.tag_configure("sugestao", foreground="#1d3557")

    # ------------------------------------------------------------------
    # Ambiente
    # ------------------------------------------------------------------

    def _conferir_ambiente(self) -> None:
        ausentes = [f for f in conferir_ambiente() if not f.ok]
        if not ausentes:
            return
        self.botao.configure(state="disabled")
        detalhe = "\n".join(f"  {f.nome}: {f.como_instalar}" for f in ausentes)
        self._escrever(f"Faltam ferramentas externas:\n{detalhe}\n", "falha")
        messagebox.showerror("Falta instalar",
                             f"O conversor precisa de:\n\n{detalhe}")

    # ------------------------------------------------------------------
    # Escolha de caminhos
    # ------------------------------------------------------------------

    def _pedir_pasta(self) -> None:
        p = filedialog.askdirectory(title="Pasta com os SVG")
        if p:
            self.entrada.set(p)

    def _pedir_arquivo(self) -> None:
        p = filedialog.askopenfilename(title="Arquivo SVG",
                                       filetypes=[("SVG", "*.svg")])
        if p:
            self.entrada.set(p)

    def _pedir_saida(self) -> None:
        p = filedialog.askdirectory(title="Pasta de saída")
        if p:
            self.saida.set(p)

    # ------------------------------------------------------------------
    # Conversão
    # ------------------------------------------------------------------

    def _split_escolhido(self) -> str:
        """O rótulo escolhido, traduzido no valor que o core entende."""
        return dict(PECAS).get(self.pecas.get(), "")

    def _opcoes(self) -> ConvertOptions:
        """A única coisa que esta camada decide: argumento -> opção."""
        return ConvertOptions(
            center=self.center.get(),
            fill=self.fill.get(),
            split=self._split_escolhido(),
            shrink=self.shrink.get(),
            simplify=self.simplify.get(),
            keep_outlines=self.keep_outlines.get(),
        )

    def _converter(self) -> None:
        if self.rodando:
            return
        if not self.entrada.get().strip():
            messagebox.showwarning("Falta a entrada",
                                   "Escolha uma pasta ou um arquivo SVG.")
            return

        entrada, saida, erro = resolver_caminhos(
            Path(self.entrada.get().strip()), self.saida.get().strip() or None)
        if erro:
            messagebox.showerror("Entrada invalida", erro)
            return

        self.rodando = True
        self.botao.configure(state="disabled", text="Convertendo...")
        self.resultados.clear()
        self.seletor.configure(values=[])
        self.escolha.set("")
        self.tela.delete("all")
        self.medida.configure(text="")
        self._limpar_registro()

        # A conversão roda fora da thread do Tk: um lote de 200 logos levaria
        # minutos, e a janela ficaria congelada o tempo todo. O core é um
        # gerador justamente para permitir isto.
        threading.Thread(target=self._trabalhar, daemon=True,
                         args=(entrada, saida, self._opcoes())).start()
        self.raiz.after(60, self._bombear)

    def _trabalhar(self, entrada: Path, saida: Path, opts: ConvertOptions) -> None:
        try:
            for ev in converter(entrada, saida, opts):
                self.fila.put(("evento", ev))
        except ErroDeConversao as e:
            self.fila.put(("erro", str(e)))
        except Exception:                        # pragma: no cover
            self.fila.put(("erro", traceback.format_exc(limit=3)))
        finally:
            self.fila.put(("fim", None))

    def _bombear(self) -> None:
        """
        Drena a fila na thread do Tk.

        Widget de Tk só pode ser tocado da thread principal; a thread de
        trabalho por isso não desenha nada, só empilha.
        """
        try:
            while True:
                tipo, carga = self.fila.get_nowait()
                if tipo == "evento":
                    self._receber(carga)
                elif tipo == "erro":
                    self._escrever(f"ERRO: {carga}\n", "falha")
                    messagebox.showerror("Falhou", str(carga))
                elif tipo == "fim":
                    self.rodando = False
                    self.botao.configure(state="normal", text="Converter")
                    return
        except queue.Empty:
            pass
        if self.rodando:
            self.raiz.after(60, self._bombear)

    def _receber(self, ev) -> None:
        if ev.kind == "inicio":
            self.barra.configure(maximum=max(1, ev.total), value=0)
            self.situacao.configure(text=f"{ev.total} arquivo(s)")
            return

        if ev.kind == "fim":
            self.situacao.configure(
                text=f"{ev.ok} ok, {ev.falhou} falha(s) de {ev.total}")
            if self.resultados and not self.escolha.get():
                primeiro = next(iter(self.resultados))
                self.escolha.set(primeiro)
                self._desenhar_previa()
            return

        self.barra.configure(value=ev.index)
        marca = {events.OK: "ok", events.AVISO: "!", events.FALHA: "FALHA"}[ev.status]
        pecas = f" [{len(ev.pecas)} peças]" if len(ev.pecas) > 1 else ""
        self._escrever(f"[{ev.index}/{ev.total}] {marca} {ev.nome}{pecas} -> "
                       f"{ev.detail}\n", ev.status)
        for nota in ev.notas:
            self._escrever(f"        {nota}\n", "nota")
        for aviso in ev.avisos:
            self._escrever(f"      ! {aviso}\n", "aviso")
        if ev.sugestao:
            self._escrever(f"      -> {ev.sugestao}\n", "sugestao")

        if ev.pecas and ev.status != events.FALHA:
            self.resultados[ev.nome] = [p.caminho for p in ev.pecas]
            self.seletor.configure(values=list(self.resultados))

    # ------------------------------------------------------------------
    # Prévia
    # ------------------------------------------------------------------

    def _ao_redimensionar(self, _evento=None) -> None:
        """
        Redesenha só quando a ampliação de fato mudaria.

        Um arraste de redimensionamento dispara dezenas de eventos, e cada
        redesenho renderiza os TGS de novo. Comparar o fator antes de redesenhar
        transforma isso em, no máximo, um redesenho por faixa de largura.
        """
        if not self.escolha.get():
            return
        if self._zoom_para(self._largura_da_fileira()) != self._zoom_atual:
            self._desenhar_previa()

    def _largura_da_fileira(self) -> int:
        pecas = self.resultados.get(self.escolha.get()) or []
        return telegram.EMOJI_PX * max(1, len(pecas))

    def _zoom_para(self, largura_fileira: int) -> int:
        # winfo_width() devolve 1 enquanto o widget não foi mapeado -- e a
        # primeira prévia costuma ser desenhada exatamente nesse momento, logo
        # depois de o lote terminar.
        disponivel = self.tela.winfo_width()
        if disponivel <= 1:
            disponivel = LARGURA_PREVIA
        return max(1, min(ZOOM_MAX, (disponivel - 24) // max(1, largura_fileira)))

    def _desenhar_previa(self) -> None:
        """
        Desenha o resultado no tamanho em que ele vai aparecer no chat.

        As peças saem ENCOSTADAS, que é como o Telegram monta emojis vizinhos
        de uma mesma linha. Ver as emendas casarem aqui substitui o ciclo de
        publicar o pacote e olhar no celular.
        """
        pecas = self.resultados.get(self.escolha.get())
        self.tela.delete("all")
        self._imagens.clear()
        if not pecas:
            return

        from PIL import Image, ImageTk
        try:
            fileira = measure.fileira(pecas, telegram.EMOJI_PX)
        except Exception as e:
            self.medida.configure(text=f"não consegui desenhar: {e}")
            return

        # A ampliação se ajusta a largura disponível: um mosaico de 6 peças tem
        # 600 px de fileira, e ampliar tudo por um fator fixo jogaria metade da
        # prévia para fora do quadro -- inclusive a faixa em tamanho real, que
        # é a referência mais importante.
        zoom = self._zoom_para(fileira.width)
        self._zoom_atual = zoom

        real = self._sobre_xadrez(fileira)
        # NEAREST de propósito: interpolar suavizaria justamente os pixels que
        # se quer inspecionar, e a prévia passaria a mentir para melhor.
        ampliada = self._sobre_xadrez(
            fileira.resize((fileira.width * zoom, fileira.height * zoom),
                           Image.NEAREST))

        y = 16
        for img, rotulo in (
                (real, "tamanho real -- é assim que aparece no chat"),
                (ampliada, f"ampliado {zoom}x")):
            foto = ImageTk.PhotoImage(img)
            self._imagens.append(foto)           # sem a referência, o Tk descarta
            self.tela.create_text(12, y - 13, anchor="nw", text=rotulo,
                                  fill="#888", font=("Segoe UI", 8))
            self.tela.create_image(12, y, anchor="nw", image=foto)
            y += img.height + 26
        self.tela.configure(height=y)

        t = measure.tinta(fileira)
        quadros = len(pecas)
        self.medida.configure(
            text=f"tinta {t.largura}x{t.altura} px em {quadros * 100}x100  |  "
                 f"{quadros} emoji(s)  |  "
                 f"maior peça {max(p.stat().st_size for p in pecas) / 1024:.1f} KB")

    def _sobre_xadrez(self, img):
        """Xadrez atrás da transparência -- senão o vão vira branco e mente."""
        from PIL import Image
        fundo = Image.new("RGBA", img.size, FUNDO_XADREZ[1] )
        lado = 8
        for y in range(0, img.height, lado):
            for x in range(0, img.width, lado):
                if (x // lado + y // lado) % 2 == 0:
                    fundo.paste(FUNDO_XADREZ[0], (x, y, min(x + lado, img.width),
                                                  min(y + lado, img.height)))
        fundo.alpha_composite(img)
        return fundo

    # ------------------------------------------------------------------

    def _escrever(self, texto: str, tag: str = "") -> None:
        self.registro.configure(state="normal")
        self.registro.insert("end", texto, tag)
        self.registro.see("end")
        self.registro.configure(state="disabled")

    def _limpar_registro(self) -> None:
        self.registro.configure(state="normal")
        self.registro.delete("1.0", "end")
        self.registro.configure(state="disabled")


def main(argv: list | None = None) -> int:
    raiz = tk.Tk()
    try:
        raiz.call("tk", "scaling", 1.3)
    except tk.TclError:
        pass
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass

    janela = Janela(raiz)
    argv = argv if argv is not None else sys.argv[1:]
    if argv:
        janela.entrada.set(argv[0])
    raiz.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
