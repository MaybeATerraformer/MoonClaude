"""Física do MOONCraude: o voo do chão até a órbita.

Aqui só tem física e matemática: nada de janela, gráfico ou leitura de campos.
É esta parte que depois vai ganhar uma "irmã" em C++ (physics.cpp).

Ordem do arquivo (cada bloco só usa o que veio antes dele):
    1. constantes
    2. o que descreve um foguete e um voo
    3. atmosfera
    4. forças (motores, direção do empuxo, arrasto)
    5. equações do movimento e o integrador (RK4)
    6. contas de órbita
    7. a simulação completa

Unidades: SEMPRE SI (m, s, kg, N, Pa, rad), a não ser quando o nome ou o
comentário avisar o contrário.

Modelo: 2D (o plano da órbita), Terra esférica, referencial inercial, ou seja,
um referencial que NÃO gira junto com a Terra.
"""
import math
from dataclasses import dataclass

import caminhos                                         # acha a PySpace em src/libs
from parameters import Gravities, Radius          # a sua PySpace


# =============================================================================
# 1. Constantes
# =============================================================================
G0 = Gravities.earg                # gravidade padrão na superfície (m/s^2)
MU = Gravities.earG                # G * massa da Terra (m^3/s^2)
RAIO = Radius.earR * 1000          # raio equatorial: a PySpace dá em km, aqui em m

OMEGA = 7.2921159e-5               # rotação da Terra (rad/s): 1 volta por dia sideral
INCLINACAO = math.radians(51.6)    # inclinação da órbita, saindo de Baikonur
# Num modelo 2D só dá para usar a parte da rotação alinhada com o plano da órbita.
OMEGA_LOCAL = OMEGA * math.cos(INCLINACAO)

CD = 0.5                           # coeficiente de arrasto no ar denso (estimativa)
CD_RAREFEITO = 2.2                 # no ar rarefeito (valor usual para satélites)
CD_BASE, CD_TOPO = 90e3, 150e3     # m: faixa onde um vira o outro (estimativa)

T_VERTICAL = 10.0                  # s subindo reto logo após a decolagem
T_MANOBRA = 10.0                   # s inclinando o nariz (o "empurrãozinho" inicial)

# Atmosfera padrão, uma linha por camada:
# (altitude da base m, temperatura na base K, gradiente K/m, pressão na base Pa)
CAMADAS = [(0, 288.15, -0.0065, 101325), (11000, 216.65, 0.0, 22632.1),
           (20000, 216.65, 0.001, 5474.89), (32000, 228.65, 0.0028, 868.019),
           (47000, 270.65, 0.0, 110.906), (51000, 270.65, -0.0028, 66.9389),
           (71000, 214.65, -0.002, 3.95642)]
R_AR = 287.053                     # constante dos gases para o ar seco (J/(kg.K))
TOPO_PADRAO = 84852                # m: até aqui vale a atmosfera padrão de cima

# Acima da atmosfera padrão: densidade exponencial por faixas (Vallado,
# "Fundamentals of Astrodynamics", tabela 8-4). Uma linha por faixa:
# (altitude da base m, densidade na base kg/m^3, altura de escala m)
# Serve para o arrasto (e o decaimento de órbitas baixas); a pressão é ~0.
ALTA = [(90e3, 3.396e-6, 5382), (100e3, 5.297e-7, 5877), (110e3, 9.661e-8, 7263),
        (120e3, 2.438e-8, 9473), (130e3, 8.484e-9, 12636), (140e3, 3.845e-9, 16149),
        (150e3, 2.070e-9, 22523), (180e3, 5.464e-10, 29740), (200e3, 2.789e-10, 37105),
        (250e3, 7.248e-11, 45546), (300e3, 2.418e-11, 53628), (350e3, 9.518e-12, 53298),
        (400e3, 3.725e-12, 58515), (450e3, 1.585e-12, 60828), (500e3, 6.967e-13, 63822),
        (600e3, 1.454e-13, 71835), (700e3, 3.614e-14, 88667), (800e3, 1.170e-14, 124640),
        (900e3, 5.245e-15, 181050), (1000e3, 3.019e-15, 268000)]
RHO_TOPO = 6.957876e-6             # kg/m^3 da atmosfera padrão em TOPO_PADRAO


# =============================================================================
# 2. O que descreve um foguete e um voo
# =============================================================================
# "@dataclass" cria sozinho o __init__ de uma classe que só guarda dados.
# Em C++, cada uma destas classes vira uma "struct".

