"""A janela do MOONCraude (Qt, com PyQt6).

Aqui só tem tela. As contas ficam em simulator.py, physics.py e analise.py.

Organização da janela:
    barra de cima : botão ••• (motores, verificação...), nome e veredito
    esquerda      : mapa, controles de play e telemetria (com os motores acesos)
    meio          : missão, eventos e gráficos
    direita       : foguete (uma seção aberta por vez) e botão Simular

Três ideias do Qt que aparecem o arquivo todo:
    widget : qualquer peça da tela (botão, campo, texto, painel...)
    layout : arruma os widgets sozinho; é ele que evita texto cortado
    sinal  : "quando isto acontecer, chame aquela função"
             (ex.: botao.clicked.connect(self.play))
"""
import html
import math
import sys
from bisect import bisect_right
from pathlib import Path
from threading import Thread
from time import perf_counter

from PyQt6.QtCore import QPointF, QRectF, QStandardPaths, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPalette, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QProgressBar, QPushButton,
    QRadioButton, QSlider, QStackedWidget, QTableWidget, QTableWidgetItem, QTextEdit, QToolButton,
    QVBoxLayout, QWidget)

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

import diario
import foguetes
import physics
from foguetes import FOGUETES
from physics import MU, OMEGA_LOCAL, RAIO

sim = None          # o módulo simulator; quem preenche é o abrir(), lá no fim

# cores: mude aqui para mudar a cara da janela inteira
FUNDO, PAINEL, BORDA = "#e9ebef", "#ffffff", "#d3d7de"
TEXTO, FRACO, AZUL = "#1f2430", "#7a8291", "#2f6fdb"
VERDE, LARANJA, VERMELHO = "#2e9e5b", "#b86e00", "#d64545"
# as chaves são os nomes que o simulator usa (sem acento): não mude as chaves
CORES_EVENTO = {"Max Q": VERMELHO, "Separacao": VERDE,
                "Corte do nucleo": "#8a4fc9", "Corte do 2o estagio": "#c2649b",
                "Corte do 3o estagio": "#2a93a8", "Corte do 4o estagio": "#a8862a",
                "Corte final": TEXTO}
# blocos fixos do foguete; os que a pessoa adiciona são e3, e4...
ESTAGIOS = (("b", "Boosters"), ("n", "Núcleo (1º estágio)"), ("s", "2º estágio"))

CAMPOS_ESTAGIO = ("motor", "qtd", "diam", "alt", "cap", "un", "prop", "seca")

# QSS é o "CSS do Qt": a aparência fica toda junta aqui
ESTILO = f"""
QMainWindow, QWidget#fundo {{ background: {FUNDO}; }}
QFrame#painel, QFrame#barra {{ background: {PAINEL}; border: 1px solid {BORDA}; }}
QLabel {{ color: {TEXTO}; }}
QLabel#fraco {{ color: {FRACO}; }}
QLabel#titulo {{ font-weight: bold; }}
QPushButton#secao {{ text-align: left; font-weight: bold; border: none;
                     background: {FUNDO}; padding: 5px 8px; }}
QPushButton#simular {{ background: {AZUL}; color: white; border: none; padding: 7px; }}
QPushButton#simular:hover {{ background: #2559b3; }}
QPushButton#simular:disabled {{ background: {BORDA}; }}
QPushButton#perfil {{ border: 1px solid {BORDA}; background: {FUNDO}; padding: 3px 10px; }}
QPushButton#perfil:checked {{ background: {AZUL}; color: white; }}
QPushButton#evento {{ border: none; background: transparent; text-align: left; padding: 0; }}
"""


# =============================================================================
# Pecinhas reaproveitadas
# =============================================================================
def rotulo(texto="", fraco=False, nome=None):
    """Um texto na tela. 'fraco' deixa cinza."""
    peca = QLabel(texto)
    if fraco or nome:
        peca.setObjectName(nome or "fraco")        # o QSS acha o widget pelo nome
    return peca


def pintar(peca, cor):
    peca.setStyleSheet(f"color: {cor};")


def painel(titulo):
    """Um cartão branco com título. Devolve (moldura, layout do conteúdo)."""
    moldura = QFrame()
    moldura.setObjectName("painel")
    coluna = QVBoxLayout(moldura)
    coluna.setContentsMargins(10, 6, 10, 8)
    coluna.setSpacing(3)
    coluna.addWidget(rotulo(titulo, nome="titulo"))
    return moldura, coluna


def linha_de(*pecas, espaco=6):
    """Coloca widgets lado a lado, encostados à esquerda."""
    linha = QHBoxLayout()
    linha.setSpacing(espaco)
    for peca in pecas:
        linha.addWidget(peca)
    linha.addStretch()                 # "mola" que empurra tudo para a esquerda
    return linha


def orbita_no_plano(r, theta, vr, vt):
    """Elementos da órbita a partir do estado: (p, e, omega).

    A órbita é a curva  raio(ang) = p / (1 + e*cos(ang - omega)), com o centro da
    Terra em um dos focos.
    """
    momento = r * vt                          # momento angular por kg
    p = momento**2 / MU
    ecos = p / r - 1                          # e*cos(anomalia verdadeira)
    esen = vr * momento / MU                  # e*sen(anomalia verdadeira)
    return p, math.hypot(ecos, esen), theta - math.atan2(esen, ecos)


