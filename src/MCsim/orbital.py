"""Manobras orbitais do MOONCraude: transferencia de Hohmann e mudanca de plano.

So contas, sem tela (a tela fica em window_orbit.py).

Simplificacoes:
    - orbitas inicial e final circulares, com a mesma linha dos nodos;
    - queimas instantaneas (o foguete "pula" de velocidade);
    - um estagio por vez; para acender um de cima, os de baixo sao soltos;
    - so a gravidade da Terra: sem atmosfera, achatamento, Lua ou Sol.
"""
import math

import caminhos                                         # acha a PySpace em src/libs
from parameters import Gravities, Radius        # a PySpace

MU = Gravities.earG                 # m^3/s^2
RAIO = Radius.earR * 1000           # km -> m
G0 = Gravities.earg                 # m/s^2, usado no Isp
ALT_MIN, ALT_MAX = 150, 100_000     # km (mais longe que isso, a Lua pesa na conta)


def v_circular(r):
    return math.sqrt(MU / r)


def vis_viva(r, a):
    """Velocidade a uma distancia r em uma orbita de semieixo maior a."""
    return math.sqrt(MU * (2 / r - 1 / a))


def queima(v_antes, v_depois, angulo):
    """delta-v para trocar de velocidade E girar o plano (lei dos cossenos)."""
    return math.sqrt(max(v_antes**2 + v_depois**2
                         - 2 * v_antes * v_depois * math.cos(angulo), 0.0))


def menor_fracao(f):
    """Acha o x entre 0 e 1 onde f(x) e minimo (busca ternaria).

    Divide o intervalo em tres e joga fora o pedaco pior. Serve porque a curva do
    custo desce e depois sobe (um vale so). Primeiro localiza o vale numa malha.
    """
    k = min(range(51), key=lambda i: f(i / 50))
    a, b = max(k - 1, 0) / 50, min(k + 1, 50) / 50
    for _ in range(60):
        m1, m2 = a + (b - a) / 3, b - (b - a) / 3
        if f(m1) < f(m2):
            b = m2
        else:
            a = m1
    return (a + b) / 2


def capacidade(estagios, props, k, carga, isp_de=G0):
    """delta-v que ainda resta do estagio k para cima, queimando um de cada vez."""
    total = 0.0
    for i in range(k, len(estagios)):
        massa = carga + sum(estagios[j]["seca"] + props[j] for j in range(i, len(estagios)))
        total += estagios[i]["isp"] * G0 * math.log(massa / (massa - props[i]))
    return total


def gastar(dvs, estagios, carga, escolha):
    """Distribui cada queima entre os estagios (equacao do foguete).

    escolha[n] = None (automatico: usa o atual ate acabar) ou o numero do estagio
    (0 = o 1o) a acender na queima n, soltando os que estao abaixo.
    """
    props = [e["prop"] for e in estagios]
    k = 0                                       # estagio de baixo ainda preso
    queimas = []
    estados = [dict(prop=sum(props), props=list(props), dv=capacidade(estagios, props, 0, carga), k=0)]
    for n, dv in enumerate(dvs):
        pedido = escolha[n] if n < len(escolha) else None
        descartado = 0.0
        if pedido is not None:
            if pedido >= len(estagios):
                raise ValueError(f"Queima {n + 1}: esse estagio nao existe.")
            if pedido < k:
                raise ValueError(f"Queima {n + 1}: o {pedido + 1}o estagio ja foi solto.")
            descartado = sum(props[k:pedido])   # propelente jogado fora junto
            k = pedido
        falta, duracao, usados = dv, 0.0, []
        while falta > 1e-9:
            e = estagios[k]
            ve = e["isp"] * G0
            massa = carga + sum(estagios[j]["seca"] + props[j]
                                for j in range(k, len(estagios)))
            tem = ve * math.log(massa / (massa - props[k]))
            usa = min(falta, tem)
            if usa > 0:
                gasto = min(massa * (1 - math.exp(-usa / ve)), props[k])
                props[k] -= gasto
                duracao += gasto / (e["empuxo"] / ve)
                usados.append(k)
                falta -= usa
            if falta > 1e-9:                    # este estagio acabou
                if k == len(estagios) - 1:
                    break                       # nao tem mais nenhum
                k += 1
        queimas.append(dict(usados=usados, duracao=duracao, falta=max(falta, 0.0),
                            descartado=descartado))
        estados.append(dict(prop=sum(props[k:]), props=list(props),
                            dv=capacidade(estagios, props, k, carga), k=k))
    return queimas, estados


