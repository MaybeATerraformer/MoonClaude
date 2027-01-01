"""Onde cada planeta esta em qualquer data entre 1800 e 2050.

Usa a tabela do JPL "Approximate Positions of the Planets" (E. M. Standish):
    https://ssd.jpl.nasa.gov/planets/approx_pos.html
Cada orbita e uma elipse que muda bem devagar. Comparando com as posicoes completas
do JPL (DE421) de 2000 a 2049, o erro medio foi de 6 mil km na Terra, 30 mil em Marte,
650 mil em Jupiter e 2,6 milhoes em Saturno (o pior).

Eixos: Sol na origem, plano da orbita da Terra (ecliptica) do ano 2000.
Tempo: segundos desde 1/1/2000 as 12 h ("J2000").
A "Terra" da tabela e o centro de massa Terra-Lua (ate 4.700 km do centro da Terra).
"""
from datetime import datetime, timedelta

import numpy as np

DIA = 86400.0
SECULO = 36525 * DIA
UA = 149_597_870_700.0              # m
MU_SOL = 1.32712440018e20           # m^3/s^2 (JPL). Com menos casas, a viagem erra a data
J2000 = datetime(2000, 1, 1, 12)
PRIMEIRO, ULTIMO = datetime(1950, 1, 1), datetime(2050, 1, 1)
OBLIQUIDADE = np.radians(23.43928)  # entre o equador da Terra e a ecliptica
# para que lado aponta o polo norte da Terra, nos eixos da ecliptica
POLO_DA_TERRA = np.array([0.0, np.sin(OBLIQUIDADE), np.cos(OBLIQUIDADE)])

# mu (m^3/s^2), raio (m), altitude minima segura (km)
# e a (UA), excentricidade, inclinacao, longitude media, do perielio e do no (graus),
# seguidos de quanto cada um muda por seculo
PLANETAS = {
    "Mercúrio": (2.2031868e13, 2_439_700, 50,
                 (0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593),
                 (0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081)),
    "Vênus": (3.24858592e14, 6_051_800, 200,
              (0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
              (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "Terra": (3.986004418e14, 6_378_137, 150,
              (1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0),
              (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "Marte": (4.282837e13, 3_396_190, 150,
              (1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
              (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "Júpiter": (1.26686534e17, 71_492_000, 2000,
                (5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909),
                (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "Saturno": (3.7931187e16, 60_268_000, 2000,
                (9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
                (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
    "Urano": (5.793939e15, 25_559_000, 1000,
              (19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503),
              (-0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589)),
    "Netuno": (6.836529e15, 24_764_000, 1000,
               (30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574),
               (0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664)),
}


def mu_de(nome):
    return PLANETAS[nome][0]


def raio_de(nome):
    return float(PLANETAS[nome][1])


def segundos(data):
    """datetime -> segundos desde J2000."""
    return (data - J2000).total_seconds()


def data_de(t):
    return J2000 + timedelta(seconds=float(t))


def periodo_de(nome):
    """Quanto dura o ano do planeta (s)."""
    return 2 * np.pi * np.sqrt((PLANETAS[nome][3][0] * UA) ** 3 / MU_SOL)


def posicao(nome, t):
    """Posicao (m) do planeta em relacao ao Sol. t (s) pode ser uma lista."""
    t = np.asarray(t, float)
    base, ritmo = PLANETAS[nome][3:]
    a, e, i, L, longo, no = (b + c * t / SECULO for b, c in zip(base, ritmo))
    a = a * UA
    i, no, w = np.radians(i), np.radians(no), np.radians(longo - no)
    M = np.radians((L - longo + 180) % 360 - 180)
    E = M + e * np.sin(M)
    for _ in range(8):                          # Newton: M = E - e sen E
        E = E - (E - e * np.sin(E) - M) / (1 - e * np.cos(E))
    x, y = a * (np.cos(E) - e), a * np.sqrt(1 - e * e) * np.sin(E)
    # do plano da orbita para os eixos da ecliptica
    cw, sw, cn, sn, ci, si = np.cos(w), np.sin(w), np.cos(no), np.sin(no), np.cos(i), np.sin(i)
    return np.stack([x * (cw * cn - sw * sn * ci) + y * (-sw * cn - cw * sn * ci),
                     x * (cw * sn + sw * cn * ci) + y * (-sw * sn + cw * cn * ci),
                     x * sw * si + y * cw * si], -1)


def estado(nome, t):
    """(posicao m, velocidade m/s) do planeta em relacao ao Sol.

    A velocidade sai da propria posicao, 100 s antes e depois. Assim as duas combinam
    entre si, o que a mira da viagem exige.
    """
    t = np.asarray(t, float)
    return posicao(nome, t), (posicao(nome, t + 100) - posicao(nome, t - 100)) / 200
