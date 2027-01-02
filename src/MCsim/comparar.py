"""Dois foguetes, a mesma órbita: qual leva mais, e como cada um sobe.

Só as contas; a janelinha fica em window_comparar.py. O "sim" que as funções recebem
é o módulo simulator, que guarda o foguete montado em sim.VOO.
"""
import math

from scipy.optimize import brentq

from physics import G0

TETO = 200_000                  # kg, o limite do campo Carga
PERTO = 8.0                     # m/s: sobra que já conta como "tanque vazio"


def voar(sim, textos, carga=None):
    """Um voo com a guiagem ajustada, até o corte final."""
    textos = dict(textos, inicio="0", fim="")
    missao = list(sim.ler_campos(textos))
    if carga is not None:
        missao[2] = carga
    _, resolveu, sobra = sim.guiar(textos, missao)
    voo = sim.VOO
    dados, info = sim.simular(voo, voo.duracao_max, 0.2)
    corte = info["marcos"].get("Corte final")
    n = sum(t <= (corte or dados["t"][-1]) for t in dados["t"])
    dados = {k: v[:n] for k, v in dados.items()}
    # o que restou no estágio que fez o corte final (kg); ele ainda está preso à carga
    ultimo = voo.estagios[-1]
    queimou = info["queima"][-1] if "queima" in info else 0.0
    resto = max(ultimo.propelente - ultimo.consumo * queimou, 0.0)
    return dict(nome=sim.NOME, voo=voo, resto=resto, carga=missao[2], resolveu=resolveu, sobra=sobra,
                chegou=resolveu and sobra >= 0, dados=dados, corte=corte,
                decolagem=dados["m"][0], twr=dados["twr"][0], g=max(dados["g"]),
                q=max(dados["q"]))


def delta_v_ideal(voo, carga):
    """Δv no vácuo de todos os estágios, com essa carga (equação do foguete)."""
    massa = carga + sum(e.propelente + e.estrutura for e in voo.estagios)
    total, fila = 0.0, list(voo.estagios)
    gasto = 0.0                                   # do núcleo, junto com os boosters
    if len(voo.fases[0].ligados) > 1:
        booster, nucleo = fila.pop(0), fila[0]
        tempo = booster.propelente / booster.consumo
        gasto = nucleo.consumo * tempo
        escape = (booster.emp_vac + nucleo.emp_vac) / (booster.consumo + nucleo.consumo)
        depois = massa - booster.propelente - gasto
        total, massa = escape * math.log(massa / depois), depois - booster.estrutura
    for e in fila:
        depois = massa - e.propelente + gasto
        total += e.isp_vac * G0 * math.log(massa / depois)
        massa, gasto = depois - e.estrutura, 0.0
    return total


def carga_maxima(sim, textos, primeiro, parar=lambda: False):
    """A carga (kg) que chega na órbita com os tanques vazios.

    O primeiro palpite vem da equação do foguete; depois, voa de novo e corrige.
    Devolve None se nem vazio ele chega, ou se não achou.
    """
    def palpite(carga, sobra):
        """Que carga gastaria essa sobra, se as perdas do voo não mudassem."""
        alvo = delta_v_ideal(voo, carga) - sobra
        f = lambda c: delta_v_ideal(voo, c) - alvo
        if f(0) <= 0:
            return 0.0
        return float(TETO) if f(TETO) >= 0 else brentq(f, 0, TETO)

    voo, r, boa = primeiro["voo"], primeiro, None
    for _ in range(6):
        if r["resolveu"]:
            if r["sobra"] >= 0 and (boa is None or r["carga"] > boa):
                boa = r["carga"]                            # essa chegou de verdade
            if 0 <= r["sobra"] < PERTO or (r["sobra"] < 0 and r["carga"] == 0):
                return boa
            nova = palpite(r["carga"], r["sobra"] - PERTO / 2)
        else:                                       # pesado demais até para tentar
            nova = ((boa or 0) + r["carga"]) / 2
        if abs(nova - r["carga"]) < 1 or parar():
            break
        r = voar(sim, textos, nova)
    return boa


def linhas(r, maxima):
    """A coluna da tabela de um foguete. maxima: kg, None (não achou) ou ... (calculando)."""
    t = lambda kg: f"{kg / 1000:.1f} t".replace(".", ",")
    n = lambda x, casas: f"{x:.{casas}f}".replace(".", ",")
    if not r["resolveu"]:
        chega = "Não achei trajetória"
    else:
        chega = "Sim" if r["chegou"] else "Não"
    if maxima is ...:
        texto, parte = "calculando...", "calculando..."
    elif maxima is None:
        texto, parte = "não achei", "não achei"
    else:
        vazio = r["decolagem"] * 1000 - r["carga"]
        texto = ("mais de " if maxima >= TETO else "") + t(maxima)
        parte = n(100 * maxima / (vazio + maxima), 1) + "%"
    return [
        ("Chega na órbita?", chega),
        ("Carga neste voo", t(r["carga"])),
        ("Δv no corte final", "?" if not r["resolveu"] else
         f"{'sobram' if r['chegou'] else 'faltam'} {abs(r['sobra']):.0f} m/s"),
        ("Carga máxima", texto),
        ("Carga máxima / massa total", parte),
        ("Massa na decolagem", t(r["decolagem"] * 1000)),
        ("Empuxo / peso na decolagem", n(r["twr"], 2)),
        ("Aceleração máxima", n(r["g"], 1) + " g"),
        ("Pressão dinâmica máxima", n(r["q"], 0) + " kPa"),
        ("Tempo até a órbita", f"{r['corte']:.0f} s" if r["corte"] else "não chegou"),
    ]
