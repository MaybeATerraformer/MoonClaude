"""Tela do modo "Em orbita". As contas ficam em orbital.py.

Mesma divisao da tela de lancamento:
    esquerda: mapa, play e telemetria | meio: manobra e graficos | direita: estagio
"""
import math
from bisect import bisect_right
from datetime import datetime
from threading import Thread
from time import perf_counter

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFontDatabase, QImage, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLineEdit,
                             QPushButton, QRadioButton, QScrollArea, QSlider, QToolTip, QVBoxLayout,
                             QWidget)

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

import diario
import interplanetario
import lagrange
import lunar_preciso
import orbital
import planetas
import rendezvous
from window import (AZUL, FRACO, LARANJA, PAINEL, TEXTO, VERDE, VERMELHO,
                    linha_de, painel, pintar, rotulo)


MAX_ESTAGIOS = 6
PLANETAS = 5                # o lugar de "Outro planeta" na lista de destinos
NINGUEM = "ninguém"         # estilingue sem planeta naquela posicao
CORES = {"Mercúrio": "#a9a29a", "Vênus": "#e3c078", "Terra": "#5a9be6", "Marte": "#d9714e",
         "Júpiter": "#d0a27a", "Saturno": "#e0cf9a", "Urano": "#8fd3d6", "Netuno": "#5f7fe0"}
# orbita de chegada sugerida (km): nos gigantes, baixa e bem esticada, que gasta menos
CHEGADA = {"Vênus": ("300", ""), "Júpiter": ("4000", "5000000"), "Saturno": ("4000", "5000000"),
           "Urano": ("4000", "1000000"), "Netuno": ("4000", "1000000")}


def nome_estagio(i):
    return f"{i + 1}º estágio"


def tempo_legivel(s):
    if s >= 86400:
        return f"{s / 86400:.1f} dias".replace(".", ",")
    h, resto = divmod(int(round(s)), 3600)
    m, s = divmod(resto, 60)
    return f"{h}h{m:02d}min" if h else f"{m}min{s:02d}s"


