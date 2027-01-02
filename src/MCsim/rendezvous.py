"""Rendezvous: achar a melhor rota ate um alvo que esta em outra orbita.

1. Busca: testa milhares de pares (quando sair, quanto tempo viajar). Para cada
   um, o problema de Lambert da a trajetoria, e dela saem as duas queimas.
2. Escolha: gastar menos, chegar mais rapido, um meio-termo ou um ponto do mapa.
3. Aproximacao: a viagem acaba 1 km atras do alvo, ja com a velocidade dele. Dali
   saem mais duas queimas pequenas, ate a acoplagem.

Simplificacoes: queimas instantaneas, so a gravidade da Terra (sem achatamento)
e viagem com menos de uma volta (as voltas a mais ficam na espera).
"""
import math
from collections import namedtuple
from functools import lru_cache

import numpy as np

import orbital
import rotas
from parameters import Gravities, Radius                # a PySpace

PONTO_DE_ESPERA = 1000      # m atras do alvo, onde a viagem termina
ALT_TETO = 40_000           # km
ESPERA_MAX = 48 * 3600.0    # s, quando a pessoa nao escolhe
ESPERA_TETO = 10 * 86400.0  # s, o maximo que da para pedir
FOLGA = 1.2                 # o "Equilibrio" aceita gastar ate 20% a mais
RESERVA = 3.0               # m/s guardados para a aproximacao final
# em volta de quem as duas naves giram. alt_min e teto: as alturas aceitas, em km
Corpo = namedtuple("Corpo", "nome mu raio alt_min teto")
TERRA = Corpo("Terra", orbital.MU, orbital.RAIO, orbital.ALT_MIN, ALT_TETO)
LUA = Corpo("Lua", Gravities.luaG, Radius.luaR * 1000, 15, 10_000)
CRITERIOS = ("Gastar menos", "Equilíbrio", "Chegar mais rápido", "Ponto do mapa")


def cw(estado, n, t):
    """(x, y, vx, vy) vistos do alvo depois de t segundos, sem motor.

    Equacoes de Clohessy-Wiltshire (alvo em orbita circular; n = rad/s dele):
    x = para cima, y = para frente. Usadas no modo Pilotar.
    """
    x, y, vx, vy = estado
    s, c = math.sin(n * t), math.cos(n * t)
    return ((4 - 3 * c) * x + s / n * vx + 2 * (1 - c) / n * vy,
            6 * (s - n * t) * x + y - 2 * (1 - c) / n * vx + (4 * s - 3 * n * t) / n * vy,
            3 * n * s * x + c * vx + 2 * s * vy,
            6 * n * (c - 1) * x - 2 * s * vx + (4 * c - 3) * vy)


# =============================================================================
# 1. A busca
# =============================================================================
def rotas_entre(nave, alvo, saida, viagem, corpo=TERRA):
    """Testa rotas. saida e viagem: listas (s) que combinam entre si.

    Devolve (delta-v das duas queimas somadas, estado na saida, estado na chegada).
    O delta-v e infinito onde nao ha rota ou onde ela raspa na atmosfera.
    """
    r1, v1 = nave.em(saida)
    r2, v2 = alvo.em(saida + viagem)
    r2 = r2 - PONTO_DE_ESPERA * v2 / rotas.tamanho(v2)[..., None]
    va, vb = rotas.lambert(r1, r2, viagem, nave.normal, corpo.mu)
    dv = rotas.tamanho(va - v1) + rotas.tamanho(v2 - vb)
    baixo = rotas.raio_minimo(r1, va, r2, vb, nave.normal, corpo.mu)
    # 1 m de folga: o arredondamento nao pode reprovar quem parte do limite
    bom = np.isfinite(dv) & (baixo >= corpo.raio + corpo.alt_min * 1000 - 1)
    return np.where(bom, dv, np.inf), (r1, v1, va), (r2, vb, v2)


