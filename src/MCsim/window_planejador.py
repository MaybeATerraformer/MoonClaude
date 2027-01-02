"""O modo Missão: vários lançamentos em uma linha do tempo só.

As contas estão em planejador.py. Aqui fica a tela:
    esquerda : linha do tempo (uma faixa por lançamento) e a tabela de etapas
    direita  : os campos do bloco escolhido na linha do tempo
"""
import copy
from threading import Thread

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit, QMenu,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import diario
import planejador
from foguetes import FOGUETES
from planejador import COMECOS, ETAPA, FAIXA, TIPOS, duracao
from window import (AZUL, FRACO, LARANJA, PAINEL, TEXTO, VERDE, VERMELHO, linha_de,
                    painel, pintar, rotulo)

COLUNAS = ("Nave", "Etapa", "Começa", "Dura", "Δv (m/s)", "Massa antes (t)", "Massa depois (t)",
           "Propelente (t)", "Δv que resta", "Observação")


def com_foguete(pronto, **mais):
    campos, extras, _ = FOGUETES[pronto]
    return dict(copy.deepcopy(FAIXA), foguete=pronto, campos=dict(campos),
                extras=list(extras), **mais)


def etapa(tipo, **mais):
    return dict(ETAPA, tipo=tipo, **mais)


def estagio(motor, qtd, prop, seca):
    return dict(motor=motor, qtd=qtd, prop=prop, seca=seca)


def exemplos():
    """{nome: faixas}. As massas das naves são estimativas, para dar um ponto de partida."""
    lua = COMECOS[2]
    return {
        # dois Longa Marcha 10, cada um com 27 t na rota da Lua:
        # https://en.wikipedia.org/wiki/Long_March_10
        "Missão lunar chinesa": [
            com_foguete("Proton-M", nome="Lanyue (pousador)", comeco=lua, carga="12500",
                        estagios=[estagio("s592", "1", "13", "1,5")],
                        etapas=[etapa(TIPOS[1], alt="200")]),
            com_foguete("Proton-M", nome="Mengzhou (tripulação)", comeco=lua, dia="14",
                        carga="13000", estagios=[estagio("s592", "2", "11,5", "2,5")],
                        etapas=[etapa(TIPOS[1], alt="100"),
                                etapa(TIPOS[3], alvo="Lanyue (pousador)")])],
        "Estação em órbita da Terra": [
            com_foguete("Proton-M", nome="Módulo", carga="15000",
                        estagios=[estagio("s592", "1", "4", "1")],
                        etapas=[etapa(TIPOS[0], alt="350")]),
            com_foguete("Soyuz-2.1a", nome="Soyuz", dia="2", carga="5000",
                        estagios=[estagio("s592", "1", "0,9", "1")],
                        etapas=[etapa(TIPOS[3], alvo="Módulo")])],
        "Sonda até a Lua": [
            com_foguete("Proton-M", nome="Sonda", carga="2000",
                        estagios=[estagio("rd0146", "1", "15", "2")],
                        etapas=[etapa(TIPOS[1], alt="100")])],
    }