# =============================================================================
# O mapa: um widget que se desenha sozinho
# =============================================================================
# No Tkinter a gente criava formas no Canvas e apagava depois. No Qt é diferente:
# o widget tem um paintEvent que pinta TUDO do zero, e update() pede uma nova
# pintura. Os pixels continuam com (0, 0) no canto de cima à esquerda.
class Mapa(QWidget):
    def __init__(self, janela):
        super().__init__()
        self.janela = janela
        self.setMinimumHeight(110)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)            # bordas suaves
        p.fillRect(self.rect(), QColor("#0f1626"))
        j, w, h = self.janela, self.width(), self.height()
        vista = j.vista()
        if vista == "foguete":
            self._foguete(p, w, h)
        elif not j.dados:
            self._texto(p, w / 2, h / 2, "Clique em Simular", centro=True)
        elif vista == "subida":
            self._subida(p, w, h)
        else:
            self._planeta(p, w, h)
        p.end()

    # ---- ajudantes de desenho ----
    def _texto(self, p, x, y, texto, cor="#8b95a8", centro=False, direita=False):
        p.setPen(QColor(cor))
        largura = p.fontMetrics().horizontalAdvance(texto)
        x -= largura / 2 if centro else largura if direita else 0
        p.drawText(QPointF(x, y + p.fontMetrics().ascent() / 2), texto)

    def _linha(self, p, pontos, cor, largura=1.0, tracejada=False):
        caneta = QPen(QColor(cor), largura)
        if tracejada:
            caneta.setStyle(Qt.PenStyle.DashLine)
        p.setPen(caneta)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(*xy) for xy in pontos]))

    def _poligono(self, p, pontos, cor, borda=None):
        p.setPen(QPen(QColor(borda)) if borda else Qt.PenStyle.NoPen)
        p.setBrush(QColor(cor))
        p.drawPolygon(QPolygonF([QPointF(*xy) for xy in pontos]))

    def _rastro(self, p, pontos):
        """Caminho já percorrido (laranja) e a bolinha do foguete."""
        if len(pontos) >= 2:
            self._linha(p, pontos, "#ffb347", 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(*pontos[-1]), 4, 4)

    # ---- as três vistas ----
    def _subida(self, p, w, h):
        """Altitude x distância. O eixo vertical é ampliado, para dar para ver."""
        d, i = self.janela.dados, self.janela.indice()
        x_max = max(max(d["x"]), 1.0)
        h_max = max(max(d["h"]), 1.0) * 1.15

        def tela(x, alt):
            return 30 + x / x_max * (w - 45), h - 25 - alt / h_max * (h - 45)

        chao = tela(0, 0)[1]
        p.fillRect(QRectF(0, chao, w, h - chao), QColor("#24573d"))
        if h_max > 100:                                        # linha de Kármán
            karman = tela(0, 100)[1]
            self._linha(p, [(30, karman), (w - 15, karman)], "#56627a", tracejada=True)
            self._texto(p, w - 18, karman - 8, "100 km", direita=True)
        self._linha(p, [tela(x, a) for x, a in zip(d["x"][::10], d["h"][::10])],
                    "#4a5672", 2)
        self._texto(p, 8, 12, f"altura ampliada | {x_max:.0f} km de distância")
        rastro = [tela(x, a) for x, a in zip(d["x"][:i + 1:5], d["h"][:i + 1:5])]
        self._rastro(p, rastro + [tela(d["x"][i], d["h"][i])])

    def _planeta(self, p, w, h):
        """Terra, subida e órbita no plano da órbita, tudo na MESMA escala."""
        j, i = self.janela, self.janela.indice()
        maior = max(j.raios)
        if j.orbita and j.orbita[1] < 1:
            maior = max(maior, j.orbita[0] / (1 - j.orbita[1]))        # apogeu
        escala = (min(w, h) / 2 - 12) / maior                          # px por m
        cx, cy = w / 2, h / 2

        def tela(r, ang):       # gira para Baikonur (ângulo 0) ficar no alto
            return cx + r * escala * math.sin(ang), cy - r * escala * math.cos(ang)

        raio = RAIO * escala
        p.setPen(QPen(QColor("#6fa8dc")))
        p.setBrush(QColor("#1d4e89"))
        p.drawEllipse(QPointF(cx, cy), raio, raio)
        self._texto(p, cx, cy, "Terra", "white", centro=True)
        if j.orbita and j.orbita[1] < 1:
            semi, e, omega = j.orbita
            angulos = [omega + math.radians(2 * k) for k in range(181)]
            self._linha(p, [tela(semi / (1 + e * math.cos(a - omega)), a)
                            for a in angulos], "#8b95a8", tracejada=True)
        self._texto(p, 8, 12, "em escala")
        rastro = [tela(r, a) for r, a in zip(j.raios[:i + 1:5], j.angulos[:i + 1:5])]
        self._rastro(p, rastro + [tela(j.raios[i], j.angulos[i])])

    def _foguete(self, p, w, h):
        """Foguete simples: boosters somem na separação, chama segue o motor."""
        j = self.janela
        voo = j.voo
        t = j.agora if j.dados else 0.0
        fase = int(j.dados["fase"][j.indice()]) if j.dados else 1
        ligados = voo.fases[fase - 1].ligados if j.dados and t > 0 else ()
        # a 1ª fase com dois ligados é a dos boosters, que são o estágio 0
        tem_booster = len(voo.fases[0].ligados) == 2
        presos = voo.presos(fase)
        juntos = tem_booster and 0 in presos
        pilha = [i for i in presos if not (tem_booster and i == 0)]      # de baixo para cima
        nucleo = 1 if tem_booster else 0
        qtd_texto = j.valor("b_qtd")
        if tem_booster and qtd_texto.isdigit() and 6 <= int(qtd_texto) <= 40:
            self._vulkan(p, w, h, int(qtd_texto), juntos, pilha, nucleo, ligados)
            return
        # mais de dois estágios: desenha menor, para caber
        a_mais = len(voo.estagios) - nucleo - 2
        u, cx, base = h / (12 + 2.1 * a_mais), w / 2, h - h / 6    # u = unidade do desenho

        def poligono(cor, *pontos):
            self._poligono(p, [(cx + px * u, base - py * u) for px, py in pontos], cor)

        def chama(x, y):
            poligono("#ffd23f", (x - 0.25, y), (x + 0.25, y), (x, y - 1.3))

        y = 0.0 if nucleo in pilha else 2.5            # sem o núcleo, flutua
        for i in pilha:
            meia, alto = (0.45, 5) if i == nucleo else (0.4, 2)
            poligono("#d9dde5" if (i - nucleo) % 2 == 0 else "#9aa3b2",
                     (-meia, y), (meia, y), (meia, y + alto), (-meia, y + alto))
            if i in ligados:
                chama(0, y)
            y += alto + 0.1
        y -= 0.1
        poligono("#ffffff", (-0.4, y), (0.4, y), (0, y + 1.2))              # ponta
        if juntos:
            for x in (-0.85, 0.85):                    # desenha 2 (um de cada lado)
                poligono("#e8833a", (x - 0.33, 0), (x + 0.33, 0), (x, 3.6))
                if 0 in ligados:
                    chama(x, 0)
        if tem_booster:
            self._texto(p, 8, 12, f"{qtd_texto} boosters" if juntos else "boosters soltos")

    def _vulkan(self, p, w, h, qtd, juntos, pilha, nucleo, ligados):
        """Silhueta do Energia-Vulkan: usada quando há 6 boosters ou mais."""
        a_mais = len(self.janela.voo.estagios) - nucleo - 2
        u, cx, base = h / (12.6 + 1.2 * a_mais), w / 2, h - h / 6

        def poligono(cor, *pontos):
            self._poligono(p, [(cx + px * u, base - py * u) for px, py in pontos],
                           cor, borda="#5b6478")

        def caixa(cor, x, meia_largura, baixo, alto):
            poligono(cor, (x - meia_largura, baixo), (x + meia_largura, baixo),
                     (x + meia_largura, alto), (x - meia_largura, alto))

        def chama(x, y):
            poligono("#ffd23f", (x - 0.18, y), (x + 0.18, y), (x, y - 1.2))

        def booster(angulo):
            x = 0.95 * math.sin(angulo)               # posição vista de frente
            cor = "#e4e7ee" if math.cos(angulo) > 0.3 else "#aab1bf"   # sombra atrás
            if 0 in ligados:
                chama(x, 0)
            caixa(cor, x, 0.2, 0, 4.4)
            poligono(cor, (x - 0.2, 4.4), (x + 0.2, 4.4), (x, 5.1))    # ponta
            caixa("#5b6478", x, 0.2, 1.0, 1.15)                        # anel

        # os boosters ficam em um círculo em volta do núcleo
        angulos = sorted((2 * math.pi * k / qtd for k in range(qtd)), key=math.cos)
        if juntos:
            for a in angulos:                         # primeiro os de trás
                if math.cos(a) < 0:
                    booster(a)
        if nucleo in pilha:
            if nucleo in ligados:
                chama(-0.25, 0)
                chama(0.25, 0)
            caixa("#f4f5f8", 0, 0.55, 0, 6.2)                          # núcleo
        if juntos:
            for a in angulos:
                if math.cos(a) >= 0:
                    booster(a)

        y = 6.2 if nucleo in pilha else 2.5           # o topo desce sem o núcleo
        for i in pilha:
            if i == nucleo:
                continue
            if i in ligados:
                chama(0, y)
            caixa("#2b303b", 0, 0.55, y, y + 0.35)                     # faixa preta
            caixa("#f4f5f8", 0, 0.55, y + 0.35, y + 1.2)               # estágio de cima
            y += 1.2
        y -= 1.2
        caixa("#2b303b", 0, 0.55, y + 1.2, y + 1.5)
        caixa("#ffffff", 0, 0.65, y + 1.5, y + 2.9)                    # coifa
        poligono("#ffffff", (-0.65, y + 2.9), (0.65, y + 2.9), (0.12, y + 3.7),
                 (-0.12, y + 3.7))
        caixa("#d64545", 0, 0.12, y + 3.7, y + 3.85)                   # ponteira
        self._texto(p, 8, 12, f"{qtd} boosters" if juntos else "boosters soltos")


class Celula(QTableWidgetItem):
    """Célula da tabela de motores que ordena certo: números, textos e "--"."""

    def __init__(self, valor):
        super().__init__(str(valor))
        if isinstance(valor, (int, float)):
            self.chave = (0, valor, "")
        else:
            self.chave = (2 if valor == "--" else 1, 0, str(valor))

    def __lt__(self, outra):                 # o Qt usa o "<" para ordenar
        return self.chave < outra.chave