@lru_cache(maxsize=8)               # clicar no mapa nao refaz a busca
def buscar(dados_nave, dados_alvo, espera_max, corpo=TERRA):
    """O mapa de rotas: esperas (colunas), viagens (linhas) e o delta-v de cada par."""
    nave, alvo = (rotas.orbita_de(*dados, corpo.mu, corpo.raio)
                  for dados in (dados_nave, dados_alvo))
    curto, longo = sorted((nave.periodo, alvo.periodo))
    if espera_max is None:
        # o "periodo sinodico" e o tempo ate a posicao relativa se repetir
        ritmo = abs(1 / curto - 1 / longo)
        sinodico = 1.05 / ritmo if ritmo > 0 else 0.0
        espera_max = min(max(sinodico, 2 * nave.periodo), ESPERA_MAX)
    colunas = int(min(max(espera_max / curto * 24, 100), 2000))
    esperas = np.linspace(0, espera_max, colunas)
    viagens = np.linspace(0.02, 1.0, 70) * longo
    dv, _, _ = rotas_entre(nave, alvo, esperas[None, :], viagens[:, None], corpo)
    return nave, alvo, esperas, viagens, dv


def melhor(busca, nota, corpo=TERRA):
    """(saida, viagem, delta-v) com a menor nota; None se nenhuma serve.

    nota(dv, chegada) diz quanto cada rota e ruim (inf = nao serve).
    """
    nave, alvo, esperas, viagens, dv = busca
    notas = nota(dv, esperas[None, :] + viagens[:, None])
    j, i = np.unravel_index(np.argmin(notas), notas.shape)
    if not np.isfinite(notas[j, i]):
        return None
    w, T, vale, dv_bom = esperas[i], viagens[j], notas[j, i], dv[j, i]
    dw, dT = esperas[1] - esperas[0], viagens[1] - viagens[0]
    for _ in range(16):             # lupa: uma grade cada vez menor em volta da melhor
        ws = np.clip(w + dw * np.linspace(-1, 1, 11), 0, esperas[-1])[None, :]
        Ts = np.clip(T + dT * np.linspace(-1, 1, 11), viagens[0], viagens[-1])[:, None]
        perto, _, _ = rotas_entre(nave, alvo, ws, Ts, corpo)
        notas = nota(perto, ws + Ts)
        j, i = np.unravel_index(np.argmin(notas), notas.shape)
        if notas[j, i] < vale:
            w, T, vale, dv_bom = ws[0, i], Ts[j, 0], notas[j, i], perto[j, i]
        dw, dT = dw / 2, dT / 2
    return float(w), float(T), float(dv_bom)


def opcoes(busca, limite, corpo=TERRA):
    """As tres rotas comparadas: {criterio: (saida, viagem, delta-v) ou None}."""
    barata = melhor(busca, lambda dv, _: dv, corpo)
    if barata is None:
        return dict.fromkeys(CRITERIOS[:3])
    return {
        CRITERIOS[0]: barata,
        # a mais rapida entre as que gastam pouco a mais que a mais barata
        CRITERIOS[1]: melhor(busca, lambda dv, t: np.where(dv <= FOLGA * barata[2], t, np.inf),
                             corpo),
        CRITERIOS[2]: melhor(busca, lambda dv, t: np.where(dv <= limite, t, np.inf),
                             corpo)}


# =============================================================================
# 2. O plano completo
# =============================================================================
def _conferir(nome, perigeu, apogeu, inclinacao, corpo):
    if not corpo.alt_min <= perigeu <= apogeu <= corpo.teto:
        raise ValueError(f"{nome}: use perigeu e apogeu de {corpo.alt_min} a {corpo.teto} km, "
                         "com o apogeu maior ou igual.")
    if not 0 <= inclinacao <= 180:
        raise ValueError(f"{nome}: inclinacao de 0 a 180 graus.")