def planejar(alt1, inc1, alt2, inc2, estagios, carga, escolha=(), n=300):
    """alt em km, inc em graus, massas em kg.

    estagios: lista (o 1o queima primeiro) de dict(prop, seca, isp [s], empuxo [N]).
    Devolve um dicionario com as queimas, o balanco e as series para os graficos.
    """
    for nome, alt in (("inicial", alt1), ("final", alt2)):
        if not ALT_MIN <= alt <= ALT_MAX:
            raise ValueError(f"Altitude {nome}: use de {ALT_MIN} a {ALT_MAX} km.")
    for nome, inc in (("inicial", inc1), ("final", inc2)):
        if not 0 <= inc <= 180:
            raise ValueError(f"Inclinacao {nome}: use de 0 a 180 graus.")
    if not estagios or carga < 0 or any(min(e.values()) <= 0 for e in estagios):
        raise ValueError("Massas, Isp e empuxo precisam ser maiores que zero.")

    r1, r2 = RAIO + alt1 * 1000, RAIO + alt2 * 1000
    a = (r1 + r2) / 2                           # semieixo da transferencia
    e = abs(r2 - r1) / (r1 + r2)
    giro = math.radians(abs(inc2 - inc1))
    sobe = r2 >= r1
    mesma_altura = abs(r2 - r1) < 1

    # O giro do plano e dividido entre as duas queimas. Quase tudo fica na mais
    # distante da Terra (foguete lento), mas uma pontinha na outra sai quase de
    # graca, porque la o foguete ja esta acelerando (ou freando) bastante.
    if mesma_altura:
        parte1 = 1.0
        dvs = [queima(v_circular(r1), v_circular(r1), giro)]
    else:
        def custo(f):                           # f = fracao do giro na 1a queima
            return [queima(v_circular(r1), vis_viva(r1, a), f * giro),
                    queima(vis_viva(r2, a), v_circular(r2), (1 - f) * giro)]
        parte1 = menor_fracao(lambda f: sum(custo(f))) if giro else 0.0
        dvs = custo(parte1)
    inc_meio = inc1 + parte1 * (inc2 - inc1)    # inclinacao depois da 1a queima

    total = sum(dvs)
    detalhes, estados = gastar(dvs, estagios, carga, escolha)
    falta = sum(q["falta"] for q in detalhes)

    # ---- series no tempo ----
    d = {k: [] for k in ("t", "h", "v", "prop", "gasto", "dv", "estagio", "inc", "px", "py")}
    feitas = 0                                  # quantas queimas ja aconteceram

    def ponto(t, r, v, angulo):
        gasto = sum(dvs[:feitas])
        d["t"].append(t)
        d["h"].append((r - RAIO) / 1000)
        d["v"].append(v)
        d["prop"].append(estados[feitas]["prop"] / 1000)
        d["dv"].append(estados[feitas]["dv"])
        d["estagio"].append(estados[feitas]["k"])
        d["gasto"].append(gasto)
        d["inc"].append(inc1 if feitas == 0 else
                        inc2 if feitas == len(dvs) else inc_meio)
        d["px"].append(r * math.cos(angulo))
        d["py"].append(r * math.sin(angulo))

    def circular(t0, angulo0, r, voltas=0.25):
        """Um pedaco de orbita circular. Devolve (instante, angulo) do fim."""
        periodo = 2 * math.pi * math.sqrt(r**3 / MU)
        for i in range(n + 1):
            f = voltas * i / n
            ponto(t0 + f * periodo, r, v_circular(r), angulo0 + 2 * math.pi * f)
        return t0 + voltas * periodo, angulo0 + 2 * math.pi * voltas

    queimas = []
    t, angulo = circular(0.0, 0.0, r1)
    queimas.append(t)
    feitas = 1
    if not mesma_altura:
        # meia elipse: do perigeu (E=0) se sobe, do apogeu (E=pi) se desce.
        # Equacao de Kepler: t = raiz(a^3/mu) * (E - e*sen E)
        e0 = 0.0 if sobe else math.pi
        escala = math.sqrt(a**3 / MU)
        for i in range(n + 1):
            E = e0 + math.pi * i / n
            r = a * (1 - e * math.cos(E))
            nu = math.atan2(math.sqrt(1 - e * e) * math.sin(E), math.cos(E) - e)
            avanco = math.pi * i / n if i in (0, n) else (nu - e0) % (2 * math.pi)
            ponto(t + escala * (E - e * math.sin(E) - e0), r, vis_viva(r, a),
                  angulo + avanco)
        t, angulo = t + escala * math.pi, angulo + math.pi
        queimas.append(t)
        feitas = 2
    circular(t, angulo, r2)

    sobra = -falta if falta > 1e-6 else estados[-1]["dv"]
    return dict(dvs=dvs, total=total, sobra=sobra, detalhes=detalhes, inc_meio=inc_meio,
                queimas=queimas, series=d, r1=r1, r2=r2,
                transferencia=0.0 if mesma_altura else math.pi * math.sqrt(a**3 / MU),
                periodo_inicial=2 * math.pi * math.sqrt(r1**3 / MU))


