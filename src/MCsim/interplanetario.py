"""Viagens entre planetas: achar a janela e depois voar a rota com todos os corpos.

1. Janelas: testa milhares de pares (data de saida, tempo de viagem). Entre os
   planetas so o Sol puxa (problema de Lambert); perto deles, so o planeta.
2. Rota precisa: integra a nave com o Sol e os 8 planetas puxando AO MESMO TEMPO, da
   queima de saida ate o ponto mais baixo na chegada, e corrige a mira ate acertar.
3. Com estilingue (estilingue.py), a rota passa por outros planetas no caminho.

Simplificacoes: queimas instantaneas; sem as luas, o achatamento dos planetas nem a
pressao da luz; viagem com menos de uma volta em torno do Sol.
"""
import math
from functools import lru_cache

import numpy as np
from scipy.integrate import solve_ivp

import estilingue
import orbital
import planetas
import rotas
from estilingue import NORTE
from planetas import DIA, MU_SOL, POLO_DA_TERRA
from rendezvous import FOLGA

CRITERIOS = ("Gastar menos", "Equilíbrio", "Viagem mais curta", "Ponto do mapa")
DESTINOS = tuple(nome for nome in planetas.PLANETAS if nome != "Terra")
LINHAS, COLUNAS = 110, 360              # tamanho do mapa de janelas


# =============================================================================
# 1. As janelas
# =============================================================================
def queima_de_escape(v_inf, mu, perigeu, apogeu=None):
    """delta-v para ligar uma orbita (raios em m) a uma fuga que termina em v_inf.

    Feita no perigeu, onde a nave e mais rapida e a queima rende mais (Oberth).
    """
    apogeu = perigeu if apogeu is None else apogeu
    na_orbita = math.sqrt(2 * mu * (1 / perigeu - 1 / (perigeu + apogeu)))
    return np.sqrt(v_inf**2 + 2 * mu / perigeu) - na_orbita


def rotas_entre(destino, pontas, saida, viagem):
    """Testa rotas. saida (s desde J2000) e viagem (s): listas que combinam entre si.

    Devolve (delta-v total, v_inf de saida, v_inf de chegada); os dois ultimos sao
    vetores: a velocidade que sobra em relacao a cada planeta, longe dele.
    pontas(v_inf de saida, v_inf de chegada) diz quanto custam as duas queimas.
    """
    r1, v1 = planetas.estado("Terra", saida)
    r2, v2 = planetas.estado(destino, saida + viagem)
    va, vb = rotas.lambert(r1, r2, viagem, NORTE, MU_SOL)
    sai, chega = va - v1, vb - v2
    dv = pontas(sai, chega)
    bom = np.isfinite(dv) & (saida + viagem < planetas.segundos(planetas.ULTIMO))
    return np.where(bom, dv, np.inf), sai, chega


@lru_cache(maxsize=8)                   # clicar no mapa nao refaz a busca
def buscar(destino, pontas, inicio, janela):
    """O mapa: datas de saida (colunas), viagens (linhas) e o delta-v de cada par."""
    meia = estilingue.meia_elipse("Terra", destino)
    esperas = np.linspace(0, janela, COLUNAS)
    viagens = np.linspace(0.2, 1.7, LINHAS) * meia
    dv, _, _ = rotas_entre(destino, pontas, inicio + esperas[None, :], viagens[:, None])
    return esperas, viagens, dv


def repeticao(um, outro):
    """Tempo (s) ate dois planetas voltarem a mesma posicao relativa."""
    return 1 / abs(1 / planetas.periodo_de(um) - 1 / planetas.periodo_de(outro))


def melhor(busca, testar, nota):
    """(espera, viagem, delta-v) com a menor nota(dv, viagem); None se nenhuma serve."""
    esperas, viagens, dv = busca
    notas = nota(dv, viagens[:, None])
    j, i = np.unravel_index(np.argmin(notas), notas.shape)
    if not np.isfinite(notas[j, i]):
        return None
    w, T, vale, dv_bom = esperas[i], viagens[j], notas[j, i], dv[j, i]
    dw, dT = esperas[1] - esperas[0], viagens[1] - viagens[0]
    for _ in range(14):             # lupa: uma grade cada vez menor em volta da melhor
        ws = np.clip(w + dw * np.linspace(-1, 1, 11), 0, esperas[-1])[None, :]
        Ts = np.clip(T + dT * np.linspace(-1, 1, 11), viagens[0], viagens[-1])[:, None]
        perto = testar(ws, Ts)
        notas = nota(perto, Ts + 0 * ws)
        j, i = np.unravel_index(np.argmin(notas), notas.shape)
        if notas[j, i] < vale:
            w, T, vale, dv_bom = ws[0, i], Ts[j, 0], notas[j, i], perto[j, i]
        dw, dT = dw / 1.7, dT / 1.7
    return float(w), float(T), float(dv_bom)


