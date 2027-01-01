"""A janelinha que compara dois foguetes (as contas ficam em comparar.py)."""
from threading import Thread

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QDialog, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

import comparar

CORES = ("#2a78d6", "#eb6834")          # azul e laranja: separáveis por quem é daltônico
GRAFICOS = (("h", "Altitude (km)"), ("v", "Vel. relativa (m/s)"),
            ("g", "Aceleração (g)"), ("q", "Pressão din. (kPa)"))


class Comparacao(QDialog):
    """foguetes: [(nome, textos), (nome, textos)], com os campos da tela de Lançamento.

    ao_acabar é chamada quando as contas param, mesmo que a janela já tenha fechado.
    """
    def __init__(self, pai, sim, foguetes, orbita, ao_acabar):
        super().__init__(pai)
        self.nomes = [nome for nome, _ in foguetes]
        self.voos, self.maximas = [None, None], [..., ...]
        self.fechada = False
        self.setWindowTitle(f"MOONCraude: {self.nomes[0]} e {self.nomes[1]}")
        self.resize(1000, 620)
        coluna = QVBoxLayout(self)
        coluna.addWidget(QLabel(f"Os dois vão para {orbita}, cada um com a própria carga."))
        self.figura = Figure(dpi=90, facecolor="white")
        self.tela = FigureCanvasQTAgg(self.figura)
        coluna.addWidget(self.tela, 1)
        self.tabela = QTableWidget(0, 3)
        self.tabela.verticalHeader().hide()
        self.tabela.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabela.setHorizontalHeaderLabels(["", *self.nomes])
        self.tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        coluna.addWidget(self.tabela)
        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        coluna.addWidget(self.aviso)

        recados, prontos, antes = [], [], (sim.VOO, sim.NOME)
        parar = lambda: self.fechada

        def trabalhar():                # roda em outra thread: NÃO mexe na tela
            try:
                for i, (nome, textos) in enumerate(foguetes):
                    recados.append(("etapa", f"Simulando {nome}..."))
                    if parar():
                        return
                    prontos.append(comparar.voar(sim, textos))
                    recados.append(("voo", i, prontos[i]))
                for i, (nome, textos) in enumerate(foguetes):
                    recados.append(("etapa", f"Procurando a carga máxima de {nome}..."))
                    if parar():
                        return
                    recados.append(("maxima", i, comparar.carga_maxima(
                        sim, textos, prontos[i], parar)))
                recados.append(("etapa", "Carga máxima é a que chega com os tanques vazios. "
                                "Um foguete real guarda uma reserva."))
            except Exception as erro:
                recados.append(("etapa", f"Não deu para comparar: {erro}"))
            finally:
                sim.VOO, sim.NOME = antes       # a tela principal continua com o dela

        linha = Thread(target=trabalhar, daemon=True)

        def conferir():                 # roda na thread da janela
            viva = linha.is_alive()     # antes de ler: assim nenhum recado se perde
            while recados:
                self.receber(*recados.pop(0))
            if viva:
                QTimer.singleShot(150, conferir)
            else:
                ao_acabar()

        linha.start()
        conferir()

    def done(self, resultado):
        self.fechada = True             # a conta para no próximo voo
        super().done(resultado)

    def receber(self, tipo, *o_que):
        if self.fechada:
            return
        if tipo == "etapa":
            self.aviso.setText(o_que[0])
            return
        i, valor = o_que
        if tipo == "voo":
            self.voos[i] = valor
            self.desenhar()
        else:
            self.maximas[i] = valor
        self.preencher()

    def desenhar(self):
        self.figura.clear()
        eixos = self.figura.subplots(1, 4)
        for eixo, (chave, titulo) in zip(eixos, GRAFICOS):
            for nome, voo, cor in zip(self.nomes, self.voos, CORES):
                if voo:
                    eixo.plot(voo["dados"]["t"], voo["dados"][chave], color=cor, linewidth=1.8,
                              label=nome)
            eixo.set_title(titulo, fontsize=9)
            eixo.set_xlabel("s", fontsize=7, labelpad=1)
            eixo.tick_params(labelsize=7)
            eixo.grid(True, alpha=0.4)
        self.figura.legend(*eixos[0].get_legend_handles_labels(), loc="lower center", ncols=2,
                           fontsize=8, frameon=False)
        self.figura.subplots_adjust(left=0.05, right=0.985, top=0.9, bottom=0.2, wspace=0.28)
        self.tela.draw()

    def preencher(self):
        colunas = [v and comparar.linhas(v, m) for v, m in zip(self.voos, self.maximas)]
        rotulos = [nome for nome, _ in next(c for c in colunas if c)]
        self.tabela.setRowCount(len(rotulos))
        for j, nome in enumerate(rotulos):
            self.tabela.setItem(j, 0, QTableWidgetItem(nome))
            for k, coluna in enumerate(colunas, 1):
                peca = QTableWidgetItem(coluna[j][1] if coluna else "...")
                peca.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tabela.setItem(j, k, peca)
        self.tabela.resizeRowsToContents()
        self.tabela.setFixedHeight(self.tabela.horizontalHeader().height() + 4     # sem sobra
                                   + self.tabela.verticalHeader().length())