# =============================================================================
# A janela principal
# =============================================================================
class Janela(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MOONCraude")
        self.resize(1340, 690)

        # ---- estado do voo mostrado ----
        self.campos = {}           # nome -> widget (o papel das StringVar do Tk)
        self.dados = None          # None = nada simulado ainda
        self.marcos = []           # [(nome, instante)]
        self.relatorio = ""
        self.voo = sim.VOO
        self.agora = 0.0
        self.curvas, self.fundo = [], None
        self.linhas_evento = []
        self.calculando = False
        self.janelinhas = []       # guarda as janelas extras para não sumirem

        # relógio do Play: a cada 50 ms chama self.passo
        self.relogio = QTimer(self)
        self.relogio.setInterval(50)
        self.relogio.timeout.connect(self.passo)

        centro = QWidget()
        centro.setObjectName("fundo")
        self.setCentralWidget(centro)
        tudo = QVBoxLayout(centro)
        tudo.setContentsMargins(6, 0, 6, 6)
        tudo.addWidget(self._barra_de_cima())
        # duas "paginas" empilhadas: so uma aparece por vez
        self.paginas = QStackedWidget()
        tudo.addWidget(self.paginas, 1)
        lancamento = QWidget()
        self.paginas.addWidget(lancamento)
        grade = QHBoxLayout(lancamento)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.addLayout(self._coluna_mapa(), 3)        # 3 e 4 = proporção da largura
        grade.addLayout(self._coluna_missao(), 4)
        grade.addWidget(self._coluna_foguete())        # largura fixa

        from window_orbit import TelaOrbita    # aqui dentro: ela importa este arquivo
        self.tela_orbita = TelaOrbita(sim, self.veredito_orbita)
        self.paginas.addWidget(self.tela_orbita)

        from window_manual import TelaManual          # rendezvous pilotado
        self.tela_manual = TelaManual(self.veredito_manual)
        self.paginas.addWidget(self.tela_manual)

        from window_planejador import TelaPlanejador  # vários lançamentos em uma missão só
        self.tela_missao = TelaPlanejador(self, sim, self.veredito_missao)
        self.paginas.addWidget(self.tela_missao)

        self.diario_lancamento = []
        self.tabela_diario, self.diario_mostrado = None, None
        self.pasta = QStandardPaths.writableLocation(          # a ultima pasta usada
            QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
        self.tela_orbita.ao_mudar = self.tela_manual.ao_mudar = self.atualizar_diario

        # valores iniciais (Soyuz) e, só depois, os sinais de "campo mudou"
        padroes = dict(sim.SOYUZ, perigeu="200", apogeu="200", carga="7200",
                       tripulado="0", limite_g="8", maxq="0", maxq_kpa="", maxq_pot="72",
                       limite_t="")
        for chave, valor in padroes.items():
            self.definir(chave, valor)
        for peca in self.campos.values():
            self._ouvir(peca)
        for pref, _ in ESTAGIOS:
            self.atualizar_leitura(pref)
        self.missao_inicial = self.missao()     # completa arquivos com campo faltando

    # ------------------------------------------------------------------ campos
    def valor(self, chave):
        """Texto de um campo, qualquer que seja o tipo de widget."""
        peca = self.campos[chave]
        if isinstance(peca, QCheckBox):
            return "1" if peca.isChecked() else "0"
        if isinstance(peca, QComboBox):
            return peca.currentText()
        return peca.text()

    def definir(self, chave, valor):
        peca = self.campos[chave]
        if isinstance(peca, QCheckBox):
            peca.setChecked(valor == "1")
        elif isinstance(peca, QComboBox):
            peca.setCurrentText(valor)
        else:
            peca.setText(valor)

    def entrada(self, chave, largura):
        campo = QLineEdit()
        campo.setFixedWidth(largura)
        self.campos[chave] = campo
        return campo

    # ------------------------------------------------------------------ topo
    def _barra_de_cima(self):
        barra = QFrame()
        barra.setObjectName("barra")
        linha = QHBoxLayout(barra)
        linha.setContentsMargins(8, 3, 10, 3)

        pontos = QToolButton()
        pontos.setText("•••")
        pontos.setAutoRaise(True)
        pontos.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        pontos.setStyleSheet("QToolButton::menu-indicator { image: none; }"
                             "QToolButton { font-size: 14pt; font-weight: bold; }")
        menu = QMenu(pontos)
        self.acao_abrir = menu.addAction("Abrir missão...", self.abrir_missao)
        menu.addAction("Salvar missão...", self.salvar_missao)
        menu.addSeparator()
        menu.addAction("Pilotar um rendezvous", lambda: self.perfis.button(2).click())
        menu.addAction("Motores da PySpace", self.janela_motores)
        menu.addAction("Verificação do voo", self.janela_verificacao)
        menu.addAction("Sobre o modelo", self.janela_sobre)
        menu.addSeparator()
        prontos = menu.addMenu("Foguetes prontos")
        for nome in FOGUETES:
            prontos.addAction(nome, lambda _=False, n=nome: self.foguete_pronto(n))
        self.acao_prontos = prontos.menuAction()
        pontos.setMenu(menu)
        linha.addWidget(pontos)

        nome = rotulo("MOONCraude", nome="titulo")
        nome.setStyleSheet("font-size: 13pt;")
        linha.addWidget(nome)

        # seletor do perfil de missao
        self.perfis = QButtonGroup(self)
        for i, texto in enumerate(("Lançamento", "Em órbita", "Pilotar", "Missão")):
            botao = QPushButton(texto)
            botao.setObjectName("perfil")
            botao.setCheckable(True)                   # fica "afundado" quando ativo
            botao.setChecked(i == 0)
            self.perfis.addButton(botao, i)
            linha.addWidget(botao)
            botao.setVisible(i != 2)                   # o Pilotar se abre pelo menu
        self.perfis.idClicked.connect(self.trocar_perfil)
        # valem para o modo que estiver aberto
        for texto, acao in (("Diário", self.janela_do_diario),
                            ("Salvar voo (CSV)", self.salvar_voo)):
            botao = QPushButton(texto)
            botao.clicked.connect(lambda _, a=acao: a())
            linha.addWidget(botao)

        self.veredito = rotulo("Monte o foguete e clique em Simular", fraco=True)
        self.veredito.setWordWrap(True)
        self.veredito.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        linha.addWidget(self.veredito, 1)
        self.veredito_orbita = rotulo("Defina as órbitas e clique em Calcular", fraco=True)
        self.veredito_orbita.setWordWrap(True)
        self.veredito_orbita.setAlignment(self.veredito.alignment())
        self.veredito_orbita.hide()
        linha.addWidget(self.veredito_orbita, 1)
        self.veredito_missao = rotulo("Clique em Calcular missão", fraco=True)
        self.veredito_missao.setWordWrap(True)
        self.veredito_missao.setAlignment(self.veredito.alignment())
        self.veredito_missao.hide()
        linha.addWidget(self.veredito_missao, 1)
        self.veredito_manual = rotulo("", fraco=True)
        self.veredito_manual.setAlignment(self.veredito.alignment())
        self.veredito_manual.hide()
        linha.addWidget(self.veredito_manual, 1)
        return barra

    def trocar_perfil(self, numero):
        """0 = lancamento, 1 = em orbita, 2 = pilotar, 3 = missao."""
        self.parar()
        self.tela_orbita.parar()
        self.tela_manual.parar()
        self.paginas.setCurrentIndex(numero)
        self.veredito.setVisible(numero == 0)
        self.veredito_orbita.setVisible(numero == 1)
        self.veredito_manual.setVisible(numero == 2)
        self.veredito_missao.setVisible(numero == 3)
        if numero == 2:
            self.tela_manual.setFocus()            # para as setas funcionarem
        self.atualizar_diario()

    # ------------------------------------------------------------------ esquerda
    def _coluna_mapa(self):
        coluna = QVBoxLayout()

        moldura, corpo = painel("MAPA")
        coluna.addWidget(moldura, 1)
        self.vistas = QButtonGroup(self)
        botoes = []
        for i, (texto, valor) in enumerate((("Foguete", "foguete"), ("Subida", "subida"),
                                            ("Planeta", "planeta"))):
            botao = QRadioButton(texto)
            botao.setProperty("vista", valor)
            botao.setChecked(i == 0)
            botao.clicked.connect(lambda: self.mapa.update())
            self.vistas.addButton(botao)
            botoes.append(botao)
        corpo.addLayout(linha_de(*botoes, espaco=10))

        self.mapa = Mapa(self)
        corpo.addWidget(self.mapa, 1)

        # o QSlider só trabalha com inteiros: usamos décimos de segundo
        self.barra_tempo = QSlider(Qt.Orientation.Horizontal)
        self.barra_tempo.valueChanged.connect(lambda v: self.ir_para(v / 10))
        corpo.addWidget(self.barra_tempo)

        controles = QHBoxLayout()
        controles.setSpacing(2)
        def botao(texto, acao, largura=34):
            peca = QPushButton(texto)
            peca.setFixedWidth(largura)
            peca.clicked.connect(lambda: acao())
            controles.addWidget(peca)
            return peca
        botao("|<", lambda: self.ir_para(0))
        botao("<<", lambda: self.ir_para(self.agora - 10))
        self.botao_play = botao("Play", self.play, 64)
        botao(">>", lambda: self.ir_para(self.agora + 10))
        botao(">|", lambda: self.ir_para(math.inf))
        controles.addStretch()
        self.velocidade = QComboBox()
        self.velocidade.addItems(["1x", "5x", "20x", "60x", "200x", "1000x"])
        self.velocidade.setCurrentText("5x")
        controles.addWidget(self.velocidade)
        corpo.addLayout(controles)

        moldura, corpo = painel("TELEMETRIA")
        coluna.addWidget(moldura)
        tabela = QGridLayout()
        tabela.setVerticalSpacing(0)
        corpo.addLayout(tabela)
        fixa = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)   # números alinhados
        self.telemetria = {}
        nomes = (("t", "Tempo"), ("h", "Altitude"), ("vi", "Vel. inercial"),
                 ("v", "Vel. relativa ao ar"), ("gama", "Inclinação (rel. ao ar)"),
                 ("g", "Aceleração"), ("q", "Pressão dinâmica"), ("m", "Massa"),
                 ("twr", "TWR"), ("x", "Distância no chão"), ("orb", "Órbita agora"))
        for linha, (chave, nome) in enumerate(nomes):
            tabela.addWidget(rotulo(nome, fraco=True), linha, 0)
            numero = rotulo("--")
            numero.setFont(fixa)
            tabela.addWidget(numero, linha, 1, Qt.AlignmentFlag.AlignRight)
            self.telemetria[chave] = numero

        # motores queimando agora (antes ficava apertado no painel da missão)
        self.motores_acesos = rotulo("")
        self.motores_acesos.setWordWrap(True)
        corpo.addWidget(self.motores_acesos)
        return coluna

    # ------------------------------------------------------------------ meio
    def _coluna_missao(self):
        coluna = QVBoxLayout()

        moldura, corpo = painel("MISSÃO  (Baikonur, 51,6 graus)")
        coluna.addWidget(moldura)
        campos = QGridLayout()
        for i, (chave, nome) in enumerate((("perigeu", "Perigeu (km)"),
                                           ("apogeu", "Apogeu (km)"),
                                           ("carga", "Carga (kg)"))):
            campos.addWidget(rotulo(nome, fraco=True), 0, i)
            campos.addWidget(self.entrada(chave, 95), 1, i)
        # limite de tempo, em minutos (vazio = ate 1 min depois do corte final)
        campos.addWidget(rotulo("Simular até (min)", fraco=True), 0, 3)
        campos.addWidget(self.entrada("limite_t", 95), 1, 3)
        campos.setColumnStretch(4, 1)                  # sobra vai para a direita
        corpo.addLayout(campos)

        # perfil de aceleração: "Tripulado" só preenche o teto, que dá para editar
        tripulado = self.campos["tripulado"] = QCheckBox("Tripulado")
        tripulado.clicked.connect(
            lambda marcado: self.definir("limite_g", "3" if marcado else "8"))
        corpo.addLayout(linha_de(tripulado, rotulo("G max", fraco=True),
                                 self.entrada("limite_g", 42)))
        maxq = self.campos["maxq"] = QCheckBox("Reduzir no Max Q")
        corpo.addLayout(linha_de(maxq, rotulo("kPa (vazio = auto)", fraco=True),
                                 self.entrada("maxq_kpa", 42), rotulo("%", fraco=True),
                                 self.entrada("maxq_pot", 42)))

        self.lista_eventos = QGridLayout()
        self.lista_eventos.setHorizontalSpacing(18)
        self.lista_eventos.setColumnStretch(2, 1)
        corpo.addLayout(self.lista_eventos)

        moldura, corpo = painel("GRÁFICOS")
        coluna.addWidget(moldura, 1)
        self.figura = Figure(dpi=90, facecolor=PAINEL)
        self.tela_graficos = FigureCanvasQTAgg(self.figura)
        self.tela_graficos.setMinimumHeight(220)
        self.tela_graficos.mpl_connect("draw_event", self._guardar_fundo)
        corpo.addWidget(self.tela_graficos, 1)
        return coluna

    # ------------------------------------------------------------------ direita
    def _coluna_foguete(self):
        moldura, corpo = painel("FOGUETE")
        moldura.setFixedWidth(300)

        self.secoes, self.leituras = {}, {}
        self.pilha = QVBoxLayout()
        corpo.addLayout(self.pilha)
        for pref, titulo in ESTAGIOS:
            self._criar_secao(pref, titulo)
        self.abrir_secao("b")
        self.botao_mais = QPushButton("+ Adicionar estágio")
        self.botao_mais.clicked.connect(lambda: self.adicionar_estagio())
        self.botao_menos = QPushButton("Remover o último")
        self.botao_menos.clicked.connect(lambda: self.remover_estagio())
        self.botao_menos.setEnabled(False)          # dois estágios é o mínimo
        corpo.addLayout(linha_de(self.botao_mais, self.botao_menos))

        corpo.addStretch()                             # empurra o resto para baixo
        self.aviso = rotulo("", fraco=True)
        self.aviso.setWordWrap(True)
        corpo.addWidget(self.aviso)
        self.progresso = QProgressBar()
        self.progresso.setRange(0, 0)                  # 0 a 0 = barra "indo e vindo"
        self.progresso.setTextVisible(False)
        self.progresso.hide()
        corpo.addWidget(self.progresso)
        self.botao_simular = QPushButton("Simular")
        self.botao_simular.setObjectName("simular")
        self.botao_simular.clicked.connect(lambda: self.confirmar())
        corpo.addWidget(self.botao_simular)
        self.botao_comparar = QPushButton("Comparar com...")
        menu = QMenu(self.botao_comparar)
        for nome in FOGUETES:
            menu.addAction(nome, lambda _=False, n=nome: self.comparar_com(n))
        menu.addSeparator()
        menu.addAction("Missão salva...", lambda: self.comparar_com())
        self.botao_comparar.setMenu(menu)
        corpo.addWidget(self.botao_comparar)
        return moldura

    def _criar_secao(self, pref, titulo):
        cabecalho = QPushButton()
        cabecalho.setObjectName("secao")
        cabecalho.clicked.connect(lambda _, p=pref: self.abrir_secao(p))
        conteudo = self._campos_do_estagio(pref)
        self.pilha.addWidget(cabecalho)
        self.pilha.addWidget(conteudo)
        self.secoes[pref] = (titulo, cabecalho, conteudo)

    def partes(self):
        """(prefixo dos campos, nome) de cada bloco do foguete, de baixo para cima."""
        return [(pref, titulo) for pref, (titulo, _, _) in self.secoes.items()]

    def extras(self):
        """O que está digitado nos estágios além do 2º."""
        return [{k: self.valor(f"{p}_{k}") for k in CAMPOS_ESTAGIO}
                for p, _ in self.partes()[len(ESTAGIOS):]]

    def adicionar_estagio(self, textos=None):
        """Põe mais um estágio no topo. Sem textos, copia o que estava lá."""
        anterior = self.partes()[-1][0]
        textos = textos or {k: self.valor(f"{anterior}_{k}") for k in CAMPOS_ESTAGIO}
        numero = len(self.secoes)                   # os boosters não contam
        pref = f"e{numero}"
        self._criar_secao(pref, f"{numero}º estágio")
        for k, valor in textos.items():
            self.definir(f"{pref}_{k}", valor)
            self._ouvir(self.campos[f"{pref}_{k}"])
        self.abrir_secao(pref)
        self._estagios_mudaram()

    def remover_estagio(self):
        pref = self.partes()[-1][0]
        _, cabecalho, conteudo = self.secoes.pop(pref)
        del self.leituras[pref]
        for k in CAMPOS_ESTAGIO:
            del self.campos[f"{pref}_{k}"]
        for peca in (cabecalho, conteudo):
            self.pilha.removeWidget(peca)
            peca.hide()
            peca.deleteLater()
        self.abrir_secao(self.partes()[-1][0])
        self._estagios_mudaram()

    def trocar_extras(self, lista):
        """Deixa os estágios além do 2º iguais aos da lista de textos."""
        while len(self.secoes) > len(ESTAGIOS):
            self.remover_estagio()
        for textos in lista:
            self.adicionar_estagio(textos)

    def _estagios_mudaram(self):
        em_linha = len(self.secoes) - 1
        self.botao_mais.setEnabled(em_linha < sim.MAX_EM_LINHA)
        self.botao_menos.setEnabled(em_linha > 2)
        self.campos_mudaram()

    def _ouvir(self, peca):
        """Avisa quando o campo mudar."""
        sinal = (peca.textChanged if isinstance(peca, QLineEdit) else
                 peca.currentTextChanged if isinstance(peca, QComboBox) else peca.toggled)
        sinal.connect(self.campos_mudaram)

    def _campos_do_estagio(self, pref):
        quadro = QWidget()
        grade = QGridLayout(quadro)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.setVerticalSpacing(2)
        linhas = (("motor", "Motor"), ("qtd", "Quantidade"), ("diam", "Diâmetro (m)"),
                  ("alt", "Altura tanques (m)"), ("cap", "ou Capacidade"),
                  ("prop", "ou Propelente (t)"), ("seca", "Massa seca (t)"))
        for i, (sufixo, nome) in enumerate(linhas):
            grade.addWidget(rotulo(nome, fraco=True), i, 0)
            chave = f"{pref}_{sufixo}"
            if sufixo == "motor":
                campo = self.campos[chave] = QComboBox()
                campo.addItems(list(sim.MOTORES))
                campo.setFixedWidth(130)
            elif sufixo == "cap":
                campo = QWidget()
                dupla = QHBoxLayout(campo)
                dupla.setContentsMargins(0, 0, 0, 0)
                dupla.setSpacing(2)
                dupla.addWidget(self.entrada(chave, 72))
                unidade = self.campos[f"{pref}_un"] = QComboBox()
                unidade.addItems(list(sim.UNIDADES))
                dupla.addWidget(unidade)
            else:
                campo = self.entrada(chave, 130)
            grade.addWidget(campo, i, 1, Qt.AlignmentFlag.AlignLeft)
        leitura = rotulo("", fraco=True)
        leitura.setWordWrap(True)
        leitura.setStyleSheet("font-size: 8pt;")
        grade.addWidget(leitura, len(linhas), 0, 1, 2)     # ocupa as 2 colunas
        self.leituras[pref] = leitura
        return quadro

    def abrir_secao(self, aberta):
        """Abre uma seção e fecha as outras (senão não cabe na tela)."""
        for pref, (titulo, cabecalho, conteudo) in self.secoes.items():
            cabecalho.setText(("[-] " if pref == aberta else "[+] ") + titulo)
            conteudo.setVisible(pref == aberta)

    def atualizar_leitura(self, pref):
        campos = {k: self.valor(f"{pref}_{k}")
                  for k in ("motor", "diam", "alt", "cap", "un")}
        self.leituras[pref].setText(sim.texto_do_tanque(campos))

    def campos_mudaram(self, *_):
        for pref, _nome in self.partes():
            self.atualizar_leitura(pref)
        if self.vista() == "foguete":
            self.mapa.update()
        if self.dados and not self.calculando:
            self.avisar("Campos mudaram: clique em Simular.", LARANJA)

    def avisar(self, texto, cor=FRACO):
        self.aviso.setText(texto)
        pintar(self.aviso, cor)

    def foguete_pronto(self, nome):
        """Preenche a tela de Lançamento com um dos foguetes de foguetes.py."""
        campos, extras, nota = FOGUETES[nome]
        self.perfis.button(0).click()
        self.preencher_foguete(campos, extras)
        self.avisar(f"{nota} Clique em Simular.")

    def preencher_foguete(self, campos, extras):
        for chave, valor in campos.items():
            self.definir(chave, valor)
        self.trocar_extras(extras)

    def abrir_foguete(self, campos, extras):
        """O modo Missão manda para cá um dos lançamentos dele."""
        self.perfis.button(0).click()
        self.preencher_foguete(campos, extras)
        self.confirmar()

    def nome_do_foguete(self):
        """O nome do foguete que está na tela de Lançamento."""
        return foguetes.nome_de({k: self.valor(k) for k in self.campos}) or "Foguete da tela"

    # ------------------------------------------------------------------ simular
    def ler_lancamento(self):
        """Os campos da tela, conferidos: (textos, missão). ValueError se algo não serve."""
        textos = {k: self.valor(k) for k in self.campos}
        textos.update(inicio="0", fim="")           # o tempo agora é pela barra
        minutos = textos["limite_t"].strip().replace(",", ".")
        if minutos:                                  # o simulator usa segundos
            try:
                valor = float(minutos)
            except ValueError:
                valor = 0
            if not 1 <= valor <= 360:
                raise ValueError("Simular até: use de 1 a 360 minutos.")
            textos["fim"] = str(valor * 60)
        missao = sim.ler_campos(textos)
        sim.montar_foguete(textos, missao[2])
        for chave in ("limite_g", "maxq_kpa", "maxq_pot"):
            if chave == "maxq_kpa" and not textos[chave].strip():
                continue                    # vazio = automatico
            valor = float(textos[chave].replace(",", "."))
            if not 0 < valor <= 100:
                raise ValueError("G max, kPa e %: use números de 1 a 100.")
        return textos, missao

    def ocupar(self, ocupado):
        """Enquanto uma conta usa o simulator, nada mais pode montar outro foguete nele."""
        self.calculando = ocupado
        for peca in (self.botao_simular, self.botao_comparar, self.acao_prontos,
                     self.acao_abrir):
            peca.setEnabled(not ocupado)

    def confirmar(self):
        """Valida os campos e faz a conta em paralelo, sem congelar a janela."""
        try:
            textos, missao = self.ler_lancamento()
        except ValueError as erro:
            self.avisar(str(erro), VERMELHO)
            return
        self.parar()
        self.ocupar(True)
        self.avisar("Calculando a trajetória...")
        self.progresso.show()
        caixa = {}

        def trabalhar():               # roda em outra thread: NÃO mexe na tela
            try:
                caixa["resultado"] = sim.calcular_missao(textos, missao)
            except ImportError:
                caixa["erro"] = "Sem o SciPy não dá para ajustar a guiagem."
            except Exception as erro:       # mostra na janela em vez de travar
                caixa["erro"] = f"Erro na simulação: {erro}"

        conta = Thread(target=trabalhar, daemon=True)
        conta.start()

        def conferir():                # roda na thread da janela, de 150 em 150 ms
            if conta.is_alive():
                QTimer.singleShot(150, conferir)
                return
            self.ocupar(False)
            self.progresso.hide()
            if "resultado" in caixa:
                self.mostrar(*caixa["resultado"])
            else:
                self.avisar(caixa.get("erro", "A conta parou."), VERMELHO)

        conferir()

    def mostrar(self, dados, marcos, titulo, cor, texto, notas):
        """Coloca um voo novo na tela."""
        self.dados, self.relatorio, self.voo = dados, texto, sim.VOO
        # guarda as quantidades deste voo (os campos podem mudar depois)
        # cada estágio do voo, de baixo para cima: (quantos motores, nome)
        partes = self.partes()
        if len(self.voo.fases[0].ligados) == 1:         # voou sem boosters
            partes = partes[1:]
        self.nomes_voo = [(self.valor(f"{p}_qtd"), nome.split(" (")[0]) for p, nome in partes]
        # a cor de cada evento agora vem de CORES_EVENTO (igual na legenda)
        self.marcos = sorted(((n, t) for n, t, _ in marcos), key=lambda m: m[1])
        cor = {"green": VERDE, "darkorange": LARANJA, "red": VERMELHO}[cor]
        self.veredito.setText(titulo)
        pintar(self.veredito, cor)
        self.avisar("")

        # trajetória no plano da órbita (theta não é gravado, mas sai de x e t)
        self.angulos = [x * 1000 / RAIO + OMEGA_LOCAL * t
                        for x, t in zip(dados["x"], dados["t"])]
        self.raios = [RAIO + h * 1000 for h in dados["h"]]
        corte = dict(self.marcos).get("Corte final")
        self.orbita = None
        if corte is not None and corte <= dados["t"][-1]:
            i = min(bisect_right(dados["t"], corte), len(dados["t"]) - 1)
            self.orbita = orbita_no_plano(self.raios[i], self.angulos[i],
                                          dados["vr"][i], dados["vt"][i])

        for linha, _, _ in self.linhas_evento:         # apaga a legenda anterior
            self.lista_eventos.removeWidget(linha)
            linha.deleteLater()
        self.linhas_evento = []
        for i, (nome, t) in enumerate(self.marcos):
            linha = QPushButton()
            linha.setObjectName("evento")
            linha.setCursor(Qt.CursorShape.PointingHandCursor)
            linha.clicked.connect(lambda _, t=t: self.ir_para(t))      # clique = pular
            corpo = QHBoxLayout(linha)          # bolinha colorida + texto
            corpo.setContentsMargins(0, 0, 0, 0)
            bola, nome_ev = QLabel(), QLabel()
            pintar(bola, CORES_EVENTO[nome])
            corpo.addWidget(bola)
            corpo.addWidget(nome_ev, 1)
            linha.setMinimumSize(170, 18)
            por_linha = (len(self.marcos) + 1) // 2        # sempre em duas linhas
            self.lista_eventos.addWidget(linha, i // por_linha, i % por_linha)
            self.linhas_evento.append((linha, nome, t))

        self.barra_tempo.setMaximum(round(dados["t"][-1] * 10))
        if dados["t"][-1] > 2000:
            self.vistas.buttons()[2].setChecked(True)          # voo longo: "Planeta"
        elif self.vista() == "foguete":
            self.vistas.buttons()[1].setChecked(True)          # pula para "Subida"
        self.montar_graficos()
        self.ir_para(0)
        self.diario_lancamento = notas
        self.atualizar_diario()

    # ------------------------------------------------------------------ gráficos
    def montar_graficos(self):
        self.figura.clear()
        self.curvas, self.fundo = [], None
        # voo longo fica mais legivel em minutos
        self.divisor = 60 if self.dados["t"][-1] > 2000 else 1
        tempos = [t / self.divisor for t in self.dados["t"]]
        eixos = self.figura.subplots(2, 2, sharex=True).flat
        paineis = (("h", "Altitude (km)"), ("v", "Vel. relativa (m/s)"),
                   ("g", "Aceleração (g)"), ("q", "Pressão din. (kPa)"))
        for eixo, (chave, titulo) in zip(eixos, paineis):
            eixo.plot(tempos, self.dados[chave], color="#d5d8de")     # voo todo
            linha, = eixo.plot([], [], color=AZUL, animated=True)
            ponto, = eixo.plot([], [], "o", color=TEXTO, markersize=4, animated=True)
            self.curvas.append((eixo, chave, linha, ponto))
            eixo.set_title(titulo, fontsize=9)
            if self.divisor == 60:
                eixo.set_xlabel("min", fontsize=7, labelpad=1)
            eixo.tick_params(labelsize=7)
            eixo.grid(True, alpha=0.4)
            for nome, t in self.marcos:
                if t <= self.dados["t"][-1]:
                    eixo.axvline(t / self.divisor, color=CORES_EVENTO[nome], linestyle="--", linewidth=0.8)
        self.figura.subplots_adjust(left=0.11, right=0.97, top=0.92, bottom=0.09,
                                    wspace=0.3, hspace=0.3)
        self.tela_graficos.draw()

    def _guardar_fundo(self, _):
        """Depois de um desenho completo, guarda o fundo para o blitting."""
        if self.curvas and not self.tela_graficos.is_saving():
            self.fundo = self.tela_graficos.copy_from_bbox(self.figura.bbox)
            self._pintar_curvas()

    def _pintar_curvas(self):
        for eixo, _, linha, ponto in self.curvas:
            eixo.draw_artist(linha)
            eixo.draw_artist(ponto)

    # ------------------------------------------------------------------ tempo
    def vista(self):
        return self.vistas.checkedButton().property("vista")

    def indice(self):
        return max(bisect_right(self.dados["t"], self.agora) - 1, 0)

    def ir_para(self, t):
        if not self.dados:
            return
        self.agora = min(max(t, 0.0), self.dados["t"][-1])
        # move a barra sem ela disparar o sinal e chamar ir_para de novo
        self.barra_tempo.blockSignals(True)
        self.barra_tempo.setValue(round(self.agora * 10))
        self.barra_tempo.blockSignals(False)
        i, d = self.indice(), self.dados

        # telemetria
        vr, vt, r = d["vr"][i], d["vt"][i], self.raios[i]
        gama = math.degrees(math.atan2(vr, vt - OMEGA_LOCAL * r))
        perigeu, apogeu = physics.orbita_atual((r, 0, vr, vt, 0))
        valores = dict(
            t=f"T+{d['t'][i]:.1f} s", h=f"{d['h'][i]:.1f} km",
            vi=f"{math.hypot(vr, vt):.0f} m/s", v=f"{d['v'][i]:.0f} m/s",
            gama=f"{gama if d['v'][i] > 1 else 90:.1f} graus", g=f"{d['g'][i]:.2f} g",
            q=f"{d['q'][i]:.1f} kPa", m=f"{d['m'][i]:.1f} t", twr=f"{d['twr'][i]:.2f}",
            x=f"{d['x'][i]:.0f} km",
            orb="balística" if perigeu < 0 else f"{perigeu:.0f} x {apogeu:.0f} km")
        for chave, texto in valores.items():
            self.telemetria[chave].setText(texto)

        # eventos: a bolinha sempre tem a cor da linha; cheia = já aconteceu
        for linha, nome, instante in self.linhas_evento:
            passou = self.agora >= instante - 1e-6
            bola, texto = linha.findChildren(QLabel)
            bola.setText("●" if passou else "○")
            texto.setText(f"{diario.nome_evento(nome)}  {instante:.0f} s")
            pintar(texto, TEXTO if passou else FRACO)

        # gráficos (blitting: repõe o fundo e pinta só as linhas)
        for _, chave, linha, ponto in self.curvas:
            pulo = i // 3000 + 1        # voo longo: desenha 1 a cada "pulo" pontos
            linha.set_data([t / self.divisor for t in d["t"][:i + 1:pulo]], d[chave][:i + 1:pulo])
            ponto.set_data([d["t"][i] / self.divisor], [d[chave][i]])
        if self.fundo is not None:
            self.tela_graficos.restore_region(self.fundo)
            self._pintar_curvas()
            self.tela_graficos.blit(self.figura.bbox)

        self.mostrar_motores()
        self.mapa.update()

    def mostrar_motores(self):
        """Escreve quais motores estão queimando no instante atual."""
        voo = self.voo
        fase = voo.fases[int(self.dados["fase"][self.indice()]) - 1]
        u = self.dados["pot"][self.indice()]
        linhas = [f"{self.nomes_voo[i][1]}: {self.nomes_voo[i][0]}x "
                  f"{voo.estagios[i].motor.upper()} {max(u, voo.estagios[i].minimo):.0%}"
                  for i in fase.ligados]
        self.motores_acesos.setText(
            "\n".join(["QUEIMANDO AGORA"] + (linhas or ["motores desligados"])))
        pintar(self.motores_acesos, AZUL if linhas else FRACO)

    def play(self):
        if self.relogio.isActive():
            self.parar()
            return
        if not self.dados:
            return
        if self.agora >= self.dados["t"][-1]:
            self.ir_para(0)
        self.antes = perf_counter()
        self.botao_play.setText("Pausa")
        self.relogio.start()

    def passo(self):
        agora = perf_counter()                       # relógio real do PC
        vezes = int(self.velocidade.currentText()[:-1])
        self.ir_para(self.agora + (agora - self.antes) * vezes)
        self.antes = agora
        if self.agora >= self.dados["t"][-1]:
            self.parar()

    def parar(self):
        self.relogio.stop()
        self.botao_play.setText("Play")

    # ------------------------------------------------------------------ diário e arquivos
    def diario_atual(self):
        return (self.diario_lancamento, self.tela_orbita.diario,
                self.tela_manual.diario, self.tela_missao.diario)[self.paginas.currentIndex()]

    def janela_do_diario(self):
        """Uma janela só, que acompanha o modo aberto. Clicar leva o voo até lá."""
        if self.tabela_diario is None:
            self.topo_diario = self.nova_janela("diário de voo", 620, 420)
            coluna = QVBoxLayout(self.topo_diario)
            self.so_avisos = QCheckBox("Só avisos e alertas")
            self.so_avisos.toggled.connect(lambda: self.atualizar_diario(True))
            coluna.addWidget(self.so_avisos)
            tabela = self.tabela_diario = QTableWidget(0, 3)
            tabela.setHorizontalHeaderLabels(("Tempo", "Nível", "O que aconteceu"))
            tabela.verticalHeader().hide()
            tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            tabela.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            tabela.setWordWrap(True)
            for c in range(3):          # a última coluna fica com o resto da largura
                tabela.horizontalHeader().setSectionResizeMode(
                    c, QHeaderView.ResizeMode.Stretch if c == 2
                    else QHeaderView.ResizeMode.ResizeToContents)
            tabela.cellClicked.connect(self.diario_clicado)
            coluna.addWidget(tabela)
            self.dica_diario = rotulo("", fraco=True)
            coluna.addWidget(self.dica_diario)
        self.atualizar_diario(True)
        self.topo_diario.show()
        self.topo_diario.raise_()

    def atualizar_diario(self, forcar=False):
        if self.tabela_diario is None:
            return
        notas, modo = self.diario_atual(), self.paginas.currentIndex()
        # pilotando, isto é chamado 20 vezes por segundo: só refaz se mudou
        if (not forcar and self.diario_mostrado is notas
                and self.linhas_lidas == len(notas)):
            return
        self.diario_mostrado, self.linhas_lidas = notas, len(notas)
        from window_orbit import tempo_legivel      # aqui dentro: ela importa este arquivo
        self.linhas_diario = [n for n in notas
                              if n[1] != diario.NORMAL or not self.so_avisos.isChecked()]
        self.tabela_diario.setRowCount(len(self.linhas_diario))
        for i, (t, nivel, texto) in enumerate(self.linhas_diario):
            quando = f"{diario.num(t, 1)} s" if modo == 0 else tempo_legivel(t)
            for c, valor in enumerate((f"T+{quando}", nivel, texto)):
                celula = QTableWidgetItem(valor)
                if nivel != diario.NORMAL:
                    celula.setForeground(QColor(VERMELHO if nivel == diario.ALERTA
                                                else LARANJA))
                self.tabela_diario.setItem(i, c, celula)
        self.tabela_diario.resizeRowsToContents()
        self.dica_diario.setText(
            ("Simule um voo primeiro.", "Calcule uma manobra primeiro.", "",
             "Calcule a missão primeiro.")[modo] if not notas
            else "Pilotando, o voo não volta no tempo." if modo == 2
            else "Cada linha é o fim de uma etapa." if modo == 3
            else "Clique em uma linha para levar o voo até aquele instante.")

    def diario_clicado(self, linha, _):
        t = self.linhas_diario[linha][0]
        modo = self.paginas.currentIndex()
        if modo == 0:
            self.parar()
            self.ir_para(t)
        elif modo == 1:
            self.tela_orbita.parar()
            self.tela_orbita.ir_para(t)

    def recado(self, texto, ruim=False):
        """Escreve no aviso do modo aberto (ou na barra de cima, no Pilotar)."""
        peca = (self.aviso, self.tela_orbita.aviso,
                self.veredito_manual, self.tela_missao.aviso)[self.paginas.currentIndex()]
        peca.setText(texto)
        pintar(peca, VERMELHO if ruim else VERDE)

    def _escolher_para_salvar(self, titulo, nome, final, filtro):
        caminho, _ = QFileDialog.getSaveFileName(
            self, titulo, str(Path(self.pasta) / nome), filtro)
        if not caminho:
            return None                                     # cancelou
        # o Linux não completa o final do nome sozinho
        if not caminho.lower().endswith(final):
            caminho += final
            if Path(caminho).exists():      # o Qt só perguntou sobre o nome sem o final
                self.recado(f"Já existe {Path(caminho).name}: escolha outro nome.", True)
                return None
        self.pasta = str(Path(caminho).parent)
        return caminho

    def salvar_voo(self):
        modo = self.paginas.currentIndex()
        if modo == 0 and self.dados:
            tabela = diario.tabela_lancamento(self.dados)
        elif modo == 1 and self.tela_orbita.resultado:
            tabela = diario.tabela_orbita(self.tela_orbita.resultado)
        elif modo == 2:
            self.tela_manual.parar()
            tabela = diario.tabela_manual(self.tela_manual.historia)
        elif modo == 3 and self.tela_missao.resultado and not self.tela_missao.velho:
            tabela = self.tela_missao.tabela_csv()
        else:
            self.recado("Ainda não há voo para salvar.", True)
            return
        nome = ("voo_lancamento.csv", "voo_em_orbita.csv", "voo_pilotado.csv",
                "missao.csv")[modo]
        caminho = self._escolher_para_salvar("Salvar voo", nome, ".csv", "Tabela CSV (*.csv)")
        if caminho:
            try:
                diario.salvar_csv(caminho, tabela, self.diario_atual())
                self.recado(f"Voo salvo: {Path(caminho).name}")
            except OSError:                  # por exemplo, aberto no Excel
                self.recado("Não consegui salvar aí. Se o arquivo estiver aberto em outro "
                            "programa, feche-o.", True)

    def missao(self):
        """Tudo o que esta digitado, nos tres modos."""
        return dict(modo=self.paginas.currentIndex(),
                    # os campos dos estágios a mais têm número no nome: vão à parte
                    lancamento={k: self.valor(k) for k in self.campos
                                if not k.startswith(tuple(sim.extras_em(self.campos)))},
                    extras=self.extras(),
                    orbita=self.tela_orbita.missao(),
                    cenario=self.tela_manual.cenario.currentText(),
                    plano=self.tela_missao.missao())

    def salvar_missao(self):
        caminho = self._escolher_para_salvar("Salvar missão", "missao.json", ".json",
                                             "Missão (*.json)")
        if caminho:
            try:
                diario.salvar_missao(caminho, self.missao())
                self.recado(f"Missão salva: {Path(caminho).name}")
            except OSError:
                self.recado("Não consegui salvar aí. Se o arquivo estiver aberto em outro "
                            "programa, feche-o.", True)

    def abrir_missao(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Abrir missão", self.pasta,
                                                 "Missão (*.json)")
        if caminho:
            self.pasta = str(Path(caminho).parent)
            self.carregar_missao(caminho)

    def ler_missao(self, caminho):
        """O conteúdo conferido de uma missão salva, ou None (e avisa o que houve)."""
        from window_manual import CENARIOS
        from rendezvous import CRITERIOS
        import interplanetario
        import planetas
        from window_orbit import MAX_ESTAGIOS, NINGUEM
        orbita = self.tela_orbita
        try:
            return diario.abrir_missao(caminho, self.missao_inicial, dict(
                motores=sim.MOTORES, motores_orbita=orbita.motores, unidades=sim.UNIDADES,
                destinos=[orbita.destino.itemText(i) for i in range(orbita.destino.count())],
                cenarios=CENARIOS, max_estagios=MAX_ESTAGIOS,
                max_extras=sim.MAX_EM_LINHA - 2, criterios=CRITERIOS,
                criterios_p=interplanetario.CRITERIOS, planetas=interplanetario.DESTINOS,
                estilingues=[NINGUEM, *planetas.PLANETAS]))
        except ValueError as erro:
            self.recado(str(erro), True)
        except OSError:
            self.recado("Não consegui abrir esse arquivo.", True)
        return None

    def carregar_missao(self, caminho):
        m = self.ler_missao(caminho)
        if m is None:
            return
        orbita = self.tela_orbita
        self.preencher_foguete(m["lancamento"], m["extras"])
        if not self.dados:                  # nada simulado ainda: desenha o foguete aberto
            try:
                textos = {k: self.valor(k) for k in self.campos}
                sim.montar_foguete(textos, sim.ler_campos(dict(textos, inicio="0", fim=""))[2])
                self.voo = sim.VOO
            except ValueError:
                pass                        # o Simular mostra o que esta errado
            self.mapa.update()
        orbita.abrir_missao(m["orbita"])
        self.tela_manual.cenario.setCurrentText(m["cenario"])
        self.tela_missao.trocar(m["plano"])
        self.perfis.button(m["modo"]).setChecked(True)
        self.trocar_perfil(m["modo"])
        if m["modo"] == 0:
            self.recado(f"Missão aberta: {Path(caminho).name}. Clique em Simular.")

    # ------------------------------------------------------------------ comparar
    def comparar_com(self, nome=None):
        """Abre a comparação do foguete da tela com um pronto ou, sem nome, um salvo."""
        from window_comparar import Comparacao
        if nome:
            campos, extras, _ = FOGUETES[nome]
        else:
            caminho, _ = QFileDialog.getOpenFileName(self, "Comparar com a missão", self.pasta,
                                                     "Missão (*.json)")
            m = self.ler_missao(caminho) if caminho else None
            if m is None:
                return
            campos, extras = m["lancamento"], m["extras"]
        try:
            daqui, missao = self.ler_lancamento()
            # a órbita é a desta tela; o resto (carga, limites) é de cada foguete
            outro = dict(campos, perigeu=daqui["perigeu"], apogeu=daqui["apogeu"],
                         inicio="0", fim="")
            for i, estagio in enumerate(extras, 3):
                outro.update({f"e{i}_{k}": v for k, v in estagio.items()})
            sim.ler_campos(outro)
        except ValueError as erro:
            self.avisar(str(erro), VERMELHO)
            return
        nomes = [foguetes.nome_de(daqui) or "Foguete da tela",
                 nome or foguetes.nome_de(outro) or Path(caminho).stem]
        if nomes[0] == nomes[1]:
            nomes = [f"{nomes[0]} (tela)", f"{nomes[1]} (pronto)" if nome else
                     f"{nomes[1]} (arquivo)"]
        self.ocupar(True)
        janela = Comparacao(self, sim, list(zip(nomes, (daqui, outro))),
                            f"{missao[0]:.0f} x {missao[1]:.0f} km", lambda: self.ocupar(False))
        self.janelinhas.append(janela)
        janela.show()

    # ------------------------------------------------------------------ janelinhas
    def nova_janela(self, titulo, largura, altura):
        topo = QDialog(self)
        topo.setWindowTitle(f"MOONCraude: {titulo}")
        topo.resize(largura, altura)
        self.janelinhas.append(topo)
        return topo

    def janela_motores(self):
        """Tabela com todos os motores da PySpace (filtra e ordena)."""
        topo = self.nova_janela("motores", 1060, 520)
        coluna = QVBoxLayout(topo)
        busca = QLineEdit()
        busca.setPlaceholderText("Filtrar (nome, país, propelente). "
                                 "Clique no título de uma coluna para ordenar.")
        coluna.addWidget(busca)

        titulos = ("Motor", "País", "Propelente", "Isp vac (s)", "Isp mar (s)",
                   "Empuxo vac (kN)", "Empuxo mar (kN)", "Massa (kg)", "Conferir")
        linhas = sim.tabela_de_motores()
        tabela = QTableWidget(len(linhas), len(titulos))
        tabela.setHorizontalHeaderLabels(titulos)
        tabela.verticalHeader().hide()
        tabela.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for i, linha in enumerate(linhas):
            for c, valor in enumerate(linha):
                celula = Celula(valor)
                if linha[-1]:                            # tem aviso: laranja
                    celula.setForeground(QColor(LARANJA))
                tabela.setItem(i, c, celula)
        tabela.setSortingEnabled(True)                   # o Qt cuida da ordenação
        tabela.sortItems(0, Qt.SortOrder.AscendingOrder)
        tabela.resizeColumnsToContents()
        tabela.horizontalHeader().setStretchLastSection(True)
        coluna.addWidget(tabela)

        def filtrar(texto):
            texto = texto.strip().lower()
            for i in range(tabela.rowCount()):
                junto = " ".join(tabela.item(i, c).text() for c in range(3)).lower()
                tabela.setRowHidden(i, texto not in junto)

        busca.textChanged.connect(filtrar)
        tabela.horizontalHeader().sortIndicatorChanged.connect(
            lambda *_: filtrar(busca.text()))
        topo.show()
        return tabela

    def janela_texto(self, titulo, texto):
        linhas = texto.split("\n")
        partes = []
        for linha in linhas:
            limpa = html.escape(linha)
            for marca, cor in (("OK", VERDE), ("ATENCAO", LARANJA), ("FALHOU", VERMELHO)):
                if linha.startswith("  [") and marca in linha[:12]:
                    limpa = f'<span style="color:{cor}">{limpa}</span>'
            partes.append(limpa)
        topo = self.nova_janela(titulo, 640, min(120 + 18 * len(linhas), 620))
        coluna = QVBoxLayout(topo)
        caixa = QTextEdit()
        caixa.setReadOnly(True)
        caixa.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        caixa.setHtml("<pre>" + "\n".join(partes) + "</pre>")
        coluna.addWidget(caixa)
        topo.show()

    def janela_verificacao(self):
        self.janela_texto("verificação", self.relatorio or "Simule um voo primeiro.")

    def janela_sobre(self):
        self.janela_texto("sobre o modelo", "\n".join((
            f"Motor de cálculo: {sim.MOTOR_DE_CALCULO}",
            "",
            "Modelo 2D, Terra esférica, atmosfera padrão até 84,8 km e ar rarefeito acima.",
            "Simplificações: Cd de 0,5 (2,2 no ar rarefeito), sem coifa nem torre",
            "de escape, sem vento.",
            "Da rotação da Terra entra a parte alinhada com a órbita de 51,6 graus.",
            "A guiagem é ajustada sozinha para cada foguete.",
            "Razões de mistura e algumas massas são estimativas.")))


def tema_claro(app):
    """Força o tema claro, mesmo que o sistema esteja no escuro."""
    app.setStyle("Fusion")
    cores = QPalette()
    for papel, cor in ((QPalette.ColorRole.Window, FUNDO), (QPalette.ColorRole.WindowText, TEXTO),
                       (QPalette.ColorRole.Base, PAINEL), (QPalette.ColorRole.AlternateBase, FUNDO),
                       (QPalette.ColorRole.Text, TEXTO), (QPalette.ColorRole.Button, FUNDO),
                       (QPalette.ColorRole.ButtonText, TEXTO), (QPalette.ColorRole.Highlight, AZUL),
                       (QPalette.ColorRole.HighlightedText, PAINEL),
                       (QPalette.ColorRole.PlaceholderText, FRACO)):
        cores.setColor(papel, QColor(cor))
    app.setPalette(cores)
    app.setStyleSheet(ESTILO)


def abrir(modulo_simulador):
    """Cria a janela. Recebe o simulador pronto (evita importar ele duas vezes)."""
    global sim
    sim = modulo_simulador
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("MOONCraude")
    tema_claro(app)
    janela = Janela()          # a variável mantém a janela viva
    janela.showMaximized()
    app.exec()


# use esta merda .venv/bin/python MCSimulador/simulator.py