def opcoes(busca, testar, limite):
    barata = melhor(busca, testar, lambda dv, _: dv)
    if barata is None:
        return dict.fromkeys(CRITERIOS[:3])
    mais_curta = lambda teto: melhor(busca, testar,
                                     lambda dv, T: np.where(dv <= teto, T, np.inf))
    return {CRITERIOS[0]: barata, CRITERIOS[1]: mais_curta(FOLGA * barata[2]),
            CRITERIOS[2]: mais_curta(limite)}


# =============================================================================
# 2. A rota com todos os corpos
# =============================================================================
class Ceu:
    """Posicao de todos os planetas durante a viagem, pronta para consultar rapido.

    Calcula de 6 em 6 horas e, no meio, usa o polinomio que bate com as posicoes e as
    velocidades das duas pontas (Hermite). Erro de centimetros: 100 m na Terra, na
    hora da queima, ja virariam milhares de km em Marte.
    """

    def __init__(self, inicio, fim):
        self.passo = DIA / 4
        n = int((fim - inicio) / self.passo) + 9
        self.t0 = inicio - 4 * self.passo
        tempos = self.t0 + np.arange(n + 1) * self.passo
        r, v = zip(*(planetas.estado(nome, tempos) for nome in planetas.PLANETAS))
        self.r, self.v = np.stack(r, 1), np.stack(v, 1) * self.passo    # (hora, planeta, xyz)
        self.mu = np.array([planetas.mu_de(nome) for nome in planetas.PLANETAS])

    def em(self, t):
        s = (t - self.t0) / self.passo
        k = min(max(int(s), 0), len(self.r) - 2)
        s -= k
        s2, s3 = s * s, s * s * s
        return ((2 * s3 - 3 * s2 + 1) * self.r[k] + (s3 - 2 * s2 + s) * self.v[k]
                + (3 * s2 - 2 * s3) * self.r[k + 1] + (s3 - s2) * self.v[k + 1])


def voar(ceu, t0, estados, t1, sem=None, **mais):
    """Integra uma ou varias naves (linhas de "estados") com todos puxando juntos.

    sem = indice de um planeta para ignorar. Como o Sol e a origem dos eixos, entra
    tambem quanto cada planeta puxa o proprio Sol (o termo r/|r|^3 dos planetas).
    """
    estados = np.atleast_2d(estados)
    mu = ceu.mu.copy()
    if sem is not None:
        mu[sem] = 0.0

    def derivada(t, y):
        y = y.reshape(-1, 6)
        r = y[:, :3]
        rp = ceu.em(t)
        d = rp[None] - r[:, None]                       # (nave, planeta, xyz)
        d3 = np.sum(d * d, -1) ** 1.5
        rp3 = np.sum(rp * rp, -1) ** 1.5
        a = np.einsum("np,npx->nx", mu / d3, d) - (mu / rp3) @ rp
        a -= MU_SOL * r / (np.sum(r * r, -1) ** 1.5)[:, None]
        return np.concatenate([y[:, 3:], a], 1).ravel()

    return solve_ivp(derivada, (t0, t1), estados.ravel(), method="DOP853",
                     rtol=1e-11, atol=np.tile([1.0] * 3 + [1e-6] * 3, len(estados)), **mais)


def plano_de_saida(direcao, inclinacao):
    """Normal da orbita de partida com a inclinacao pedida que contem "direcao".

    A nave so consegue fugir numa direcao que esteja no plano da orbita. Se a direcao
    fica mais ao norte (ou ao sul) do que a inclinacao alcanca, usa a menor que serve.
    Devolve (normal, inclinacao usada em graus).
    """
    s = direcao / rotas.tamanho(direcao)
    seno = float(s @ POLO_DA_TERRA)                     # seno da declinacao
    lado = POLO_DA_TERRA - seno * s                     # parte do polo fora de s
    cosseno = float(rotas.tamanho(lado))                # = cos(declinacao)
    lado = lado / cosseno
    c = min(math.cos(math.radians(inclinacao)) / cosseno, 1.0)
    c = max(c, -1.0)
    normal = c * lado + math.sqrt(1 - c * c) * np.cross(s, lado)
    return normal, math.degrees(math.acos(max(-1.0, min(1.0, float(normal @ POLO_DA_TERRA)))))


