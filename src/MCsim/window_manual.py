"""Rendezvous manual: voce pilota a nave nos ultimos metros ate o alvo."""
import math
from time import perf_counter

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QFontDatabase, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PyQt6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QPushButton,
                             QVBoxLayout, QWidget)

import diario
import orbital
from rendezvous import cw
from window import FRACO, LARANJA, TEXTO, VERDE, VERMELHO, linha_de, painel, pintar, rotulo

ALTITUDE = 420                      # km: o alvo fica onde fica a estacao espacial
RAIO_ACOPLA = 10                    # m
VEL_ACOPLA = 0.2                    # m/s

CENARIOS = {                        # (x para cima, y para frente), em metros
    "Fácil: 200 m atrás": (0, -200),
    "Médio: 500 m atrás": (0, -500),
    "Difícil: abaixo e atrás": (-300, -800),
    "Difícil: acima e à frente": (250, 600),
}


class Radar(QWidget):
    """O alvo no centro; a nave e o caminho que ela vai fazer sem motor."""

    def __init__(self, tela):
        super().__init__()
        self.tela = tela
        self.setMinimumSize(300, 300)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0f1626"))
        t, w, h = self.tela, self.width(), self.height()
        x, y = t.estado[0], t.estado[1]
        meia = max(abs(x) * 1.4, abs(y) * 1.2 * h / w, 40)      # zoom automatico, m
        escala = (h / 2 - 20) / meia

        def ponto(cima, frente):
            return QPointF(w / 2 + frente * escala, h / 2 - cima * escala)

        p.setPen(QPen(QColor("#26324c")))
        p.drawLine(QPointF(0, h / 2), QPointF(w, h / 2))
        p.drawLine(QPointF(w / 2, 0), QPointF(w / 2, h))

        # linha tracejada: para onde voce vai se nao mexer em nada
        futuro = [cw(t.estado, t.n, k * 30) for k in range(121)]
        p.setPen(QPen(QColor("#ffb347"), 1.5, Qt.PenStyle.DashLine))
        p.drawPolyline(QPolygonF([ponto(f[0], f[1]) for f in futuro]))
        if len(t.rastro) > 1:
            p.setPen(QPen(QColor("#56627a"), 2))
            p.drawPolyline(QPolygonF([ponto(*q) for q in t.rastro]))

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#7fd1a0"), 1.5))
        raio = max(RAIO_ACOPLA * escala, 7)
        p.drawEllipse(ponto(0, 0), raio, raio)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#7fd1a0"))
        p.drawRect(int(w / 2) - 4, int(h / 2) - 4, 8, 8)
        p.setBrush(QColor("white"))
        p.drawEllipse(ponto(x, y), 5, 5)

        p.setPen(QColor("#8b95a8"))
        p.drawText(QPointF(8, 16), "o quadrado verde é o alvo")
        p.drawText(QPointF(w / 2 + 6, 16), "↑ para cima (espaço)")
        p.drawText(QPointF(w / 2 + 6, h - 8), "↓ Terra")
        p.drawText(QPointF(w - 130, h / 2 - 6), "frente (órbita) →")
        p.drawText(QPointF(8, h / 2 - 6), "← atrás")
        p.drawText(QPointF(8, h - 8), f"tela: {2 * meia * w / h:.0f} m de largura")


