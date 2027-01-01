"""L1 e L2: os pontos onde a nave acompanha a Lua (Terra e Lua puxando juntas).

Neles a gravidade das duas se combina de um jeito que a nave gira em volta da
Terra no MESMO ritmo da Lua. So que o equilibrio e como um lapis em pe: qualquer
desvio cresce sozinho. Por isso existe a opcao de manter a posicao.

O voo e integrado pelo orbital.cpp. Aqui ficam o ponto, as correcoes e as series.

"Mapa girando": eixos que giram com a Lua. Nele a Terra e a Lua ficam paradas:
    x = da Terra para a Lua        y = no sentido em que a Lua anda

Simplificacoes: Lua em circulo, sem Sol, tudo no mesmo plano, queimas instantaneas.
"""
import math
import random

import jacobi
import lunar_preciso
import orbital
from orbital import MU, RAIO

DIA = 86400.0
MAX_PONTOS = 5000           # linhas que vao para a tela (um ano tem bem mais)
LONGE_DEMAIS = 20_000e3     # m: acima disso a conta das correcoes nao vale mais


class Ponto:
    """L1 ou L2: onde fica e quao depressa um desvio cresce."""

    def __init__(self, nome):
        v = lunar_preciso.Viagem(200, 100)      # so para pegar os numeros da Lua
        self.nome, self.D, self.w = nome, v.D, v.w
        self.mu_l, self.raio_l = v.mu_l, v.raio_l
        # L1 fica entre a Terra e a Lua; L2, atras da Lua
        a, b = (0.70, 0.95) if nome == "L1" else (1.05, 1.40)
        self.x = self._achar(a * self.D, b * self.D)

        # Perto do ponto, com desvio (x, y) e c = mu_T/r^3 + mu_L/d^3:
        #     x'' =  2w*y' + (w^2 + 2c)*x        y'' = -2w*x' + (w^2 - c)*y
        # Uma das solucoes cresce como e^(lam*t): e ela que expulsa a nave.
        w2 = self.w**2
        c = MU / self.x**3 + self.mu_l / abs(self.x - self.D)**3
        self.lam = math.sqrt((c - 2 * w2 + math.sqrt(9 * c * c - 8 * c * w2)) / 2)
        self.dobra = math.log(2) / self.lam     # s para o desvio dobrar
        # "filtro" que mede so a parte que cresce (autovetor a esquerda):
        #     fuga = fx*x + fy*y + gx*vx + gy*vy
        self.gx = 1.0
        self.gy = ((w2 + 2 * c) / self.lam - self.lam) / (2 * self.w)
        self.fx = (w2 + 2 * c) * self.gx / self.lam
        self.fy = (w2 - c) * self.gy / self.lam

    def _achar(self, a, b):
        """Bissecao: onde gravidade da Terra + da Lua + giro se anulam."""
        centro = self.mu_l / (MU + self.mu_l) * self.D      # centro de massa

        def soma(x):
            d = x - self.D
            return (self.w**2 * (x - centro) - MU / x**2
                    - self.mu_l * d / abs(d)**3)

        for _ in range(100):
            m = (a + b) / 2
            if soma(a) * soma(m) <= 0:
                b = m
            else:
                a = m
        return (a + b) / 2

    def girar(self, t, x, y, vx, vy):
        """Do referencial parado para o mapa girando (desvio em relacao ao ponto)."""
        c, s = math.cos(self.w * t), math.sin(self.w * t)
        gx, gy = c * x + s * y, -s * x + c * y
        return (gx - self.x, gy,
                c * vx + s * vy + self.w * gy, -s * vx + c * vy - self.w * gx)

    def desgirar(self, t, dx, dy, dvx, dvy):
        """O caminho de volta."""
        c, s = math.cos(self.w * t), math.sin(self.w * t)
        gx, gy = dx + self.x, dy
        ux, uy = dvx - self.w * gy, dvy + self.w * gx
        return (c * gx - s * gy, s * gx + c * gy, c * ux - s * uy, s * ux + c * uy)

    def correcao(self, desvio):
        """Menor queima que zera a parte que cresce. Devolve (dvx, dvy).

        Nao traz a nave de volta ao centro: so impede a fuga. Ela fica
        balancando em volta do ponto, o que sai muito mais barato.
        """
        x, y, vx, vy = desvio
        fuga = self.fx * x + self.fy * y + self.gx * vx + self.gy * vy
        k = -fuga / (self.gx**2 + self.gy**2)
        return k * self.gx, k * self.gy


