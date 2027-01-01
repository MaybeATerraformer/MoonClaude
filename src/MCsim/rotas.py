"""Orbitas em 3D e o problema de Lambert, para qualquer corpo central.

Orbita:  onde a nave esta em qualquer instante, sabendo posicao e velocidade
         em um so (equacao de Kepler; vale para elipse e para hiperbole).
lambert: que velocidade leva de um ponto a outro em um tempo escolhido?

Tudo aceita listas de tempos do numpy: assim da para testar milhares de rotas
de uma vez. Os vetores ficam na ultima dimensao (x, y, z).
"""
import numpy as np

from orbital import MU, RAIO


def tamanho(v):
    return np.sqrt(np.sum(v * v, axis=-1))


def _escalar(a, b):
    return np.sum(a * b, axis=-1)


class Orbita:
    """Orbita que passa por r (m) com velocidade v (m/s) no instante t0 (s)."""

    def __init__(self, r, v, t0=0.0, mu=MU):
        r, v = np.asarray(r, float), np.asarray(v, float)
        self.mu, self.t0 = mu, t0
        dist = tamanho(r)
        h = np.cross(r, v)                              # momento angular por kg
        self.normal = h / tamanho(h)
        self.a = 1 / (2 / dist - _escalar(v, v) / mu)   # negativo na hiperbole
        exc = np.cross(v, h) / mu - r / dist            # aponta para o perigeu
        self.e = float(tamanho(exc))
        if self.e < 1e-9:                               # circulo: nao tem perigeu
            self.e, exc = 0.0, r
        self.p = exc / tamanho(exc)                     # eixos no plano da orbita
        self.q = np.cross(self.normal, self.p)
        self.n = np.sqrt(mu / abs(self.a) ** 3)         # rad/s, em media
        self.periodo = 2 * np.pi / self.n if self.a > 0 else np.inf
        self.perigeu = self.a * (1 - self.e)            # raio, m
        # "anomalia media" em t0: um angulo que cresce sempre no mesmo ritmo
        x, y = _escalar(r, self.p), _escalar(r, self.q)
        if self.a > 0:
            E = np.arctan2(y / np.sqrt(1 - self.e**2), x + self.a * self.e)
            self.m0 = E - self.e * np.sin(E)
        else:
            H = np.arcsinh(y / (-self.a * np.sqrt(self.e**2 - 1)))
            self.m0 = self.e * np.sinh(H) - H

    def em(self, t):
        """(posicoes, velocidades) nos instantes t."""
        M = self.m0 + self.n * (np.asarray(t, float) - self.t0)
        a, e = self.a, self.e
        if a > 0:
            M = np.mod(M + np.pi, 2 * np.pi) - np.pi
            E = M + e * np.sin(M)
            for _ in range(50):                         # Newton: M = E - e sen E
                passo = (E - e * np.sin(E) - M) / (1 - e * np.cos(E))
                E = E - np.clip(passo, -1, 1)
                if np.max(np.abs(passo)) < 1e-14:
                    break
            b = a * np.sqrt(1 - e * e)
            x, y = a * (np.cos(E) - e), b * np.sin(E)
            ritmo = self.n / (1 - e * np.cos(E))        # dE/dt
            vx, vy = -a * np.sin(E) * ritmo, b * np.cos(E) * ritmo
        else:
            H = np.arcsinh(M / e)
            for _ in range(50):                         # M = e senh H - H
                passo = (e * np.sinh(H) - H - M) / (e * np.cosh(H) - 1)
                H = H - np.clip(passo, -1, 1)
                if np.max(np.abs(passo)) < 1e-14:
                    break
            b = -a * np.sqrt(e * e - 1)
            x, y = a * (np.cosh(H) - e), b * np.sinh(H)
            ritmo = self.n / (e * np.cosh(H) - 1)
            vx, vy = a * np.sinh(H) * ritmo, b * np.cosh(H) * ritmo
        monta = lambda i, j: np.multiply.outer(i, self.p) + np.multiply.outer(j, self.q)
        return monta(x, y), monta(vx, vy)


def orbita_de(perigeu, apogeu, inclinacao, arg_perigeu, posicao, mu=MU, raio=RAIO):
    """Orbita a partir dos numeros da tela, em km e graus.

    arg_perigeu: do no (onde a orbita cruza o plano de referencia) ate o perigeu.
    posicao: do no ate onde a nave esta em t = 0. Os dois no sentido do movimento.
    """
    rp, ra = raio + perigeu * 1000, raio + apogeu * 1000
    a, e = (rp + ra) / 2, (ra - rp) / (ra + rp)
    i, w = np.radians(inclinacao), np.radians(arg_perigeu)
    nu = np.radians(posicao) - w                        # angulo a partir do perigeu
    semi = a * (1 - e * e)
    r = semi / (1 + e * np.cos(nu))
    u = nu + w
    lado = np.array([0.0, np.cos(i), np.sin(i)])        # 90 graus a frente do no
    no = np.array([1.0, 0.0, 0.0])
    fora = np.cos(u) * no + np.sin(u) * lado            # para cima
    frente = -np.sin(u) * no + np.cos(u) * lado
    k = np.sqrt(mu / semi)
    return Orbita(r * fora, k * (e * np.sin(nu) * fora + (1 + e * np.cos(nu)) * frente), mu=mu)