@dataclass
class Estagio:
    """Um estágio (ou o conjunto de todos os boosters juntos)."""
    motor: str            # nome do motor na PySpace
    propelente: float     # kg no começo
    estrutura: float      # massa seca, kg (tanques, motores, fluidos auxiliares)
    emp_vac: float        # empuxo total no vácuo, N
    emp_nm: float         # empuxo total ao nível do mar, N
    isp_vac: float        # impulso específico no vácuo, s
    consumo: float        # vazão de massa, kg/s
    minimo: float = 1.0   # menor potência possível (1.0 = o motor não reduz)

    @property             # calculado na hora: usa-se "e.cheio", sem parênteses
    def cheio(self):
        return self.propelente + self.estrutura


@dataclass
class Fase:
    """Um trecho do voo: do fim da fase anterior até o próximo evento.

    Os estágios são citados pela posição na lista Voo.estagios (0, 1, 2...).
    A fase acaba quando o estágio "relogio" queimou "ate" segundos, contados em
    potência máxima e desde que ele acendeu (voando a 50%, o relógio anda a 50%).
    """
    ligados: tuple        # estágios queimando
    area: float           # área frontal, m^2
    relogio: int = -1     # qual estágio marca o fim (-1 = a fase não acaba)
    ate: float = 0.0      # s de queima desse estágio, em potência máxima
    solta: tuple = ()     # estágios soltos no fim
    evento: str = ""      # nome do evento que encerra a fase
    corta: bool = False   # pode desligar ao chegar na velocidade da órbita?


@dataclass
class Voo:
    """Tudo o que a simulação precisa saber sobre UMA missão."""
    estagios: tuple            # de baixo para cima; o último é o que chega em órbita
    fases: tuple               # em ordem; a última é sempre a de motores desligados
    carga: float               # carga útil, kg
    perigeu: float             # órbita pedida, km de altitude
    apogeu: float              # órbita pedida, km de altitude
    t_separacao: float         # instante em que os boosters saem, s
    duracao_max: float         # até onde simular, s
    # guiagem: estes três são os "botões" que o ajuste automático gira
    angulo_manobra: float      # quanto o nariz inclina na manobra, graus
    guia_a: float              # tan(inclinação do nariz) em t_separacao
    guia_b: float              # quanto essa tangente muda por segundo
    extra_virtual: float = 0.0 # kg; só o ajuste usa, para medir o quanto falta
    limite_g: float = 0.0      # teto de aceleração em g (0 = sem teto)
    q_reduz: float = 0.0       # kPa; acima disso reduz a potência (0 = não)
    pot_maxq: float = 1.0      # potência usada acima de q_reduz (0 a 1)

    def presos(self, fase):
        """Quais estágios ainda fazem parte do foguete na fase (1, 2, 3...)."""
        soltos = {i for f in self.fases[:fase - 1] for i in f.solta}
        return [i for i in range(len(self.estagios)) if i not in soltos]


def fases_do_foguete(estagios, areas, t_separacao=None):
    """A lista de fases de um foguete em que cada estágio acende quando o de baixo acaba.

    estagios: de baixo para cima. Com t_separacao, o primeiro são os boosters,
    que queimam junto com o segundo e saem nesse instante.
    areas: uma por fase, contando a última (motores desligados).
    """
    fases, primeiro = [], 0
    if t_separacao is not None:
        fases.append(Fase((0, 1), areas[0], relogio=0, ate=t_separacao, solta=(0,),
                          evento="Separacao"))
        primeiro = 1
    for i in range(primeiro, len(estagios)):
        e, ultimo = estagios[i], i == len(estagios) - 1
        fases.append(Fase((i,), areas[len(fases)], relogio=i, ate=e.propelente / e.consumo,
                          solta=() if ultimo else (i,),
                          evento="Corte final" if ultimo else
                          "Corte do nucleo" if i == primeiro else
                          f"Corte do {i - primeiro + 1}o estagio",
                          corta=True))
    return tuple(fases) + (Fase((), areas[len(fases)]),)