def partida(v_inf, inclinacao, raio):
    """(posicao, velocidade, normal) em relacao a Terra, no perigeu, logo apos a queima.

    v_inf: vetor da velocidade que deve sobrar longe da Terra.
    """
    mu, v2 = orbital.MU, float(v_inf @ v_inf)
    normal, _ = plano_de_saida(v_inf, inclinacao)
    s = v_inf / math.sqrt(v2)
    e = 1 + raio * v2 / mu
    abre = math.acos(-1 / e)                            # do perigeu ate a direcao final
    p = math.cos(abre) * s - math.sin(abre) * np.cross(normal, s)
    q = np.cross(normal, p)
    return raio * p, math.sqrt(v2 + 2 * mu / raio) * q, normal


def chegada_de(r, v, mu):
    """O que uma hiperbole em volta do planeta promete, antes de chegar perto.

    Devolve (v_inf que entra, vetor B, tempo ate o ponto mais baixo). B e onde a nave
    passaria se o planeta nao puxasse: a melhor coisa para mirar, porque muda em linha
    reta com a velocidade de saida.
    """
    v2 = float(v @ v) - 2 * mu / rotas.tamanho(r)
    a = mu / v2                                         # semieixo, positivo aqui
    h = np.cross(r, v)
    exc = np.cross(v, h) / mu - r / rotas.tamanho(r)
    e = float(rotas.tamanho(exc))
    n = h / rotas.tamanho(h)
    p = exc / e
    q = np.cross(n, p)
    s = p / e + math.sqrt(1 - 1 / e**2) * q             # direcao de chegada
    b = a * math.sqrt(e * e - 1) * np.cross(s, n)
    H = math.asinh(float(r @ v) / (e * math.sqrt(mu * a)))
    return math.sqrt(v2) * s, b, -(e * math.sinh(H) - H) * math.sqrt(a**3 / mu)