def voar(p, desvio_km, dias, manter, intervalo, erro):
    """Integra o voo. Devolve (linhas, queimas, fim).

    linhas: (t, x, y, vx, vy, numero de queimas ja feitas), referencial parado
    queimas: lista de (t, dv)
    fim: None, "Lua" ou "Terra" se bateu, "fugiu" se saiu do alcance das correcoes
    """
    sistema = (MU, p.mu_l, p.D, p.w, p.raio_l, 0.0)
    sorte = random.Random(1)            # semente fixa: mesma entrada, mesmo voo
    estado = p.desgirar(0.0, desvio_km * 1000, 0.0, 0.0, 0.0)
    t, fim_voo = 0.0, dias * DIA
    linhas, queimas = [], []
    passo = intervalo * DIA if manter else fim_voo
    while t < fim_voo - 1:
        if manter:
            desvio = p.girar(t, *estado)
            if math.hypot(desvio[0], desvio[1]) > LONGE_DEMAIS:
                return linhas, queimas, "fugiu"
            dvx, dvy = p.correcao(desvio)
            queimas.append((t, math.hypot(dvx, dvy)))
            # nenhuma queima real e perfeita: sobra um errinho em direcao qualquer
            a = sorte.uniform(0, 2 * math.pi)
            estado = p.desgirar(t, desvio[0], desvio[1],
                                desvio[2] + dvx + erro * math.cos(a),
                                desvio[3] + dvy + erro * math.sin(a))
        trecho = lunar_preciso.propagar(estado, t, min(t + passo, fim_voo), sistema)
        for linha in trecho:
            linhas.append((*linha, len(queimas)))
            lt, x, y = linha[:3]
            if math.hypot(x, y) < RAIO:
                return linhas, queimas, "Terra"
            if math.hypot(x - p.D * math.cos(p.w * lt),
                          y - p.D * math.sin(p.w * lt)) < p.raio_l:
                return linhas, queimas, "Lua"
        if trecho[-1][0] <= t:
            break                       # o integrador nao andou: nao trava aqui
        t, estado = trecho[-1][0], trecho[-1][1:]
    return linhas, queimas, None


# =============================================================================
# A viagem: da orbita da Terra ate o ponto
# =============================================================================
# Duas queimas: a ida, no sentido da orbita, e a chegada, que iguala a velocidade
# com a do ponto. Com o tempo de viagem T fixo, sobram duas perguntas (quanto
# queimar e em que lugar da orbita) e duas exigencias (chegar no x e no y certos).

def _tentar(p, r1, dv, angulo, T):
    """Ajusta a ida pelo metodo de Newton. Devolve (total, dv, angulo, linhas) ou None."""
    sistema = (MU, p.mu_l, p.D, p.w, p.raio_l, 0.0)

    def voo(dv, angulo):
        v, c, s = orbital.v_circular(r1) + dv, math.cos(angulo), math.sin(angulo)
        linhas = lunar_preciso.propagar((r1 * c, r1 * s, -v * s, v * c), 0.0, T, sistema)
        return linhas, p.girar(*linhas[-1])

    for _ in range(30):
        linhas, d = voo(dv, angulo)
        if linhas[-1][0] < T - 1:
            return None                         # o integrador nao chegou ao fim
        if math.hypot(d[0], d[1]) < 100:        # chegou a menos de 100 m do ponto
            lua = min(math.hypot(x - p.D * math.cos(p.w * t), y - p.D * math.sin(p.w * t))
                      for t, x, y, _, _ in linhas)
            # a partida ja e em r1: se passou mais baixo, rasparia na Terra
            if (lua < p.raio_l + 50e3
                    or min(math.hypot(x, y) for _, x, y, _, _ in linhas) < r1 - 1000):
                return None
            return dv + math.hypot(d[2], d[3]), dv, angulo, linhas
        # quanto a chegada muda com um tiquinho a mais de queima e de angulo
        a, b = voo(dv + 1e-3, angulo)[1], voo(dv, angulo + 1e-7)[1]
        a = [(a[i] - d[i]) / 1e-3 for i in (0, 1)]
        b = [(b[i] - d[i]) / 1e-7 for i in (0, 1)]
        det = a[0] * b[1] - b[0] * a[1]
        if det == 0:
            return None
        muda_dv = -(d[0] * b[1] - b[0] * d[1]) / det
        muda_ang = -(a[0] * d[1] - a[1] * d[0]) / det
        freio = min(1.0, 20 / max(abs(muda_dv), 1e-9), 0.1 / max(abs(muda_ang), 1e-9))
        dv, angulo = dv + freio * muda_dv, angulo + freio * muda_ang
        if not 2000 < dv < 6000:
            return None
    return None


