"""Guiagem automatica do MOONCraude.

Tem tres "botoes": a inclinacao da manobra inicial e os numeros A e B da lei da
tangente linear, tan(angulo do nariz) = A + B * t.

O ajuste procura, entre as trajetorias ACEITAVEIS, a que sobra mais propelente.
Aceitavel quer dizer:
    1. terminar na orbita pedida (altitude e velocidade vertical certas)
    2. nao mergulhar: sem perder altura abaixo de 100 km, e no maximo
       50 km de descida acima disso
    3. Max Q dentro do limite
"""
import math

import physics
from physics import G0, RAIO

LIMITE_Q = 50.0          # kPa  (referencia de estudo, nao de um foguete real)
QUEDA_BAIXA = 2.0        # km de descida tolerada abaixo de 100 km
QUEDA_ALTA = 50.0        # km de descida tolerada em qualquer altura
LIMITES = ([0.02, -0.5, -0.03], [15.0, 6.0, 0.005])       # manobra, A, B


def delta_v_restante(voo, info):
    """Delta-v (m/s) que ainda resta nos tanques no corte final.

    Negativo = faltou (o ajuste empresta um propelente "virtual" para medir).
    """
    massa = info["corte"][4]
    sup = voo.superior
    seco = voo.carga + sup.estrutura
    if "Corte do nucleo" in info["marcos"]:            # ja esta no superior
        return sup.isp_vac * G0 * math.log(massa / seco)

    # chegou na orbita ainda no nucleo: sobra o resto do nucleo E o superior
    nuc = voo.nucleo
    resto = max(nuc.propelente - nuc.consumo * info["queima_nucleo"], 0.0)
    dv_nucleo = nuc.isp_vac * G0 * math.log(massa / (massa - resto))
    dv_superior = sup.isp_vac * G0 * math.log((seco + sup.propelente) / seco)
    return dv_nucleo + dv_superior


class Avaliador:
    """Voa uma combinacao dos tres botoes e da as notas."""

    def __init__(self, voo, simular, v_alvo):
        self.voo, self.simular, self.v_alvo = voo, simular, v_alvo
        self.folga_h, self.folga_v = 5.0, 20.0     # km e m/s aceitos na busca
        self.melhor = None          # (delta-v restante, botoes) entre as aceitaveis
        self.menos_pior = None      # (nota de erro, botoes), se nenhuma for aceitavel

    def __call__(self, botoes, dt):
        """Devolve a lista de erros (tudo zero = perfeito)."""
        voo = self.voo
        p = tuple(float(x) for x in botoes)
        voo.angulo_manobra, voo.guia_a, voo.guia_b = p
        dados, info = self.simular(voo, voo.duracao_max, dt)
        if info["corte"] is None:                          # caiu antes do corte
            return [50 + (voo.duracao_max - dados["t"][-1]) / 50, 50, 50, 50, 50, 50]

        fim = info["marcos"]["Corte final"]
        pico = queda = queda_baixa = 0.0
        for t, h in zip(dados["t"], dados["h"]):
            if t > fim:
                break
            pico = max(pico, h)
            queda = max(queda, pico - h)
            if h < 100:
                queda_baixa = max(queda_baixa, pico - h)

        r, _, vr, vt, _ = info["corte"]
        erro_h = (r - RAIO) / 1000 - voo.perigeu           # km
        falta_v = min(vt - self.v_alvo, 0.0)               # so se faltou combustivel
        max_q = max(dados["q"])
        erros = [erro_h / self.folga_h, vr / self.folga_v, falta_v / 20,
                 max(0.0, max_q - LIMITE_Q) / 5,
                 max(0.0, queda_baixa - QUEDA_BAIXA) / 2,
                 max(0.0, queda - QUEDA_ALTA) / 10]

        nota = sum(e * e for e in erros)
        if self.menos_pior is None or nota < self.menos_pior[0]:
            self.menos_pior = (nota, p)
        aceitavel = (abs(erro_h) < self.folga_h and abs(vr) < self.folga_v and falta_v > -2
                     and max_q <= LIMITE_Q + 0.5 and queda_baixa <= QUEDA_BAIXA + 0.5
                     and queda <= QUEDA_ALTA + 2)
        if aceitavel:
            dv = delta_v_restante(voo, info)
            if self.melhor is None or dv > self.melhor[0]:
                self.melhor = (dv, p)
        return erros


