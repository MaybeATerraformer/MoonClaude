"""Viagem a Lua com a trajetoria "precisa": Terra e Lua puxando o tempo todo.

A conta pesada esta em orbital.cpp. Aqui ficam a ponte com o C++ (ctypes) e a
busca da queima que faz a nave chegar na altura certa.
"""
import ctypes
import math
import os

import jacobi
import orbital
from orbital import G0, MU, RAIO
import caminhos                                         # acha a PySpace em src/libs
from parameters import Gravities, MoonsDistances, Radius

MAX_LINHAS = 100_000
_lib = None


def biblioteca():
    """Carrega a liborbital.so (desta pasta ou de ../CppPhysics)."""
    global _lib
    if _lib:
        return _lib
    aqui = os.path.dirname(os.path.abspath(__file__))
    for pasta in (aqui, os.path.join(aqui, "..", "CppPhysics")):
        for ext in caminhos.EXTENSOES:                  # .dll (Windows) ou .so (Linux)
            caminho = os.path.join(pasta, "liborbital" + ext)
            if not os.path.exists(caminho):
                continue
            lib = ctypes.CDLL(caminho)
            vetor = ctypes.POINTER(ctypes.c_double)
            lib.propagar.argtypes = [vetor, ctypes.c_double, ctypes.c_double, vetor,
                                     ctypes.c_int, vetor, ctypes.c_int]
            _lib = lib
            return lib
    raise ValueError("Falta compilar: g++ -std=c++17 -O2 -shared -fPIC "
                     "CppPhysics/orbital.cpp -o CppPhysics/liborbital.so "
                     "(no Windows: -static e liborbital.dll)")


def propagar(estado, t0, t_fim, sistema, parar=False):
    """Devolve a lista de (t, x, y, vx, vy)."""
    saida = (ctypes.c_double * (5 * MAX_LINHAS))()
    n = biblioteca().propagar((ctypes.c_double * 4)(*estado), t0, t_fim,
                              (ctypes.c_double * 6)(*sistema), int(parar),
                              saida, MAX_LINHAS)
    return [tuple(saida[5 * i:5 * i + 5]) for i in range(n)]


class Viagem:
    """Os numeros fixos de uma viagem: orbitas pedidas e a Lua."""

    def __init__(self, alt1, alt_lua):
        self.mu_l, self.raio_l = Gravities.luaG, Radius.luaR * 1000
        self.D = MoonsDistances.EarLua * 1000
        self.w = math.sqrt((MU + self.mu_l) / self.D**3)
        self.r1, self.rp = RAIO + alt1 * 1000, self.raio_l + alt_lua * 1000
        self.soi = self.D * (self.mu_l / MU) ** 0.4

    def relativo(self, linha, theta0):
        """Posicao e velocidade da nave em relacao a Lua: (x, y, vx, vy)."""
        t, x, y, vx, vy = linha
        ang = theta0 + self.w * t
        c, s = math.cos(ang), math.sin(ang)
        return (x - self.D * c, y - self.D * s,
                vx + self.D * self.w * s, vy - self.D * self.w * c)

    def voar(self, dv, theta0):
        """Queima a ida em angulo 0 e voa ate o ponto mais perto da Lua.

        Devolve (linhas, erro_lado): a distancia minima COM SINAL, positiva
        quando a nave passa girando no sentido anti-horario em volta da Lua.
        """
        inicio = (self.r1, 0.0, 0.0, orbital.v_circular(self.r1) + dv)
        sistema = (MU, self.mu_l, self.D, self.w, self.raio_l, theta0)
        linhas = propagar(inicio, 0.0, 9 * 86400, sistema, parar=True)
        x, y, vx, vy = self.relativo(linhas[-1], theta0)
        giro = x * vy - y * vx
        d = math.hypot(x, y)
        if d < 0.8 * self.raio_l * 1.01:        # parou antes: estima pela conica
            v2 = vx * vx + vy * vy
            a = 1 / (2 / d - v2 / self.mu_l)
            e = math.sqrt(max(1 - giro**2 / (self.mu_l * a), 0))
            d = a * (1 - e)
        return linhas, math.copysign(d, giro)

    def buscar(self, dv, nominal):
        """Acha o angulo da Lua (instante de partida) que passa na altura pedida."""
        passos = [nominal + math.radians(k) for k in range(-60, 61, 4)]
        erros = [self.voar(dv, th)[1] - self.rp for th in passos]
        achados = []
        for i in range(len(passos) - 1):
            if erros[i] * erros[i + 1] >= 0 or abs(erros[i] - erros[i + 1]) > self.soi:
                continue
            a, b, ea = passos[i], passos[i + 1], erros[i]
            for _ in range(40):                         # bissecao
                m = (a + b) / 2
                em = self.voar(dv, m)[1] - self.rp
                if ea * em <= 0:
                    b = m
                else:
                    a, ea = m, em
                if abs(em) < 500:                       # erro menor que 500 m
                    break
            linhas, lado = self.voar(dv, m)
            if abs(lado - self.rp) < 5000:
                x, y, vx, vy = self.relativo(linhas[-1], m)
                loi = math.hypot(vx, vy) - math.sqrt(self.mu_l / self.rp)
                achados.append((loi, m, linhas))
        return min(achados, key=lambda s: s[0]) if achados else None


