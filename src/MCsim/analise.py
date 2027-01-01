"""Analise de um voo ja simulado: balanco de delta-v, verificacoes e comparacao.

Nao muda nada no voo: so le os dados que a simulacao gravou.
"""
import math

import physics
from physics import MU, RAIO

# Numeros publicados sobre a Soyuz, para comparar (nao entram na simulacao).
# CSA = Agencia Espacial Canadense, voo tripulado saindo de Baikonur:
#   https://asc-csa.gc.ca/eng/vehicles/soyuz/journey-of-the-soyuz.asp
# (evento, instante em s, altitude em km)
SOYUZ_REAL = [("Separacao", 118, 49),
              ("Corte do nucleo", 288, 167),
              ("Corte final", 526, 202)]


# =============================================================================
# 1. Balanco de delta-v
# =============================================================================
# A velocidade (no referencial inercial) muda por tres motivos: empuxo, arrasto
# e gravidade. Somando cada um ao longo do voo:
#
#   v_final = v_inicial + ideal - pressao - direcao - arrasto - gravidade
#
#   ideal     = soma de (empuxo no VACUO / massa) * dt
#   pressao   = empuxo que o ar roubou dos motores
#   direcao   = empuxo que apontava fora da direcao do movimento
#   arrasto   = resistencia do ar
#   gravidade = parte da gravidade contraria ao movimento (g * sen(gama))

def _parcelas(voo, dados, i):
    """Aceleracoes (m/s^2) no instante i: ideal, pressao, direcao, arrasto, gravidade."""
    t = dados["t"][i]
    r = RAIO + dados["h"][i] * 1000
    m = dados["m"][i] * 1000
    vr, vt = dados["vr"][i], dados["vt"][i]
    fase = int(dados["fase"][i])
    estado = (r, 0.0, vr, vt, m)                  # theta nao influi nas forcas
    v = math.hypot(vr, vt)
    ur, ut = vr / v, vt / v                       # direcao do movimento

    u = dados["pot"][i]
    empuxo, _ = physics.motores(voo, fase, r - RAIO, u)
    vacuo, _ = physics.motores(voo, fase, 1e6, u) # bem alto = sem atmosfera
    ang = physics.inclinacao_nariz(voo, t, estado)
    arr_r, arr_t, _ = physics.arrasto(voo, fase, estado)

    # produto escalar: quanto do empuxo aponta na direcao do movimento
    alinhado = math.sin(ang) * ur + math.cos(ang) * ut
    return (vacuo / m,
            (vacuo - empuxo) / m,
            empuxo * (1 - alinhado) / m,
            -(arr_r * ur + arr_t * ut) / m,
            MU / r**2 * ur)


def balanco(voo, dados, info):
    """Integra as parcelas da decolagem ate o corte final (ou ate o fim)."""
    fim = info["marcos"].get("Corte final", dados["t"][-1])
    ultimo = max(i for i, t in enumerate(dados["t"]) if t <= fim + 1e-9)
    somas = [0.0] * 5
    antes = _parcelas(voo, dados, 0)
    for i in range(1, ultimo + 1):
        agora = _parcelas(voo, dados, i)
        dt = dados["t"][i] - dados["t"][i - 1]
        # regra do trapezio: media dos dois pontos vezes o intervalo
        somas = [s + (a + b) / 2 * dt for s, a, b in zip(somas, antes, agora)]
        antes = agora
    ideal, pressao, direcao, arrasto, gravidade = somas
    inicial = math.hypot(dados["vr"][0], dados["vt"][0])        # rotacao da Terra
    final = math.hypot(dados["vr"][ultimo], dados["vt"][ultimo])
    # se as contas estao certas, a soma reconstroi a velocidade final
    sobra_da_conta = final - (inicial + ideal - pressao - direcao - arrasto - gravidade)
    return dict(inicial=inicial, ideal=ideal, pressao=pressao, direcao=direcao,
                arrasto=arrasto, gravidade=gravidade, final=final, erro=sobra_da_conta)


