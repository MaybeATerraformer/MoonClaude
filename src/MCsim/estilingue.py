"""Estilingue gravitacional: ganhar (ou perder) velocidade passando perto de um planeta.

Visto do planeta, a nave entra e sai com a MESMA velocidade: a gravidade so gira a
direcao. Mas o planeta tambem anda em volta do Sol, e, somando a velocidade dele, a
nave sai mais rapida ou mais lenta. Quanto mais baixo e mais devagar passa, mais gira:

    seno(giro / 2) = 1 / (1 + rp * v_inf^2 / mu)

Uma rota e uma lista de datas: saida, um sobrevoo por planeta e chegada. Entre duas
datas a nave segue a orbita de Lambert em volta do Sol.
"""
from functools import lru_cache

import numpy as np

import planetas
import rotas
from planetas import DIA, MU_SOL

NORTE = np.array([0.0, 0.0, 1.0])
GUARDAR = 4             # quantos comecos de rota ficam em cada casa da busca
CASAS = 50              # casas de data de chegada, para cada dia de saida
POR_ANO = 10.0          # m/s: entre rotas quase iguais, prefere a que demora menos
PENA = 2.0              # peso do giro que o planeta nao consegue dar


def sobrevoo(v_entra, v_sai, nome):
    """Ate que altura descer para girar de v_entra a v_sai? (vetores v_inf, m/s)

    Devolve (raio do ponto mais baixo, delta-v da queima feita ali, giro que faltou em
    m/s). Se as duas velocidades tem o mesmo tamanho, a queima e zero: estilingue puro.
    """
    mu, raio, alt = planetas.PLANETAS[nome][:3]
    baixo, alto = raio + alt * 1000, planetas.PLANETAS[nome][3][0] * planetas.UA * (
        mu / MU_SOL) ** 0.4                             # da altitude minima ate a borda
    vi, vo = rotas.tamanho(v_entra), rotas.tamanho(v_sai)
    with np.errstate(all="ignore"):
        giro = np.arccos(np.clip(np.sum(v_entra * v_sai, -1) / (vi * vo), -1, 1))

        def gira(rp):                                   # meia volta de cada lado
            return np.arcsin(1 / (1 + rp * vi**2 / mu)) + np.arcsin(1 / (1 + rp * vo**2 / mu))

        a, b = np.full(np.shape(giro), np.log(baixo)), np.full(np.shape(giro), np.log(alto))
        for _ in range(30):                             # bissecao: mais alto, gira menos
            meio = (a + b) / 2
            muito = gira(np.exp(meio)) > giro
            a, b = np.where(muito, meio, a), np.where(muito, b, meio)
        rp = np.exp((a + b) / 2)
        dv = np.abs(np.sqrt(vo**2 + 2 * mu / rp) - np.sqrt(vi**2 + 2 * mu / rp))
        falta = np.maximum(giro - gira(baixo), 0)
    return rp, dv, 2 * np.minimum(vi, vo) * np.sin(falta / 2)


def pernas(caminho, datas):
    """Velocidades de uma rota inteira. datas: vetor com a data (s) de cada planeta.

    Devolve [(v_inf ao sair de um planeta, v_inf ao chegar no proximo), ...].
    """
    lista = []
    for de, para, t1, t2 in zip(caminho, caminho[1:], datas, datas[1:]):
        r1, v1 = planetas.estado(de, t1)
        r2, v2 = planetas.estado(para, t2)
        va, vb = rotas.lambert(r1, r2, t2 - t1, NORTE, MU_SOL)
        lista.append((va - v1, vb - v2))
    return lista


def custo(caminho, datas, queimas_das_pontas):
    """(delta-v total, giro que faltou) de uma ou mais rotas (uma por linha)."""
    datas = np.atleast_2d(datas)
    ruim = np.any(np.diff(datas, axis=1) < 10 * DIA, axis=1)
    seguras = np.where(ruim[:, None], datas[:, :1] + np.arange(datas.shape[1]) * 100 * DIA, datas)
    trechos = pernas(caminho, seguras.T)
    total = queimas_das_pontas(trechos[0][0], trechos[-1][1])
    falta = np.zeros(len(datas))
    for nome, (_, entra), (sai, _) in zip(caminho[1:], trechos, trechos[1:]):
        _, dv, sem_giro = sobrevoo(entra, sai, nome)
        total, falta = total + dv, falta + sem_giro
    total = np.where(ruim | ~np.isfinite(total), np.inf, total)
    return total, np.where(np.isfinite(total), falta, np.inf)


