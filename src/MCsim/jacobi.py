"""Constante de Jacobi: a prova de que a conta com Terra e Lua juntas esta certa.

Com a Terra e a Lua puxando, a energia da nave muda sozinha (a Lua anda e da ou tira
um pouco). Mas, nos eixos que giram com a Lua, um numero nao muda enquanto o motor esta
desligado:

    C = w^2 * (distancia ao centro de massa)^2 + 2 * (mu_T / r_T + mu_L / r_L) - v^2

com v medida nesses eixos. Se C mudar sem queima, o integrador errou. Aqui ela sai
dividida por (w * D)^2, como nos livros: em L1, parada, C = 3,188. (Alguns livros, como
o de Szebehely, somam ainda m1 * m2, que aqui vale 0,012.)
"""
import math

from orbital import MU

LIMITE = 1e-5           # variacao relativa aceita; o normal e ficar abaixo de 1e-6


def constante(x, y, vx, vy, mu_l, D, w):
    """x, y (m) e vx, vy (m/s) nos eixos que giram: Terra na origem, Lua em (D, 0)."""
    centro = mu_l / (MU + mu_l) * D
    c = (w * w * ((x - centro) ** 2 + y * y) + 2 * MU / math.hypot(x, y)
         + 2 * mu_l / math.hypot(x - D, y) - vx * vx - vy * vy)
    return c / (w * D) ** 2


def conferir(valores, gasto):
    """Separa o voo nos trechos sem queima: [(inicio, fim, C, variacao relativa), ...]."""
    trechos, a = [], 0
    for i in range(1, len(valores) + 1):
        if i == len(valores) or gasto[i] != gasto[a]:
            parte = valores[a:i]
            meio = (max(parte) + min(parte)) / 2
            trechos.append((a, i - 1, parte[0], (max(parte) - min(parte)) / abs(meio)))
            a = i
    return trechos