def refinar(rota, inclinacao, r_saida, r_baixo):
    """Voa a rota com todos os corpos, corrigindo a mira planeta por planeta.

    rota: dict(caminho, datas, trechos), como sai da busca de janelas.
    Cada trecho tem um so ajuste, um vetor de velocidade: na saida da Terra, a que deve
    sobrar longe dela; nos sobrevoos, a queima no ponto mais baixo. Devolve (v_inf de
    saida, queimas dos sobrevoos, passagens, voos) ou ValueError se nao convergir.
    """
    caminho, datas, trechos = rota["caminho"], rota["datas"], rota["trechos"]
    nomes = list(planetas.PLANETAS)
    ceu = Ceu(datas[0], datas[-1] + 20 * DIA)
    passo = 0.01                                        # m/s, para medir a influencia
    falhou = ValueError("nao fechou")
    terra = np.concatenate(planetas.estado("Terra", datas[0]))

    def corrigir(w, medidas, desejado, maximo):
        influencia = (medidas[1:] - medidas[0]).T / passo
        ajuste = np.linalg.solve(influencia, desejado - medidas[0])
        maior = float(rotas.tamanho(ajuste))
        return w + ajuste * min(1.0, maximo / max(maior, 1e-9)), maior

    def mirar(largar, w, agora, nome, fim, v_sai):
        """Acha o ajuste w que faz a nave passar por "nome" em "fim".

        v_sai: para onde o sobrevoo deve jogar a nave (None = e a chegada).
        """
        mu, raio, alt = planetas.PLANETAS[nome][:3]
        indice, teto = nomes.index(nome), 500.0 if agora == datas[0] else 100.0

        def quatro(w):
            """A nave da vez e tres com um empurraozinho em x, y e z."""
            return np.array([largar(w + e) for e in np.vstack([np.zeros(3), np.eye(3) * passo])])

        # a) finge que o planeta nao puxa e acerta o centro dele
        r_fim, v_fim = planetas.estado(nome, fim)
        for _ in range(15):
            y = voar(ceu, agora, quatro(w), fim, sem=indice).y[:, -1].reshape(4, 6)
            w, mudou = corrigir(w, y[:, :3], r_fim, teto)
            if mudou < 0.05:
                break
        else:
            raise falhou

        # b) com ele puxando, mira do lado: o vetor B que leva ao ponto mais baixo certo.
        # Mede a mira antes de chegar, quando a hiperbole ja esta definida.
        v_rel = rotas.tamanho(y[0, 3:] - v_fim)
        esfera = rotas.tamanho(r_fim) * (mu / MU_SOL) ** 0.4    # esfera de influencia
        # abaixo disto e so arredondamento, que cresce nas viagens de muitos anos
        folga = 3e-4 * raio * max(1.0, (fim - agora) / (1000 * DIA))
        for distancia in (1.0, 0.25, 0.04):
            antes = fim - min(distancia * esfera / v_rel, 0.3 * (fim - agora))
            onde = np.concatenate(planetas.estado(nome, antes))
            for _ in range(12):
                y = voar(ceu, agora, quatro(w), antes).y[:, -1].reshape(4, 6) - onde
                vistas = [chegada_de(nave[:3], nave[3:], mu) for nave in y]
                s = vistas[0][0]
                vi = float(rotas.tamanho(s))
                s = s / vi
                if v_sai is None:       # a orbita de chegada fica perto da ecliptica
                    rp = r_baixo
                    eixo_n = NORTE - (NORTE @ s) * s
                else:                   # passa do lado que joga para o proximo planeta
                    rp = float(estilingue.sobrevoo(vistas[0][0], v_sai, nome)[0])
                    eixo_n = np.cross(s, v_sai)
                eixo_n = eixo_n / rotas.tamanho(eixo_n)
                eixo_b = np.cross(s, eixo_n)
                medidas = np.array([[b @ eixo_b, b @ eixo_n, falta] for _, b, falta in vistas])
                quer = np.array([rp * math.sqrt(1 + 2 * mu / (rp * vi * vi)), 0.0, fim - antes])
                erro = np.abs(medidas[0] - quer)
                if max(erro[:2]) < folga and erro[2] < 5:
                    break
                w, _ = corrigir(w, medidas, quer, teto)
            else:
                raise falhou

        # c) o voo de verdade, ate o ponto mais baixo
        def mais_baixo(t, y):
            rp, vp = planetas.estado(nome, t)
            return float((y[:3] - rp) @ (y[3:] - vp))
        mais_baixo.terminal, mais_baixo.direction = True, 1

        ida = voar(ceu, agora, largar(w), antes, dense_output=True)
        resto = voar(ceu, antes, ida.y[:, -1], fim + 5 * DIA, events=mais_baixo,
                     dense_output=True)
        if not resto.t_events[0].size:
            raise falhou
        t = float(resto.t_events[0][0])
        final = resto.y_events[0][0]
        rel = final - np.concatenate(planetas.estado(nome, t))
        baixo = float(rotas.tamanho(rel[:3]))
        if baixo < raio:
            raise falhou
        return w, dict(nome=nome, t=t, r=baixo, v=float(rotas.tamanho(rel[3:])), estado=final), (
            agora, antes, t, ida.sol, resto.sol)

    def da_terra(w):
        r, v, _ = partida(w, inclinacao, r_saida)
        return terra + np.concatenate([r, v])

    try:
        largar, w, agora = da_terra, np.array(trechos[0][0]), datas[0]
        ajustes, passagens, voos = [], [], []
        for k, nome in enumerate(caminho[1:]):
            v_sai = trechos[k + 1][0] if k + 1 < len(trechos) else None
            w, passagem, voo = mirar(largar, w, agora, nome, datas[k + 1], v_sai)
            ajustes.append(w)
            passagens.append(passagem)
            voos.append(voo)
            if v_sai is not None:       # a queima do sobrevoo comeca como a conta rapida
                estado, agora = passagem["estado"], passagem["t"]
                v_planeta = planetas.estado(nome, agora)[1]
                rumo = (estado[3:] - v_planeta) / passagem["v"]
                v_certa = math.sqrt(float(v_sai @ v_sai)
                                    + 2 * planetas.mu_de(nome) / passagem["r"])
                largar = lambda w, e=estado: e + np.concatenate([np.zeros(3), w])
                w = rumo * (v_certa - passagem["v"])
    except np.linalg.LinAlgError:
        raise falhou
    return ajustes[0], [float(rotas.tamanho(w)) for w in ajustes[1:]], passagens, voos


