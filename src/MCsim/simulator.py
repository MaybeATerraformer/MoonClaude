"""Simulador do MOONCraude: montagem do foguete, guiagem e missao.
A janela fica em window.py.

A fisica do voo fica em physics.py (deixe os dois arquivos na mesma pasta).
Simplificacoes: Cd nao depende do Mach, sem reducao de potencia, sem coifa/torre de escape,
sem vento; da rotacao entra a parte alinhada com a orbita de 51,6 graus.
"""
import math
import sys

import caminhos                                         # acha a PySpace em src/libs
from parameters import ChemEngines, ChemProp, Engine, NucEngines, pairs      # a PySpace
import parameters
import physics                                          # a fisica do voo
import analise                                          # balanco e verificacoes
import diario                                           # o que aconteceu no voo
import guiagem                                          # ajuste da trajetoria
from physics import G0, T_VERTICAL, T_MANOBRA

try:                                    # usa o C++ se a biblioteca estiver compilada
    from bridgepycpp import simular
    MOTOR_DE_CALCULO = "C++"
except (ImportError, OSError) as erro:
    print(f"C++ indisponivel ({erro}); usando o Python.")
    from physics import simular
    MOTOR_DE_CALCULO = "Python"

# ---------------- montagem do foguete ----------------
MOTORES = {nome: motor
           for pais in (ChemEngines.Russia, ChemEngines.Brazil)
           for nome, motor in vars(pais).items() if isinstance(motor, Engine)}

# Motores nucleares termicos (NTR): o reator esquenta hidrogenio, sem queimar nada. So
# para o modo Em orbita. Ordem dos dados: Isp mar, Isp vac (s), empuxo mar, vac (kN),
# massa (kg), pressao da camara (psi), propelente.
NUCLEARES = {
    # testado no chao em 1969: en.wikipedia.org/wiki/NERVA
    "nerva_xe": Engine(710, 841, None, 246.663, 18144, 560, ChemProp.Liquids.lh2),
    # projetos modernos no papel: ntrs.nasa.gov/citations/20140009572 (tabela 4)
    "ntr_pequeno": Engine(None, 899.6, None, 33.2, 1730, 600, ChemProp.Liquids.lh2),
    "ntr_grande": Engine(None, 911.5, None, 113.3, 3305, 1000, ChemProp.Liquids.lh2),
}
# e os da PySpace: (Isp vac, empuxo vac, massa, camara, temperatura do nucleo, propelente)
for _nome, _m in vars(NucEngines.US).items():
    if isinstance(_m, tuple) and len(_m) == 6:
        NUCLEARES[_nome] = Engine(None, _m[0], None, _m[1], _m[2], _m[3],
                                  _m[5] or ChemProp.Liquids.lh2)

# razao de mistura oxidante/combustivel em massa: valores TIPICOS, nao de cada motor
MISTURA = {"rg1_lox": 2.5, "rp1_lox": 2.5, "kero_lox": 2.5, "lh2_lox": 6.0,
           "udmh_nto": 2.6, "e90_lox": 1.6, "pbn9_nto": 3.0}

# Soyuz-2.1a: massas em t POR UNIDADE; a massa seca inclui fluidos auxiliares
SOYUZ = dict(
    b_motor="rd107a", b_qtd="4", b_diam="2.68", b_alt="", b_cap="", b_un="kL",
    b_prop="39.16", b_seca="5.253",
    n_motor="rd108a", n_qtd="1", n_diam="2.95", n_alt="", n_cap="", n_un="kL",
    n_prop="90.1", n_seca="9.665",
    s_motor="rd0110", s_qtd="1", s_diam="2.66", s_alt="", s_cap="", s_un="kL",
    s_prop="25.4", s_seca="2.355")

# menor potencia de cada motor. So entra quem tem fonte; os outros nao reduzem.
POTENCIA_MINIMA = {
    "rd170": 0.40,     # en.wikipedia.org/wiki/RD-170
    "rd180": 0.47,     # en.wikipedia.org/wiki/RD-180
    "rd191": 0.30,     # en.wikipedia.org/wiki/RD-191 (a pagina cita 27% e 30%)
    "rd0120": 0.45,    # fplib.org/partners/mwade/engines/rd0120.htm (Astronautix)
}