class LinhaDoTempo(QWidget):
    """Uma faixa por lançamento, um bloco por etapa. Clicar em um bloco abre os campos dele."""
    LARGO, ALTO, VAO, TITULO = 132, 50, 26, 22

    def __init__(self, tela):
        super().__init__()
        self.tela = tela
        self.caixas = {}

    def arrumar(self):
        """Em que coluna cada bloco fica: quem acopla vem depois da outra nave."""
        faixas = self.tela.faixas
        nomes = [f["nome"] for f in faixas]
        colunas = {(i, k): k + 1 for i, f in enumerate(faixas)
                   for k in range(-1, len(f["etapas"]))}
        for _ in faixas:                        # cada volta empurra mais um nível
            for i, f in enumerate(faixas):
                for k, e in enumerate(f["etapas"]):
                    antes = colunas[i, k - 1]
                    if e["tipo"] == TIPOS[3] and e["alvo"] in nomes and e["alvo"] != f["nome"]:
                        j = nomes.index(e["alvo"])
                        antes = max(antes, colunas[j, len(faixas[j]["etapas"]) - 1])
                    colunas[i, k] = antes + 1
        passo = self.LARGO + self.VAO
        linha = self.ALTO + self.TITULO + 14
        self.caixas = {(i, k): QRectF(10 + c * passo, 6 + i * linha + self.TITULO, self.LARGO,
                                      self.ALTO) for (i, k), c in colunas.items()}
        self.setMinimumSize(int(max(x.right() for x in self.caixas.values())) + 12,
                            len(faixas) * linha + 10)
        self.update()

    def mousePressEvent(self, evento):
        for chave, caixa in self.caixas.items():
            if caixa.contains(evento.position()):
                self.tela.escolher(*chave)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        faixas = self.tela.faixas
        nomes = [f["nome"] for f in faixas]
        feitas = self.tela.por_bloco()
        fonte = p.font()
        for i, f in enumerate(faixas):
            primeira = self.caixas[i, -1]
            fonte.setBold(True)
            p.setFont(fonte)
            p.setPen(QColor(TEXTO))
            p.drawText(QPointF(primeira.x(), primeira.y() - 7), f["nome"])
            fonte.setBold(False)
            p.setFont(fonte)
            for k, e in enumerate(f["etapas"]):
                a, b = self.caixas[i, k - 1], self.caixas[i, k]
                p.setPen(QPen(QColor(FRACO), 1.5))
                p.drawLine(QPointF(a.right(), a.center().y()), QPointF(b.left(), b.center().y()))
                if e["tipo"] == TIPOS[3] and e["alvo"] in nomes and e["alvo"] != f["nome"]:
                    j = nomes.index(e["alvo"])
                    de = self.caixas[j, len(faixas[j]["etapas"]) - 1]
                    sai = QPointF(de.right(), de.center().y())
                    chega = QPointF(b.center().x(), b.top() if j < i else b.bottom())
                    curva = QPainterPath(sai)
                    curva.quadTo(QPointF(chega.x(), sai.y()), chega)
                    p.setPen(QPen(QColor(AZUL), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPath(curva)
        for (i, k), caixa in self.caixas.items():
            x = feitas.get((i, k))
            cor, fundo = (FRACO, PAINEL) if x is None or not x["feita"] else (
                (VERMELHO, "#fdeeee") if x["problema"] else (VERDE, "#eef8f1"))
            escolhido = (i, k) == self.tela.escolhido
            caneta = QPen(QColor(AZUL if escolhido else cor), 2.4 if escolhido else 1.2)
            if x is not None and not x["feita"]:
                caneta.setStyle(Qt.PenStyle.DashLine)
            p.setPen(caneta)
            p.setBrush(QColor(fundo))
            p.drawRoundedRect(caixa, 5, 5)
            p.setPen(QColor(TEXTO))
            f = faixas[i]
            titulo = f["comeco"] if k < 0 else f["etapas"][k]["tipo"]
            p.drawText(caixa.adjusted(7, 5, -4, -25), Qt.AlignmentFlag.AlignVCenter, titulo)
            p.setPen(QColor(cor if x and x["problema"] else FRACO))
            p.drawText(caixa.adjusted(7, 24, -4, -5), Qt.AlignmentFlag.AlignVCenter,
                       self.embaixo(f, k, x))

    @staticmethod
    def embaixo(f, k, x):
        if x is None:
            if k < 0:
                return f["foguete"] if f["comeco"] == COMECOS[0] else f"dia {f['dia']}"
            return ""
        if not x["feita"]:
            return "não chega aqui"
        if x["problema"]:
            return "não fecha"
        if k < 0:
            return (f["foguete"] if f["comeco"] == COMECOS[0] else
                    f"{x['antes'] / 1000:.1f} t".replace(".", ","))
        return " · ".join(t for t in (f"{x['dv']:.0f} m/s" if x["dv"] else "",
                                      duracao(x["duracao"]) if x["duracao"] else "") if t)


class TelaPlanejador(QWidget):
    def __init__(self, janela, sim, veredito):
        super().__init__()
        self.janela, self.sim, self.veredito = janela, sim, veredito
        self.motores = [*sim.MOTORES, *sim.NUCLEARES]
        self.faixas = exemplos()["Missão lunar chinesa"]
        self.escolhido = (0, -1)
        self.resultado, self.memoria, self.diario = None, {}, []
        self.velho = False                      # os campos mudaram depois da última conta
        tudo = QHBoxLayout(self)
        tudo.setContentsMargins(0, 0, 0, 0)
        esquerda = QVBoxLayout()
        tudo.addLayout(esquerda, 1)
        moldura, corpo = painel("LINHA DO TEMPO")
        esquerda.addWidget(moldura, 2)
        self.linha = LinhaDoTempo(self)
        rolagem = QScrollArea()
        rolagem.setWidget(self.linha)
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.Shape.NoFrame)
        rolagem.setStyleSheet(f"QScrollArea, QScrollArea > QWidget > QWidget {{ background: {PAINEL}; }}")
        corpo.addWidget(rolagem)
        mais = QPushButton("+ Lançamento")
        mais.clicked.connect(lambda: self.nova_faixa())
        pronto = QPushButton("Exemplos")
        menu = QMenu(pronto)
        for nome in exemplos():
            menu.addAction(nome, lambda _=False, n=nome: self.trocar(exemplos()[n]))
        pronto.setMenu(menu)
        corpo.addLayout(linha_de(mais, pronto))

        moldura, corpo = painel("ETAPAS")
        esquerda.addWidget(moldura, 3)
        self.tabela = QTableWidget(0, len(COLUNAS))
        self.tabela.setHorizontalHeaderLabels(COLUNAS)
        self.tabela.verticalHeader().hide()
        self.tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tabela.setWordWrap(True)
        self.tabela.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents)
        topo = self.tabela.horizontalHeader()
        topo.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        topo.setSectionResizeMode(len(COLUNAS) - 1, QHeaderView.ResizeMode.Stretch)
        self.tabela.cellClicked.connect(self.linha_clicada)
        corpo.addWidget(self.tabela)

        moldura, corpo = painel("BLOCO ESCOLHIDO")
        moldura.setFixedWidth(310)
        tudo.addWidget(moldura)
        self.rolagem = QScrollArea()
        self.rolagem.setWidgetResizable(True)
        self.rolagem.setFrameShape(QFrame.Shape.NoFrame)
        self.rolagem.setStyleSheet(rolagem.styleSheet())
        corpo.addWidget(self.rolagem, 1)
        self.aviso = rotulo("", fraco=True)
        self.aviso.setWordWrap(True)
        corpo.addWidget(self.aviso)
        self.botao = QPushButton("Calcular missão")
        self.botao.setObjectName("simular")
        self.botao.clicked.connect(lambda: self.calcular())
        corpo.addWidget(self.botao)
        self.linha.arrumar()
        self.montar_campos()

    # ------------------------------------------------------------------ dados
    def missao(self):
        return copy.deepcopy(self.faixas)

    def trocar(self, faixas):
        """Abre outra missão inteira (um exemplo ou a de um arquivo)."""
        self.faixas = copy.deepcopy(faixas)
        self.escolhido, self.resultado, self.diario = (0, -1), None, []
        self.tabela.setRowCount(0)
        self.veredito.setText("Clique em Calcular missão")
        pintar(self.veredito, FRACO)
        self.aviso.setText("")
        self.velho = False
        self.linha.arrumar()
        self.montar_campos()

    def por_bloco(self):
        """As contas de cada bloco. Vazio se a missão mudou depois delas."""
        if self.resultado is None or self.velho:
            return {}
        return {(x["faixa"], x["etapa"]): x for x in self.resultado["etapas"]}

    def mudou(self, arrumar=False):
        if self.resultado is not None and not self.velho:
            self.velho = True
            self.aviso.setText("A missão mudou: clique em Calcular missão.")
            pintar(self.aviso, LARANJA)
        if arrumar:
            self.linha.arrumar()
        self.linha.update()

    def escolher(self, i, k):
        self.escolhido = (i, k)
        self.linha.update()
        self.montar_campos()
        self.marcar_linha()

    def marcar_linha(self):
        """Destaca na tabela a etapa do bloco escolhido."""
        for linha, x in enumerate(self.resultado["etapas"] if self.resultado else []):
            if (x["faixa"], x["etapa"]) == self.escolhido and not self.velho:
                self.tabela.selectRow(linha)

    def linha_clicada(self, linha, _):
        if not self.velho:
            x = self.resultado["etapas"][linha]
            self.escolher(x["faixa"], x["etapa"])

    def nova_faixa(self):
        if len(self.faixas) >= planejador.MAX_FAIXAS:
            self.aviso.setText(f"O máximo é {planejador.MAX_FAIXAS} lançamentos.")
            return
        nomes = {f["nome"] for f in self.faixas}
        nome = next(f"Nave {n}" for n in range(1, 10) if f"Nave {n}" not in nomes)
        self.faixas.append(com_foguete("Proton-M", nome=nome))
        self.mudou(True)
        self.escolher(len(self.faixas) - 1, -1)

    def tirar_faixa(self, i):
        self.faixas.pop(i)
        self.mudou(True)
        self.escolher(0, -1)

    def nova_etapa(self, i, k):
        """Põe uma etapa logo depois do bloco k."""
        etapas = self.faixas[i]["etapas"]
        if len(etapas) >= planejador.MAX_ETAPAS:
            self.aviso.setText(f"O máximo é {planejador.MAX_ETAPAS} etapas por lançamento.")
            return
        etapas.insert(k + 1, dict(ETAPA))
        self.mudou(True)
        self.escolher(i, k + 1)

    def mexer_etapa(self, i, k, para):
        """para: -1 = antes, +1 = depois, 0 = tira."""
        etapas = self.faixas[i]["etapas"]
        tirada = etapas.pop(k)
        if para:
            etapas.insert(k + para, tirada)
        self.mudou(True)
        self.escolher(i, k + para if para else k - 1)

    # ------------------------------------------------------------------ campos do bloco
    def montar_campos(self):
        i, k = self.escolhido
        quadro = QWidget()
        coluna = QVBoxLayout(quadro)
        coluna.setContentsMargins(0, 0, 4, 0)
        (self._campos_do_comeco if k < 0 else self._campos_da_etapa)(coluna, i, k)
        coluna.addStretch()
        self.rolagem.setWidget(quadro)          # o anterior é apagado pelo Qt

    def _texto(self, dados, chave, largura=90, ao_mudar=None):
        campo = QLineEdit(dados[chave])
        campo.setFixedWidth(largura)

        def guardar(texto):
            dados[chave] = texto
            self.mudou()
            if ao_mudar:
                ao_mudar()
        campo.textEdited.connect(guardar)
        campo.returnPressed.connect(self.calcular)
        return campo

    def _lista(self, dados, chave, itens, refazer=True, largura=None):
        lista = QComboBox()
        lista.addItems(itens)
        lista.setCurrentText(dados[chave])
        if largura:
            lista.setFixedWidth(largura)

        def guardar(texto):
            dados[chave] = texto
            self.mudou(refazer)
            if refazer:                         # os campos dependem dele
                QTimer.singleShot(0, self.montar_campos)
        lista.textActivated.connect(guardar)
        return lista

    def _caixa(self, dados, chave, texto):
        caixa = QCheckBox(texto)
        caixa.setChecked(dados[chave])

        def guardar(marcada):
            dados[chave] = marcada
            self.mudou()
        caixa.toggled.connect(guardar)
        return caixa

    def _grade(self, coluna, pares):
        grade = QGridLayout()
        for j, (nome, peca) in enumerate(pares):
            grade.addWidget(rotulo(nome, fraco=True), j, 0)
            grade.addWidget(peca, j, 1, Qt.AlignmentFlag.AlignLeft)
        grade.setColumnStretch(1, 1)
        coluna.addLayout(grade)

    def _campos_do_comeco(self, coluna, i, _):
        f = self.faixas[i]
        antigo = [f["nome"]]

        def trocou_o_nome():                    # quem acopla nela segue apontando para ela
            for outra in self.faixas:
                for e in outra["etapas"]:
                    if e["alvo"] == antigo[0]:
                        e["alvo"] = f["nome"]
            antigo[0] = f["nome"]
        pares = [("Nave", self._texto(f, "nome", 170, trocou_o_nome)),
                 ("Começa", self._lista(f, "comeco", COMECOS)),
                 ("No dia", self._texto(f, "dia"))]
        if f["comeco"] == COMECOS[0]:
            foguete = QPushButton(f["foguete"])
            menu = QMenu(foguete)
            for nome in FOGUETES:
                menu.addAction(nome, lambda _=False, n=nome: self.trocar_foguete(f, n))
            menu.addSeparator()
            menu.addAction("O da tela Lançamento", lambda: self.trocar_foguete(f, None))
            foguete.setMenu(menu)
            pares.append(("Foguete", foguete))
        if f["comeco"] != COMECOS[2]:
            pares.append(("Altitude (km)", self._texto(f, "alt")))
        if f["comeco"] == COMECOS[1]:
            pares.append(("Inclinação (graus)", self._texto(f, "inc")))
        self._grade(coluna, pares)
        if f["comeco"] == COMECOS[0]:
            caixa = self._caixa(f, "levar", "O último estágio do foguete segue junto")
            caixa.setToolTip("O propelente que sobrou nele empurra a nave primeiro.")
            coluna.addWidget(caixa)
            coluna.addWidget(self._abrir("Abrir no modo Lançamento"))

        coluna.addWidget(rotulo("A NAVE", nome="titulo"))
        self._grade(coluna, [("Carga (kg)", self._texto(f, "carga"))])
        grade = QGridLayout()
        for c, nome in enumerate(("Motor", "Qtd", "Prop. (t)", "Seca (t)")):
            grade.addWidget(rotulo(nome, fraco=True), 0, c)
        for j, e in enumerate(f["estagios"], 1):
            grade.addWidget(self._lista(e, "motor", self.motores, False, 92), j, 0)
            for c, (chave, largura) in enumerate((("qtd", 30), ("prop", 52), ("seca", 52)), 1):
                grade.addWidget(self._texto(e, chave, largura), j, c)
            tirar = QPushButton("×")
            tirar.setFixedWidth(22)
            tirar.setToolTip("Tirar este estágio")
            tirar.setEnabled(len(f["estagios"]) > 1)
            tirar.clicked.connect(lambda _, e=e: self.mexer_estagios(f, e))
            grade.addWidget(tirar, j, 4)
        coluna.addLayout(grade)
        coluna.addWidget(rotulo("O de cima queima primeiro.", fraco=True))
        mais = QPushButton("+ Estágio")
        mais.setEnabled(len(f["estagios"]) < planejador.MAX_ESTAGIOS)
        mais.clicked.connect(lambda: self.mexer_estagios(f, None))
        depois = QPushButton("+ Etapa")
        depois.clicked.connect(lambda: self.nova_etapa(i, -1))
        tirar = QPushButton("Tirar nave")
        tirar.setEnabled(len(self.faixas) > 1)
        tirar.clicked.connect(lambda: self.tirar_faixa(i))
        coluna.addLayout(linha_de(mais, depois, tirar))

    def _campos_da_etapa(self, coluna, i, k):
        f = self.faixas[i]
        e = f["etapas"][k]
        pares = [("Etapa", self._lista(e, "tipo", TIPOS))]
        if e["tipo"] == TIPOS[0]:
            pares += [("Nova altitude (km)", self._texto(e, "alt")),
                      ("Inclinação (graus)", self._texto(e, "inc"))]
        elif e["tipo"] == TIPOS[1]:
            pares += [("Altitude na Lua (km)", self._texto(e, "alt"))]
        elif e["tipo"] == TIPOS[2]:
            pares += [("Dias", self._texto(e, "dias"))]
        else:
            outras = [x["nome"] for x in self.faixas if x is not f]
            lista = self._lista(e, "alvo", ["(escolha)", *outras])
            pares += [("Com", lista), ("Ela está à frente (graus)", self._texto(e, "fase"))]
        self._grade(coluna, pares)
        dica = {TIPOS[0]: "Na Lua, a inclinação não entra na conta.",
                TIPOS[3]: "A outra nave fica parada e vira carga desta. As duas precisam estar "
                          "em alturas diferentes, para uma alcançar a outra."}.get(e["tipo"])
        if dica:
            texto = rotulo(dica, fraco=True)
            texto.setWordWrap(True)
            coluna.addWidget(texto)
        coluna.addWidget(self._caixa(e, "soltar", "Soltar antes o estágio de baixo"))
        if e["tipo"] != TIPOS[2]:
            coluna.addWidget(self._abrir("Abrir no modo Em órbita"))
        depois = QPushButton("+ Etapa")
        depois.clicked.connect(lambda: self.nova_etapa(i, k))
        antes, para_frente, tirar = QPushButton("←"), QPushButton("→"), QPushButton("Tirar")
        antes.setEnabled(k > 0)
        para_frente.setEnabled(k < len(f["etapas"]) - 1)
        for botao, para in ((antes, -1), (para_frente, 1), (tirar, 0)):
            botao.clicked.connect(lambda _, p=para: self.mexer_etapa(i, k, p))
        for botao in (antes, para_frente):
            botao.setFixedWidth(30)
        coluna.addLayout(linha_de(depois, antes, para_frente, tirar))

    def mexer_estagios(self, f, tirar):
        if tirar is None:
            f["estagios"].append(dict(planejador.ESTAGIO))
        else:
            f["estagios"] = [e for e in f["estagios"] if e is not tirar]
        self.mudou()
        QTimer.singleShot(0, self.montar_campos)

    def trocar_foguete(self, f, nome):
        if nome:
            novo = com_foguete(nome)
            f.update({k: novo[k] for k in ("foguete", "campos", "extras")})
        else:
            m = self.janela.missao()
            f.update(foguete=self.janela.nome_do_foguete(), campos=m["lancamento"],
                     extras=m["extras"])
        self.mudou()
        QTimer.singleShot(0, self.montar_campos)

    # ------------------------------------------------------------------ abrir nas outras telas
    def _abrir(self, texto):
        botao = QPushButton(texto)
        x = self.por_bloco().get(self.escolhido)
        pronta = x is not None and x["feita"] and "estagios" in x
        # só dá para mostrar lá o que aquela tela sabe fazer
        i, k = self.escolhido
        if pronta and k >= 0:
            tipo = self.faixas[i]["etapas"][k]["tipo"]
            pronta = x["de"][0] == "Terra" and tipo != TIPOS[2]
        botao.setEnabled(pronta)
        if not pronta:
            botao.setToolTip("Calcule a missão primeiro." if x is None else
                             "As outras telas só começam em órbita da Terra.")
        botao.clicked.connect(lambda: self.abrir_bloco(i, k, x))
        return botao

    def abrir_bloco(self, i, k, x):
        f = self.faixas[i]
        if k < 0:
            campos = dict(f["campos"], perigeu=f["alt"], apogeu=f["alt"],
                          carga=f"{x['antes']:.0f}")
            self.janela.abrir_foguete(campos, f["extras"])
            return
        e, (_, alt, inc) = f["etapas"][k], x["de"]
        t = lambda v: f"{v:g}".replace(".", ",")
        m = self.janela.tela_orbita.missao()
        modelo = m["estagios"][0]
        estagios = x["estagios"][1:] if e["soltar"] else x["estagios"]
        m["estagios"] = [dict(modelo, motor=s["nome"], qtd=str(s["qtd"]), diam="", alt="",
                              cap="", un="kL", prop=f"{s['prop'] / 1000:.4f}".replace(".", ","),
                              seca=f"{s['seca'] / 1000:.4f}".replace(".", ","))
                         for s in estagios if s["prop"] > 1]
        m["escolhas"] = [0] * len(m["escolhas"])
        m["campos"]["carga"] = f"{x['carga']:.0f}"
        if e["tipo"] == TIPOS[0]:
            m["destino"] = "Órbita da Terra"
            m["campos"].update(alt1=t(alt), inc1=t(inc), alt2=e["alt"], inc2=e["inc"])
        elif e["tipo"] == TIPOS[1]:
            m["destino"] = "Lua"
            m["campos"].update(partida=t(alt), lunar=e["alt"])
        else:
            alvo = [y for y in self.resultado["etapas"]
                    if self.faixas[y["faixa"]]["nome"] == e["alvo"]][-1]
            m["destino"] = "Rendezvous"
            _, alta, inca = alvo["para"]
            m["campos"].update(minha=t(alt), minha_ap="", minha_inc=t(inc), alvo=t(alta),
                               alvo_ap="", alvo_inc=t(inca), fase=e["fase"], giro="0", espera="",
                               limite="")
            m["criterio"] = "Gastar menos"
        if not m["estagios"]:
            self.aviso.setText("A nave chega aqui sem propelente.")
            return
        self.janela.perfis.button(1).click()
        self.janela.tela_orbita.abrir_missao(m)

    # ------------------------------------------------------------------ a conta
    def calcular(self):
        if self.janela.calculando:
            self.aviso.setText("Espere a outra conta acabar.")
            return
        faixas, caixa, sim = self.missao(), {}, self.sim
        self.janela.ocupar(True)
        self.botao.setEnabled(False)
        self.velho = False
        self.resultado = None
        pintar(self.aviso, FRACO)
        recados = ["Calculando..."]
        antes = sim.VOO, sim.NOME

        def trabalhar():                        # roda em outra thread: NÃO mexe na tela
            try:
                caixa["r"] = planejador.planejar(sim, faixas, self.memoria, recados.append)
            except Exception as erro:
                caixa["erro"] = str(erro)
            finally:
                sim.VOO, sim.NOME = antes

        conta = Thread(target=trabalhar, daemon=True)
        conta.start()

        def conferir():                         # roda na thread da janela
            if conta.is_alive():
                self.aviso.setText(recados[-1])
                QTimer.singleShot(100, conferir)
                return
            self.janela.ocupar(False)
            self.botao.setEnabled(True)
            if "erro" in caixa:
                self.aviso.setText(caixa["erro"])
                pintar(self.aviso, VERMELHO)
            elif faixas != self.faixas:         # mexeram nos campos durante a conta
                self.calcular()
            else:
                self.mostrar(caixa["r"])

        conferir()

    def mostrar(self, r):
        self.resultado, self.velho = r, False
        self.aviso.setText("")
        self.veredito.setText(r["veredito"])
        pintar(self.veredito, VERDE if r["fecha"] else VERMELHO)
        t = lambda kg: f"{kg / 1000:.1f}".replace(".", ",")
        self.tabela.setRowCount(len(r["etapas"]))
        for linha, x in enumerate(r["etapas"]):
            nome = self.faixas[x["faixa"]]["nome"]
            if x["feita"]:
                textos = [nome, x["titulo"], "T+" + duracao(x["inicio"]), duracao(x["duracao"]),
                          f"{x['dv']:.0f}", t(x["antes"]), t(x["depois"]), t(x["prop"]),
                          f"{x['resta']:.0f}", x["problema"] or x["nota"]]
            else:
                textos = [nome, x["titulo"]] + [""] * 7 + [x["nota"]]
            cor = (VERMELHO if x["problema"] else FRACO if not x["feita"] else TEXTO)
            for c, texto in enumerate(textos):
                celula = QTableWidgetItem(texto)
                celula.setForeground(QColor(cor))
                if 2 <= c < len(COLUNAS) - 1:
                    celula.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                            | Qt.AlignmentFlag.AlignVCenter)
                self.tabela.setItem(linha, c, celula)
        self.diario = sorted(
            ((x["inicio"] + x["duracao"],
              diario.ALERTA if x["problema"] else diario.NORMAL,
              f"{self.faixas[x['faixa']]['nome']}: {x['titulo']}. "
              f"{x['problema'] or x['nota'] or x['onde']}") for x in r["etapas"] if x["feita"]),
            key=lambda n: n[0])
        self.janela.atualizar_diario()
        self.linha.update()
        self.montar_campos()
        self.marcar_linha()

    def tabela_csv(self):
        """As etapas como colunas, na ordem em que começam."""
        feitas = sorted((x for x in self.resultado["etapas"] if x["feita"]),
                        key=lambda x: x["inicio"])
        return dict(tempo_s=[x["inicio"] for x in feitas],
                    nave=[self.faixas[x["faixa"]]["nome"] for x in feitas],
                    etapa=[x["titulo"] for x in feitas],
                    duracao_s=[x["duracao"] for x in feitas],
                    delta_v_m_s=[x["dv"] for x in feitas],
                    massa_antes_kg=[x["antes"] for x in feitas],
                    massa_depois_kg=[x["depois"] for x in feitas],
                    propelente_kg=[x["prop"] for x in feitas],
                    delta_v_restante_m_s=[x["resta"] for x in feitas])