class TelaManual(QWidget):
    def __init__(self, veredito):
        super().__init__()
        self.veredito = veredito
        self.ao_mudar = lambda: None        # a janela troca: atualiza o diario
        self.n = math.sqrt(orbital.MU / (orbital.RAIO + ALTITUDE * 1000) ** 3)
        self.estado = (0, -200, 0, 0)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.relogio = QTimer(self)
        self.relogio.setInterval(50)
        self.relogio.timeout.connect(self.passo)

        grade = QHBoxLayout(self)
        grade.setContentsMargins(0, 0, 0, 0)

        moldura, corpo = painel("VISÃO DO ALVO")
        self.radar = Radar(self)
        corpo.addWidget(self.radar, 1)
        grade.addWidget(moldura, 1)

        direita = QVBoxLayout()
        grade.addLayout(direita)

        moldura, corpo = painel("COMANDOS  (ou use as setas)")
        moldura.setFixedWidth(340)
        direita.addWidget(moldura)
        cruz = QGridLayout()
        corpo.addLayout(cruz)
        for texto, linha, coluna, dx, dy, tecla in (
                ("▲ Cima", 0, 1, 1, 0, "Up"), ("▼ Baixo", 2, 1, -1, 0, "Down"),
                ("◀ Trás", 1, 0, 0, -1, "Left"), ("Frente ▶", 1, 2, 0, 1, "Right")):
            botao = self._botao(texto, lambda dx=dx, dy=dy: self.empurrar(dx, dy))
            cruz.addWidget(botao, linha, coluna)
            self._atalho(tecla, lambda dx=dx, dy=dy: self.empurrar(dx, dy))
        cruz.addWidget(self._botao("Parar", self.frear), 1, 1)
        self.forca = QComboBox()
        self.forca.addItems(["0,05 m/s", "0,2 m/s", "1 m/s"])
        self.forca.setCurrentText("0,2 m/s")
        corpo.addLayout(linha_de(rotulo("Força do empurrão", fraco=True), self.forca))

        self.botao_tempo = self._botao("▶ Iniciar o tempo", self.play)
        self.botao_tempo.setObjectName("simular")
        corpo.addWidget(self.botao_tempo)
        self._atalho("Space", self.play)
        self.velocidade = QComboBox()
        self.velocidade.addItems(["1x", "5x", "20x", "60x", "200x"])
        self.velocidade.setCurrentText("20x")
        corpo.addLayout(linha_de(rotulo("Velocidade do tempo", fraco=True), self.velocidade))

        moldura, corpo = painel("PAINEL")
        moldura.setFixedWidth(340)
        direita.addWidget(moldura)
        tabela = QGridLayout()
        corpo.addLayout(tabela)
        fixa = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.numeros = {}
        for i, (chave, nome) in enumerate((("dist", "Distância"), ("vel", "Velocidade"),
                                           ("apro", "Aproximação"), ("dv", "Δv gasto"),
                                           ("t", "Tempo"))):
            tabela.addWidget(rotulo(nome, fraco=True), i, 0)
            self.numeros[chave] = rotulo("--")
            self.numeros[chave].setFont(fixa)
            tabela.addWidget(self.numeros[chave], i, 1, Qt.AlignmentFlag.AlignRight)

        moldura, corpo = painel("COMO JOGAR")
        moldura.setFixedWidth(340)
        direita.addWidget(moldura, 1)
        texto = rotulo(
            f"Objetivo: chegar a menos de {RAIO_ACOPLA} m do alvo, devagar "
            f"(até {VEL_ACOPLA} m/s).\n\n"
            "A linha laranja mostra o seu futuro: ajeite-a até ela passar pelo alvo.\n\n"
            "Truque da órbita: empurrar para FRENTE faz você subir e ficar para trás. "
            "Empurrar para TRÁS faz você descer e passar à frente.", fraco=True)
        texto.setWordWrap(True)
        corpo.addWidget(texto)
        self.cenario = QComboBox()
        self.cenario.addItems(list(CENARIOS))
        self.cenario.currentTextChanged.connect(lambda _: self.reiniciar())
        corpo.addWidget(self.cenario)
        corpo.addWidget(self._botao("Recomeçar", self.reiniciar))
        corpo.addStretch()
        for combo in (self.forca, self.velocidade, self.cenario):
            combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # senao roubam as setas
        self.reiniciar()

    def _botao(self, texto, acao):
        botao = QPushButton(texto)
        botao.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # deixa as setas livres
        botao.setMinimumHeight(30)
        botao.clicked.connect(lambda: acao())
        return botao

    def _atalho(self, tecla, acao):
        atalho = QShortcut(QKeySequence(tecla), self)
        atalho.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        atalho.activated.connect(acao)

    # ------------------------------------------------------------------ voo
    def reiniciar(self):
        self.parar()
        x, y = CENARIOS[self.cenario.currentText()]
        self.estado = (x, y, 0.0, 0.0)
        self.t, self.gasto, self.acabou = 0.0, 0.0, False
        self.rastro = [(x, y)]
        # o voo inteiro, para o CSV e para o diario
        self.historia = {k: [] for k in ("t", "x", "y", "vx", "vy", "gasto")}
        self.diario = [(0.0, diario.NORMAL, f"Começo: {self.cenario.currentText()}")]
        self.anotar()
        self.veredito.setText("Leve a nave até o alvo!")
        pintar(self.veredito, FRACO)
        self.mostrar()

    def anotar(self, texto=None, nivel=diario.NORMAL):
        """Grava o instante atual e, se tiver texto, uma linha no diario."""
        for chave, valor in zip(self.historia, (self.t, *self.estado, self.gasto)):
            self.historia[chave].append(valor)
        if texto:
            self.diario.append((self.t, nivel, texto))
        self.ao_mudar()

    def empurrar(self, dx, dy):
        if self.acabou:
            return
        dv = float(self.forca.currentText().split()[0].replace(",", "."))
        x, y, vx, vy = self.estado
        self.estado = (x, y, vx + dx * dv, vy + dy * dv)
        self.gasto += dv
        lado = {(1, 0): "cima", (-1, 0): "baixo", (0, 1): "frente", (0, -1): "trás"}[dx, dy]
        self.anotar(f"Empurrão para {lado}: {diario.num(dv, 2)} m/s")
        self.mostrar()

    def frear(self):
        """Zera a velocidade em relacao ao alvo (custa o delta-v dela)."""
        if self.acabou:
            return
        x, y, vx, vy = self.estado
        self.estado = (x, y, 0.0, 0.0)
        self.gasto += math.hypot(vx, vy)
        self.anotar(f"Parou em relação ao alvo: {diario.num(math.hypot(vx, vy), 2)} m/s")
        self.mostrar()

    def play(self):
        if self.relogio.isActive():
            self.parar()
        elif not self.acabou:
            self.antes = perf_counter()
            self.botao_tempo.setText("❚❚ Pausar")
            self.relogio.start()

    def parar(self):
        self.relogio.stop()
        self.botao_tempo.setText("▶ Iniciar o tempo")

    def passo(self):
        agora = perf_counter()
        self.avancar((agora - self.antes) * int(self.velocidade.currentText()[:-1]))
        self.antes = agora

    def avancar(self, segundos):
        # anda de meio em meio segundo para nao "atravessar" o alvo
        while segundos > 0 and not self.acabou:
            dt = min(segundos, 0.5)
            self.estado = cw(self.estado, self.n, dt)
            self.t += dt
            segundos -= dt
            self.conferir()
        if not self.acabou:             # a chegada ja foi anotada em conferir
            self.anotar()
        self.rastro.append(self.estado[:2])
        del self.rastro[:-2000]
        self.mostrar()

    def conferir(self):
        x, y, vx, vy = self.estado
        if math.hypot(x, y) > RAIO_ACOPLA:
            return
        vel = math.hypot(vx, vy)
        self.acabou = True
        self.parar()
        if vel <= VEL_ACOPLA:
            texto, cor = (f"ACOPLOU! Δv gasto: {self.gasto:.2f} m/s em "
                          f"{self.t / 60:.0f} min.", VERDE)
        else:
            texto, cor = (f"BATEU a {vel:.2f} m/s (máximo {VEL_ACOPLA}). Recomece!",
                          VERMELHO)
        self.anotar(texto, diario.NORMAL if cor == VERDE else diario.ALERTA)
        self.veredito.setText(texto)
        pintar(self.veredito, cor)

    def mostrar(self):
        x, y, vx, vy = self.estado
        dist = math.hypot(x, y)
        aproxima = -(x * vx + y * vy) / dist if dist else 0.0
        valores = dict(dist=f"{dist:.1f} m", vel=f"{math.hypot(vx, vy):.2f} m/s",
                       apro=f"{aproxima:+.2f} m/s", dv=f"{self.gasto:.2f} m/s",
                       t=f"{int(self.t // 60)}min{int(self.t % 60):02d}s")
        for chave, valor in valores.items():
            self.numeros[chave].setText(valor)
        rapido = math.hypot(vx, vy) > VEL_ACOPLA
        pintar(self.numeros["vel"], LARANJA if rapido else TEXTO)
        self.radar.update()