def planejar(alt1, alt_lua, estagios, carga, escolha=()):
    """Mesma resposta de orbital.planejar_lua, mas com a trajetoria integrada."""
    conicas = orbital.planejar_lua(alt1, alt_lua, estagios, carga, escolha)  # valida
    v = Viagem(alt1, alt_lua)
    vc = orbital.v_circular(v.r1)

    # tenta algumas forcas de queima e fica com a que gasta menos no total
    melhor = None
    for alcance in (0.97, 1.0, 1.05, 1.15):
        a = (v.r1 + alcance * v.D) / 2
        dv = orbital.vis_viva(v.r1, a) - vc
        tempo = math.pi * math.sqrt(a**3 / MU)
        achado = v.buscar(dv, math.pi - v.w * tempo)
        if achado and (melhor is None or dv + achado[0] < melhor[0]):
            melhor = (dv + achado[0], dv, achado[1], achado[0], achado[2])
    if not melhor:
        raise ValueError("Nao achei uma trajetoria que chegue nessa orbita lunar.")
    _, tli, theta0, loi, ida = melhor
    dvs = [tli, loi]
    detalhes, estados = orbital.gastar(dvs, estagios, carga, escolha)
    falta = sum(q["falta"] for q in detalhes)

    # orbita lunar depois da captura, tambem integrada
    t_cap, x, y, vx, vy = ida[-1]
    rx, ry, rvx, rvy = v.relativo(ida[-1], theta0)
    freio = loi / math.hypot(rvx, rvy)
    depois = (x, y, vx - rvx * freio, vy - rvy * freio)
    volta = 2 * math.pi * math.sqrt(v.rp**3 / v.mu_l)
    sistema = (MU, v.mu_l, v.D, v.w, v.raio_l, theta0)
    orbita_lua = propagar(depois, t_cap, t_cap + 2 * volta, sistema)

    # ---- series no tempo (mesmo formato de orbital.py) ----
    d = {k: [] for k in ("t", "h", "v", "prop", "gasto", "dv", "estagio", "inc",
                         "px", "py", "lx", "ly", "qx", "qy", "jacobi")}
    periodo = 2 * math.pi * math.sqrt(v.r1**3 / MU)
    t_ida = periodo / 4                                 # espera antes de partir

    def ponto(t, x, y, vx, vy, feitas, th):
        ang = th + v.w * t
        lx, ly = v.D * math.cos(ang), v.D * math.sin(ang)
        rx, ry, rvx, rvy = v.relativo((t, x, y, vx, vy), th)
        perto = math.hypot(rx, ry) < v.soi              # mede em relacao a quem?
        d["t"].append(t + t_ida)
        d["h"].append((math.hypot(rx, ry) - v.raio_l if perto
                       else math.hypot(x, y) - RAIO) / 1000)
        d["v"].append(math.hypot(rvx, rvy) if perto else math.hypot(vx, vy))
        d["prop"].append(estados[feitas]["prop"] / 1000)
        d["gasto"].append(sum(dvs[:feitas]))
        d["dv"].append(estados[feitas]["dv"])
        d["estagio"].append(estados[feitas]["k"])
        d["inc"].append(0.0)
        for chave, valor in (("px", x), ("py", y), ("lx", lx), ("ly", ly),
                             ("qx", rx), ("qy", ry)):
            d[chave].append(valor)
        # os mesmos numeros nos eixos que giram com a Lua
        c, s = math.cos(ang), math.sin(ang)
        gx, gy = c * x + s * y, -s * x + c * y
        d["jacobi"].append(jacobi.constante(gx, gy, c * vx + s * vy + v.w * gy,
                                            -s * vx + c * vy - v.w * gx, v.mu_l, v.D, v.w))

    for i in range(100):
        f = i / 100
        ang = math.pi / 2 * (f - 1)
        c, s = math.cos(ang), math.sin(ang)
        ponto((f - 1) * t_ida, v.r1 * c, v.r1 * s, -vc * s, vc * c, 0, theta0)
    for linha in ida:
        ponto(*linha, 1, theta0)
    for linha in orbita_lua:
        ponto(*linha, 2, theta0)

    # quanto a queima das conicas erraria, partindo na hora que elas mandam
    a = (v.r1 + v.D) / 2
    nominal = math.pi - v.w * math.pi * math.sqrt(a**3 / MU)
    erro_conicas = abs(v.voar(conicas["dvs"][0], nominal)[1]) - v.raio_l

    alturas = [math.hypot(*v.relativo(l, theta0)[:2]) - v.raio_l for l in orbita_lua]
    resultado_conicas = (f"bateria na Lua" if erro_conicas < 0 else
                         f"passaria a {erro_conicas / 1000:.0f} km do chão")
    nota = (f"Cônicas previam ida {conicas['dvs'][0]:.0f} e captura "
            f"{conicas['dvs'][1]:.0f} m/s; com a ida delas a nave {resultado_conicas}. "
            f"Órbita final: {min(alturas) / 1000:.0f} a {max(alturas) / 1000:.0f} km.")

    return dict(conicas, dvs=dvs, total=tli + loi, detalhes=detalhes, series=d,
                sobra=-falta if falta > 1e-6 else estados[-1]["dv"],
                queimas=[t_ida, t_cap + t_ida], transferencia=t_cap, nota=nota)
