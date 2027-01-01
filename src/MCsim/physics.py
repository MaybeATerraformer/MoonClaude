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

CD = 0.5                           # coeficiente de arrasto (estimativa, constante)

T_VERTICAL = 10.0                  # s subindo reto logo após a decolagem
T_MANOBRA = 10.0                   # s inclinando o nariz (o "empurrãozinho" inicial)

# Atmosfera padrão, uma linha por camada:
# (altitude da base m, temperatura na base K, gradiente K/m, pressão na base Pa)
CAMADAS = [(0, 288.15, -0.0065, 101325), (11000, 216.65, 0.0, 22632.1),
           (20000, 216.65, 0.001, 5474.89), (32000, 228.65, 0.0028, 868.019),
           (47000, 270.65, 0.0, 110.906), (51000, 270.65, -0.0028, 66.9389),
           (71000, 214.65, -0.002, 3.95642)]
R_AR = 287.053                     # constante dos gases para o ar seco (J/(kg.K))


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
class Voo:
    """Tudo o que a simulação precisa saber sobre UMA missão."""
    nucleo: Estagio
    superior: Estagio
    booster: Estagio | None    # None = foguete sem boosters
    area: float                # área frontal para o arrasto, m^2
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


# =============================================================================
# 3. Atmosfera
# =============================================================================
def atmosfera(h):
    """Devolve (pressão em Pa, densidade em kg/m^3) na altitude h (m)."""
    if h > 84852:                      # acima disso o modelo trata como vácuo
        return 0.0, 0.0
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
# As "fases" do voo:
#     1 = boosters + núcleo     2 = só o núcleo
#     3 = estágio superior      4 = motores desligados

def motores(voo, fase, h, u=1.0):
    """Devolve (empuxo total em N, consumo total em kg/s) na altitude h.

    u = potência pedida; cada motor respeita o próprio mínimo.
    Simplificação: empuxo e consumo caem juntos (o Isp não muda).
    """
    ligados = {1: (voo.booster, voo.nucleo), 2: (voo.nucleo,),
               3: (voo.superior,), 4: ()}[fase]
    p, _ = atmosfera(h)                # "_" = valor que não vamos usar
    empuxo = consumo = 0.0
    for e in ligados:
        # A pressão do ar "rouba" empuxo. Vai em linha reta do valor de vácuo
        # (p = 0) até o valor de nível do mar (p = 101325 Pa).
        f = max(u, e.minimo)
        empuxo += f * (e.emp_vac - (e.emp_vac - e.emp_nm) * p / 101325)
        consumo += f * e.consumo
    return empuxo, consumo


def inclinacao_nariz(voo, t, estado):
    """Ângulo do empuxo acima do horizonte local (rad). É a "guiagem"."""
    r, _, vr, vt, _ = estado

    if t < T_VERTICAL:                              # 1) sobe reto
        return math.pi / 2                          #    (90 graus)

    if t < T_VERTICAL + T_MANOBRA:                  # 2) inclina aos poucos
        fracao = (t - T_VERTICAL) / T_MANOBRA       #    vai de 0 até 1
        return math.radians(90 - voo.angulo_manobra * fracao)

    if t < voo.t_separacao:                         # 3) curva gravitacional:
        # o nariz segue o vento (velocidade em relação ao ar), então quem
        # vai deitando a trajetória é a própria gravidade
        return math.atan2(vr, vt - OMEGA_LOCAL * r)

    # 4) lei da tangente linear: tan(ângulo) = A + B * tempo
    return math.atan(voo.guia_a + voo.guia_b * (t - voo.t_separacao))


def arrasto(voo, estado):
    """Devolve (arrasto radial N, arrasto tangencial N, pressão dinâmica Pa)."""
    r, _, vr, vt, _ = estado
    _, rho = atmosfera(r - RAIO)
    # velocidade em relação ao AR (a atmosfera gira junto com a Terra)
    ur, ut = vr, vt - OMEGA_LOCAL * r
    v = math.hypot(ur, ut)                     # sqrt(ur^2 + ut^2)
    # D = 1/2 * rho * v^2 * Cd * A, apontando contra a velocidade.
    # Aqui k já carrega um "v"; multiplicar por (-ur, -ut) dá o outro e a direção.
    k = 0.5 * rho * CD * voo.area * v
    return -k * ur, -k * ut, 0.5 * rho * v * v