def planejar(nave, alvo, fase, giro, criterio, estagios, carga, escolha=(),
             espera_max=None, limite=None, ponto=None, corpo=TERRA):
    """nave e alvo: (perigeu km, apogeu km, inclinacao graus).

    fase: graus que o alvo esta a frente em t = 0 (a nave comeca no perigeu dela).
    giro: graus entre o perigeu da nave e o do alvo.
    espera_max (s) e limite (m/s): None = automatico. ponto = (saida s, viagem s).
    """
    _conferir("Sua nave", *nave, corpo)
    _conferir("Alvo", *alvo, corpo)
    if not (-360 <= fase <= 360 and -360 <= giro <= 360):
        raise ValueError("Angulos do alvo: use de -360 a 360 graus.")
    if espera_max is not None and not 600 <= espera_max <= ESPERA_TETO:
        raise ValueError("Espera maxima: use de 0,2 a 240 horas.")
    if limite is not None and limite <= 0:
        raise ValueError("Limite de delta-v: use um numero maior que zero.")
    if not estagios or carga < 0 or any(min(e.values()) <= 0 for e in estagios):
        raise ValueError("Massas, Isp e empuxo precisam ser maiores que zero.")

    busca = buscar((*nave, 0.0, 0.0), (*alvo, giro, fase), espera_max, corpo)
    o_nave, o_alvo, esperas, viagens, dv_mapa = busca
    nos_tanques = orbital.gastar([], estagios, carga, ())[1][0]["dv"]
    teto = min(nos_tanques, limite or math.inf)
    rotas_boas = opcoes(busca, teto - RESERVA, corpo)
    if criterio == CRITERIOS[3]:
        if ponto is None or ponto[0] < 0 or ponto[1] <= 0:
            raise ValueError("Clique em um ponto do mapa de rotas ou digite a saida e a viagem.")
        dv = float(rotas_entre(o_nave, o_alvo, *np.array(ponto, float)[:, None], corpo)[0][0])
        if not math.isfinite(dv):
            raise ValueError("Esse ponto nao tem rota segura: ela rasparia na atmosfera.")
        rota = (*ponto, dv)
    else:
        rota = rotas_boas[criterio]
        if rota is None and criterio == CRITERIOS[2]:
            rota = rotas_boas[CRITERIOS[0]]     # nem a mais barata cabe: mostra ela
        if rota is None:
            raise ValueError("Nao achei rota: aumente a espera maxima.")
    saida, viagem = rota[:2]
    chegada = saida + viagem

    # ---- as quatro queimas ----
    _, (r1, v1, va), (r2, vb, v2) = rotas_entre(o_nave, o_alvo, np.array([saida]),
                                                np.array([viagem]), corpo)
    o_viagem = rotas.Orbita(r1[0], va[0], saida, corpo.mu)
    t_apro = min(o_alvo.periodo / 4, 1800.0)
    fim = chegada + t_apro
    r3, v3 = o_alvo.em(fim)
    vc, vd = rotas.lambert(r2, r3[None], t_apro, o_alvo.normal, corpo.mu)
    o_apro = rotas.Orbita(r2[0], vc[0], chegada, corpo.mu)
    dvs = [float(rotas.tamanho(x)) for x in (va[0] - v1[0], v2[0] - vb[0],
                                            vc[0] - v2[0], v3 - vd[0])]
    detalhes, estados = orbital.gastar(dvs, estagios, carga, escolha)
    falta = sum(q["falta"] for q in detalhes)

    # ---- series no tempo ----
    d = {k: [] for k in ("t", "h", "v", "prop", "gasto", "dv", "estagio", "inc", "px", "py",
                         "pz", "ax", "ay", "rx", "ry", "rz", "dist")}
    # o desenho mostra as orbitas de frente para o plano da nave
    eixos = np.array([o_nave.p, o_nave.q])

    def trecho(orbita, de, ate, passos, feitas):
        t = np.linspace(de, ate, passos)
        r, v = orbita.em(t)
        ra, v_alvo = o_alvo.em(t)
        cima = ra / rotas.tamanho(ra)[:, None]
        lado = o_alvo.normal
        rel = r - ra
        normal = np.cross(r, v)
        plano, plano_alvo = r @ eixos.T, ra @ eixos.T
        d["t"] += t.tolist()
        d["h"] += ((rotas.tamanho(r) - corpo.raio) / 1000).tolist()
        d["v"] += rotas.tamanho(v).tolist()
        d["inc"] += np.degrees(np.arccos(np.clip(normal[:, 2] / rotas.tamanho(normal),
                                                 -1, 1))).tolist()
        for k, valores in (("px", plano[:, 0]), ("py", plano[:, 1]), ("pz", r @ o_nave.normal),
                           ("ax", plano_alvo[:, 0]), ("ay", plano_alvo[:, 1]),
                           ("rx", np.sum(rel * cima, axis=1)),
                           ("ry", np.sum(rel * np.cross(lado, cima), axis=1)),
                           ("rz", rel @ lado), ("dist", rotas.tamanho(rel))):
            d[k] += valores.tolist()
        for k, valor in (("prop", estados[feitas]["prop"] / 1000), ("gasto", sum(dvs[:feitas])),
                         ("dv", estados[feitas]["dv"]), ("estagio", estados[feitas]["k"])):
            d[k] += [valor] * passos

    trecho(o_nave, 0.0, saida, max(60, min(int(saida / o_nave.periodo * 60), 6000)), 0)
    trecho(o_viagem, saida, chegada, 301, 1)
    trecho(o_apro, chegada, fim, 301, 3)        # a 2a e a 3a queima sao seguidas
    trecho(o_alvo, fim, fim + 600, 50, 4)       # acoplada

    # ---- o que dizer ----
    def resumo(nome, r):
        return f"{nome}: {r[2]:.0f} m/s, acopla em {tempo(r[0] + r[1] + t_apro)}"

    linhas = [resumo(nome, r) if r else f"{nome}: nenhuma rota cabe em {max(teto, 0):.0f} m/s"
              for nome, r in rotas_boas.items()]
    if nave[0] == nave[1] and alvo[0] == alvo[1] and nave[2] == alvo[2] and nave[0] != alvo[0]:
        ra, rb = corpo.raio + nave[0] * 1000, corpo.raio + alvo[0] * 1000
        a = (ra + rb) / 2
        v = lambda raio, semieixo: math.sqrt(corpo.mu * (2 / raio - 1 / semieixo))
        hohmann = abs(v(ra, a) - v(ra, ra)) + abs(v(rb, rb) - v(rb, a))
        linhas.append(f"Hohmann (o mínimo teórico): {hohmann:.0f} m/s, viagem de "
                      f"{tempo(math.pi * math.sqrt(a**3 / corpo.mu))}")
    linhas.append(f"Espera de {tempo(saida)}; a aproximação final sai de "
                  f"{PONTO_DE_ESPERA} m atrás do alvo")

    ritmo = abs(1 / o_nave.periodo - 1 / o_alvo.periodo)
    if ritmo * ESPERA_TETO < 1:
        linhas.append("As duas órbitas têm quase o mesmo período, e a janela barata nunca "
                      "chega: mude antes a altitude da sua nave")
    elif ritmo * esperas[-1] < 1:
        linhas.append(f"A janela se repete a cada {1 / ritmo / 3600:.0f} h: com uma espera "
                      "máxima maior, pode sair mais barato")

    desenho = []
    for orbita in (o_nave, o_alvo):
        pontos = orbita.em(np.linspace(0, orbita.periodo, 181))[0] @ eixos.T
        desenho.append(pontos.tolist())
    sobra = -falta if falta > 1e-6 else estados[-1]["dv"]
    return dict(rdv=True, dvs=dvs, total=sum(dvs), detalhes=detalhes, series=d, sobra=sobra,
                queimas=[saida, chegada, chegada, fim], orbitas=desenho,
                raio_max=max(max(map(_raio, pontos)) for pontos in desenho),
                transferencia=viagem, periodo_inicial=o_nave.periodo, nota="\n".join(linhas),
                nomes=("Saída", "Chegada", "Aproximar", "Frear"),
                mapa=dict(esperas=esperas, viagens=viagens, dv=dv_mapa, teto=teto),
                escolhida=rota, opcoes=rotas_boas)


def _raio(ponto):
    return math.hypot(*ponto)


def tempo(s):
    minutos = round(s / 60)
    return f"{minutos // 60} h {minutos % 60:02d} min" if minutos >= 60 else f"{minutos} min"