def viagem(p, alt1, dias=None):
    """A ida mais barata de uma orbita de alt1 km ate o ponto.

    dias = tempo de viagem; None procura o que gasta menos (de 2,5 a 7 dias).
    """
    r1 = RAIO + alt1 * 1000

    def melhor_em(T, chutes=()):
        chutes = list(chutes)
        for apogeu in (1.0, 1.1, 1.4):
            dv = orbital.vis_viva(r1, (r1 + apogeu * p.x) / 2) - orbital.v_circular(r1)
            chutes += [(dv, p.w * T - math.pi + extra) for extra in (-0.3, 0.0, 0.3)]
        achados = [a for a in (_tentar(p, r1, dv, ang, T) for dv, ang in chutes) if a]
        return min(achados, key=lambda a: a[0]) if achados else None

    if dias:
        melhor, T = melhor_em(dias * DIA), dias * DIA
    else:
        todos = [(melhor_em(k * DIA / 2), k * DIA / 2) for k in range(5, 15)]
        todos = [(a, T) for a, T in todos if a]
        melhor, T = min(todos, key=lambda par: par[0][0]) if todos else (None, 0.0)
        passo = DIA / 4
        while melhor and passo > DIA / 50:      # refina o tempo em volta do melhor
            vizinhos = [(_tentar(p, r1, melhor[1], melhor[2] + p.w * s, T + s), T + s)
                        for s in (-passo, passo)]
            vizinhos = [(a, t) for a, t in vizinhos if a and a[0] < melhor[0]]
            if vizinhos:
                melhor, T = min(vizinhos, key=lambda par: par[0][0])
            else:
                passo /= 2
    if not melhor:
        raise ValueError("Nao achei uma viagem ate o ponto: tente outro tempo.")
    total, dv, angulo, linhas = melhor
    return dict(ida=dv, chegada=total - dv, T=T, angulo=angulo, linhas=linhas, r1=r1)