def _stumpff(z):
    """C(z) e S(z): juntam elipse (z > 0), parabola (0) e hiperbole (z < 0)."""
    z = np.asarray(z, float)
    s = np.sqrt(np.abs(z))
    perto, hiperbole = s < 0.03, z < 0                  # perto de 0: serie de Taylor
    s = np.where(perto, 1.0, s)
    # 1 - cos s = 2 sen^2(s/2): perto de uma volta completa, 1 - cos s daria zero
    C, S = 2 * (np.sin(s / 2) / s) ** 2, (s - np.sin(s)) / s**3
    if hiperbole.any():
        C = np.where(hiperbole, (np.cosh(s) - 1) / s**2, C)
        S = np.where(hiperbole, (np.sinh(s) - s) / s**3, S)
    if perto.any():
        C = np.where(perto, 1 / 2 - z / 24 + z * z / 720, C)
        S = np.where(perto, 1 / 6 - z / 120 + z * z / 5040, S)
    return C, S


def _raiz(f, a, b, fa, fb, serve):
    """Onde f vale zero, entre a e b (um intervalo por casa; so importam as de "serve").

    Chandrupatla (1997): usa a parabola deitada pelos tres ultimos pontos quando ela e
    confiavel, e a metade do intervalo quando nao e.
    """
    c, fc, passo = a, fa, np.full(np.shape(a), 0.5)
    for _ in range(60):
        x = a + passo * (b - a)
        fx = f(x)
        mesmo = np.sign(fx) == np.sign(fa)
        c, fc = np.where(mesmo, a, b), np.where(mesmo, fa, fb)
        b, fb = np.where(mesmo, b, a), np.where(mesmo, fb, fa)
        a, fa = x, fx                                   # a e sempre o ponto mais novo
        largura = np.abs(b - a)
        folga = 1e-14 * (1 + np.abs(a)) / largura
        if np.all(~serve | (fa == 0) | (folga > 0.5)):
            break
        xi, fi = (a - b) / (c - b), (fa - fb) / (fc - fb)
        boa = (fi**2 < xi) & ((1 - fi) ** 2 < 1 - xi)
        curva = (fa / (fb - fa) * fc / (fb - fc)
                 + (c - a) / (b - a) * fa / (fc - fa) * fb / (fc - fb))
        passo = np.where(boa & np.isfinite(curva), curva, 0.5)
        passo = np.clip(passo, np.minimum(folga, 0.5), np.maximum(1 - folga, 0.5))
    return np.where(np.abs(fb) < np.abs(fa), b, a)


def lambert(r1, r2, tempo, normal, mu=MU):
    """Velocidades na saida e na chegada para ir de r1 a r2 em "tempo" segundos.

    Viaja no sentido da orbita de vetor "normal", com menos de uma volta.
    Metodo das variaveis universais (Curtis, "Orbital Mechanics", cap. 5). No lugar
    de Newton, o metodo de Chandrupatla: a raiz fica sempre cercada, como na bissecao,
    mas a cerca fecha com uma curva que passa pelos tres ultimos pontos.
    Onde nao ha solucao, devolve nan.
    """
    d1, d2 = tamanho(r1), tamanho(r2)
    cruz = np.cross(r1, r2)
    cosseno = np.clip(_escalar(r1, r2) / (d1 * d2), -1, 1)
    # o seno sai do produto vetorial: perto de 180 graus, arccos perderia precisao
    seno = np.where(_escalar(cruz, normal) < 0, -1, 1) * tamanho(cruz) / (d1 * d2)
    with np.errstate(all="ignore"):
        A = seno * np.sqrt(d1 * d2 / (1 - cosseno))

        def voo(z):
            C, S = _stumpff(z)
            y = d1 + d2 + A * (z * S - 1) / np.sqrt(C)
            t = ((y / C) ** 1.5 * S + A * np.sqrt(y)) / np.sqrt(mu)
            return y, np.where(y > 0, t, 0.0)           # y < 0: z baixo demais

        baixo = np.full(np.shape(seno), -60.0)
        alto = np.full(np.shape(seno), 4 * np.pi**2 * (1 - 1e-9))
        erro = lambda z: np.arctan(np.log(voo(z)[1] / tempo))     # o tempo cresce com z
        f_baixo, f_alto = erro(baixo), erro(alto)
        serve = (f_baixo < 0) & (f_alto > 0)
        y = voo(_raiz(erro, baixo, alto, f_baixo, f_alto, serve))[0]
        f, g, gp = 1 - y / d1, A * np.sqrt(y / mu), 1 - y / d2
        serve &= np.abs(seno) > 1e-6          # 0 ou 180 graus: plano indefinido
        g = np.where(serve, g, np.nan)[..., None]
        v1 = (r2 - f[..., None] * r1) / g
        return v1, (gp[..., None] * r2 - r1) / g


def raio_minimo(r1, v1, r2, v2, normal, mu=MU):
    """O ponto mais baixo (m, do centro) do caminho de r1 ate r2."""
    with np.errstate(all="ignore"):
        h = tamanho(np.cross(r1, v1))
        d1 = tamanho(r1)
        exc = np.cross(v1, np.cross(r1, v1)) / mu - r1 / d1[..., None]
        perigeu = h * h / mu / (1 + tamanho(exc))
        desce, sobe = _escalar(r1, v1) < 0, _escalar(r2, v2) > 0
        longa = _escalar(np.cross(r1, r2), normal) < 0          # mais de 180 graus
        # saiu descendo e chegou subindo = passou pelo perigeu. Se nos dois pontos
        # faz a mesma coisa, so passou se deu mais de meia volta.
        passa = np.where(desce == sobe, desce, longa)
        return np.where(passa, perigeu, np.minimum(d1, tamanho(r2)))