# =============================================================================
# 3. Atmosfera
# =============================================================================
def atmosfera(h):
    """Devolve (pressão em Pa, densidade em kg/m^3) na altitude h (m)."""
    if h > TOPO_PADRAO:                # ar rarefeito: só a densidade importa
        return 0.0, densidade_alta(h)
    h = max(h, 0.0)

    # procura de cima para baixo a primeira camada cuja base está abaixo de h
    for base, t_base, grad, p_base in reversed(CAMADAS):
        if h >= base:
            break

    t = t_base + grad * (h - base)     # temperatura varia em linha reta na camada
    if grad == 0:                      # camada isotérmica: pressão cai exponencialmente
        p = p_base * math.exp(-G0 * (h - base) / (R_AR * t_base))
    else:                              # camada com gradiente: lei de potência
        p = p_base * (t / t_base) ** (-G0 / (grad * R_AR))
    return p, p / (R_AR * t)           # densidade pela lei dos gases: rho = p/(R*T)


def densidade_alta(h):
    """Densidade (kg/m^3) acima de TOPO_PADRAO, até além de 1000 km."""
    base, rho0, escala = ALTA[0]
    if h < base:
        # entre 84,852 e 90 km: liga as duas tabelas sem degrau
        # (interpolação em escala logarítmica)
        f = (h - TOPO_PADRAO) / (base - TOPO_PADRAO)
        return RHO_TOPO * (rho0 / RHO_TOPO) ** f
    for base, rho0, escala in reversed(ALTA):
        if h >= base:
            break
    return rho0 * math.exp(-(h - base) / escala)


# =============================================================================
# 4. Forças
# =============================================================================
# O "estado" do foguete é uma lista com 5 números:
#     r      distância ao centro da Terra, m
#     theta  ângulo percorrido em volta da Terra, rad
#     vr     velocidade radial (para cima), m/s
#     vt     velocidade tangencial (para o lado), m/s
#     m      massa atual, kg
#
# "fase" é a posição na lista voo.fases, contando a partir de 1. Na Soyuz:
#     1 = boosters + núcleo     2 = só o núcleo
#     3 = estágio superior      4 = motores desligados

def motores(voo, fase, h, u=1.0):
    """Devolve (empuxo total em N, consumo total em kg/s) na altitude h.

    u = potência pedida; cada motor respeita o próprio mínimo.
    Simplificação: empuxo e consumo caem juntos (o Isp não muda).
    """
    ligados = [voo.estagios[i] for i in voo.fases[fase - 1].ligados]
    p, _ = atmosfera(h)                # "_" = valor que não vamos usar
    empuxo = consumo = 0.0
    for e in ligados:
        # A pressão do ar "rouba" empuxo. Vai em linha reta do valor de vácuo
        # (p = 0) até o valor de nível do mar (p = 101325 Pa).
        f = max(u, e.minimo)
        empuxo += f * (e.emp_vac - (e.emp_vac - e.emp_nm) * p / 101325)
        consumo += f * e.consumo
    return empuxo, consumo


def inclinacao_nariz(voo, t, estado, ramo=None):
    """Ângulo do empuxo acima do horizonte local (rad). É a "guiagem".

    ramo = instante que decide QUAL trecho da guiagem vale (padrão: o próprio t).
    A simulação passa o começo do sub-passo: assim um passo que termina
    exatamente numa troca de trecho não mistura os dois trechos nas contas.
    """
    r, _, vr, vt, _ = estado
    ramo = t if ramo is None else ramo

    if ramo < T_VERTICAL:                           # 1) sobe reto
        return math.pi / 2                          #    (90 graus)

    if ramo < T_VERTICAL + T_MANOBRA:               # 2) inclina aos poucos
        fracao = (t - T_VERTICAL) / T_MANOBRA       #    vai de 0 até 1
        return math.radians(90 - voo.angulo_manobra * fracao)

    # (1e-9: o relógio da separação é uma soma e pode parar um fio de cabelo antes)
    if ramo < voo.t_separacao - 1e-9:               # 3) curva gravitacional:
        # o nariz segue o vento (velocidade em relação ao ar), então quem
        # vai deitando a trajetória é a própria gravidade
        return math.atan2(vr, vt - OMEGA_LOCAL * r)

    # 4) lei da tangente linear: tan(ângulo) = A + B * tempo
    return math.atan(voo.guia_a + voo.guia_b * (t - voo.t_separacao))


def coef_arrasto(h):
    """Cd na altitude h (m): sobe de CD até CD_RAREFEITO numa curva em S.

    É a integral de uma taxa de crescimento. Com taxa constante sairia uma reta,
    com uma quina em cada ponta. Aqui a taxa começa e termina em zero:
        S(f) = integral de 6*s*(1 - s) ds, de 0 até f = 3*f^2 - 2*f^3
    onde f vai de 0 (em CD_BASE) até 1 (em CD_TOPO).
    """
    f = min(max((h - CD_BASE) / (CD_TOPO - CD_BASE), 0.0), 1.0)
    return CD + (CD_RAREFEITO - CD) * f * f * (3 - 2 * f)