def potencia(voo, fase, t, estado):
    """Quanto os motores devem entregar agora (0 a 1)."""
    if fase == 4 or (voo.limite_g <= 0 and voo.q_reduz <= 0):
        return 1.0
    r, _, vr, vt, m = estado
    arr_r, arr_t, q = arrasto(voo, estado)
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

    ligados = {1: (voo.booster, voo.nucleo), 2: (voo.nucleo,), 3: (voo.superior,)}[fase]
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
def derivadas(voo, t, estado, fase, u=1.0):
    """Quanto cada item do estado muda por segundo (mesma ordem do estado).

    É a 2a lei de Newton escrita em coordenadas polares.
    """
    r, _, vr, vt, m = estado
    empuxo, consumo = motores(voo, fase, r - RAIO, u)
    arr_r, arr_t, _ = arrasto(voo, estado)
    ang = inclinacao_nariz(voo, t, estado)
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
    arr_r, arr_t, q = arrasto(voo, y)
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
             sobra   = propelente que restou no superior (kg), ou None
    """
    duracao = duracao or voo.duracao_max
    nucleo, superior, booster = voo.nucleo, voo.superior, voo.booster

    # --- condições iniciais: parado na plataforma ---
    massa = nucleo.cheio + superior.cheio + voo.carga
    massa += booster.cheio if booster else 0
    # "parado" no chão, mas já girando junto com a Terra (vt não é zero!)
    y = [RAIO, 0.0, 0.0, OMEGA_LOCAL * RAIO, massa]

    dados = {k: [] for k in ("t", "h", "v", "g", "twr", "q", "m", "x",
                                "vr", "vt", "fase", "pot")}
    fase, marcos, orbita, corte = (1 if booster else 2), {}, None, None

    fim_nucleo = nucleo.propelente / nucleo.consumo
    fim_superior = fim_nucleo + (superior.propelente
                                 + voo.extra_virtual) / superior.consumo
    v_alvo = velocidade_alvo(voo.perigeu, voo.apogeu)
    # quanto tempo de queima cada estágio "economizou" por voar reduzido.
    # t - atraso = tempo equivalente a 100% de potência
    atraso_b = atraso_n = atraso_s = 0.0

    passos = round(duracao / dt)
    for i in range(passos + 1):
        t = i * dt      # multiplicar não acumula erro, ao contrário de t += dt

        # --- 1) aconteceu algum evento? ---
        proxima = fase
        if fase == 1 and t - atraso_b >= voo.t_separacao - 1e-9:
            proxima, nome = 2, "Separacao"
            # solta os boosters: estrutura + o propelente que ainda sobrou neles
            solta = booster.cheio - booster.consumo * min(
                t - atraso_b, booster.propelente / booster.consumo)
        elif fase == 2 and t - atraso_n >= fim_nucleo:
            proxima, nome = 3, "Corte do nucleo"
            solta = nucleo.estrutura
        elif ((fase in (2, 3) and y[3] >= v_alvo - 1e-6)
              or (fase == 3 and t - atraso_n - atraso_s >= fim_superior)):
            # chegou na velocidade pedida (no núcleo ou no superior), ou acabou
            # o propelente
            proxima, nome, solta = 4, "Corte final", 0.0
            orbita, corte = orbita_atual(y), list(y)    # list() faz uma cópia
            sobra = y[4] - voo.carga - superior.estrutura
            if fase == 2:                   # cortou ainda com o núcleo preso
                sobra -= nucleo.estrutura

        if proxima != fase:
            registrar(voo, dados, t, y, fase)     # último instante ANTES
            y[4] -= solta                         # descarta a massa
            fase, marcos[nome] = proxima, t

        # --- 2) anota o instante atual ---
        registrar(voo, dados, t, y, fase)

        # --- 3) avança um passo ---
        if i < passos:
            antes = y
            # "lambda" = função rapidinha, para o rk4 receber só (t, estado)
            u = potencia(voo, fase, t, y)         # fica constante durante o passo
            y = rk4(lambda tt, yy: derivadas(voo, tt, yy, fase, u), t, y, dt)
            if fase == 1:
                atraso_b += (1 - max(u, booster.minimo)) * dt
            if fase in (1, 2):
                atraso_n += (1 - max(u, nucleo.minimo)) * dt
            if fase == 3:
                atraso_s += (1 - max(u, superior.minimo)) * dt
            # se a velocidade alvo foi cruzada NO MEIO do passo, volta até o
            # ponto exato (interpolação linear entre "antes" e "depois")
            if fase in (2, 3) and antes[3] < v_alvo < y[3]:
                f = (v_alvo - antes[3]) / (y[3] - antes[3])
                y = [a + f * (b - a) for a, b in zip(antes, y)]

        if y[0] < RAIO - 1:
            break                                 # caiu no chão

    info = dict(marcos=marcos, orbita=orbita, corte=corte,
                queima_nucleo=marcos.get("Corte final", 0) - atraso_n,
                sobra=sobra if orbita else None)
    return dados, info