def planejar(nome, desvio_km, dias, manter, intervalo, erro_cm, estagios, carga,
             escolha=(), partida=None, dias_viagem=None):
    """nome: "L1" ou "L2". desvio_km: quanto a nave comeca fora do ponto.

    intervalo: dias entre correcoes. erro_cm: erro de cada queima, em cm/s.
    partida: altitude (km) da orbita de onde sai a viagem; None = ja no ponto.
    dias_viagem: tempo de viagem; None = o mais barato.
    """
    if not 0 <= abs(desvio_km) <= 5000:
        raise ValueError("Desvio inicial: use de -5000 a 5000 km.")
    if not 1 <= dias <= 365:
        raise ValueError("Duracao: use de 1 a 365 dias.")
    if manter and not 0.5 <= intervalo <= 14:
        raise ValueError("Correcao a cada: use de 0,5 a 14 dias.")
    if manter and not 0 <= erro_cm <= 100:
        raise ValueError("Erro de cada queima: use de 0 a 100 cm/s.")
    if not estagios or carga < 0 or any(min(e.values()) <= 0 for e in estagios):
        raise ValueError("Massas, Isp e empuxo precisam ser maiores que zero.")

    if partida is not None:
        if not orbital.ALT_MIN <= partida <= 2000:
            raise ValueError(f"Orbita de partida: use de {orbital.ALT_MIN} a 2000 km.")
        if dias_viagem is not None and not 2 <= dias_viagem <= 10:
            raise ValueError("Tempo de viagem: use de 2 a 10 dias, ou deixe vazio.")

    p = Ponto(nome)
    ida = viagem(p, partida, dias_viagem) if partida is not None else None
    # quem vem da Terra freia em cima do ponto; o erro da chegada vira o desvio
    linhas, queimas, fim = voar(p, 0.0 if ida else desvio_km, dias, manter, intervalo,
                                erro_cm / 100)
    # (t, desvio girando..., quantas queimas ja foram), com t = 0 no comeco do voo
    pontos = [(l[0], *p.girar(*l[:5]), l[5]) for l in linhas]
    extras = []                                 # a ida e a chegada
    if ida:
        espera = math.pi / 2 * math.sqrt(ida["r1"]**3 / MU)     # 1/4 de volta antes
        v1, antes = orbital.v_circular(ida["r1"]), []
        for i in range(41):
            t = -espera * (1 - i / 40)
            ang = ida["angulo"] + math.pi / 2 * (i / 40 - 1)
            c, s = math.cos(ang), math.sin(ang)
            antes.append((t + espera, *p.girar(t, ida["r1"] * c, ida["r1"] * s,
                                               -v1 * s, v1 * c), 0))
        antes += [(l[0] + espera, *p.girar(*l), 1) for l in ida["linhas"]]
        chegou = espera + ida["T"]
        pontos = antes + [(q[0] + chegou, *q[1:5], q[5] + 2) for q in pontos]
        queimas = [(t + chegou, dv) for t, dv in queimas]
        extras = [(espera, ida["ida"]), (chegou, ida["chegada"])]
    corr = [dv for _, dv in queimas]
    dvs = [dv for _, dv in extras] + corr
    # so a 1a correcao escolhe o estagio; as outras seguem com ele
    detalhes, estados = orbital.gastar(dvs, estagios, carga, escolha[:len(extras) + 1])
    falta = sum(q["falta"] for q in detalhes)
    total = sum(dvs)

    gasto = [0.0]
    for dv in dvs:
        gasto.append(gasto[-1] + dv)
    d = {k: [] for k in ("t", "h", "v", "prop", "gasto", "dv", "estagio", "inc",
                         "dist", "gx", "gy", "jacobi")}
    salto = max(1, math.ceil(len(pontos) / MAX_PONTOS))
    for i, (t, dx, dy, dvx, dvy, n) in enumerate(pontos):
        # guarda uma a cada "salto", e sempre a ultima e a chegada em cada queima
        if i % salto and i + 1 < len(pontos) and pontos[i + 1][5] == n:
            continue
        dist = math.hypot(dx, dy) / 1000
        d["t"].append(t)
        d["dist"].append(dist)
        d["h"].append((math.hypot(dx + p.x, dy) - RAIO) / 1000)
        d["v"].append(math.hypot(dvx, dvy))         # em relacao ao ponto
        d["prop"].append(estados[n]["prop"] / 1000)
        d["gasto"].append(gasto[n])
        d["dv"].append(estados[n]["dv"])
        d["estagio"].append(estados[n]["k"])
        d["inc"].append(0.0)
        d["gx"].append(dx)
        d["gy"].append(dy)
        d["jacobi"].append(jacobi.constante(dx + p.x, dy, dvx, dvy, p.mu_l, p.D, p.w))

    # daqui para baixo, so a estadia no ponto conta (sem a viagem)
    inicio = extras[-1][0] if extras else 0.0
    estadia = [(t - inicio, dist) for t, dist in zip(d["t"], d["dist"]) if t >= inicio]
    voados = estadia[-1][0] / DIA
    nota = (f"{nome}: {p.x / 1e6:.0f} mil km da Terra, {abs(p.x - p.D) / 1e6:.0f} mil km "
            f"da Lua. Um desvio dobra a cada {p.dobra / 3600:.0f} h.")
    if ida:
        nota += f" Viagem de {ida['T'] / DIA:.1f} dias com Terra e Lua puxando."
    if fim in ("Lua", "Terra"):
        nota += f" A nave bateu na {fim} em {voados:.1f} dias."
    elif fim == "fugiu":
        nota += " A nave escapou: corrija com mais frequência."
    elif manter:
        # a 1a queima so arruma o desvio inicial: fica fora da conta anual
        nota += (f" {len(corr)} correções: a 1ª com {corr[0]:.1f} m/s e depois "
                 f"{sum(corr[1:]) / voados * 365:.1f} m/s por ano. "
                 f"Ficou a no máximo {max(dist for _, dist in estadia):.0f} km do ponto.")
    else:
        longe = next((t for t, dist in estadia if dist > 1000), None)
        nota += (f" Sem correções, passou de 1.000 km em {longe / DIA:.1f} dias."
                 if longe is not None else " Ainda está a menos de 1.000 km.")

    # a tela mostra todas as correcoes em uma linha so
    k = len(extras)
    resumo, juntas = detalhes[:k], detalhes[k:]
    nomes, instantes = ["Ida", "Chegada"][:k], [t for t, _ in extras]
    if corr:
        resumo = resumo + [dict(
            usados=sorted({e for q in juntas for e in q["usados"]}),
            duracao=max(q["duracao"] for q in juntas), falta=sum(q["falta"] for q in juntas),
            descartado=sum(q["descartado"] for q in juntas))]
        nomes.append(f"{len(corr)} correções")
        instantes.append(queimas[0][0])
    return dict(lag=True, nome=nome, total=total, viagem=bool(ida), inicio=inicio,
                dvs=[dv for _, dv in extras] + ([sum(corr)] if corr else []),
                detalhes=resumo, series=d, correcoes=queimas, fim=fim,
                sobra=-falta if falta > 1e-6 else estados[-1]["dv"],
                queimas=instantes, nomes=nomes,
                x=p.x, D=p.D, pontos={n: Ponto(n).x for n in ("L1", "L2")}, raio_lua=p.raio_l, dobra=p.dobra, transferencia=ida["T"] if ida else 0.0,
                periodo_inicial=(2 * math.pi * math.sqrt(ida["r1"]**3 / MU) if ida
                                 else intervalo * DIA), nota=nota)