def arrasto(voo, fase, estado):
    """Devolve (arrasto radial N, arrasto tangencial N, pressão dinâmica Pa).

    A área muda com a fase: ao soltar um estágio, o foguete fica mais "fino".
    """
    r, _, vr, vt, _ = estado
    _, rho = atmosfera(r - RAIO)
    # velocidade em relação ao AR (a atmosfera gira junto com a Terra)
    ur, ut = vr, vt - OMEGA_LOCAL * r
    v = math.hypot(ur, ut)                     # sqrt(ur^2 + ut^2)
    # D = 1/2 * rho * v^2 * Cd * A, apontando contra a velocidade.
    # Aqui k já carrega um "v"; multiplicar por (-ur, -ut) dá o outro e a direção.
    k = 0.5 * rho * coef_arrasto(r - RAIO) * voo.fases[fase - 1].area * v
    return -k * ur, -k * ut, 0.5 * rho * v * v


def potencia(voo, fase, t, estado):
    """Quanto os motores devem entregar agora (0 a 1)."""
    if not voo.fases[fase - 1].ligados or (voo.limite_g <= 0 and voo.q_reduz <= 0):
        return 1.0
    r, _, vr, vt, m = estado
    arr_r, arr_t, q = arrasto(voo, fase, estado)
    u = 1.0
    if voo.q_reduz > 0:                                  # alivia no Max Q
        # entra aos poucos, entre 90% e 100% do limite. Se fosse um "liga/desliga",
        # o motor ficaria piscando quando q estivesse bem em cima do limite
        entrada = min(max((q / 1000 / voo.q_reduz - 0.9) / 0.1, 0.0), 1.0)
        u = 1 - (1 - voo.pot_maxq) * entrada
    if voo.limite_g <= 0:
        return u

    # empuxo máximo para |empuxo + arrasto| / m não passar do teto
    ang = inclinacao_nariz(voo, t, estado)
    nd = math.sin(ang) * arr_r + math.cos(ang) * arr_t
    disc = nd * nd - (arr_r**2 + arr_t**2) + (voo.limite_g * G0 * m)**2
    teto = -nd + math.sqrt(max(disc, 0.0))

    ligados = [voo.estagios[i] for i in voo.fases[fase - 1].ligados]
    p, _ = atmosfera(r - RAIO)
    cheios = [(e.emp_vac - (e.emp_vac - e.emp_nm) * p / 101325, e.minimo)
              for e in ligados]
    if sum(f * max(u, mn) for f, mn in cheios) <= teto:
        return u
    # todos reduzem na mesma proporção; quem chega no mínimo fica parado nele
    # e os outros compensam
    presos = [False] * len(cheios)
    for _ in cheios:
        fixo = sum(f * mn for (f, mn), preso in zip(cheios, presos) if preso)
        livre = sum(f for (f, _), preso in zip(cheios, presos) if not preso)
        if livre == 0:
            break
        g = (teto - fixo) / livre
        presos = [mn >= g for _, mn in cheios]
    livre = sum(f for (f, _), preso in zip(cheios, presos) if not preso)
    if livre == 0:
        return 0.0                              # todos no mínimo: passa do teto
    fixo = sum(f * mn for (f, mn), preso in zip(cheios, presos) if preso)
    return min(u, max((teto - fixo) / livre, 0.0))


# =============================================================================
# 5. Equações do movimento e integrador
# =============================================================================
def derivadas(voo, t, estado, fase, u=1.0, ramo=None):
    """Quanto cada item do estado muda por segundo (mesma ordem do estado).

    É a 2a lei de Newton escrita em coordenadas polares.
    """
    r, _, vr, vt, m = estado
    empuxo, consumo = motores(voo, fase, r - RAIO, u)
    arr_r, arr_t, _ = arrasto(voo, fase, estado)
    ang = inclinacao_nariz(voo, t, estado, ramo)
    return (
        vr,                                              # dr/dt
        vt / r,                                          # dtheta/dt
        # vt^2/r = termo "centrífugo"; MU/r^2 = gravidade
        vt * vt / r - MU / r**2 + (empuxo * math.sin(ang) + arr_r) / m,   # dvr/dt
        # -vr*vt/r = conservação do momento angular (subiu, vt diminui)
        -vr * vt / r + (empuxo * math.cos(ang) + arr_t) / m,              # dvt/dt
        -consumo,                                        # dm/dt
    )