# =============================================================================
# Ida ate a Lua: "conicas remendadas"
# =============================================================================
# Longe da Lua so a Terra puxa (elipse). Dentro da esfera de influencia so a Lua
# puxa (hiperbole). A Lua anda em circulo, no mesmo plano da orbita de partida.
def planejar_lua(alt1, alt_lua, estagios, carga, escolha=(), n=600):
    """alt1: orbita de partida na Terra (km). alt_lua: orbita lunar (km)."""
    from parameters import MoonsDistances
    mu_l, raio_l = Gravities.luaG, Radius.luaR * 1000
    D = MoonsDistances.EarLua * 1000
    if D < 1e8:
        raise ValueError("parameters.py: EarLua deve ser 384_400 (km), com _ e nao ponto.")
    if not ALT_MIN <= alt1 <= ALT_MAX:
        raise ValueError(f"Altitude de partida: use de {ALT_MIN} a {ALT_MAX} km.")
    if not 15 <= alt_lua <= 10_000:
        raise ValueError("Orbita lunar: use de 15 a 10000 km.")
    if not estagios or carga < 0 or any(min(e.values()) <= 0 for e in estagios):
        raise ValueError("Massas, Isp e empuxo precisam ser maiores que zero.")

    r1, rp = RAIO + alt1 * 1000, raio_l + alt_lua * 1000
    a = (r1 + D) / 2
    e = (D - r1) / (D + r1)
    meia = math.pi * math.sqrt(a**3 / MU)               # tempo do perigeu ao apogeu
    w_lua = math.sqrt((MU + mu_l) / D**3)               # rad/s
    soi = D * (mu_l / MU) ** 0.4                        # esfera de influencia
    v_inf = w_lua * D - vis_viva(D, a)                  # a Lua vem mais rapido
    v_hip = math.sqrt(v_inf**2 + 2 * mu_l / rp)         # no ponto mais baixo
    v_orb = math.sqrt(mu_l / rp)
    dvs = [vis_viva(r1, a) - v_circular(r1), v_hip - v_orb]
    detalhes, estados = gastar(dvs, estagios, carga, escolha)
    falta = sum(q["falta"] for q in detalhes)

    d = {k: [] for k in ("t", "h", "v", "prop", "gasto", "dv", "estagio", "inc",
                         "px", "py", "lx", "ly", "qx", "qy")}
    feitas = 0
    t_ida = None                                        # instante da 1a queima

    def lua(t):
        """Posicao da Lua: ela precisa estar em 180 graus quando a nave chega."""
        ang = math.pi - w_lua * (meia - (t - t_ida))
        return D * math.cos(ang), D * math.sin(ang)

    def ponto(t, h, v, x, y):
        lx, ly = lua(t)
        d["t"].append(t)
        d["h"].append(h / 1000)
        d["v"].append(v)
        d["prop"].append(estados[feitas]["prop"] / 1000)
        d["gasto"].append(sum(dvs[:feitas]))
        d["dv"].append(estados[feitas]["dv"])
        d["estagio"].append(estados[feitas]["k"])
        d["inc"].append(0.0)
        for chave, valor in (("px", x), ("py", y), ("lx", lx), ("ly", ly),
                             ("qx", x - lx), ("qy", y - ly)):
            d[chave].append(valor)

    # 1) um quarto de volta esperando, terminando no angulo 0
    periodo = 2 * math.pi * math.sqrt(r1**3 / MU)
    t_ida = periodo / 4
    for i in range(n // 4 + 1):
        f = i / (n // 4)
        ang = math.pi / 2 * (f - 1)
        ponto(f * t_ida, r1 - RAIO, v_circular(r1), r1 * math.cos(ang), r1 * math.sin(ang))
    queimas = [t_ida]
    feitas = 1

    # 2) elipse ate entrar na esfera de influencia da Lua
    escala = math.sqrt(a**3 / MU)
    t = t_ida
    for i in range(n + 1):
        E = math.pi * i / n
        r = a * (1 - e * math.cos(E))
        nu = math.atan2(math.sqrt(1 - e * e) * math.sin(E), math.cos(E) - e)
        agora = t_ida + escala * (E - e * math.sin(E))
        x, y = r * math.cos(nu), r * math.sin(nu)
        lx, ly = lua(agora)
        if math.hypot(x - lx, y - ly) <= soi:
            break
        t = agora
        ponto(t, r - RAIO, vis_viva(r, a), x, y)

    # 3) hiperbole em volta da Lua, da borda da esfera ate o ponto mais baixo
    ah = mu_l / v_inf**2
    eh = 1 + rp / ah
    H0 = math.acosh((soi / ah + 1) / eh)
    escala_h = math.sqrt(ah**3 / mu_l)
    duracao_h = escala_h * (eh * math.sinh(H0) - H0)
    # a nave chega pela frente da Lua: isso define para onde aponta o ponto baixo
    omega = 1.5 * math.pi + math.acos(-1 / eh)
    chegada = t + duracao_h
    for i in range(n + 1):
        H = H0 * (1 - i / n)
        r = ah * (eh * math.cosh(H) - 1)
        nu = -2 * math.atan(math.sqrt((eh + 1) / (eh - 1)) * math.tanh(H / 2))
        agora = chegada - escala_h * (eh * math.sinh(H) - H)
        lx, ly = lua(agora)
        ponto(agora, r - raio_l, math.sqrt(v_inf**2 + 2 * mu_l / r),
              lx + r * math.cos(nu + omega), ly + r * math.sin(nu + omega))
    queimas.append(chegada)
    feitas = 2

    # 4) uma volta na orbita lunar
    volta = 2 * math.pi * math.sqrt(rp**3 / mu_l)
    for i in range(n // 2 + 1):
        f = i / (n // 2)
        agora = chegada + f * volta
        lx, ly = lua(agora)
        ang = omega + 2 * math.pi * f
        ponto(agora, rp - raio_l, v_orb, lx + rp * math.cos(ang), ly + rp * math.sin(ang))

    total = sum(dvs)
    sobra = -falta if falta > 1e-6 else estados[-1]["dv"]
    return dict(lua=True, dvs=dvs, total=total, sobra=sobra, detalhes=detalhes,
                queimas=queimas, series=d, r1=r1, r2=rp, D=D, soi=soi, raio_lua=raio_l,
                transferencia=chegada - t_ida, periodo_inicial=periodo)