MAX_EM_LINHA = 5             # estagios um em cima do outro, sem contar os boosters
UNIDADES = {"L": 0.001, "kL": 1.0, "ML": 1000.0}     # quantos m^3 vale cada uma
DOMO = 0.08                  # altura de cada domo / altura do tanque
PAREDE = 0.0035              # espessura da parede do tanque, m (3 a 4 mm)
ENCHIMENTO = 0.97            # o resto e gas de pressurizacao (estimativa)


def nome_do_par(motor):
    return next(n for n, v in vars(parameters).items()
                if isinstance(v, pairs) and v == motor.comb)


def massa_no_volume(volume, motor):
    """Propelente (kg) que cabe em 'volume' m^3, pelas densidades da PySpace."""
    if not isinstance(motor.comb, pairs):           # nuclear: um liquido so
        return volume * motor.comb.density * 1000
    r = MISTURA[nome_do_par(motor)]
    comb = motor.comb.fuel.density * 1000          # g/cm^3 -> kg/m^3
    oxid = motor.comb.oxidizer.density * 1000
    return volume * (1 + r) / (r / oxid + 1 / comb)


def ler_positivo(texto, nome):
    """None se vazio; senao um numero maior que zero."""
    texto = texto.strip().replace(",", ".")
    if not texto:
        return None
    try:
        valor = float(texto)
    except ValueError:
        valor = -1
    if not 0 < valor < math.inf:
        raise ValueError(f"{nome}: digite um numero maior que zero.")
    return valor


def volume_do_cilindro(diametro, altura):
    """Volume util (m^3) de um tanque: cilindro com um domo em cada ponta.

    'altura' e a altura total, com os domos. Cada domo e meio elipsoide
    achatado com 8% da altura. O volume de um domo e (2/3)*pi*R^2*a, ou seja,
    2/3 de um cilindro do mesmo tamanho.
    """
    a = DOMO * altura                       # altura de um domo
    raio = diametro / 2 - PAREDE            # raio por dentro da parede
    a_dentro = a - PAREDE
    if raio <= 0 or a_dentro <= 0:
        raise ValueError("Tanque pequeno demais para a espessura da parede.")
    cilindro = math.pi * raio**2 * (altura - 2 * a)
    domos = 2 * (2 / 3) * math.pi * raio**2 * a_dentro
    return (cilindro + domos) * ENCHIMENTO


def propelente_por_unidade(nome, motor, campos):
    """kg de propelente, a partir de UMA das tres formas de informar."""
    altura = ler_positivo(campos["alt"], f"{nome}, altura")
    capacidade = ler_positivo(campos["cap"], f"{nome}, capacidade")
    toneladas = ler_positivo(campos["prop"], f"{nome}, propelente")
    if sum(v is not None for v in (altura, capacidade, toneladas)) != 1:
        raise ValueError(f"{nome}: preencha SO UM entre altura, capacidade ou "
                         "propelente (t), e deixe os outros vazios.")
    if toneladas:
        return toneladas * 1000
    if capacidade:
        return massa_no_volume(capacidade * UNIDADES[campos["un"]], motor)
    diametro = ler_positivo(campos["diam"], f"{nome}, diametro")
    if diametro is None:
        raise ValueError(f"{nome}: falta o diametro do tanque.")
    return massa_no_volume(volume_do_cilindro(diametro, altura), motor)


def _hidrogenio(motor):
    """O hidrogenio e tao leve que o tanque fica enorme e pesa mais."""
    fuel = motor.comb.fuel if isinstance(motor.comb, pairs) else motor.comb
    return fuel.abrev == "LH2"