def rk4(f, t, y, dt):
    """Runge-Kutta de 4a ordem: avança o estado y de t até t + dt.

    Em vez de usar só a inclinação do começo do passo (método de Euler), mede
    quatro inclinações (começo, dois meios e fim) e faz uma média ponderada.
    """
    k1 = f(t, y)
    k2 = f(t + dt / 2, [a + dt / 2 * b for a, b in zip(y, k1)])
    k3 = f(t + dt / 2, [a + dt / 2 * b for a, b in zip(y, k2)])
    k4 = f(t + dt, [a + dt * b for a, b in zip(y, k3)])
    # "zip" anda pelas listas juntas, pegando um item de cada por vez
    return [a + dt / 6 * (b + 2 * c + 2 * d + e)
            for a, b, c, d, e in zip(y, k1, k2, k3, k4)]


# =============================================================================
# 6. Contas de órbita
# =============================================================================
def orbita_atual(estado):
    """(perigeu, apogeu) em km de altitude, se os motores desligassem agora."""
    r, _, vr, vt, _ = estado
    energia = (vr * vr + vt * vt) / 2 - MU / r      # energia por kg
    a = -MU / (2 * energia)                         # semieixo maior
    # excentricidade, a partir da energia e do momento angular (r * vt).
    # O max(..., 0) evita raiz de número negativo por erro de arredondamento.
    e = math.sqrt(max(1 + 2 * energia * (r * vt)**2 / MU**2, 0))
    return (a * (1 - e) - RAIO) / 1000, (a * (1 + e) - RAIO) / 1000


def velocidade_alvo(perigeu, apogeu):
    """Velocidade no perigeu de uma órbita perigeu x apogeu (km). Vis-viva."""
    rp = RAIO + perigeu * 1000
    a = RAIO + (perigeu + apogeu) * 500     # média dos dois, já em metros
    return math.sqrt(MU * (2 / rp - 1 / a))


# =============================================================================
# 7. A simulação
# =============================================================================
def registrar(voo, dados, t, y, fase):
    """Anota em 'dados' as grandezas do instante t (é o que vai para os gráficos)."""
    r, theta, vr, vt, m = y
    u = potencia(voo, fase, t, y)
    empuxo, _ = motores(voo, fase, r - RAIO, u)
    arr_r, arr_t, q = arrasto(voo, fase, y)
    ang = inclinacao_nariz(voo, t, y)
    # aceleração "sentida" (a de um acelerômetro): empuxo + arrasto, SEM gravidade
    sentida = math.hypot(empuxo * math.sin(ang) + arr_r,
                         empuxo * math.cos(ang) + arr_t)
    dados["t"].append(t)                                        # s
    dados["h"].append((r - RAIO) / 1000)                        # altitude, km
    dados["v"].append(math.hypot(vr, vt - OMEGA_LOCAL * r))     # m/s (rel. ao ar)
    dados["g"].append(sentida / m / G0)                         # em "g"
    dados["twr"].append(empuxo / (m * MU / r**2))               # empuxo / peso
    dados["q"].append(q / 1000)                                 # kPa
    dados["m"].append(m / 1000)                                 # t
    # distância percorrida sobre o chão (desconta o que a Terra girou), km
    dados["x"].append((theta - OMEGA_LOCAL * t) * RAIO / 1000)
    # as três abaixo não vão para os gráficos: são para o balanço (analise.py)
    dados["vr"].append(vr)                                      # m/s (inercial)
    dados["vt"].append(vt)                                      # m/s (inercial)
    dados["fase"].append(fase)
    dados["pot"].append(u)