# =============================================================================
# 3. O plano completo
# =============================================================================
def _polir(caminho, pontas, inicio, janela, rotas_, **mais):
    """Melhora as rotas achadas na grade: [(datas, delta-v), ou None se nao serve]."""
    passo = max(0.5 * janela / 149 / DIA, 5)
    return [(datas, float(total)) if math.isfinite(total) and falta < 1 else None
            for datas, total, falta in zip(*estilingue.polir(
                caminho, rotas_, pontas, passo=passo, limites=(inicio, inicio + janela), **mais))]


@lru_cache(maxsize=8)
def _opcoes_estilingue(caminho, pontas, inicio, janela, limite):
    """{criterio: (datas, delta-v) ou None}, como opcoes(), para rotas com estilingue."""
    _, viagens, dv, todas = _buscar_estilingue(caminho, pontas, inicio, janela)
    polir = lambda rotas_, **mais: _polir(caminho, pontas, inicio, janela, rotas_, **mais)

    # as melhores casas do mapa, longe umas das outras, e o fundo do vale de cada uma
    vistas = []
    for k in np.argsort(dv, axis=None)[:3000]:
        j, i = np.unravel_index(k, dv.shape)
        if not math.isfinite(dv[j, i]) or len(vistas) >= 10:
            break
        if all(abs(j - a) + abs(i - b) > 6 for a, b in vistas):
            vistas.append((j, i))
    polidas = polir([todas[j, i] + inicio for j, i in vistas]) if vistas else []
    nota = lambda p: p[1] + estilingue.POR_ANO * (p[0][-1] - p[0][0]) / (365.25 * DIA)
    barata = min((p for p in polidas if p), key=nota, default=None)
    if barata is None:
        return dict.fromkeys(CRITERIOS[:3])

    def curta(teto):
        """A viagem mais curta que cabe em "teto"."""
        boa = barata if barata[1] <= teto else None
        # na grade os custos saem um pouco altos: 1,5x deixa passar quem vai melhorar
        linhas = np.flatnonzero(dv.min(axis=1) <= 1.5 * teto)
        linhas = linhas[:12]
        if len(linhas):
            novas = polir([todas[j, int(np.argmin(dv[j]))] + inicio for j in linhas],
                          duracao=viagens[linhas])
            boa = next((n for n in novas if n and n[1] <= teto), boa)
        if boa is None:
            return None
        corte = 0.03                                    # vai encurtando enquanto couber
        for _ in range(20):
            dura = (boa[0][-1] - boa[0][0]) * (1 - corte)
            nova, = polir([boa[0][0] + (boa[0] - boa[0][0]) * (1 - corte)], duracao=[dura])
            if nova and nova[1] <= teto:
                boa, corte = nova, min(1.5 * corte, 0.1)
            else:
                corte /= 2
                if corte < 0.002:
                    break
        return boa

    meio = curta(FOLGA * barata[1])
    # encurtar as vezes cai em um vale mais fundo: confere se ele sai mais barato
    outra = meio and polir([meio[0]])[0]
    if outra and nota(outra) < nota(barata):
        barata = outra
    return {CRITERIOS[0]: barata, CRITERIOS[1]: meio, CRITERIOS[2]: curta(limite)}


def _escolher(caminho, inicio, janela, pontas, limite, criterio, ponto):
    """Faz a busca. Devolve (mapa para a tela, opcoes, datas da rota escolhida)."""
    if len(caminho) == 2:
        destino = caminho[1]
        busca = buscar(destino, pontas, inicio, janela)
        testar = lambda w, T: rotas_entre(destino, pontas, inicio + w, T)[0]
        rotas_boas = opcoes(busca, testar, limite)
        if criterio == CRITERIOS[3]:
            dv = float(testar(np.array([ponto[0]]), np.array([ponto[1]]))[0])
            escolhida = (*ponto, dv) if math.isfinite(dv) else None
        else:
            escolhida = rotas_boas[criterio] or rotas_boas[CRITERIOS[0]]
        datas = escolhida and np.array([0, escolhida[1]]) + inicio + escolhida[0]
        return busca, rotas_boas, escolhida, datas

    esperas, viagens, dv, todas = _buscar_estilingue(caminho, pontas, inicio, janela)
    achadas = _opcoes_estilingue(caminho, pontas, inicio, janela, limite)
    if criterio == CRITERIOS[3]:
        # o mais perto do clique que tem rota
        longe = (np.abs(esperas[None, :] - ponto[0]) / esperas[-1]
                 + np.abs(viagens[:, None] - ponto[1]) / viagens[-1])
        longe = np.where(np.isfinite(dv), longe, np.inf)
        j, i = np.unravel_index(np.argmin(longe), longe.shape)
        escolhida = None
        if longe[j, i] < 0.04:
            datas = todas[j, i] + inicio
            # estica a rota da casa para a saida e a duracao pedidas
            datas = (datas - datas[0]) / (datas[-1] - datas[0]) * ponto[1] + inicio + ponto[0]
            escolhida, = _polir(caminho, pontas, inicio, janela, [datas],
                                presas=(0, len(caminho) - 1))
    else:
        escolhida = achadas[criterio] or achadas[CRITERIOS[0]]
    resumir = lambda r: r and (float(r[0][0] - inicio), float(r[0][-1] - r[0][0]), r[1])
    return ((esperas, viagens, dv), {k: resumir(r) for k, r in achadas.items()},
            resumir(escolhida), escolhida and escolhida[0])