def montar_estagio(nome_estagio, campos, motores_qtd, tanques, do_solo, avisos):
    """Estagio inteiro (kg, N). 'tanques' multiplica as massas por unidade.

    campos: motor, diam, alt, cap, un, prop, seca (textos). seca vazia = estima.
    """
    nome_motor = campos["motor"].strip().lower()
    motor = MOTORES.get(nome_motor) or NUCLEARES.get(nome_motor)
    if motor is None:
        raise ValueError(f"{nome_estagio}: motor '{nome_motor}' nao esta na PySpace.")
    if motor.vcisp is None or motor.vcthr is None:
        raise ValueError(f"{nome_estagio}: {nome_motor} nao tem Isp/empuxo no vacuo.")
    if do_solo and motor.slthr is None:
        raise ValueError(f"{nome_estagio}: {nome_motor} nao tem empuxo ao nivel do mar.")

    propelente = propelente_por_unidade(nome_estagio, motor, campos)
    fracao = 0.12 if _hidrogenio(motor) else 0.06
    seca = ler_positivo(campos["seca"], f"{nome_estagio}, massa seca")
    estrutura = (seca * 1000 if seca else
                 fracao * propelente + motor.mass * motores_qtd / tanques)
    if propelente <= 0 or estrutura <= 0:
        raise ValueError(f"{nome_estagio}: as massas precisam ser maiores que zero.")

    vac = motor.vcthr * 1000 * motores_qtd
    nivel_mar = motor.slthr * 1000 * motores_qtd if motor.slthr else vac
    if motor.slthr and motor.slisp:
        dif = abs((motor.slthr / motor.slisp) / (motor.vcthr / motor.vcisp) - 1)
        if dif > 0.02:
            avisos.append(f"{nome_motor}: dados nao fecham ({dif:.0%})")
    propelente, estrutura = propelente * tanques, estrutura * tanques
    return physics.Estagio(motor=nome_motor, propelente=propelente, estrutura=estrutura,
                           emp_vac=vac, emp_nm=nivel_mar, isp_vac=motor.vcisp,
                           consumo=vac / (motor.vcisp * G0),
                           minimo=POTENCIA_MINIMA.get(nome_motor, 1.0))


GUIA_SOYUZ = (5.2810, 0.814305, -0.0019436)


def extras_em(campos):
    """Os prefixos dos estagios alem do 2o que existem nos campos: e3, e4..."""
    return [f"e{i}" for i in range(3, MAX_EM_LINHA + 1) if f"e{i}_motor" in campos]


def montar_foguete(campos, carga, perigeu=200.0, apogeu=200.0):
    """Le os campos, monta os estagios e confere se o foguete faz sentido.

    Os campos comecam com b (boosters), n (nucleo), s (2o estagio) e, se houver
    mais, e3, e4... (3o estagio, 4o...).
    """
    global VOO, NOME
    avisos = []
    def inteiro(chave, minimo):
        try:
            n = int(campos[chave])
        except ValueError:
            n = -1
        if not minimo <= n <= 40:
            raise ValueError(f"Quantidade invalida: use de {minimo} a 40.")
        return n

    def diametro(chave):
        try:
            d = float(campos[chave].replace(",", "."))
        except ValueError:
            d = 0
        if not 0 < d <= 20:
            raise ValueError("Diametro invalido: use um valor entre 0 e 20 m.")
        return d

    def parte(pref):
        return {k: campos[f"{pref}_{k}"]
                for k in ("motor", "diam", "alt", "cap", "un", "prop", "seca")}

    nb = inteiro("b_qtd", 0)
    nucleo = montar_estagio("Nucleo", parte("n"), inteiro("n_qtd", 1), 1, True, avisos)
    booster = (montar_estagio("Boosters", parte("b"), nb, nb, True, avisos)
               if nb else None)
    prefixos = ["s"] + extras_em(campos)
    superiores = [montar_estagio(f"{i}o estagio", parte(pref), inteiro(f"{pref}_qtd", 1), 1,
                                 False, avisos) for i, pref in enumerate(prefixos, 2)]

    queima_nucleo = nucleo.propelente / nucleo.consumo
    soyuz = (len(superiores) == 1
             and all(campos[k].strip().lower() == v.lower() for k, v in SOYUZ.items()))
    if booster:
        t_sep = 118.0 if soyuz else booster.propelente / booster.consumo
        if t_sep >= queima_nucleo:
            raise ValueError("O nucleo acaba antes dos boosters: aumente o propelente dele.")
    else:
        t_sep = 0.45 * queima_nucleo          # so troca o modo de guiagem
    if t_sep <= T_VERTICAL + T_MANOBRA:
        # diz QUEM queima pouco, por quanto tempo e qual seria o minimo
        if booster:
            quem, tempo, minimo = "Boosters queimam", t_sep, T_VERTICAL + T_MANOBRA
        else:                                 # aqui t_sep = 45% do nucleo
            quem, tempo = "Nucleo queima", queima_nucleo
            minimo = (T_VERTICAL + T_MANOBRA) / 0.45
        raise ValueError(f"{quem} so {int(tempo)} s (precisa passar de {minimo:.0f} s): "
                         "confira propelente, altura ou capacidade.")

    estagios = ([booster] if booster else []) + [nucleo] + superiores   # de baixo para cima
    massa = sum(e.cheio for e in estagios) + carga
    empuxo = nucleo.emp_nm + (booster.emp_nm if booster else 0)
    twr = empuxo / (massa * G0)
    if twr < 1.1:
        raise ValueError(f"REPROVADO: TWR na decolagem {twr:.2f} (minimo 1,1).")

    # area frontal de cada fase: a cada separacao sobra so o que continua voando.
    # Vale o mais largo entre o de baixo e os que ficam em cima dele.
    # Sem o diametro de um estagio, usa o do nucleo.
    def circulo(d):
        return math.pi / 4 * d**2

    circulos = [circulo(diametro("n_diam"))]
    for pref in prefixos:
        tem = campos[f"{pref}_diam"].strip()
        circulos.append(circulo(diametro(f"{pref}_diam" if tem else "n_diam")))
    areas = [max(circulos[i:]) for i in range(len(circulos))]
    if booster:
        areas.insert(0, areas[0] + nb * circulo(diametro("b_diam")))
    areas.append(areas[-1])                         # motores desligados
    fim = queima_nucleo + sum(e.propelente / e.consumo for e in superiores)
    angulo, guia_a, guia_b = GUIA_SOYUZ            # ponto de partida do ajuste
    VOO = physics.Voo(estagios=tuple(estagios),
                      fases=physics.fases_do_foguete(estagios, areas,
                                                     t_sep if booster else None),
                      carga=carga,
                      perigeu=perigeu, apogeu=apogeu, t_separacao=t_sep,
                      duracao_max=float(max(600, math.ceil(fim + 60))),
                      angulo_manobra=angulo, guia_a=guia_a, guia_b=guia_b)
    NOME = "Soyuz-2.1a" if soyuz else "Foguete personalizado"
    return avisos