def ajustar(voo, simular, dt=0.2):
    """Acha os botoes e os deixa gravados em 'voo'.

    Devolve (resolveu, delta_v_restante). Negativo = quanto falta.
    """
    from scipy.optimize import least_squares
    avaliar = Avaliador(voo, simular, physics.velocidade_alvo(voo.perigeu, voo.apogeu))
    voo.extra_virtual = min(2000.0, 0.8 * voo.superior.estrutura)
    fim_queima = (voo.nucleo.propelente / voo.nucleo.consumo
                  + voo.superior.propelente / voo.superior.consumo)

    def nota(p, passo):
        return sum(e * e for e in avaliar(p, passo))

    def refinar(partida):
        print(".", end="", flush=True)
        least_squares(avaliar, partida, args=(dt,), diff_step=1e-4, max_nfev=30,
                      bounds=LIMITES, x_scale=[0.1, 0.05, 0.0002])

    try:
        # 1) varredura grossa: muitas combinacoes com passo de 1 s
        candidatos = []
        for manobra in (0.1, 0.3, 0.7, 1.5, 3.0, 5.0, 8.0, 12.0):
            print(".", end="", flush=True)
            for a in (0.2, 0.5, 1.0, 1.8, 3.0):
                for final in (-0.4, 0.0, 0.3):         # inclinacao no fim da queima
                    b = (final - a) / max(fim_queima - voo.t_separacao, 1.0)
                    p = (manobra, a, min(max(b, -0.03), 0.005))
                    candidatos.append((nota(p, 1.0), p))

        # 2) refina as melhores (uma por valor de manobra, para variar a partida)
        partidas, vistas = [], set()
        for _, p in sorted(candidatos):
            if p[0] not in vistas:
                vistas.add(p[0])
                partidas.append(p)
        for p in [(voo.angulo_manobra, voo.guia_a, voo.guia_b)] + partidas:
            refinar(p)

        # 3) a partir da melhor, procura gastar menos: mexe na manobra inicial e
        #    deixa A e B se reajustarem. O passo vai diminuindo.
        passo = 1.35
        for _ in range(12):
            if avaliar.melhor is None or passo < 1.02:
                break
            antes, (manobra, a, b) = avaliar.melhor
            for fator in (passo, 1 / passo):
                nova = min(max(manobra * fator, 0.02), 15.0)
                print(".", end="", flush=True)
                least_squares(lambda x: avaliar((nova, x[0], x[1]), dt), (a, b),
                              diff_step=1e-4, max_nfev=15,
                              bounds=(LIMITES[0][1:], LIMITES[1][1:]),
                              x_scale=[0.05, 0.0002])
                if avaliar.melhor[0] > antes + 1:
                    break                              # melhorou: segue daqui
            else:
                passo = 1 + (passo - 1) / 2            # nao melhorou: passo menor

        # 4) acabamento: com a melhor em maos, exige uma orbita mais certinha
        if avaliar.melhor:
            frouxa = avaliar.melhor
            avaliar.melhor, avaliar.folga_h, avaliar.folga_v = None, 1.5, 4.0
            refinar(frouxa[1])
            if avaliar.melhor is None:          # nao deu: fica com a anterior
                avaliar.melhor = frouxa
    finally:
        voo.extra_virtual = 0.0

    if avaliar.melhor:
        dv, botoes = avaliar.melhor
        voo.angulo_manobra, voo.guia_a, voo.guia_b = botoes
        return True, dv
    voo.angulo_manobra, voo.guia_a, voo.guia_b = avaliar.menos_pior[1]
    return False, None