# =============================================================================
# 2. Verificacoes
# =============================================================================
# Os limites sao referencias para estudo, nao especificacoes de um foguete real.

def verificacoes(voo, dados, info, bal, resolveu, sobra):
    """Lista de (nome, valor em texto, nota). Nota: "OK", "ATENCAO" ou "FALHOU"."""
    def nota(ok, atencao):
        return "OK" if ok else "ATENCAO" if atencao else "FALHOU"

    twr, g, q = dados["twr"][0], max(dados["g"]), max(dados["q"])
    lista = [
        ("TWR na decolagem (>= 1,2)", f"{twr:.2f}", nota(twr >= 1.2, twr >= 1.1)),
        (f"G maximo (<= {voo.limite_g or 3:g})", f"{g:.2f} g",
         nota(g <= (voo.limite_g or 3) * 1.01, g <= (voo.limite_g or 3) * 1.15)),
        ("Max Q (<= 50 kPa)", f"{q:.1f} kPa", nota(q <= 50, q <= 60)),
    ]
    if info["orbita"]:
        perigeu, apogeu = info["orbita"]
        erro = max(abs(perigeu - voo.perigeu), abs(apogeu - voo.apogeu))
        lista.append(("Orbita pedida (erro <= 5 km)", f"{perigeu:.0f} x {apogeu:.0f} km",
                      nota(erro <= 5, erro <= 20)))
    else:
        lista.append(("Orbita pedida", "nao houve corte", "FALHOU"))
    if resolveu:
        lista.append(("Margem (>= 100 m/s)", f"{sobra:.0f} m/s",
                      nota(sobra >= 100, sobra >= 0)))
    else:
        lista.append(("Margem", "sem trajetoria", "FALHOU"))
    lista.append(("Balanco de delta-v fecha (< 5 m/s)", f"{bal['erro']:+.2f} m/s",
                  nota(abs(bal["erro"]) < 5, abs(bal["erro"]) < 20)))
    return lista


# =============================================================================
# 3. Relatorio em texto
# =============================================================================
def relatorio(voo, dados, info, resolveu, sobra, eh_soyuz):
    """Junta tudo em um texto (vai para a janela e para o terminal)."""
    bal = balanco(voo, dados, info)
    linhas = ["BALANCO DE DELTA-V (m/s), da decolagem ao corte"]
    for rotulo, sinal, chave in (("Rotacao da Terra", "+", "inicial"),
                                 ("Motores no vacuo (ideal)", "+", "ideal"),
                                 ("Perda: pressao do ar nos motores", "-", "pressao"),
                                 ("Perda: direcao do empuxo", "-", "direcao"),
                                 ("Perda: arrasto", "-", "arrasto"),
                                 ("Perda: gravidade", "-", "gravidade"),
                                 ("Velocidade final (inercial)", "=", "final")):
        linhas.append(f"  {sinal} {rotulo:<34}{bal[chave]:>8.0f}")

    linhas += ["", "VERIFICACOES"]
    for nome, valor, resultado in verificacoes(voo, dados, info, bal, resolveu, sobra):
        linhas.append(f"  [{resultado:^7}] {nome:<36}{valor}")

    if eh_soyuz:
        linhas += ["", "SOYUZ: SIMULADO x PUBLICADO (CSA, voo tripulado)",
                   f"  {'evento':<18}{'t (s)':>12}{'altitude (km)':>18}"]
        for evento, t_real, h_real in SOYUZ_REAL:
            t = info["marcos"].get(evento)
            if t is None:
                continue
            # altitude no primeiro instante gravado a partir do evento
            h = next(h for tt, h in zip(dados["t"], dados["h"]) if tt >= t - 1e-9)
            linhas.append(f"  {evento:<18}{t:>5.0f} x {t_real:<4}{h:>11.0f} x {h_real:<4}")
        linhas.append("  (os 118 s da separacao sao fixados no modelo: nao contam como prova)")
    return "\n".join(linhas)