# ---------------- guiagem ----------------
def ajustar_guiagem():
    """Ajusta a guiagem de VOO (as contas estao em guiagem.py)."""
    print(f"Ajustando a guiagem ({MOTOR_DE_CALCULO}) ", end="", flush=True)
    resultado = guiagem.ajustar(VOO, simular)
    print()
    return resultado


def veredito(resolveu, sobra):
    """Texto e cor do aviso sobre a missao."""
    if not resolveu:
        return ("NAO ACHEI TRAJETORIA (isso nao prova que seja impossivel). "
                "Mostrando a melhor tentativa.", "red")
    if sobra < 0:
        return (f"NAO CHEGA: faltam cerca de {-sobra:.0f} m/s. "
                "Trajetoria abaixo da orbita pedida.", "red")
    if sobra < 100:
        return f"VIAVEL COM MARGEM APERTADA: sobram {sobra:.0f} m/s.", "darkorange"
    return f"VIAVEL: sobram {sobra:.0f} m/s.", "green"


def resumo(d, info):
    i = max(range(len(d["q"])), key=d["q"].__getitem__)
    print(f"Decolagem: {d['m'][0]:.1f} t, TWR {d['twr'][0]:.2f}")
    print(f"Max Q: {d['q'][i]:.1f} kPa em t={d['t'][i]:.0f} s, {d['h'][i]:.1f} km")
    print(f"Fim da subida (t={d['t'][-1]:.0f} s): {d['h'][-1]:.1f} km, "
          f"{d['v'][-1]:.0f} m/s (relativa ao ar), {d['g'][-1]:.2f} g")
    print(f"G maximo: {max(d['g']):.2f} g ")
    if info["orbita"] and info["orbita"][0] < 100:
        print("TRAJETORIA BALISTICA: o foguete volta para a atmosfera.")
    elif info["orbita"]:
        perigeu, apogeu = info["orbita"]
        print(f"ORBITA: {perigeu:.0f} x {apogeu:.0f} km, "
              f"sobra de propelente nos tanques: {info['sobra']:.0f} kg")
    else:
        print("Ainda nao esta em orbita neste instante.")