def simular(voo, duracao=None, dt=0.05):
    """Voa o foguete de t = 0 até 'duracao', em passos de 'dt' segundos.

    Devolve (dados, info):
      dados: listas com a história do voo (ver registrar)
      info:  marcos  = {nome do evento: instante}
             orbita  = (perigeu, apogeu) no corte final, ou None
             corte   = estado no corte final, ou None
             sobra   = propelente que restou no foguete (kg), ou None
             presos  = estágios que ainda estavam no foguete no corte final
             queima  = s que cada estágio queimou, contados em potência máxima
    """
    duracao = duracao or voo.duracao_max
    estagios = voo.estagios

    # --- condições iniciais: parado na plataforma ---
    massa = sum(e.cheio for e in estagios) + voo.carga
    # "parado" no chão, mas já girando junto com a Terra (vt não é zero!)
    y = [RAIO, 0.0, 0.0, OMEGA_LOCAL * RAIO, massa]

    dados = {k: [] for k in ("t", "h", "v", "g", "twr", "q", "m", "x",
                                "vr", "vt", "fase", "pot")}
    fase, marcos, orbita, corte, presos = 1, {}, None, None, []
    v_alvo = velocidade_alvo(voo.perigeu, voo.apogeu)
    # quanto cada estágio já queimou, em segundos de potência máxima
    queima = [0.0] * len(estagios)

    # queima que falta para a fase acabar, e a rapidez com que ela passa (1 =
    # potência cheia). O evento de velocidade (corte final) é tratado à parte.
    def relogio(f, u):
        if f.relogio < 0:
            return math.inf, 1.0
        e, ate = estagios[f.relogio], f.ate
        if fase == final - 1:                   # só o ajuste usa (ver guiagem.py)
            ate += voo.extra_virtual / e.consumo
        return ate - queima[f.relogio], max(u, e.minimo)

    def massa_solta(f):
        """Estrutura dos estágios soltos + o propelente que sobrou neles."""
        return sum(estagios[i].cheio - min(estagios[i].consumo * queima[i],
                                           estagios[i].propelente) for i in f.solta)

    def evento(nome, agora, y, proxima, solta):
        """Registra antes e depois, descarta a massa e troca de fase."""
        nonlocal fase
        registrar(voo, dados, agora, y, fase)     # último instante ANTES
        y[4] -= solta
        fase, marcos[nome] = proxima, agora
        registrar(voo, dados, agora, y, fase)     # primeiro instante DEPOIS

    def corte_final(agora, y):
        nonlocal orbita, corte, sobra, presos
        orbita, corte = orbita_atual(y), list(y)      # list() faz uma cópia
        presos = voo.presos(fase)
        sobra = y[4] - voo.carga - sum(estagios[i].estrutura for i in presos)
        evento("Corte final", agora, y, final, 0.0)

    sobra = None
    final = len(voo.fases)              # a fase de motores desligados
    passos = round(duracao / dt)
    for i in range(passos + 1):
        t = i * dt      # multiplicar não acumula erro, ao contrário de t += dt
        registrar(voo, dados, t, y, fase)         # anota o instante atual
        if i == passos:
            break

        # --- avança de t até t + dt, parando EXATAMENTE em cada evento ---
        agora, resta = t, dt
        while resta > 1e-12:
            f = voo.fases[fase - 1]
            if f.corta and y[3] >= v_alvo - 1e-6:
                corte_final(agora, y)             # já chegou na velocidade
                continue
            u = potencia(voo, fase, agora, y)     # fica constante no sub-passo
            falta, ritmo = relogio(f, u)
            # o sub-passo também para nas trocas de trecho da guiagem
            trocas = [tg - agora for tg in (T_VERTICAL, T_VERTICAL + T_MANOBRA,
                                            voo.t_separacao) if tg - agora > 1e-12]
            limite = min([resta] + trocas)
            h = min(limite, max(falta, 0.0) / ritmo)
            bateu_relogio = falta / ritmo <= limite   # o evento cai neste sub-passo
            fase_passo, ramo = fase, agora

            def passo(hh):
                return rk4(lambda tt, yy: derivadas(voo, tt, yy, fase_passo, u, ramo),
                           agora, y, hh)
            novo = passo(h) if h > 0 else list(y)

            cruzou = f.corta and y[3] < v_alvo <= novo[3]
            if cruzou:
                # a velocidade alvo foi cruzada DENTRO do sub-passo: acha o
                # instante exato pelo método de Newton (3 voltas bastam)
                h = h * (v_alvo - y[3]) / (novo[3] - y[3])    # chute linear
                for _ in range(3):
                    novo = passo(h)
                    acel = derivadas(voo, agora + h, novo, fase, u, ramo)[3]
                    h -= (novo[3] - v_alvo) / acel
                novo = passo(h)

            for i in f.ligados:
                queima[i] += max(u, estagios[i].minimo) * h
            y, agora, resta = novo, agora + h, resta - h

            if cruzou or (bateu_relogio and fase == final - 1):
                corte_final(agora, y)           # chegou na velocidade ou secou
            elif bateu_relogio:
                evento(f.evento, agora, y, fase + 1, massa_solta(f))

        if y[0] < RAIO - 1:
            break                                 # caiu no chão

    info = dict(marcos=marcos, orbita=orbita, corte=corte,
                sobra=sobra, presos=presos, queima=queima)
    return dados, info