class MapaOrbita(QWidget):
    """Terra e orbitas vistas de cima, em escala."""

    def __init__(self, tela):
        super().__init__()
        self.tela = tela
        self.setMinimumHeight(110)
        self.setMouseTracking(True)         # para mostrar o valor embaixo do mouse
        self.imagem = (None, None)          # (mapa de rotas, desenho dele)
        self.elipses = (None, None)         # (resultado, orbitas dos planetas)

    def mostra_rotas(self):
        r = self.tela.resultado
        return bool(r and r.get("mapa") and self.tela.vista_rotas.isChecked())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0f1626"))
        r, w, h = self.tela.resultado, self.width(), self.height()
        if not r:
            p.setPen(QColor("#8b95a8"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Clique em Calcular")
            return
        if r.get("lua"):
            self.desenhar_lua(p, r, w, h)
            return
        if self.mostra_rotas():
            self.desenhar_rotas(p, r, w, h)
            return
        if r.get("rdv"):
            self.desenhar_rdv(p, r, w, h)
            return
        if r.get("lag"):
            self.desenhar_lagrange(p, r, w, h)
            return
        if r.get("inter"):
            self.desenhar_planetas(p, r, w, h)
            return
        escala = (min(w, h) / 2 - 12) / max(r["r1"], r["r2"])      # px por metro
        centro = QPointF(w / 2, h / 2)

        def ponto(x, y):
            return centro + QPointF(x * escala, -y * escala)

        p.setPen(QPen(QColor("#6fa8dc")))
        p.setBrush(QColor("#1d4e89"))
        raio = orbital.RAIO * escala
        p.drawEllipse(centro, raio, raio)

        p.setBrush(Qt.BrushStyle.NoBrush)
        for r_orbita, cor in ((r["r1"], "#7fd1a0"), (r["r2"], "#c59bf0")):
            caneta = QPen(QColor(cor), 1, Qt.PenStyle.DashLine)
            p.setPen(caneta)
            p.drawEllipse(centro, r_orbita * escala, r_orbita * escala)

        d, i = r["series"], self.tela.indice()
        pontos = [ponto(x, y) for x, y in zip(d["px"][:i + 1], d["py"][:i + 1])]
        p.setPen(QPen(QColor("#ffb347"), 2))
        p.drawPolyline(QPolygonF(pontos))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(pontos[-1], 4, 4)

        p.setPen(QColor("#8b95a8"))
        p.drawText(QPointF(8, 16), "visto de cima, em escala")

    def desenhar_rdv(self, p, r, w, h):
        d, i = r["series"], self.tela.indice()
        perto = self.tela.vista_perto.isChecked()
        if perto:       # alvo no centro; frente para a direita, Terra para baixo
            escala = (w / 2 - 12) / 1300
            pontos = [QPointF(w / 2 + y * escala, h / 2 - x * escala)
                      for x, y, dist in zip(d["rx"][:i + 1], d["ry"][:i + 1], d["dist"][:i + 1])
                      if dist < 1500]
            alvo = QPointF(w / 2, h / 2)
        else:
            escala = (min(w, h) / 2 - 12) / r["raio_max"]

            def ponto(x, y):
                return QPointF(w / 2 + x * escala, h / 2 - y * escala)

            p.setPen(QPen(QColor("#6fa8dc")))
            p.setBrush(QColor("#1d4e89"))
            p.drawEllipse(ponto(0, 0), orbital.RAIO * escala, orbital.RAIO * escala)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for orbita, cor in zip(r["orbitas"], ("#56627a", "#7fd1a0")):   # nave, alvo
                p.setPen(QPen(QColor(cor), 1, Qt.PenStyle.DashLine))
                p.drawPolyline(QPolygonF([ponto(*xy) for xy in orbita]))
            pontos = [ponto(x, y) for x, y in zip(d["px"][:i + 1], d["py"][:i + 1])]
            pontos = pontos[-400:]          # so o trecho recente, para nao virar borrao
            alvo = ponto(d["ax"][i], d["ay"][i])
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#ffb347"), 2))
        p.drawPolyline(QPolygonF(pontos))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#7fd1a0"))
        p.drawRect(int(alvo.x()) - 4, int(alvo.y()) - 4, 8, 8)
        p.setBrush(QColor("white"))
        if pontos:
            p.drawEllipse(pontos[-1], 4, 4)
        p.setPen(QColor("#8b95a8"))
        dist = d["dist"][i]
        texto = f"{dist:.0f} m" if dist < 2000 else f"{dist / 1000:.0f} km"
        p.drawText(QPointF(8, 16), f"verde = alvo  |  distância: {texto}")
        if perto and not pontos:
            p.drawText(QPointF(8, 34), "ainda longe: clique em Chegada")

    # ---- mapa de rotas: espera (para a direita) x viagem (para cima), cor = delta-v ----
    def area_rotas(self):
        return QRectF(44, 46, max(self.width() - 58, 10), max(self.height() - 84, 10))

    def rota_em(self, pos):
        """(saida s, viagem s, delta-v) no ponto da tela, ou None fora do mapa."""
        area, m = self.area_rotas(), self.tela.resultado["mapa"]
        fx = (pos.x() - area.left()) / area.width()
        fy = (area.bottom() - pos.y()) / area.height()
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return None
        i, j = round(fx * (len(m["esperas"]) - 1)), round(fy * (len(m["viagens"]) - 1))
        return float(m["esperas"][i]), float(m["viagens"][j]), float(m["dv"][j, i])

    def mouseMoveEvent(self, evento):
        rota = self.rota_em(evento.position()) if self.mostra_rotas() else None
        if rota is None:
            QToolTip.hideText()
            return
        custo = f"{rota[2]:.0f} m/s" if np.isfinite(rota[2]) else "sem rota segura"
        inicio = self.tela.resultado["mapa"].get("inicio")
        if inicio is not None:                  # entre planetas: datas
            QToolTip.showText(evento.globalPosition().toPoint(),
                              f"{custo}\nsai em {planetas.data_de(inicio + rota[0]):%d/%m/%Y}\n"
                              f"viagem de {interplanetario.tempo(rota[1])}", self)
            return
        QToolTip.showText(evento.globalPosition().toPoint(),
                          f"{custo}\nespera {rendezvous.tempo(rota[0])}\n"
                          f"viagem {rendezvous.tempo(rota[1])}", self)

    def mousePressEvent(self, evento):
        rota = self.rota_em(evento.position()) if self.mostra_rotas() else None
        if rota and np.isfinite(rota[2]):
            self.tela.escolher_ponto(rota[0], rota[1])

    def desenhar_rotas(self, p, r, w, h):
        m, area = r["mapa"], self.area_rotas()
        dv = m["dv"]
        bons = dv[np.isfinite(dv)]
        cinza, claro = QColor("#8b95a8"), QColor("#d5dbe6")
        if not bons.size:
            p.setPen(cinza)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nenhuma rota segura")
            return
        minimo = float(bons.min())
        # as cores param em 10x o minimo (4x entre planetas): dali para cima, nao interessa
        vezes = 10 if m.get("inicio") is None else 4
        maximo = max(min(float(bons.max()), vezes * minimo), 1.01 * minimo)
        # uma cor so, do claro (barato) ao quase fundo (caro), em escala logaritmica
        rampa = np.array([[0xcd, 0xe2, 0xfb], [0x5a, 0x9b, 0xe6], [0x1c, 0x3a, 0x66]], float)
        if self.imagem[0] is not dv:
            with np.errstate(divide="ignore", invalid="ignore"):
                f = np.clip(np.log(dv / minimo) / np.log(maximo / minimo), 0, 1)
            f = np.where(np.isfinite(dv), f, 1)
            cores = np.stack([np.interp(f, (0, 0.5, 1), rampa[:, c]) for c in range(3)], -1)
            cores[~np.isfinite(dv)] = (0x0f, 0x16, 0x26)        # sem rota: cor do fundo
            cores = np.ascontiguousarray(cores[::-1].astype(np.uint8))
            alto, largo = dv.shape
            figura = QImage(cores.data, largo, alto, 3 * largo, QImage.Format.Format_RGB888)
            self.imagem = (dv, figura.copy())                   # copia: a memoria e do numpy
        p.drawImage(area, self.imagem[1])
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#26324c")))
        p.drawRect(area)

        # escala de cores
        p.setPen(cinza)
        p.drawText(QPointF(8, 16), "Δv da rota (claro = barato). Clique para escolher.")
        barra = QRectF(area.left() + 62, 24, area.width() - 150, 8)
        for k in range(int(barra.width())):
            cor = [int(np.interp(k / barra.width(), (0, 0.5, 1), rampa[:, c])) for c in range(3)]
            p.fillRect(QRectF(barra.left() + k, barra.top(), 1.5, 8), QColor(*cor))
        p.drawText(QPointF(area.left(), 33), f"{minimo:.0f} m/s")
        p.drawText(QPointF(barra.right() + 6, 33), f"{maximo:.0f} ou mais")

        # eixos
        inicio = m.get("inicio")
        anos = inicio is not None and m["viagens"][-1] > 2000 * planetas.DIA
        unidade = 365.25 * planetas.DIA if anos else 60 if inicio is None else planetas.DIA
        horas, minutos = m["esperas"][-1] / 3600, m["viagens"][-1] / unidade
        for k in range(5):
            x, y = area.left() + area.width() * k / 4, area.bottom() - area.height() * k / 4
            valor = horas * k / 4
            texto = f"{valor:.0f}" if horas >= 20 else f"{valor:.1f}".replace(".", ",")
            if inicio is not None:
                texto = f"{planetas.data_de(inicio + valor * 3600):%m/%Y}"
            largura = p.fontMetrics().horizontalAdvance(texto)
            p.drawText(QPointF(min(max(x - largura / 2, 2), w - largura - 2), area.bottom() + 15), texto)
            if k:
                y_min = (m["viagens"][0] / unidade + (minutos - m["viagens"][0] / unidade) * k / 4)
                texto = f"{y_min:.1f}".replace(".", ",") if anos else f"{y_min:.0f}"
                p.drawText(QPointF(38 - p.fontMetrics().horizontalAdvance(texto), y + 4), texto)
        p.drawText(QPointF(area.left(), h - 6), "espera antes de sair (horas)" if inicio is None
                   else "data de saída")
        p.save()
        p.translate(11, area.bottom() - 4)
        p.rotate(-90)
        p.drawText(QPointF(0, 0), "viagem (min)" if inicio is None else
                   "viagem (anos)" if anos else "viagem (dias)")
        p.restore()

        # a rota escolhida (anel cheio) e as sugeridas (pontos numerados)
        def lugar(saida, viagem):
            fy = (viagem - m["viagens"][0]) / (m["viagens"][-1] - m["viagens"][0])
            return QPointF(area.left() + area.width() * saida / m["esperas"][-1],
                           area.bottom() - area.height() * fy)

        for n, rota in enumerate(r["opcoes"].values(), 1):
            if rota:
                c = lugar(*rota[:2])
                p.setPen(QPen(QColor("#0f1626"), 2))
                p.setBrush(QColor("#ffb347"))
                p.drawEllipse(c, 5, 5)
                # o numero foge da borda e do vizinho
                lado = -16 if c.x() > area.right() - 20 else 8
                onde = c + QPointF(lado, -8 if n != 2 else 16)
                p.fillRect(QRectF(onde.x() - 3, onde.y() - 11, 13, 14), QColor("#0f1626"))
                p.setPen(claro)
                p.drawText(onde, str(n))
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = lugar(*r["escolhida"][:2])
        for cor, largura in (("#0f1626", 5), ("white", 2)):
            p.setPen(QPen(QColor(cor), largura))
            p.drawEllipse(c, 10, 10)

    def desenhar_planetas(self, p, r, w, h):
        """O Sol no centro, visto do norte; ou o destino no centro, na vista de perto."""
        d, i, destino = r["series"], self.tela.indice(), r["caminho"][-1]
        perto = self.tela.vista_perto.isChecked()
        cinza = QColor("#8b95a8")
        if perto:
            meia = 3 * interplanetario.raio_da_esfera(destino)
            centro = r["planetas"][destino]
        else:
            # cabe a orbita mais larga da viagem, com um pouco de folga
            meia = max(max(map(abs, d["px"])), max(map(abs, d["py"])),
                       *(planetas.PLANETAS[n][3][0] * planetas.UA * 1.06 for n in r["caminho"]))
        escala = (min(w, h) / 2 - 12) / meia

        def ponto(x, y):
            return QPointF(w / 2 + x * escala, h / 2 - y * escala)

        def disco(c, raio, cor):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(cor))
            p.drawEllipse(c, raio, raio)

        if perto:
            c = ponto(0, 0)
            p.setPen(QPen(QColor("#56627a"), 1, Qt.PenStyle.DashLine))
            p.drawEllipse(c, meia / 3 * escala, meia / 3 * escala)      # esfera de influencia
            disco(c, max(planetas.raio_de(destino) * escala, 4), CORES[destino])
            p.setPen(QColor("#d5dbe6"))
            p.drawText(c + QPointF(8, 14), destino)
            trilha = [ponto(x - a, y - b) for x, y, (a, b) in
                      zip(d["px"][:i + 1], d["py"][:i + 1], centro)]
        else:
            for nome, orbita in self.orbitas(r):
                if planetas.PLANETAS[nome][3][0] * planetas.UA > 1.5 * meia:
                    continue
                na_rota = nome in r["caminho"]
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor("#56627a" if na_rota else "#26324c"), 1))
                p.drawPolyline(QPolygonF([ponto(*xy) for xy in orbita]))
                c = ponto(*r["planetas"][nome][i])
                disco(c, 5 if na_rota else 3, CORES[nome])
                if na_rota:
                    p.setPen(QColor("#d5dbe6"))
                    p.drawText(c + QPointF(8, -6), nome)
            disco(ponto(0, 0), 6, "#ffd23f")
            trilha = [ponto(x, y) for x, y in zip(d["px"][:i + 1], d["py"][:i + 1])]
            p.setBrush(Qt.BrushStyle.NoBrush)       # o resto do caminho, apagado
            p.setPen(QPen(QColor("#7a5a2c"), 1, Qt.PenStyle.DashLine))
            p.drawPolyline(QPolygonF([ponto(x, y) for x, y in zip(d["px"][i:], d["py"][i:])]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#ffb347"), 2))
        p.drawPolyline(QPolygonF(trilha))
        disco(trilha[-1], 4, "white")
        p.setPen(cinza)
        data = planetas.data_de(r["zero"] + self.tela.agora).strftime("%d/%m/%Y")
        p.drawText(QPointF(8, 16), f"{data}  |  " + (f"{destino} parado no centro" if perto
                                                    else "Sol no centro, visto do norte"))
        if perto and d["dist"][i] * 1e9 > meia:
            p.drawText(QPointF(8, 34), "ainda longe: clique na última queima")

    def orbitas(self, r):
        """A elipse de cada planeta, calculada uma vez por resultado."""
        if self.elipses[0] is not r:
            lista = []
            for nome in planetas.PLANETAS:
                t = r["zero"] + np.linspace(0, planetas.periodo_de(nome), 181)
                lista.append((nome, planetas.posicao(nome, t)[:, :2].tolist()))
            self.elipses = (r, lista)
        return self.elipses[1]

    def desenhar_lagrange(self, p, r, w, h):
        """Mapa que gira com a Lua: Terra, Lua, L1 e L2 ficam parados."""
        d, i = r["series"], self.tela.indice()
        perto = self.tela.vista_perto.isChecked()
        if perto:       # o ponto no centro; o zoom abre conforme a nave se afasta
            # vindo da Terra, so conta o que ja voou depois de chegar
            desde = bisect_right(d["t"], r["inicio"] - 1)
            perto_dali = d["dist"][desde:i + 1] or d["dist"][i:i + 1]
            maior = max(max(perto_dali) * 1000, 5000)
            meia = 10 ** math.ceil(math.log10(maior))       # 10, 100, 1.000 km...
            if maior <= meia / 2:
                meia /= 2
            meio_x, escala = r["x"], (min(w, h) / 2 - 20) / meia
        else:           # da Terra ate um pouco depois de L2
            meio_x, escala = 0.58 * r["D"], min((w - 24) / (1.36 * r["D"]),
                                                (h - 24) / (0.5 * r["D"]))

        def ponto(x, y):
            return QPointF(w / 2 + (x - meio_x) * escala, h / 2 - y * escala)

        if perto:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#56627a"), 1, Qt.PenStyle.DashLine))
            for parte in (0.5, 1):
                p.drawEllipse(ponto(r["x"], 0), meia * parte * escala, meia * parte * escala)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            for x, raio, cor in ((0, orbital.RAIO, "#1d4e89"), (r["D"], r["raio_lua"], "#9aa0aa")):
                p.setBrush(QColor(cor))
                p.drawEllipse(ponto(x, 0), max(raio * escala, 4), max(raio * escala, 4))
            p.setPen(QColor("#8b95a8"))
            p.drawText(ponto(0, 0) + QPointF(-4, 22), "Terra")
            p.drawText(ponto(r["D"], 0) + QPointF(-10, 22), "Lua")

        # a trilha; o desenho para de crescer longe da tela
        pontos = [ponto(r["x"] + x, y) for x, y in zip(d["gx"][:i + 1], d["gy"][:i + 1])]
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#ffb347"), 1.5))
        p.drawPolyline(QPolygonF(pontos))
        # uma cruz em cada ponto de Lagrange; o escolhido fica verde
        for nome, x in r["pontos"].items():
            if perto and nome != r["nome"]:
                continue
            c = ponto(x, 0)
            p.setPen(QPen(QColor("#7fd1a0" if nome == r["nome"] else "#8b95a8"), 2))
            p.drawLine(c + QPointF(-5, 0), c + QPointF(5, 0))
            p.drawLine(c + QPointF(0, -5), c + QPointF(0, 5))
            p.drawText(c + QPointF(-7, -10), nome)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(pontos[-1], 3.5, 3.5)
        p.setPen(QColor("#8b95a8"))
        if perto:
            p.drawText(QPointF(8, 16), "gira com a Lua  |  círculo maior: "
                       + f"{meia / 1000:,.0f} km".replace(",", "."))
            p.drawText(QPointF(8, h - 8), "< Terra     Lua >" if r["nome"] == "L1"
                       else "< Lua e Terra")
        else:
            p.drawText(QPointF(8, 16), "gira com a Lua, em escala")

    def desenhar_lua(self, p, r, w, h):
        d, i = r["series"], self.tela.indice()
        perto = self.tela.vista_perto.isChecked()
        if perto:       # Lua parada no centro, a nave em volta dela
            meia_tela, xs, ys = r["r2"] * 3, d["qx"], d["qy"]
            corpo, raio_corpo, cor = (0, 0), r["raio_lua"], "#9aa0aa"
        else:           # Terra no centro, Lua andando
            meia_tela, xs, ys = r["D"] * 1.05, d["px"], d["py"]
            corpo, raio_corpo, cor = (0, 0), orbital.RAIO, "#1d4e89"
        escala = (min(w, h) / 2 - 8) / meia_tela

        def ponto(x, y):
            return QPointF(w / 2 + x * escala, h / 2 - y * escala)

        def disco(x, y, raio, cor):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(cor))
            p.drawEllipse(ponto(x, y), max(raio * escala, 4), max(raio * escala, 4))

        def circulo(x, y, raio, cor):
            p.setPen(QPen(QColor(cor), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(ponto(x, y), raio * escala, raio * escala)

        disco(*corpo, raio_corpo, cor)
        if perto:
            circulo(0, 0, r["r2"], "#c59bf0")           # orbita lunar pedida
        else:
            circulo(0, 0, r["D"], "#56627a")            # orbita da Lua
            disco(d["lx"][i], d["ly"][i], r["raio_lua"], "#9aa0aa")
            circulo(d["lx"][i], d["ly"][i], r["soi"], "#8b95a8")    # esfera de influencia
        pontos = [ponto(x, y) for x, y in zip(xs[:i + 1], ys[:i + 1])]
        # na vista de perto, a parte longe da Lua fica fora da tela (o Qt recorta)
        p.setPen(QPen(QColor("#ffb347"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF(pontos))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(pontos[-1], 4, 4)
        p.setPen(QColor("#8b95a8"))
        p.drawText(QPointF(8, 16), "Lua no centro" if perto else "Terra no centro, em escala")


class BlocoEstagio(QWidget):
    """Os campos de um estagio. Cada clique em "Adicionar" cria um destes."""

    def __init__(self, tela, iniciais):
        super().__init__()
        self.tela, self.campos = tela, {}
        sim = tela.sim
        coluna = QVBoxLayout(self)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(2)

        topo = QHBoxLayout()
        self.cabecalho = QPushButton()
        self.cabecalho.setObjectName("secao")
        self.cabecalho.clicked.connect(lambda: tela.abrir_estagio(self))
        topo.addWidget(self.cabecalho, 1)
        self.remover = QPushButton("×")
        self.remover.setFixedWidth(26)
        self.remover.setToolTip("Remover este estágio")
        self.remover.clicked.connect(lambda: tela.remover_estagio(self))
        topo.addWidget(self.remover)
        coluna.addLayout(topo)

        self.corpo = QWidget()
        coluna.addWidget(self.corpo)
        grade = QGridLayout(self.corpo)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.setVerticalSpacing(2)
        linhas = (("motor", "Motor"), ("qtd", "Quantidade"), ("diam", "Diâmetro (m)"),
                  ("alt", "Altura tanques (m)"), ("cap", "ou Capacidade"),
                  ("prop", "ou Propelente (t)"), ("seca", "Massa seca (t)"))
        for i, (chave, nome) in enumerate(linhas):
            grade.addWidget(rotulo(nome, fraco=True), i, 0)
            if chave == "motor":
                peca = self.campos[chave] = QComboBox()
                peca.addItems(list(tela.motores))
                peca.setCurrentText(iniciais[chave])
                peca.setFixedWidth(130)
                peca.currentTextChanged.connect(self.mudou)
            elif chave == "cap":
                peca = QWidget()
                dupla = QHBoxLayout(peca)
                dupla.setContentsMargins(0, 0, 0, 0)
                dupla.setSpacing(2)
                dupla.addWidget(self._linha(chave, iniciais, 72))
                unidade = self.campos["un"] = QComboBox()
                unidade.addItems(list(sim.UNIDADES))
                unidade.setCurrentText(iniciais["un"])
                unidade.currentTextChanged.connect(self.mudou)
                dupla.addWidget(unidade)
            else:
                peca = self._linha(chave, iniciais, 130)
            grade.addWidget(peca, i, 1, Qt.AlignmentFlag.AlignLeft)
        self.leitura = rotulo("", fraco=True)          # "cabem X kL = Y t"
        self.leitura.setWordWrap(True)
        self.leitura.setStyleSheet("font-size: 8pt;")
        grade.addWidget(self.leitura, len(linhas), 0, 1, 2)
        self.mudou()

    def _linha(self, chave, iniciais, largura):
        campo = self.campos[chave] = QLineEdit(iniciais[chave])
        campo.setFixedWidth(largura)
        campo.textChanged.connect(self.mudou)
        campo.returnPressed.connect(self.tela.calcular)
        return campo

    def textos(self):
        return {k: (p.currentText() if isinstance(p, QComboBox) else p.text())
                for k, p in self.campos.items()}

    def mudou(self, *_):
        if len(self.campos) == 8:                      # so depois de tudo criado
            self.leitura.setText(self.tela.sim.texto_do_tanque(self.textos()))
            self.tela.campos_mudaram()


PADRAO_ESTAGIO = dict(motor="rd0124", qtd="1", diam="2,66", alt="", cap="", un="kL",
                      prop="20", seca="2,5")


class TelaOrbita(QWidget):
    def __init__(self, sim, veredito):
        """sim: o modulo simulator; veredito: o texto da barra de cima."""
        super().__init__()
        self.sim = sim
        self.motores = {n: m for n, m in (sim.MOTORES | sim.NUCLEARES).items()
                        if m.vcisp and m.vcthr}
        self.veredito = veredito
        self.resultado, self.diario = None, []
        self.calculando = self.de_novo = False      # so a viagem entre planetas demora
        self.ao_mudar = lambda: None        # a janela troca: atualiza o diario
        self.agora = 0.0
        self.campos, self.curvas, self.fundo = {}, [], None
        self.estagios = []                  # um BlocoEstagio para cada

        self.relogio = QTimer(self)
        self.relogio.setInterval(50)
        self.relogio.timeout.connect(self.passo)

        grade = QHBoxLayout(self)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.addLayout(self._coluna_mapa(), 3)
        grade.addLayout(self._coluna_manobra(), 4)
        grade.addWidget(self._coluna_estagios())
        self.adicionar_estagio()            # comeca com um so

    def entrada(self, chave, padrao, largura=95):
        campo = self.campos[chave] = QLineEdit(padrao)
        campo.setFixedWidth(largura)
        campo.textChanged.connect(self.campos_mudaram)
        campo.returnPressed.connect(self.calcular)
        return campo

    # ------------------------------------------------------------------ montagem
    def _coluna_mapa(self):
        coluna = QVBoxLayout()
        moldura, corpo = painel("MAPA")
        coluna.addWidget(moldura, 1)
        # duas vistas, so para a viagem a Lua
        self.vista_longe = QRadioButton("Terra–Lua")
        self.vista_perto = QRadioButton("Perto da Lua")
        self.vista_longe.setChecked(True)
        for botao in (self.vista_longe, self.vista_perto):
            botao.hide()
            botao.clicked.connect(lambda: self.mapa.update())
        self.vista_rotas = QRadioButton("Mapa de rotas")        # so no rendezvous
        self.vista_rotas.hide()
        self.vista_rotas.clicked.connect(lambda: self.mapa.update())
        corpo.addLayout(linha_de(self.vista_longe, self.vista_perto, self.vista_rotas,
                                 espaco=10))
        self.mapa = MapaOrbita(self)
        corpo.addWidget(self.mapa, 1)

        self.barra_tempo = QSlider(Qt.Orientation.Horizontal)
        self.barra_tempo.setRange(0, 10_000)        # fracao do tempo total
        self.barra_tempo.valueChanged.connect(self.barra_mexeu)
        corpo.addWidget(self.barra_tempo)

        controles = QHBoxLayout()
        controles.setSpacing(2)
        for texto, acao in (("|<", lambda: self.ir_para(0)), ("Play", self.play),
                            (">|", lambda: self.ir_para(math.inf))):
            botao = QPushButton(texto)
            botao.setFixedWidth(64 if texto == "Play" else 34)
            botao.clicked.connect(lambda _, a=acao: a())
            controles.addWidget(botao)
            if texto == "Play":
                self.botao_play = botao
        controles.addStretch()
        self.velocidade = QComboBox()
        self.velocidade.addItems(["60x", "200x", "1000x", "5000x", "20000x", "100000x",
                                  "1000000x", "5000000x", "20000000x"])
        self.velocidade.setCurrentText("1000x")
        controles.addWidget(self.velocidade)
        corpo.addLayout(controles)

        moldura, corpo = painel("TELEMETRIA")
        coluna.addWidget(moldura)
        tabela = QGridLayout()
        tabela.setVerticalSpacing(0)
        corpo.addLayout(tabela)
        fixa = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.telemetria, self.nomes_trocados = {}, {}
        nomes = (("est", "Estágio ativo"), ("t", "Tempo"), ("h", "Altitude"), ("v", "Velocidade"),
                 ("inc", "Inclinação"), ("prop", "Propelente"), ("dv", "Δv restante"))
        for linha, (chave, nome) in enumerate(nomes):
            esquerda = rotulo(nome, fraco=True)
            if chave in ("h", "inc"):           # mudam de nome na viagem entre planetas
                self.nomes_trocados[chave] = esquerda
            tabela.addWidget(esquerda, linha, 0)
            numero = self.telemetria[chave] = rotulo("--")
            numero.setFont(fixa)
            tabela.addWidget(numero, linha, 1, Qt.AlignmentFlag.AlignRight)
        return coluna

    def _coluna_manobra(self):
        coluna = QVBoxLayout()
        moldura, corpo = painel("MANOBRA")
        coluna.addWidget(moldura)
        self.destino = QComboBox()
        self.destino.addItems(["Órbita da Terra", "Lua", "Rendezvous", "L1", "L2",
                               "Outro planeta"])
        corpo.addLayout(linha_de(rotulo("Destino", fraco=True), self.destino))
        campos = QGridLayout()
        campos.addWidget(rotulo("Altitude (km)", fraco=True), 0, 1)
        campos.addWidget(rotulo("Inclinação (graus)", fraco=True), 0, 2)
        for linha, (nome, n, alt, inc) in enumerate(
                (("Órbita inicial", "1", "200", "51,6"), ("Órbita final", "2", "35786", "0")), 1):
            campos.addWidget(rotulo(nome), linha, 0)
            campos.addWidget(self.entrada("alt" + n, alt), linha, 1)
            campos.addWidget(self.entrada("inc" + n, inc), linha, 2)
        campos.setColumnStretch(3, 1)
        self.campos_terra = QWidget()
        campos.setContentsMargins(0, 0, 0, 0)
        self.campos_terra.setLayout(campos)
        corpo.addWidget(self.campos_terra)

        self.campos_lua = QWidget()
        lua = QGridLayout(self.campos_lua)
        lua.setContentsMargins(0, 0, 0, 0)
        for linha, (chave, nome, padrao) in enumerate(
                (("partida", "Órbita de partida (km)", "200"),
                 ("lunar", "Órbita lunar (km)", "100"))):
            lua.addWidget(rotulo(nome), linha, 0)
            lua.addWidget(self.entrada(chave, padrao), linha, 1)
        # marcado: integra a trajetoria em C++ (Terra e Lua juntas)
        self.precisa = QCheckBox("Trajetória precisa (C++)")
        self.precisa.clicked.connect(lambda: self.calcular())
        lua.addWidget(self.precisa, 2, 0, 1, 2)
        lua.setColumnStretch(2, 1)
        self.campos_lua.hide()
        corpo.addWidget(self.campos_lua)
        self.campos_rdv = QWidget()
        rdv = QGridLayout(self.campos_rdv)
        rdv.setContentsMargins(0, 0, 0, 0)
        for k, nome in enumerate(("Perigeu (km)", "Apogeu (km)", "Inclinação (graus)"), 1):
            rdv.addWidget(rotulo(nome, fraco=True), 0, k)
        for linha, (nome, chave, altura) in enumerate((("Sua nave", "minha", "200"),
                                                       ("Alvo", "alvo", "420")), 1):
            rdv.addWidget(rotulo(nome), linha, 0)
            rdv.addWidget(self.entrada(chave, altura), linha, 1)
            rdv.addWidget(self.entrada(chave + "_ap", ""), linha, 2)
            self.campos[chave + "_ap"].setPlaceholderText("circular")
            rdv.addWidget(self.entrada(chave + "_inc", "51,6"), linha, 3)
        for k, (chave, nome, padrao) in enumerate(
                (("fase", "Alvo à sua frente (graus)", "40"),
                 ("giro", "Giro do perigeu do alvo (graus)", "0"),
                 ("espera", "Esperar no máximo (h)", ""),
                 ("limite", "Gastar no máximo (m/s)", ""),
                 ("sair", "Sair em (h)", ""),
                 ("viajar", "Viajar por (min)", ""))):
            rdv.addWidget(rotulo(nome), 3 + k // 2, 2 * (k % 2))
            rdv.addWidget(self.entrada(chave, padrao), 3 + k // 2, 2 * (k % 2) + 1)
        for chave in ("espera", "limite"):
            self.campos[chave].setPlaceholderText("automático")
        self.criterio = QComboBox()
        self.criterio.addItems(rendezvous.CRITERIOS)
        self.criterio.currentIndexChanged.connect(lambda _: self.criterio_mudou())
        rdv.addWidget(rotulo("Escolher a rota por"), 6, 0)
        rdv.addWidget(self.criterio, 6, 1, 1, 2)
        for chave in ("sair", "viajar"):
            self.campos[chave].setEnabled(False)
        rdv.setColumnStretch(4, 1)
        rdv.setHorizontalSpacing(10)
        self.campos_rdv.hide()
        corpo.addWidget(self.campos_rdv)
        self.campos_lag = QWidget()
        lag = QGridLayout(self.campos_lag)
        lag.setContentsMargins(0, 0, 0, 0)
        self.manter = QCheckBox("Manter posição (queimas de correção)")
        self.manter.setChecked(True)
        self.manter.clicked.connect(self.manter_mudou)
        lag.addWidget(self.manter, 0, 0, 1, 2)
        for linha, (chave, nome, padrao) in enumerate(
                (("desvio", "Começa fora do ponto (km)", "100"),
                 ("dias", "Duração (dias)", "60"),
                 ("intervalo", "Corrigir a cada (dias)", "3"),
                 ("erro", "Erro de cada queima (cm/s)", "1")), 1):
            lag.addWidget(rotulo(nome), linha, 0)
            lag.addWidget(self.entrada(chave, padrao), linha, 1)
        lag.setColumnStretch(4, 1)
        lag.setHorizontalSpacing(10)
        # marcado: a nave sai da orbita da Terra em vez de comecar no ponto
        self.da_terra = QCheckBox("Partir da órbita da Terra")
        self.da_terra.clicked.connect(self.da_terra_mudou)
        lag.addWidget(self.da_terra, 0, 2, 1, 2)
        for linha, (chave, nome, padrao) in enumerate(
                (("saida", "Órbita de partida (km)", "200"),
                 ("viagem", "Viagem (dias, vazio = a mais barata)", "")), 1):
            lag.addWidget(rotulo(nome), linha, 2)
            lag.addWidget(self.entrada(chave, padrao), linha, 3)
            self.campos[chave].setEnabled(False)
        self.campos_lag.hide()
        corpo.addWidget(self.campos_lag)
        corpo.addWidget(self._campos_planetas())
        self.destino.currentIndexChanged.connect(self.destino_mudou)

        # uma linha por queima: texto (clique = pular) e qual estagio acender
        self.linhas_queima = []
        for i in range(5):          # com tres estilingues, usa as cinco
            botao = QPushButton(f"○ Queima {i + 1}")
            botao.setObjectName("evento")
            botao.clicked.connect(lambda _, i=i: self.pular_para_queima(i))
            escolha = QComboBox()
            escolha.addItem("automático")
            escolha.setFixedWidth(110)
            escolha.currentIndexChanged.connect(self.escolha_mudou)
            linha = QHBoxLayout()
            linha.addWidget(botao, 1)
            linha.addWidget(escolha)
            corpo.addLayout(linha)
            self.linhas_queima.append((botao, escolha))
        self.resumo = rotulo("", fraco=True)
        self.resumo.setWordWrap(True)
        corpo.addWidget(self.resumo)

        moldura, corpo = painel("GRÁFICOS")
        coluna.addWidget(moldura, 1)
        self.figura = Figure(dpi=90, facecolor=PAINEL)
        self.tela_graficos = FigureCanvasQTAgg(self.figura)
        self.tela_graficos.setMinimumHeight(220)
        self.tela_graficos.mpl_connect("draw_event", self._guardar_fundo)
        corpo.addWidget(self.tela_graficos, 1)
        return coluna

    def _campos_planetas(self):
        self.campos_inter = QWidget()
        grade = QGridLayout(self.campos_inter)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.setHorizontalSpacing(10)

        def lista(itens, atual):
            combo = QComboBox()
            combo.addItems(itens)
            combo.setCurrentText(atual)
            combo.setFixedWidth(95)
            return combo

        self.planeta = lista(interplanetario.DESTINOS, "Marte")
        self.planeta.currentTextChanged.connect(self.planeta_mudou)
        grade.addWidget(rotulo("Ir para"), 0, 0)
        grade.addWidget(self.planeta, 0, 1)
        self.captura = QCheckBox("Entrar em órbita na chegada")
        self.captura.setChecked(True)
        self.captura.clicked.connect(self.captura_mudou)
        grade.addWidget(self.captura, 0, 2, 1, 2)
        self.passar = [lista([NINGUEM, *planetas.PLANETAS], NINGUEM) for _ in range(3)]
        for combo in self.passar:
            combo.currentTextChanged.connect(self.campos_mudaram)
        grade.addWidget(rotulo("Estilingue em"), 1, 0)
        grade.addLayout(linha_de(*self.passar, espaco=6), 1, 1, 1, 3)
        for k, (chave, nome, padrao) in enumerate(
                (("p_data", "Procurar a partir de", "01/01/2027"),
                 ("p_anos", "Procurar por (anos)", ""),
                 ("p_alt", "Órbita de partida (km)", "200"),
                 ("p_inc", "Inclinação de partida", "51,6"),
                 ("p_baixo", "Chegada: perigeu (km)", "250"),
                 ("p_alto", "Chegada: apogeu (km)", ""),
                 ("p_limite", "Gastar no máximo (m/s)", ""))):
            grade.addWidget(rotulo(nome), 2 + k // 2, 2 * (k % 2))
            grade.addWidget(self.entrada(chave, padrao), 2 + k // 2, 2 * (k % 2) + 1)
        for chave, dica in (("p_anos", "automático"), ("p_limite", "automático"),
                            ("p_alto", "circular")):
            self.campos[chave].setPlaceholderText(dica)
        # marcado: a nave voa com o Sol e os oito planetas puxando ao mesmo tempo
        self.todos = QCheckBox("Gravidade de todos os planetas")
        self.todos.setChecked(True)
        self.todos.clicked.connect(lambda: self.calcular())
        grade.addWidget(self.todos, 5, 2, 1, 2)
        self.criterio_p = QComboBox()
        self.criterio_p.addItems(interplanetario.CRITERIOS)
        self.criterio_p.currentIndexChanged.connect(lambda _: self.criterio_mudou())
        grade.addWidget(rotulo("Escolher a rota por"), 6, 0)
        grade.addWidget(self.criterio_p, 6, 1, 1, 2)
        for k, (chave, nome) in enumerate((("p_sair", "Sair em (data)"),
                                           ("p_viajar", "Viajar por (dias)"))):
            grade.addWidget(rotulo(nome), 7, 2 * k)
            grade.addWidget(self.entrada(chave, ""), 7, 2 * k + 1)
            self.campos[chave].setEnabled(False)
        grade.setColumnStretch(4, 1)
        self.campos_inter.hide()
        return self.campos_inter

    def planeta_mudou(self, nome):
        """Sugere uma orbita de chegada que faz sentido no planeta escolhido."""
        for chave, valor in zip(("p_baixo", "p_alto"), CHEGADA.get(nome, ("250", ""))):
            self.campos[chave].setText(valor)
        self.arrumar_destino(PLANETAS)
        self.calcular()

    def captura_mudou(self):
        self.campos["p_alto"].setEnabled(self.captura.isChecked())
        self.calcular()

    def _coluna_estagios(self):
        moldura, corpo = painel("ESTÁGIOS")
        moldura.setFixedWidth(320)
        carga = linha_de(rotulo("Carga (kg)", fraco=True), self.entrada("carga", "3000"))
        corpo.addLayout(carga)

        # area com rolagem: com varios estagios nao cabe tudo na tela
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QScrollArea.Shape.NoFrame)
        rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        dentro = QWidget()
        self.pilha = QVBoxLayout(dentro)
        self.pilha.setContentsMargins(0, 0, 0, 0)
        self.botao_adicionar = QPushButton("+ Adicionar estágio")
        self.botao_adicionar.clicked.connect(lambda: self.adicionar_estagio())
        self.pilha.addWidget(self.botao_adicionar)      # fica sempre embaixo do ultimo
        self.pilha.addStretch()
        rolagem.setWidget(dentro)
        corpo.addWidget(rolagem, 1)

        self.aviso = rotulo("", fraco=True)
        self.aviso.setWordWrap(True)
        corpo.addWidget(self.aviso)
        botao = QPushButton("Calcular")
        botao.setObjectName("simular")          # mesmo estilo azul do Simular
        botao.clicked.connect(lambda: self.calcular())
        corpo.addWidget(botao)
        return moldura

    # ------------------------------------------------------------------ estagios
    def adicionar_estagio(self, iniciais=None):
        if len(self.estagios) >= MAX_ESTAGIOS:
            return
        # o novo ja vem copiando o anterior, para so ajustar o que muda
        iniciais = iniciais or (self.estagios[-1].textos() if self.estagios
                                else PADRAO_ESTAGIO)
        novo = BlocoEstagio(self, iniciais)
        self.pilha.insertWidget(len(self.estagios), novo)
        self.estagios.append(novo)
        self.abrir_estagio(novo)
        self.estagios_mudaram()

    def remover_estagio(self, bloco):
        self.estagios.remove(bloco)
        self.pilha.removeWidget(bloco)
        bloco.hide()
        bloco.deleteLater()
        self.abrir_estagio(self.estagios[-1])
        self.estagios_mudaram()

    def abrir_estagio(self, aberto):
        """Abre um estagio e fecha os outros."""
        for i, bloco in enumerate(self.estagios):
            bloco.cabecalho.setText(("[-] " if bloco is aberto else "[+] ") + nome_estagio(i))
            bloco.corpo.setVisible(bloco is aberto)

    def estagios_mudaram(self):
        """Atualiza nomes, botoes e as opcoes de cada queima."""
        for bloco in self.estagios:
            bloco.remover.setVisible(len(self.estagios) > 1)
        self.botao_adicionar.setEnabled(len(self.estagios) < MAX_ESTAGIOS)
        for _, escolha in self.linhas_queima:
            escolha.blockSignals(True)
            escolha.clear()                 # volta para "automatico"
            escolha.addItems(["automático"] + [nome_estagio(i)
                                              for i in range(len(self.estagios))])
            escolha.blockSignals(False)
        self.campos_mudaram()

    def arrumar_destino(self, i):
        lua, rdv, lag, inter = i == 1, i == 2, i in (3, 4), i == PLANETAS
        self.campos_terra.setVisible(i == 0)
        self.campos_lua.setVisible(lua)
        self.campos_rdv.setVisible(rdv)
        self.campos_lag.setVisible(lag)
        self.campos_inter.setVisible(inter)
        self.vista_longe.setText("Terra" if rdv else "Sistema Solar" if inter else "Terra–Lua")
        self.vista_perto.setText("Perto do alvo" if rdv else
                                 f"Perto de {self.planeta.currentText()}" if inter else
                                 f"Perto de {self.destino.currentText()}" if lag else "Perto da Lua")
        self.vista_longe.setVisible(i > 0)
        self.vista_perto.setVisible(i > 0)
        self.vista_rotas.setVisible(rdv or inter)
        if rdv or inter:
            self.vista_rotas.setChecked(True)
        elif self.vista_rotas.isChecked():
            self.vista_longe.setChecked(True)
        if lag:
            self.vista_perto.setChecked(True)
        self.velocidade.setCurrentText("1000000x" if inter else "100000x" if lag else "20000x" if lua else "1000x")
        self.resultado, self.diario = None, []      # descarta o do outro destino
        self.ao_mudar()

    def destino_mudou(self, i):
        self.arrumar_destino(i)
        self.calcular()

    def manter_mudou(self):
        self.arrumar_manter()
        self.calcular()

    def arrumar_manter(self):
        for chave in ("intervalo", "erro"):         # so valem com as correcoes
            self.campos[chave].setEnabled(self.manter.isChecked())

    def criterio_mudou(self):
        self.arrumar_criterio()
        self.calcular()

    def arrumar_criterio(self):
        livre = self.criterio.currentText() == rendezvous.CRITERIOS[3]
        for chave in ("sair", "viajar"):            # nos outros, so mostram a resposta
            self.campos[chave].setEnabled(livre)
        livre = self.criterio_p.currentText() == interplanetario.CRITERIOS[3]
        for chave in ("p_sair", "p_viajar"):
            self.campos[chave].setEnabled(livre)

    def escolher_ponto(self, saida, viagem):
        """Clique no mapa de rotas."""
        if self.calculando:
            return
        if self.resultado.get("inter"):
            self.escrever_viagem(self.resultado["mapa"]["inicio"] + saida, viagem)
            self.criterio_p.blockSignals(True)
            self.criterio_p.setCurrentText(interplanetario.CRITERIOS[3])
            self.criterio_p.blockSignals(False)
            self.criterio_mudou()
            return
        self.escrever_rota(saida, viagem)
        self.criterio.blockSignals(True)
        self.criterio.setCurrentText(rendezvous.CRITERIOS[3])
        self.criterio.blockSignals(False)
        self.criterio_mudou()

    def escrever_rota(self, saida, viagem):
        for chave, valor in (("sair", saida / 3600), ("viajar", viagem / 60)):
            self.campos[chave].blockSignals(True)       # isto nao e a pessoa digitando
            self.campos[chave].setText(f"{valor:.4f}".replace(".", ","))
            self.campos[chave].blockSignals(False)

    def escrever_viagem(self, saida, viagem):
        for chave, texto in (("p_sair", planetas.data_de(saida).strftime("%d/%m/%Y")),
                             ("p_viajar", f"{viagem / planetas.DIA:.1f}".replace(".", ","))):
            self.campos[chave].blockSignals(True)
            self.campos[chave].setText(texto)
            self.campos[chave].blockSignals(False)

    def da_terra_mudou(self):
        self.arrumar_da_terra()
        self.calcular()

    def arrumar_da_terra(self):
        sai = self.da_terra.isChecked()
        self.campos["saida"].setEnabled(sai)
        self.campos["viagem"].setEnabled(sai)
        self.campos["desvio"].setEnabled(not sai)   # quem viaja chega no ponto
        (self.vista_longe if sai else self.vista_perto).setChecked(True)

    # ------------------------------------------------------------------ missao
    def missao(self):
        """Tudo o que esta digitado neste modo (vai para o arquivo de missao)."""
        return dict(destino=self.destino.currentText(),
                    campos={k: c.text() for k, c in self.campos.items()},
                    precisa=self.precisa.isChecked(), manter=self.manter.isChecked(),
                    da_terra=self.da_terra.isChecked(), criterio=self.criterio.currentText(),
                    planeta=self.planeta.currentText(), captura=self.captura.isChecked(),
                    estilingues=[c.currentText() for c in self.passar],
                    todos=self.todos.isChecked(), criterio_p=self.criterio_p.currentText(),
                    estagios=[b.textos() for b in self.estagios],
                    escolhas=[c.currentIndex() for _, c in self.linhas_queima])

    def abrir_missao(self, m):
        """Preenche tudo e calcula uma vez so, no fim."""
        self.parar()
        self.destino.blockSignals(True)
        self.destino.setCurrentText(m["destino"])
        self.destino.blockSignals(False)
        for combo, texto in zip([self.planeta, *self.passar, self.criterio_p],
                                [m["planeta"], *m["estilingues"], m["criterio_p"]]):
            combo.blockSignals(True)
            combo.setCurrentText(texto)
            combo.blockSignals(False)
        self.captura.setChecked(m["captura"])
        self.todos.setChecked(m["todos"])
        self.campos["p_alto"].setEnabled(m["captura"])
        for chave, valor in m["campos"].items():
            self.campos[chave].setText(valor)
        for caixa, chave in ((self.precisa, "precisa"), (self.manter, "manter"),
                             (self.da_terra, "da_terra")):
            caixa.setChecked(m[chave])
        self.criterio.blockSignals(True)
        self.criterio.setCurrentText(m["criterio"])
        self.criterio.blockSignals(False)
        self.arrumar_criterio()
        self.arrumar_manter()
        self.arrumar_da_terra()
        self.vista_longe.setChecked(True)
        self.arrumar_destino(self.destino.currentIndex())
        if self.da_terra.isChecked():
            self.vista_longe.setChecked(True)
        for bloco in self.estagios:
            self.pilha.removeWidget(bloco)
            bloco.hide()
            bloco.deleteLater()
        self.estagios = []
        for textos in m["estagios"]:
            self.adicionar_estagio(textos)
        for (_, escolha), k in zip(self.linhas_queima, m["escolhas"]):
            escolha.blockSignals(True)
            escolha.setCurrentIndex(k)
            escolha.blockSignals(False)
        self.calcular()

    def escolha_mudou(self, _):
        if self.resultado:
            self.calcular()

    def pular_para_queima(self, i):
        if self.resultado and i < len(self.resultado["queimas"]):
            self.ir_para(self.resultado["queimas"][i])

    # ------------------------------------------------------------------ conta
    def campos_mudaram(self, *_):
        if self.resultado:
            self.aviso.setText("Campos mudaram: clique em Calcular.")
            pintar(self.aviso, LARANJA)

    def calcular(self):
        if self.calculando:             # o que mudou agora entra assim que esta conta acabar
            self.de_novo = True
            return

        def numero(chave, nome):
            try:
                return float(self.campos[chave].text().strip().replace(",", "."))
            except ValueError:
                raise ValueError(f"{nome}: digite um numero.")

        def ou_vazio(chave, nome):
            return numero(chave, nome) if self.campos[chave].text().strip() else None

        try:
            estagios, avisos = [], []
            for i, bloco in enumerate(self.estagios):
                textos = bloco.textos()
                nome = nome_estagio(i)
                try:
                    qtd = int(textos["qtd"])
                except ValueError:
                    qtd = 0
                if not 1 <= qtd <= 40:
                    raise ValueError(f"{nome}: quantidade de 1 a 40.")
                # a mesma montagem de tanque do lancamento (domos, parede etc.)
                e = self.sim.montar_estagio(nome, textos, qtd, 1, False, avisos)
                estagios.append(dict(prop=e.propelente, seca=e.estrutura,
                                     isp=e.isp_vac, empuxo=e.emp_vac))
            # indice 0 do combo = automatico (None)
            escolha = [c.currentIndex() - 1 if c.currentIndex() > 0 else None
                       for _, c in self.linhas_queima]
            carga = numero("carga", "Carga")
            if self.destino.currentIndex() == PLANETAS:
                def data(chave, nome):
                    try:
                        return datetime.strptime(self.campos[chave].text().strip(), "%d/%m/%Y")
                    except ValueError:
                        raise ValueError(f"{nome}: use uma data como 31/12/2028.")

                inicio, criterio, ponto = data("p_data", "Procurar a partir de"), None, None
                criterio = self.criterio_p.currentText()
                if criterio == interplanetario.CRITERIOS[3]:
                    ponto = ((data("p_sair", "Sair em") - inicio).total_seconds(),
                             numero("p_viajar", "Viajar por") * planetas.DIA)
                dados = (self.planeta.currentText(),
                         tuple(n for n in (c.currentText() for c in self.passar) if n != NINGUEM),
                         inicio, ou_vazio("p_anos", "Procurar por"),
                         numero("p_alt", "Orbita de partida"),
                         numero("p_inc", "Inclinacao de partida"),
                         numero("p_baixo", "Chegada, perigeu"),
                         ou_vazio("p_alto", "Chegada, apogeu") if self.captura.isChecked() else None,
                         self.captura.isChecked(), self.todos.isChecked(), criterio, estagios,
                         carga, escolha, ou_vazio("p_limite", "Gastar no maximo"), ponto)
                self.calcular_em_paralelo(lambda: interplanetario.planejar(*dados), avisos)
                return
            if self.destino.currentIndex() >= 3:
                viagem = (None, None)
                if self.da_terra.isChecked():
                    viagem = (numero("saida", "Orbita de partida"),
                              ou_vazio("viagem", "Tempo de viagem"))
                r = lagrange.planejar(
                    self.destino.currentText(), numero("desvio", "Desvio inicial"),
                    numero("dias", "Duracao"), self.manter.isChecked(),
                    numero("intervalo", "Intervalo"), numero("erro", "Erro das queimas"),
                    estagios, carga, escolha, *viagem)
            elif self.destino.currentIndex() == 2:
                def orbita(chave, nome):            # apogeu vazio = circular
                    perigeu = numero(chave, f"{nome}, perigeu")
                    apogeu = ou_vazio(chave + "_ap", f"{nome}, apogeu")
                    return (perigeu, perigeu if apogeu is None else apogeu,
                            numero(chave + "_inc", f"{nome}, inclinacao"))

                criterio, ponto = self.criterio.currentText(), None
                espera = ou_vazio("espera", "Espera maxima")
                if criterio == rendezvous.CRITERIOS[3]:
                    ponto = (numero("sair", "Sair em") * 3600,
                             numero("viajar", "Viajar por") * 60)
                r = rendezvous.planejar(
                    orbita("minha", "Sua nave"), orbita("alvo", "Alvo"),
                    numero("fase", "Angulo do alvo"), numero("giro", "Giro do perigeu"),
                    criterio, estagios, carga, escolha,
                    None if espera is None else espera * 3600,
                    ou_vazio("limite", "Gastar no maximo"), ponto)
                if ponto is None:
                    self.escrever_rota(*r["escolhida"][:2])
            elif self.destino.currentIndex() == 1:
                funcao = (lunar_preciso.planejar if self.precisa.isChecked()
                          else orbital.planejar_lua)
                r = funcao(
                    numero("partida", "Orbita de partida"), numero("lunar", "Orbita lunar"),
                    estagios, carga, escolha)
            else:
                r = orbital.planejar(
                    numero("alt1", "Altitude inicial"), numero("inc1", "Inclinacao inicial"),
                    numero("alt2", "Altitude final"), numero("inc2", "Inclinacao final"),
                    estagios, carga, escolha)
        except ValueError as erro:
            self.aviso.setText(str(erro))
            pintar(self.aviso, VERMELHO)
            return
        self.mostrar(r, avisos)

    def calcular_em_paralelo(self, conta, avisos):
        """A busca entre planetas pode levar muitos segundos: nao congela a janela."""
        self.calculando, self.de_novo = True, False
        self.parar()
        com = sum(x.currentText() != NINGUEM for x in self.passar)
        self.aviso.setText("Procurando a melhor rota entre os planetas..."
                           + (" Com 2 ou 3 estilingues, pode levar mais de um minuto."
                              if com > 1 else ""))
        pintar(self.aviso, FRACO)
        caixa, destino = {}, self.destino.currentIndex()

        def trabalhar():                # roda em outra thread: NAO mexe na tela
            try:
                caixa["r"] = conta()
            except ValueError as erro:
                caixa["erro"] = str(erro)
            except Exception as erro:
                caixa["erro"] = f"Erro na conta: {erro}"

        linha = Thread(target=trabalhar, daemon=True)
        linha.start()

        def conferir():                 # roda na thread da janela, de 100 em 100 ms
            if linha.is_alive():
                QTimer.singleShot(100, conferir)
                return
            self.calculando = False
            if self.de_novo or self.destino.currentIndex() != destino:
                self.calcular()
            elif "r" in caixa:
                r = caixa["r"]
                if self.criterio_p.currentText() != interplanetario.CRITERIOS[3]:
                    self.escrever_viagem(r["mapa"]["inicio"] + r["escolhida"][0],
                                         r["escolhida"][1])
                self.mostrar(r, avisos)
            else:
                self.aviso.setText(caixa["erro"])
                pintar(self.aviso, VERMELHO)

        conferir()

    def mostrar(self, r, avisos):
        """Poe um resultado na tela."""
        self.parar()
        self.resultado = r
        self.diario = diario.da_orbita(r, avisos)
        self.ao_mudar()
        self.aviso.setText("; ".join(sorted(set(avisos))))
        pintar(self.aviso, LARANJA)

        if r.get("fim"):
            texto, cor = {"fugiu": "ESCAPOU do ponto."}.get(
                r["fim"], f"BATEU na {r['fim']}."), VERMELHO
        elif r.get("lag") and not r["dvs"]:
            texto, cor = "À DERIVA: sem queimas de correção.", LARANJA
        elif r["sobra"] < 0:
            texto, cor = f"NÃO CHEGA: faltam {-r['sobra']:.0f} m/s.", VERMELHO
        else:
            texto, cor = f"VIÁVEL: sobram {r['sobra']:.0f} m/s.", VERDE
        # queima longa demais estraga a aproximacao de queima instantanea
        maior = max(q["duracao"] for q in r["detalhes"]) if r["detalhes"] else 0.0
        if maior > 0.1 * r["periodo_inicial"]:
            texto += (f"\nATENÇÃO: queima de {tempo_legivel(maior)}, longa para "
                      "a conta instantânea: o Δv real será maior.")
            cor = LARANJA if cor == VERDE else cor
        self.veredito.setText(texto)
        pintar(self.veredito, cor)

        resumo = f"Total: {r['total']:.0f} m/s"
        if r["transferencia"]:
            nome = "Viagem" if r.get("lua") or r.get("lag") or r.get("inter") else "Transferência"
            resumo += f"   |   {nome}: {tempo_legivel(r['transferencia'])}"
        if r.get("nota"):
            resumo += "\n" + r["nota"]
        self.resumo.setText(resumo)

        for i, (botao, escolha) in enumerate(self.linhas_queima):
            existe = i < len(r["dvs"])
            botao.setVisible(existe)
            escolha.setVisible(existe)
            if not existe:
                continue
            q = r["detalhes"][i]
            quem = " + ".join(f"{k + 1}º" for k in q["usados"]) or "nenhum"
            if r.get("nomes"):
                titulo = r["nomes"][i]
            elif r.get("lua"):
                titulo = ("Ida (TLI)", "Captura (LOI)")[i]
            else:
                titulo = f"Queima {i + 1}"
            texto = (f"{titulo}:  {r['dvs'][i]:.{1 if r['dvs'][i] < 10 else 0}f} m/s  ({quem} est., "
                     f"{tempo_legivel(q['duracao'])})")
            if q["falta"] > 1e-6:
                texto += f"  faltam {q['falta']:.0f}"
            if q["descartado"] > 1:
                texto += f"\n     solta {q['descartado'] / 1000:.2f} t de propelente sem usar"
            botao.setProperty("texto", texto)

        self.montar_graficos()
        self.ir_para(0)

    # ------------------------------------------------------------------ gráficos
    def montar_graficos(self):
        self.figura.clear()
        self.curvas, self.fundo = [], None
        d = self.resultado["series"]
        lua, lag = self.resultado.get("lua"), self.resultado.get("lag")
        self.divisor, unidade = (86400, "dias") if lua or lag or self.resultado.get("inter") else (3600, "horas")
        horas = [t / self.divisor for t in d["t"]]
        eixos = self.figura.subplots(2, 2, sharex=True).flat
        paineis = (("h", "Altitude: Terra, depois Lua (km)" if lua else "Altitude (km)"), ("v", "Velocidade (m/s)"),
                   ("prop", "Propelente (t)"), ("gasto", "Δv gasto (m/s)"))
        if lag:
            nome = self.resultado["nome"]
            paineis = (("dist", f"Distância até {nome} (km)"),
                       ("v", f"Velocidade em relação a {nome} (m/s)")) + paineis[2:]
        if self.resultado.get("inter"):
            paineis = (("h", "Distância até o Sol (milhões de km)"),
                       ("v", "Velocidade em relação ao Sol (km/s)")) + paineis[2:]
        for eixo, (chave, titulo) in zip(eixos, paineis):
            eixo.plot(horas, d[chave], color="#d5d8de")
            linha, = eixo.plot([], [], color=AZUL, animated=True)
            ponto, = eixo.plot([], [], "o", color=TEXTO, markersize=4, animated=True)
            self.curvas.append((chave, eixo, linha, ponto))
            eixo.set_title(titulo, fontsize=9)
            if eixo.get_subplotspec().is_last_row():
                eixo.set_xlabel(unidade, fontsize=7, labelpad=1)
            eixo.tick_params(labelsize=7)
            eixo.grid(True, alpha=0.4)
            eixo.ticklabel_format(axis="y", useOffset=False)    # sem "+1.934e2"
            for t in self.resultado["queimas"]:
                eixo.axvline(t / self.divisor, color=VERMELHO, linestyle="--", linewidth=0.8)
        self.figura.subplots_adjust(left=0.11, right=0.97, top=0.92, bottom=0.15,
                                    wspace=0.3, hspace=0.35)
        self.tela_graficos.draw()

    def _guardar_fundo(self, _):
        if self.curvas and not self.tela_graficos.is_saving():
            self.fundo = self.tela_graficos.copy_from_bbox(self.figura.bbox)
            for _, eixo, linha, ponto in self.curvas:
                eixo.draw_artist(linha)
                eixo.draw_artist(ponto)

    # ------------------------------------------------------------------ tempo
    def indice(self):
        return max(bisect_right(self.resultado["series"]["t"], self.agora) - 1, 0)

    def barra_mexeu(self, valor):
        if self.resultado:
            self.ir_para(self.resultado["series"]["t"][-1] * valor / 10_000)

    def ir_para(self, t):
        r = self.resultado
        if not r:
            return
        d = r["series"]
        self.agora = min(max(t, 0.0), d["t"][-1])
        self.barra_tempo.blockSignals(True)
        self.barra_tempo.setValue(round(10_000 * self.agora / d["t"][-1]))
        self.barra_tempo.blockSignals(False)

        # no instante exato de uma queima, mostra o estado DEPOIS dela
        i = self.indice()
        valores = dict(t=f"T+{tempo_legivel(d['t'][i])}", h=f"{d['h'][i]:.0f} km",
                       v=f"{d['v'][i]:.0f} m/s", inc="plano da Lua" if r.get("lua") else f"{d['inc'][i]:.1f} graus",
                       prop=f"{d['prop'][i]:.2f} t",
                       dv=f"{d['dv'][i]:.0f} m/s", est=nome_estagio(d["estagio"][i]))
        if r.get("lag"):
            valores["h"] = f"a {d['dist'][i]:.0f} km de {r['nome']}"
            valores["v"] = f"{d['v'][i]:.2f} m/s do ponto"
            valores["inc"] = "plano da Lua"
        if r.get("inter"):
            valores["h"] = f"{d['h'][i]:.1f} milhões de km do Sol".replace(".", ",")
            valores["v"] = f"{d['v'][i]:.1f} km/s (Sol)".replace(".", ",")
            valores["inc"] = f"{r['caminho'][-1]} a {d['dist'][i]:.1f} mi de km".replace(".", ",")
        self.nomes_trocados["h"].setText("Posição" if r.get("inter") else "Altitude")
        self.nomes_trocados["inc"].setText("Destino" if r.get("inter") else "Inclinação")
        for chave, texto in valores.items():
            self.telemetria[chave].setText(texto)

        for (botao, _), instante in zip(self.linhas_queima, r["queimas"]):
            passou = self.agora >= instante - 1e-6
            botao.setText(("● " if passou else "○ ") + botao.property("texto"))
            botao.setStyleSheet(f"color: {TEXTO if passou else FRACO};")

        for chave, eixo, linha, ponto in self.curvas:
            linha.set_data([x / self.divisor for x in d["t"][:i + 1]], d[chave][:i + 1])
            ponto.set_data([d["t"][i] / self.divisor], [d[chave][i]])
        if self.fundo is not None:
            self.tela_graficos.restore_region(self.fundo)
            for _, eixo, linha, ponto in self.curvas:
                eixo.draw_artist(linha)
                eixo.draw_artist(ponto)
            self.tela_graficos.blit(self.figura.bbox)
        self.mapa.update()

    def play(self):
        if self.relogio.isActive():
            self.parar()
            return
        if not self.resultado:
            return
        if self.agora >= self.resultado["series"]["t"][-1]:
            self.ir_para(0)
        self.antes = perf_counter()
        self.botao_play.setText("Pausa")
        self.relogio.start()

    def passo(self):
        agora = perf_counter()
        vezes = int(self.velocidade.currentText()[:-1])
        self.ir_para(self.agora + (agora - self.antes) * vezes)
        self.antes = agora
        if self.agora >= self.resultado["series"]["t"][-1]:
            self.parar()

    def parar(self):
        self.relogio.stop()
        self.botao_play.setText("Play")