class Pontas:
    """As queimas de saida e de chegada, para qualquer v_inf. Serve de chave do cache."""

    def __init__(self, destino, r_saida, r_baixo, r_alto, captura):
        self.dados = (destino, r_saida, r_baixo, r_alto, captura)

    def __hash__(self):
        return hash(self.dados)

    def __eq__(self, outro):
        return self.dados == outro.dados

    def saida(self, v):
        return queima_de_escape(v, orbital.MU, self.dados[1])

    def chegada(self, v):
        destino, _, r_baixo, r_alto, captura = self.dados
        if not captura:
            return 0.0 * v                              # so passa pelo planeta
        return queima_de_escape(v, planetas.mu_de(destino), r_baixo, r_alto)

    def __call__(self, sai, chega):
        total = 0.0
        if sai is not None:
            total = total + self.saida(rotas.tamanho(sai))
        if chega is not None:
            total = total + self.chegada(rotas.tamanho(chega))
        return total


@lru_cache(maxsize=8)                   # clicar no mapa nao refaz a busca
def _buscar_estilingue(caminho, pontas, inicio, janela):
    return estilingue.buscar(caminho, inicio, janela, pontas)


def planejar(destino, por, inicio, anos, partida_km, inclinacao, baixo, alto, captura, precisa,
             criterio, estagios, carga, escolha=(), limite=None, ponto=None):
    """Da orbita da Terra ate "destino", passando pelos planetas da lista "por".

    inicio: datetime em que a busca comeca; anos: por quanto tempo procurar (None = o
    bastante para a janela se repetir). baixo e alto: orbita de chegada (km).
    captura: False = so passa pelo destino. ponto = (espera s, viagem s).
    """
    caminho = ("Terra", *por, destino)
    if any(a == b for a, b in zip(caminho, caminho[1:])):
        raise ValueError("Estilingue: dois planetas seguidos nao podem ser iguais.")
    if not planetas.PRIMEIRO <= inicio < planetas.ULTIMO:
        raise ValueError("Procurar a partir de: use uma data de 1950 a 2049.")
    if anos is not None and not 0.1 <= anos <= 30:
        raise ValueError("Procurar por: use de 0,1 a 30 anos.")
    if not orbital.ALT_MIN <= partida_km <= orbital.ALT_MAX:
        raise ValueError(f"Orbita de partida: use de {orbital.ALT_MIN} a {orbital.ALT_MAX} km.")
    if not 0 <= inclinacao <= 180:
        raise ValueError("Inclinacao de partida: use de 0 a 180 graus.")
    mu, raio, minima = planetas.PLANETAS[destino][:3]
    alto = baixo if alto is None else alto
    teto_km = raio_da_esfera(destino) / 2000
    if not minima <= baixo <= alto <= teto_km:
        raise ValueError(f"Orbita de chegada em {destino}: use de {minima} a {teto_km:.0f} km, "
                         "com o apogeu maior ou igual.")
    if limite is not None and limite <= 0:
        raise ValueError("Limite de delta-v: use um numero maior que zero.")
    if criterio == CRITERIOS[3] and (ponto is None or ponto[0] < 0 or ponto[1] <= 0):
        raise ValueError("Clique em um ponto do mapa de rotas ou digite a saida e a viagem.")
    if not estagios or carga < 0 or any(min(e.values()) <= 0 for e in estagios):
        raise ValueError("Massas, Isp e empuxo precisam ser maiores que zero.")

    t0 = planetas.segundos(inicio)
    janela = anos * 365.25 * DIA if anos else min(
        1.05 * max(repeticao(a, b) for a, b in zip(caminho, caminho[1:])), 12 * 365.25 * DIA)
    janela = min(janela, planetas.segundos(planetas.ULTIMO) - t0)
    r_saida = orbital.RAIO + partida_km * 1000
    r_baixo, r_alto = raio + baixo * 1000, raio + alto * 1000
    pontas = Pontas(destino, r_saida, r_baixo, r_alto, captura)
    nos_tanques = orbital.gastar([], estagios, carga, ())[1][0]["dv"]
    teto = min(nos_tanques, limite or math.inf)
    busca, rotas_boas, escolhida, datas = _escolher(caminho, t0, janela, pontas, teto, criterio,
                                                    ponto)
    if escolhida is None:
        raise ValueError("Esse ponto nao tem rota que funcione." if criterio == CRITERIOS[3]
                         else "Nao achei rota: procure por mais anos ou troque os planetas.")

    # ---- a rota escolhida: primeiro a conta rapida ----
    trechos = [(a[0], b[0]) for a, b in estilingue.pernas(caminho, datas[:, None])]
    rota = dict(caminho=caminho, datas=datas, trechos=trechos)
    v_sai = trechos[0][0]
    passagens = []
    for nome, t, (_, entra), (sai, _) in zip(por, datas[1:], trechos, trechos[1:]):
        rp, dv, _ = estilingue.sobrevoo(entra, sai, nome)
        passagens.append(dict(nome=nome, t=t, r=float(rp), dv=float(dv)))
    dvs = ([float(pontas.saida(rotas.tamanho(v_sai)))] + [p["dv"] for p in passagens]
           + [float(pontas.chegada(rotas.tamanho(trechos[-1][1])))])
    rapida, falhou, voos, ultima = sum(dvs), False, None, dict(t=datas[-1], r=r_baixo)
    if precisa:
        try:
            v_sai, queimas_meio, novas, voos = refinar(rota, inclinacao, r_saida, r_baixo)
            *passagens, ultima = novas
            fica = math.sqrt(2 * mu * (1 / ultima["r"] - 1 / (ultima["r"] + r_alto)))
            dvs = ([float(pontas.saida(rotas.tamanho(v_sai)))] + queimas_meio
                   + [ultima["v"] - fica if captura else 0.0])
        except ValueError:
            falhou = True

    nomes = ["Saída da Terra"] + [f"Sobrevoo {de_quem(p['nome'])}" for p in passagens]
    instantes = [datas[0]] + [p["t"] for p in passagens]
    if captura:
        nomes.append(f"Chegada em {destino}")
        instantes.append(ultima["t"])
    else:
        dvs = dvs[:-1]
    detalhes, estados = orbital.gastar(dvs, estagios, carga, escolha)
    falta = sum(q["falta"] for q in detalhes)

    # ---- series no tempo: T+0 = 5 dias antes da saida, ainda em volta da Terra ----
    zero, fim = datas[0] - 5 * DIA, ultima["t"] + 20 * DIA * captura
    pedacos = [("Terra", zero, datas[0], 6)]
    marcos = [datas[0]] + [p["t"] for p in passagens] + [ultima["t"]]
    pedacos += [(k, a, b, 260) for k, (a, b) in enumerate(zip(marcos, marcos[1:]))]
    if captura:
        pedacos.append((destino, ultima["t"], fim, 21))
    tempos, estados_nave, feitas = [], [], []
    for quem, a, b, n in pedacos:
        t = np.linspace(a, b, n)
        if isinstance(quem, int) and voos:          # mais pontos perto dos planetas
            perto = np.geomspace(1e-5, 0.5, 90) * (b - a)
            t = np.unique(np.r_[t, a + perto, b - perto])
        if isinstance(quem, str):
            y = np.hstack(planetas.estado(quem, t))
        elif voos:
            _, corte, _, antes, depois = voos[quem]
            y = np.vstack([antes(t[t <= corte]).T, depois(t[t > corte]).T])
        else:
            r1, v1 = planetas.estado(caminho[quem], datas[quem])
            y = np.hstack(rotas.Orbita(r1, v1 + trechos[quem][0], datas[quem], MU_SOL).em(t))
        tempos.append(t)
        estados_nave.append(y)
        na = quem + 1 if isinstance(quem, int) else (0 if quem == "Terra" and not feitas
                                                     else len(dvs))
        feitas.append(np.full(len(t), na))
    t, y, feitas = np.concatenate(tempos), np.vstack(estados_nave), np.concatenate(feitas)
    r, v = y[:, :3], y[:, 3:]
    onde = {nome: planetas.posicao(nome, t) for nome in planetas.PLANETAS}
    d = dict(t=(t - zero).tolist(), h=(rotas.tamanho(r) / 1e9).tolist(),
             v=(rotas.tamanho(v) / 1000).tolist(),
             px=r[:, 0].tolist(), py=r[:, 1].tolist(), pz=r[:, 2].tolist(),
             prop=[estados[k]["prop"] / 1000 for k in feitas],
             gasto=[sum(dvs[:k]) for k in feitas], dv=[estados[k]["dv"] for k in feitas],
             estagio=[estados[k]["k"] for k in feitas], inc=[0.0] * len(t),
             dist=(rotas.tamanho(r - onde[destino]) / 1e9).tolist(),
             terra=(rotas.tamanho(r - onde["Terra"]) / 1e9).tolist())

    # ---- o que dizer ----
    dia = lambda s: planetas.data_de(s).strftime("%d/%m/%Y")
    linhas = [f"{nome}: {x[2]:.0f} m/s, sai em {dia(t0 + x[0])}, viagem de {tempo(x[1])}"
              + (" (não cabe nesta nave)" if x[2] > teto else "") if x
              else f"{nome}: nenhuma rota cabe em {max(teto, 0):.0f} m/s"
              for nome, x in rotas_boas.items()]
    for p in passagens:
        altura = (p["r"] - planetas.raio_de(p["nome"])) / 1000
        linhas.append(f"Sobrevoo {de_quem(p['nome'])} em {dia(p['t'])}, a {milhar(altura)} km de altura")
    if por:
        direta = opcoes(buscar(destino, pontas, t0, janela),
                        lambda w, T: rotas_entre(destino, pontas, t0 + w, T)[0], teto)[CRITERIOS[0]]
        if direta:
            linhas.append(f"Sem estilingue, na mesma busca: {direta[2]:.0f} m/s, "
                          f"viagem de {tempo(direta[1])}")
    linhas.append(f"Chega em {dia(ultima['t'])}; C3 de saída: {float(v_sai @ v_sai) / 1e6:.1f} "
                  "km²/s²")
    precisa_de = plano_de_saida(v_sai, inclinacao)[1]
    if abs(precisa_de - inclinacao) > 0.05:
        linhas.append(f"Para ir nessa direção, a órbita de partida precisa de {precisa_de:.1f} "
                      "graus de inclinação")
    if voos:
        linhas.append(f"Com a gravidade de todos os planetas: {sum(dvs):.0f} m/s "
                      f"(a conta rápida deu {rapida:.0f})")
    elif falhou:
        linhas.append("A rota com todos os corpos não fechou aqui: esta é a conta rápida, só "
                      "com o Sol")
    sobra = -falta if falta > 1e-6 else estados[-1]["dv"]
    dvs = [float(x) for x in dvs]
    return dict(inter=True, dvs=dvs, total=sum(dvs), detalhes=detalhes, series=d, sobra=sobra,
                queimas=[x - zero for x in instantes], nomes=nomes, caminho=caminho,
                planetas={k: p[:, :2].tolist() for k, p in onde.items()},
                zero=zero, transferencia=ultima["t"] - datas[0], nota="\n".join(linhas),
                periodo_inicial=2 * math.pi * math.sqrt(r_saida**3 / orbital.MU),
                mapa=dict(esperas=busca[0], viagens=busca[1], dv=busca[2], teto=teto, inicio=t0),
                escolhida=escolhida, opcoes=rotas_boas, precisa=bool(voos),
                passagens=[(p["nome"], p["t"] - zero, p["r"]) for p in passagens])


def raio_da_esfera(nome):
    """Raio (m) da esfera de influencia: dentro dela, o planeta manda mais que o Sol."""
    dados = planetas.PLANETAS[nome]
    return dados[3][0] * planetas.UA * (dados[0] / MU_SOL) ** 0.4


def de_quem(nome):
    return "da Terra" if nome == "Terra" else f"de {nome}"


def milhar(x):
    return f"{x:,.0f}".replace(",", ".")


def tempo(s):
    dias = s / DIA
    return f"{dias:.0f} dias" if dias < 1000 else f"{dias / 365.25:.1f} anos".replace(".", ",")
