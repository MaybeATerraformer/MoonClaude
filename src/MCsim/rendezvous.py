"""Rendezvous: encontrar um alvo que esta em outra orbita (mesmo plano).

Longe: orbitas circulares, espera pela janela e transferencia de Hohmann.
Perto: equacoes de Clohessy-Wiltshire, que descrevem o movimento VISTO DO ALVO:
    x = para cima (afastando da Terra)     y = para frente (sentido da orbita)
"""
import math

import orbital
from orbital import MU, RAIO

PONTO_DE_ESPERA = 1000      # m atras do alvo, onde a transferencia termina


def cw(estado, n, t):
    """(x, y, vx, vy) depois de t segundos, sem motor. n = rad/s do alvo."""
    x, y, vx, vy = estado
    s, c = math.sin(n * t), math.cos(n * t)
    return ((4 - 3 * c) * x + s / n * vx + 2 * (1 - c) / n * vy,
            6 * (s - n * t) * x + y - 2 * (1 - c) / n * vx + (4 * s - 3 * n * t) / n * vy,
            3 * n * s * x + c * vx + 2 * s * vy,
            6 * n * (c - 1) * x - 2 * s * vx + (4 * c - 3) * vy)


def velocidade_para(x, y, destino_x, destino_y, n, t):
    """Velocidade inicial que leva de (x, y) ate o destino em t segundos."""
    # o caminho e linear na velocidade: basta resolver um sistema 2x2
    livre = cw((x, y, 0, 0), n, t)
    so_vx = cw((0, 0, 1, 0), n, t)
    so_vy = cw((0, 0, 0, 1), n, t)
    a, b, c, d = so_vx[0], so_vy[0], so_vx[1], so_vy[1]
    ex, ey = destino_x - livre[0], destino_y - livre[1]
    det = a * d - b * c
    return (ex * d - b * ey) / det, (a * ey - ex * c) / det