def eventos(d, info):
    """Lista (nome, instante, cor) dos eventos que aconteceram."""
    i = max(range(len(d["q"])), key=d["q"].__getitem__)
    lista = []
    if i < len(d["t"]) - 1:
        lista.append(("Max Q", d["t"][i], "red"))
    cores = {"Separacao": "green", "Corte final": "black"}
    lista += [(nome, t, cores.get(nome, "purple")) for nome, t in info["marcos"].items()]
    return lista


def tabela_de_motores():
    """Uma linha por motor, com um aviso quando os dados nao fecham."""
    linhas = []
    for pais, grupo in (("Russia", ChemEngines.Russia), ("Brasil", ChemEngines.Brazil)):
        for nome, m in vars(grupo).items():
            if not isinstance(m, Engine):
                continue
            obs = []
            if m.vcisp is None or m.vcthr is None:
                obs.append("sem dado no vacuo")
            if m.slisp and m.vcisp and m.slisp > m.vcisp:
                obs.append("Isp mar maior que vac")
            if m.slthr and m.vcthr and m.slthr > m.vcthr:
                obs.append("empuxo mar maior que vac")
            if m.slthr and m.slisp and m.vcthr and m.vcisp:
                # a vazao de massa (empuxo / Isp) quase nao muda com a altitude
                dif = abs((m.slthr / m.slisp) / (m.vcthr / m.vcisp) - 1)
                if dif > 0.02:
                    obs.append(f"vazao mar x vac difere {dif:.0%}")
            valores = [m.vcisp, m.slisp, m.vcthr, m.slthr, m.mass]
            linhas.append([nome, pais, f"{m.comb.fuel.abrev}/{m.comb.oxidizer.abrev}"]
                          + ["--" if v is None else v for v in valores]
                          + ["; ".join(obs)])
    return linhas


def ler_campos(textos):
    """Valida a missao. Devolve os numeros ou levanta ValueError."""
    def numero(chave, nome, minimo, maximo, padrao):
        texto = textos[chave].strip().replace(",", ".")
        try:
            valor = float(texto) if texto else padrao
        except ValueError:
            raise ValueError(f"{nome}: digite um numero.")
        if not minimo <= valor <= maximo:
            raise ValueError(f"{nome}: use um valor de {minimo:.0f} a {maximo:.0f}.")
        return valor

    perigeu = numero("perigeu", "Perigeu", 150, 400, 200)
    apogeu = numero("apogeu", "Apogeu", perigeu, 1500, perigeu)
    carga = numero("carga", "Carga", 0, 200_000, 7200)
    inicio = numero("inicio", "Mostrar de", 0, 5000, 0)
    fim = None                              # vazio = corte final + 60 s
    if textos["fim"].strip():
        fim = numero("fim", "Mostrar ate", inicio + 1, 1e5, None)
    return perigeu, apogeu, carga, inicio, fim


def texto_do_tanque(t):
    """Capacidade e massa de propelente a partir dos campos de um estagio."""
    try:
        altura = ler_positivo(t["alt"], "altura")
        diametro = ler_positivo(t["diam"], "diametro")
        capacidade = ler_positivo(t["cap"], "capacidade")
    except ValueError:
        return ""
    frase, volume = "", None
    if altura and diametro:
        volume = volume_do_cilindro(diametro, altura)
        valor = volume / UNIDADES[t["un"]]
        casas = 0 if valor >= 100 else 1 if valor >= 10 else 3
        frase = f"{valor:.{casas}f} {t['un']} uteis".replace(".", ",")
    elif capacidade:
        volume = capacidade * UNIDADES[t["un"]]
    nome = t["motor"].strip().lower()
    motor = MOTORES.get(nome) or NUCLEARES.get(nome)
    if volume and motor:
        massa = massa_no_volume(volume, motor) / 1000
        par = (f"{motor.comb.fuel.abrev}/{motor.comb.oxidizer.abrev}"
               if isinstance(motor.comb, pairs) else motor.comb.abrev)
        frase += f" = {massa:.1f} t de {par}".replace(".", ",")
    return frase.strip()