def meia_elipse(de, para):
    a = (planetas.PLANETAS[de][3][0] + planetas.PLANETAS[para][3][0]) / 2 * planetas.UA
    return np.pi * np.sqrt(a**3 / MU_SOL)


@lru_cache(maxsize=8)
def _trechos(de, para, inicio, passo, quantas, viagens):
    """Todas as viagens entre dois planetas: saida no dia i, durando viagens[j] passos."""
    saida = inicio + np.arange(quantas)[:, None] * passo
    viagem = np.array(viagens)[None, :] * passo
    r1, v1 = planetas.estado(de, saida)
    r2, v2 = planetas.estado(para, saida + viagem)
    va, vb = rotas.lambert(r1, r2, viagem, NORTE, MU_SOL)
    return va - v1, vb - v2


def _primeiros(casa, ordem, quantos):
    """Dos itens em "ordem" (do mais barato ao mais caro), os primeiros de cada casa."""
    quais = np.argsort(casa[ordem], kind="stable")      # junta por casa, baratos antes
    juntas = casa[ordem][quais]
    comeco = np.r_[0, np.flatnonzero(np.diff(juntas)) + 1]
    posicao = np.arange(len(juntas)) - np.repeat(comeco, np.diff(np.r_[comeco, len(juntas)]))
    return ordem[np.sort(quais[posicao < quantos])]