def planejar(alt1, alt2, fase, estagios, carga, escolha=()):
    """alt1: sua orbita, alt2: a do alvo (km). fase: graus que o alvo esta a frente."""
    for alt in (alt1, alt2):
        if not orbital.ALT_MIN <= alt <= 2000:
            raise ValueError(f"Rendezvous: altitudes de {orbital.ALT_MIN} a 2000 km.")
    if abs(alt1 - alt2) < 10:
        raise ValueError("Use pelo menos 10 km de diferenca: na mesma altura o alvo "
                         "nunca se aproxima.")
    if not 0 <= fase < 360:
        raise ValueError("Angulo do alvo: use de 0 a 359 graus.")
    if not estagios or carga < 0 or any(min(e.values()) <= 0 for e in estagios):
        raise ValueError("Massas, Isp e empuxo precisam ser maiores que zero.")

    r1, r2 = RAIO + alt1 * 1000, RAIO + alt2 * 1000
    a = (r1 + r2) / 2
    e = abs(r2 - r1) / (r1 + r2)
    n1, n2 = math.sqrt(MU / r1**3), math.sqrt(MU / r2**3)
    meia = math.pi * math.sqrt(a**3 / MU)
    sobe = r2 > r1

    # angulo que o alvo precisa ter a frente na hora de sair
    saida = math.pi - n2 * meia + PONTO_DE_ESPERA / r2
    fase0 = math.radians(fase)
    sinodico = 2 * math.pi / abs(n1 - n2)           # tempo entre duas janelas
    espera = ((saida - fase0) / (n2 - n1)) % sinodico

    # aproximacao final: 1/4 de volta, do ponto de espera ate o alvo
    t_apro = math.pi / (2 * n2)
    vx0, vy0 = velocidade_para(0, -PONTO_DE_ESPERA, 0, 0, n2, t_apro)
    fim = cw((0, -PONTO_DE_ESPERA, vx0, vy0), n2, t_apro)

    dvs = [abs(orbital.vis_viva(r1, a) - orbital.v_circular(r1)),
           abs(orbital.v_circular(r2) - orbital.vis_viva(r2, a)),
           math.hypot(vx0, vy0), math.hypot(fim[2], fim[3])]
    detalhes, estados = orbital.gastar(dvs, estagios, carga, escolha)
    falta = sum(q["falta"] for q in detalhes)

    d = {k: [] for k in ("t", "h", "v", "prop", "gasto", "dv", "estagio", "inc",
                         "px", "py", "ax", "ay", "rx", "ry", "dist")}
    feitas = 0

    def ponto(t, r, v, ang, rel=None):
        """rel = (x, y) visto do alvo; se nao vier, calcula pelas duas posicoes."""
        alvo = fase0 + n2 * t
        if rel:
            ang = alvo + rel[1] / r2
            r = r2 + rel[0]
            dist = math.hypot(*rel)
        else:
            dif = ang - alvo
            rel = (r * math.cos(dif) - r2, r * math.sin(dif))
            dist = math.hypot(*rel)
        d["t"].append(t)
        d["h"].append((r - RAIO) / 1000)
        d["v"].append(v)
        d["prop"].append(estados[feitas]["prop"] / 1000)
        d["gasto"].append(sum(dvs[:feitas]))
        d["dv"].append(estados[feitas]["dv"])
        d["estagio"].append(estados[feitas]["k"])
        d["inc"].append(0.0)
        d["px"].append(r * math.cos(ang))
        d["py"].append(r * math.sin(ang))
        d["ax"].append(r2 * math.cos(alvo))
        d["ay"].append(r2 * math.sin(alvo))
        d["rx"].append(rel[0])
        d["ry"].append(rel[1])
        d["dist"].append(dist)

    # 1) espera na sua orbita
    voltas = espera * n1 / (2 * math.pi)
    passos = max(200, min(int(voltas * 60), 6000))
    for i in range(passos + 1):
        t = espera * i / passos
        ponto(t, r1, orbital.v_circular(r1), n1 * t)
    feitas = 1
    # 2) meia elipse (equacao de Kepler)
    e0 = 0.0 if sobe else math.pi
    escala = math.sqrt(a**3 / MU)
    for i in range(301):
        E = e0 + math.pi * i / 300
        r = a * (1 - e * math.cos(E))
        nu = math.atan2(math.sqrt(1 - e * e) * math.sin(E), math.cos(E) - e)
        avanco = math.pi * i / 300 if i in (0, 300) else (nu - e0) % (2 * math.pi)
        ponto(espera + escala * (E - e * math.sin(E) - e0), r,
              orbital.vis_viva(r, a), n1 * espera + avanco)
    chegada = espera + meia
    feitas = 3                      # circulariza e ja comeca a aproximacao
    # 3) aproximacao final, vista do alvo
    for i in range(301):
        dt = t_apro * i / 300
        x, y, vx, vy = cw((0, -PONTO_DE_ESPERA, vx0, vy0), n2, dt)
        ponto(chegada + dt, r2, orbital.v_circular(r2), 0, rel=(x, y))
    feitas = 4
    for i in range(101):
        ponto(chegada + t_apro + 600 * i / 100, r2, orbital.v_circular(r2), 0, rel=(0.0, 0.0))

    nota = (f"Espera pela janela: {espera / 3600:.1f} h. As duas últimas queimas são "
            f"a aproximação, a partir de {PONTO_DE_ESPERA} m atrás do alvo.")
    return dict(rdv=True, dvs=dvs, total=sum(dvs), detalhes=detalhes, series=d,
                sobra=-falta if falta > 1e-6 else estados[-1]["dv"],
                queimas=[espera, chegada, chegada, chegada + t_apro], r1=r1, r2=r2,
                transferencia=meia, periodo_inicial=2 * math.pi / n1, nota=nota,
                nomes=("Saída", "Chegada", "Aproximar", "Frear"))