def calcular_missao(textos, missao):
    """Toda a conta de uma missao (sem mexer na janela)."""
    perigeu, apogeu, carga, inicio, fim = missao
    avisos = montar_foguete(textos, carga, perigeu, apogeu)
    VOO.limite_g = float(textos.get("limite_g", "0").replace(",", ".") or 0)
    reduzir = textos.get("maxq") == "1"
    if VOO.limite_g or reduzir:           # reduzido, a queima demora mais
        VOO.duracao_max *= 1.6
    if reduzir:
        VOO.pot_maxq = float(textos["maxq_pot"].replace(",", ".")) / 100
        if textos["maxq_kpa"].strip():    # limite digitado
            VOO.q_reduz = float(textos["maxq_kpa"].replace(",", "."))
        else:                             # automatico: voa uma vez sem reduzir
            ajustar_guiagem()
            livre, _ = simular(VOO, VOO.duracao_max, 0.2)
            VOO.q_reduz = 0.9 * max(livre["q"])     # alivia em volta do pico
    resolveu, folga = ajustar_guiagem()
    frase, cor = veredito(resolveu, folga)
    dados, info = simular(VOO, VOO.duracao_max, 0.2)
    # So a subida conta nos alertas: se nao chegou em orbita, o voo calculado ja
    # inclui a queda, e o ar na volta pareceria um Max Q enorme do lancamento.
    corte = info["marcos"].get("Corte final", dados["t"][-1])
    n = sum(t <= corte for t in dados["t"])
    subida = {k: v[:n] for k, v in dados.items()}
    resumo(subida, info)
    print(frase)
    texto = analise.relatorio(VOO, subida, info, resolveu, folga, NOME == "Soyuz-2.1a")
    print("\n" + texto)
    if max(subida["q"]) > 60:        # limite de referencia, nao e de um foguete real
        avisos.append(f"ALERTA: Max Q de {max(subida['q']):.0f} kPa, a estrutura "
                      "provavelmente nao aguenta")
    teto = VOO.limite_g or 6
    if max(subida["g"]) > teto * 1.01:
        avisos.append(f"ALERTA: pico de {max(subida['g']):.1f} g (limite {teto:g} g)")
    if cor == "green" and any(a.startswith("ALERTA") for a in avisos):
        cor = "darkorange"          # chega em orbita so no papel
    titulo = f"{NOME}: {frase}"
    if VOO.q_reduz:
        titulo += f" | Max Q: reduz perto de {VOO.q_reduz:.1f} kPa"
    if avisos:
        titulo += "\n" + "; ".join(sorted(set(avisos)))

    inicio = min(inicio, dados["t"][-1] - 1)
    if fim is None:                 # depois do corte nada muda: para 60 s depois
        fim = info["marcos"].get("Corte final", dados["t"][-1]) + 60
        if fim <= inicio:           # pediu para comecar depois disso: vai ate o fim
            fim = dados["t"][-1]
    manter = [i for i, t in enumerate(dados["t"]) if inicio <= t <= fim + 1e-6]
    trecho = {k: [v[i] for i in manter] for k, v in dados.items()}

    # Pediu um limite maior que o voo calculado: voa de novo, ate la. So o que
    # aparece na tela muda. Guiagem, verificacoes e alertas continuam sendo os
    # da SUBIDA (senao uma reentrada contaria como Max Q do lancamento).
    if fim > dados["t"][-1]:
        longo, _ = simular(VOO, fim, 0.2)
        manter = [i for i, t in enumerate(longo["t"]) if t >= inicio]
        trecho = {k: [v[i] for i in manter] for k, v in longo.items()}
    notas = diario.do_lancamento(VOO, subida, info, resolveu, folga, avisos, trecho)
    return trecho, eventos(subida, info), titulo, cor, texto, notas


montar_foguete(SOYUZ, 7200)       # comeca com a Soyuz


def abrir():
    try:
        import window               # so aqui: assim da para calcular sem tela
    except ImportError as erro:
        print(f"Falta um modulo para abrir a janela: {erro.name}")
        return
    window.abrir(sys.modules[__name__])


if __name__ == "__main__":
    abrir()

#.venv/bin/python MCSimulador/simulator.py usa essa porra meo