def buscar(caminho, inicio, janela, queimas_das_pontas, colunas=150, linhas=90):
    """Testa combinacoes de datas, um planeta por vez, guardando os melhores comecos.

    Devolve (esperas, viagens, mapa do delta-v, mapa das datas de cada rota).
    """
    passo = janela / (colunas - 1)
    duracoes = []
    for de, para in zip(caminho, caminho[1:]):
        lista = np.geomspace(0.12, 1.7, 54) * meia_elipse(de, para) / passo
        duracoes.append(tuple(sorted(set(max(int(round(x)), 1) for x in lista))))

    # comecos de rota: dia de saida, dia de agora, velocidade de entrada, custo, datas
    saida = agora = np.arange(colunas)
    entra, gasto, datas = None, np.zeros(colunas), agora[:, None]
    for n, (de, para, viagens) in enumerate(zip(caminho, caminho[1:], duracoes)):
        ultimo = n == len(duracoes) - 1
        v_sai, v_chega = _trechos(de, para, inicio, passo, int(agora.max()) + 1, viagens)
        quem, qual = np.meshgrid(np.arange(len(saida)), np.arange(len(viagens)), indexing="ij")
        quem, qual = quem.ravel(), qual.ravel()
        sai, chega = v_sai[agora[quem], qual], v_chega[agora[quem], qual]
        if n == 0:
            novo = queimas_das_pontas(sai, None)
        else:
            _, dv, falta = sobrevoo(entra[quem], sai, de)
            novo = gasto[quem] + dv + PENA * falta
        if ultimo:
            novo = novo + queimas_das_pontas(None, chega)
        fim = agora[quem] + np.array(viagens)[qual]
        bom = np.isfinite(novo) & (inicio + fim * passo < planetas.segundos(planetas.ULTIMO))
        quem, qual, fim, novo = quem[bom], qual[bom], fim[bom], novo[bom]
        if not quem.size:
            break
        ordem = np.argsort(novo, kind="stable")
        if not ultimo:                                  # so os melhores de cada casa
            largura = max(1, int(fim.max() - fim.min()) // CASAS)
            ordem = _primeiros(saida[quem] * 100_000 + fim // largura, ordem, GUARDAR)
        datas = np.column_stack([datas[quem[ordem]], fim[ordem]])
        entra = v_chega[agora[quem[ordem]], qual[ordem]]
        saida, agora, gasto = saida[quem[ordem]], fim[ordem], novo[ordem]

    esperas = np.arange(colunas) * passo
    total = (agora - saida) * passo
    # o mapa vai da viagem mais curta a mais longa entre as que nao sao absurdas
    uteis = total[gasto < 5 * gasto.min()] if len(datas) else np.array([1.0, 2.0]) * passo
    fim = max(uteis.max(), uteis.min() + 10 * passo)
    linhas = min(linhas, round((fim - uteis.min()) / passo) + 1)      # sem linha vazia no mapa
    viagens = np.linspace(uteis.min(), fim, linhas)
    mapa = np.full((linhas, colunas), np.inf)
    rota = np.zeros((linhas, colunas, len(caminho)))
    if len(datas) and datas.shape[1] == len(caminho):
        j = np.rint((total - viagens[0]) / (viagens[1] - viagens[0])).astype(int)
        dentro = (j >= 0) & (j < linhas)
        # do mais caro ao mais barato: o ultimo que escreve em cada casa e o melhor
        for k in np.flatnonzero(dentro)[::-1]:
            mapa[j[k], saida[k]], rota[j[k], saida[k]] = gasto[k], datas[k] * passo
    return esperas, viagens, mapa, rota


def polir(caminho, rotas_, queimas_das_pontas, presas=(), limites=(-np.inf, np.inf),
          passo=10.0, duracao=None):
    """Mexe nas datas de cada rota ate gastar o minimo.

    rotas_: uma linha de datas por rota; todas sao melhoradas juntas, mas uma nao
    interfere na outra. presas: indices que nao podem mudar. duracao (s, uma por
    rota): fixa a viagem inteira.

    Sorteia 90 rotas em volta da atual, fica com as 9 melhores e sorteia de novo na
    regiao delas: a nuvem encolhe e anda ate o fundo do vale ("entropia cruzada").
    passo: tamanho da primeira nuvem, em dias.
    Devolve (datas, delta-v, giro que faltou), com uma linha por rota.
    """
    sorteio = np.random.default_rng(1)          # sempre os mesmos: o resultado se repete
    melhor = np.array(rotas_, float)
    quantas, planetas_ = melhor.shape
    if duracao is not None:                     # a chegada passa a seguir a saida
        duracao = np.asarray(duracao, float)
        presas = (*presas, planetas_ - 1)
        melhor[:, -1] = melhor[:, 0] + duracao
    livres = [i for i in range(planetas_) if i not in presas]

    def nota(d):
        total, falta = custo(caminho, d, queimas_das_pontas)
        fora = (d[:, 0] < limites[0]) | (d[:, 0] > limites[1])
        demora = (d[:, -1] - d[:, 0]) / (365.25 * DIA) * POR_ANO
        return np.where(fora | ~np.isfinite(total), np.inf, total + 20 * falta + demora)

    if livres:
        vale = nota(melhor)
        centro = melhor[:, livres].copy()
        nuvem = np.repeat(np.eye(len(livres))[None] * passo * DIA, quantas, axis=0)
        andando = np.arange(quantas)            # as rotas que ainda estao melhorando
        for _ in range(45):
            pontos = sorteio.standard_normal((90, len(livres)))
            d = np.repeat(melhor[andando, None], 90, axis=1)
            d[:, :, livres] = centro[andando, None] + pontos @ nuvem[andando].swapaxes(1, 2)
            if duracao is not None:
                d[:, :, -1] = d[:, :, 0] + duracao[andando, None]
            notas = nota(d.reshape(-1, planetas_)).reshape(-1, 90)
            parou = []
            for k, datas, n in zip(andando, d, notas):
                quais = np.argsort(n)[:9]
                if not np.isfinite(n[quais[-1]]):
                    nuvem[k] *= 0.7
                    continue
                if n[quais[0]] < vale[k]:
                    vale[k], melhor[k] = n[quais[0]], datas[quais[0]]
                elite = datas[quais][:, livres]
                centro[k] = elite.mean(0)
                desvio = elite - centro[k]
                # a raiz da covariancia da elite e a proxima nuvem (com folga de 30%)
                cov = desvio.T @ desvio / 9 + np.eye(len(livres))
                nuvem[k] = np.linalg.cholesky(cov) * 1.3
                if np.sqrt(np.trace(cov)) < 300:        # 5 min: o vale e bem mais largo
                    parou.append(k)
            andando = np.setdiff1d(andando, parou)
            if not len(andando):
                break
    return melhor, *custo(caminho, melhor, queimas_das_pontas)
