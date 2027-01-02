"""Planejador: uma missão inteira, com um ou mais lançamentos.

Cada lançamento é uma FAIXA: uma nave que começa em algum lugar e segue uma lista de
etapas. A massa e o propelente que restam em uma etapa são o começo da próxima. Quando
uma nave acopla na outra, a que ficou parada vira carga da que chegou.

As contas de cada etapa são as das outras telas: comparar.py (lançamento), orbital.py
(órbitas e Lua) e rendezvous.py (encontro). Aqui só fica a ligação entre elas.

Simplificações: órbitas circulares, queimas instantâneas, ida à Lua pelas cônicas,
naves no mesmo plano em volta da Lua e nenhum propelente evapora na espera.
"""
import json
import math

import comparar
import orbital
import rendezvous
from rendezvous import LUA, TERRA

DIA = 86400.0
COMECOS = ("Lançamento", "Em órbita da Terra", "A caminho da Lua")
TIPOS = ("Mudar de órbita", "Ir para a Lua", "Esperar", "Acoplar")
INCLINACAO_DO_LANCAMENTO = 51.6     # Baikonur, a base do simulador
ESPERA_LONGA = 3                    # dias; com mais que isso, o hidrogênio pesa na conta
MAX_FAIXAS, MAX_ETAPAS, MAX_ESTAGIOS = 4, 10, 4

ESTAGIO = dict(motor="s592", qtd="1", prop="5", seca="1")
ETAPA = dict(tipo=TIPOS[0], alt="400", inc="51,6", dias="1", alvo="", fase="90", soltar=False)
FAIXA = dict(nome="Nave 1", comeco=COMECOS[0], dia="0", alt="200", inc="51,6", foguete="Proton-M",
             campos={}, extras=[], levar=False, carga="5000", estagios=[ESTAGIO], etapas=[])


class Parou(Exception):
    """A etapa não pode ser feita; o texto diz por quê."""


def numero(texto, nome, minimo, maximo):
    try:
        valor = float(str(texto).strip().replace(".", "").replace(",", ".")
                      if "," in str(texto) else str(texto).strip())
    except ValueError:
        raise Parou(f"{nome}: digite um número.")
    if not minimo <= valor <= maximo:               # nan também cai aqui
        faixa = " a ".join(f"{x:g}".replace(".", ",") for x in (minimo, maximo))
        raise Parou(f"{nome}: use de {faixa}.")
    return valor


# =============================================================================
# 1. A nave
# =============================================================================
class Nave:
    """O que muda ao longo da missão: lugar, hora, estágios que restam e carga."""

    def __init__(self, sim, faixa):
        self.nome = faixa["nome"]
        self.carga = numero(faixa["carga"], "Carga da nave (kg)", 0, 200_000)
        self.estagios = []
        if not 1 <= len(faixa["estagios"]) <= MAX_ESTAGIOS:
            raise Parou(f"A nave precisa ter de 1 a {MAX_ESTAGIOS} estágios.")
        for i, e in enumerate(faixa["estagios"], 1):
            qtd = int(numero(e["qtd"], f"{i}º estágio, quantidade", 1, 40))
            numero(e["prop"], f"{i}º estágio, propelente (t)", 0.001, 2000)
            numero(e["seca"], f"{i}º estágio, massa seca (t)", 0.001, 500)
            try:
                m = sim.montar_estagio(f"{i}º estágio da nave", dict(e, diam="", alt="", cap="",
                                       un="kL"), qtd, 1, False, [])
            except ValueError as erro:
                raise Parou(str(erro))
            self.estagios.append(self.estagio(sim, m))
        self.t = numero(faixa["dia"], "Dia do começo", 0, 3650) * DIA
        self.corpo, self.alt, self.inc = None, 0.0, 0.0
        self.acoplada_em = None             # nome da nave que a levou

    @staticmethod
    def estagio(sim, m, prop=None):
        motor = sim.MOTORES.get(m.motor) or sim.NUCLEARES.get(m.motor)
        return dict(nome=m.motor, prop=m.propelente if prop is None else prop, seca=m.estrutura,
                    isp=m.isp_vac, empuxo=m.emp_vac,
                    qtd=round(m.emp_vac / (motor.vcthr * 1000)), frio=sim._hidrogenio(motor))

    @property
    def massa(self):
        return self.carga + sum(e["prop"] + e["seca"] for e in self.estagios)

    def resta(self):
        """(propelente kg, Δv m/s) que ainda há nos tanques."""
        return sum(e["prop"] for e in self.estagios), orbital.capacidade(
            self.estagios, [e["prop"] for e in self.estagios], 0, self.carga)

    def soltar(self):
        if len(self.estagios) < 2:
            raise Parou("só há um estágio, não dá para soltar ele.")
        self.estagios.pop(0)

    def queimar(self, dvs):
        """Gasta os Δv. Devolve (quanto faltou em m/s, a queima mais longa em s)."""
        queimas, estados = orbital.gastar(
            dvs, [{k: e[k] for k in ("prop", "seca", "isp", "empuxo")} for e in self.estagios],
            self.carga, ())
        fim = estados[-1]
        self.estagios = [dict(e, prop=p) for e, p in
                         list(zip(self.estagios, fim["props"]))[fim["k"]:]]
        return sum(q["falta"] for q in queimas), max(q["duracao"] for q in queimas)


def hohmann(corpo, alt1, inc1, alt2, inc2):
    """(as duas queimas, o tempo da viagem) entre órbitas circulares."""
    r1, r2 = (corpo.raio + h * 1000 for h in (alt1, alt2))
    giro = math.radians(abs(inc2 - inc1))
    v = lambda r, a: math.sqrt(corpo.mu * (2 / r - 1 / a))
    if abs(r2 - r1) < 1:
        return ([orbital.queima(v(r1, r1), v(r1, r1), giro)] if giro else []), 0.0
    a = (r1 + r2) / 2
    custo = lambda f: [orbital.queima(v(r1, r1), v(r1, a), f * giro),
                       orbital.queima(v(r2, a), v(r2, r2), (1 - f) * giro)]
    parte = orbital.menor_fracao(lambda f: sum(custo(f))) if giro else 0.0
    return custo(parte), math.pi * math.sqrt(a**3 / corpo.mu)


# =============================================================================
# 2. As etapas. Cada função muda a nave e devolve (Δv, falta, observação)
# =============================================================================
def lancar(sim, faixa, nave, memoria):
    alt = numero(faixa["alt"], "Altitude (km)", 150, 400)
    campos = dict(faixa["campos"], perigeu=f"{alt:g}", apogeu=f"{alt:g}", inicio="0", fim="")
    for i, e in enumerate(faixa["extras"], 3):
        campos.update({f"e{i}_{k}": v for k, v in e.items()})
    massa = nave.massa
    if massa > comparar.TETO:
        raise Parou("o lançamento aceita naves de até 200 t.")
    # o mesmo foguete com a mesma massa não precisa voar de novo
    chave = json.dumps([campos, round(massa, 3)], sort_keys=True)
    if chave not in memoria:
        try:
            memoria[chave] = comparar.voar(sim, campos, massa)
        except (ValueError, KeyError) as erro:
            raise Parou(f"foguete: {erro}")
    voo = memoria[chave]
    if not voo["resolveu"]:
        toneladas = f"{massa / 1000:.1f}".replace(".", ",")
        raise Parou(f"o {faixa['foguete']} não achou trajetória com {toneladas} t de nave. "
                    "Ela deve estar pesada demais.")
    nave.corpo, nave.alt, nave.inc = TERRA, alt, INCLINACAO_DO_LANCAMENTO
    if not voo["chegou"]:
        return 0.0, -voo["sobra"], "o foguete não chega nessa órbita com essa nave"
    nave.t += voo["corte"]
    nota = f"o foguete chega com {voo['sobra']:.0f} m/s de sobra"
    if faixa["levar"]:
        ultimo = voo["voo"].estagios[-1]
        nave.estagios.insert(0, nave.estagio(sim, ultimo, max(voo["resto"], 1e-3)))
        nota += f"; o último estágio segue junto, com {voo['resto'] / 1000:.1f} t de propelente"
    return 0.0, 0.0, nota.replace(".", ",")


def comecar(sim, faixa, nave, memoria):
    if faixa["comeco"] == COMECOS[0]:
        return lancar(sim, faixa, nave, memoria)
    if faixa["comeco"] == COMECOS[1]:
        nave.alt = numero(faixa["alt"], "Altitude (km)", TERRA.alt_min, TERRA.teto)
        nave.inc = numero(faixa["inc"], "Inclinação", 0, 180)
        nave.corpo = TERRA
        return 0.0, 0.0, "já está em órbita"
    return 0.0, 0.0, "já saiu da Terra"


def mudar(nave, etapa, _):
    if nave.corpo is None:
        raise Parou("a nave ainda está a caminho da Lua. Use antes a etapa \"Ir para a Lua\".")
    alt = numero(etapa["alt"], "Altitude (km)", nave.corpo.alt_min, nave.corpo.teto)
    inc = numero(etapa["inc"], "Inclinação", 0, 180) if nave.corpo is TERRA else nave.inc
    dvs, tempo = hohmann(nave.corpo, nave.alt, nave.inc, alt, inc)
    falta, longa = nave.queimar(dvs) if dvs else (0.0, 0.0)
    nave.t += tempo
    nave.alt, nave.inc = alt, inc
    return sum(dvs), falta, aviso_da_queima(longa)


def ir_para_a_lua(nave, etapa, _):
    if nave.corpo is LUA:
        raise Parou("a nave já está na Lua.")
    alt = numero(etapa["alt"], "Altitude na Lua (km)", LUA.alt_min, LUA.teto)
    de_fora = nave.corpo is None                # já fez a queima de saída
    try:
        r = orbital.planejar_lua(200 if de_fora else nave.alt, alt,
                                 [dict(prop=1, seca=1, isp=1, empuxo=1)], 0)
    except ValueError as erro:
        raise Parou(str(erro))
    dvs = r["dvs"][1:] if de_fora else r["dvs"]
    falta, longa = nave.queimar(dvs)
    nave.t += r["transferencia"]
    nave.corpo, nave.alt, nave.inc = LUA, alt, 0.0
    partes = " + ".join(f"{x:.0f}" for x in dvs)
    nota = (f"freada de {partes} m/s" if de_fora else f"saída e freada: {partes} m/s")
    return sum(dvs), falta, "; ".join(x for x in (nota, aviso_da_queima(longa)) if x)


def esperar(nave, etapa, _):
    dias = numero(etapa["dias"], "Dias de espera", 0, 3650)
    nave.t += dias * DIA
    return 0.0, 0.0, aviso_do_frio(nave, dias)


def acoplar(nave, etapa, alvo):
    if nave.corpo is None or alvo.corpo is None:
        raise Parou("as duas naves precisam estar em órbita.")
    if nave.corpo is not alvo.corpo:
        raise Parou(f"{nave.nome} está em volta da {nave.corpo.nome} e {alvo.nome}, da "
                    f"{alvo.corpo.nome}.")
    janela = repete(nave.corpo, nave.alt, alvo.alt)
    if janela > rendezvous.ESPERA_TETO:
        longe = next(d for d in range(5, 2000, 5)
                     if repete(nave.corpo, alvo.alt + d, alvo.alt) < rendezvous.ESPERA_TETO)
        raise Parou(f"uma está a {nave.alt:g} km e a outra a {alvo.alt:g} km, perto demais: uma "
                    f"quase não alcança a outra. Deixe pelo menos {longe} km de diferença.")
    fase = numero(etapa["fase"], "Graus que o alvo está à frente", -360, 360)
    sozinha = max(alvo.t - nave.t, 0.0), max(nave.t - alvo.t, 0.0)      # quem chegou antes
    nave.t = max(nave.t, alvo.t)
    try:
        r = rendezvous.planejar(
            (nave.alt, nave.alt, nave.inc), (alvo.alt, alvo.alt, alvo.inc), fase, 0.0,
            rendezvous.CRITERIOS[0],
            [{k: e[k] for k in ("prop", "seca", "isp", "empuxo")} for e in nave.estagios
             if e["prop"] > 0] or [dict(prop=1e-3, seca=1, isp=1, empuxo=1)],
            nave.carga, corpo=nave.corpo,
            espera_max=max(1.05 * janela, 12 * 3600) if janela * 1.05 < rendezvous.ESPERA_TETO
            else rendezvous.ESPERA_TETO)
    except ValueError as erro:
        raise Parou(str(erro))
    falta, longa = nave.queimar(r["dvs"])
    nave.t += r["queimas"][-1]
    nave.alt, nave.inc = alvo.alt, alvo.inc
    espera = r["queimas"][0] + sozinha[0], nave.t - alvo.t
    notas = [f"espera {duracao(r['queimas'][0])} até a janela", aviso_da_queima(longa),
             aviso_do_frio(nave, espera[0] / DIA), aviso_do_frio(alvo, espera[1] / DIA)]
    if falta <= 1e-6:
        nave.carga += alvo.massa                # a outra nave vira carga
        alvo.acoplada_em = nave.nome
    return r["total"], falta, "; ".join(x for x in notas if x)


def repete(corpo, alt1, alt2):
    """De quanto em quanto tempo (s) as duas naves voltam à mesma posição relativa."""
    n1, n2 = (math.sqrt(corpo.mu / (corpo.raio + h * 1000) ** 3) for h in (alt1, alt2))
    return 2 * math.pi / abs(n1 - n2) if n1 != n2 else math.inf


FAZER = dict(zip(TIPOS, (mudar, ir_para_a_lua, esperar, acoplar)))


def aviso_da_queima(segundos):
    return f"queima de {duracao(segundos)}, longa para a conta instantânea" if (
        segundos > 900) else ""


def aviso_do_frio(nave, dias):
    if dias > ESPERA_LONGA and any(e["frio"] and e["prop"] > 1 for e in nave.estagios):
        return (f"{nave.nome} espera {dias:.0f} dias com hidrogênio, e parte dele evaporaria "
                "(não está na conta)")
    return ""


def duracao(s):
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    if s < 2 * DIA:
        return f"{s / 3600:.1f} h".replace(".", ",")
    return f"{s / DIA:.1f} dias".replace(".", ",")


# =============================================================================
# 3. A missão
# =============================================================================
def planejar(sim, faixas, memoria=None, avisar=lambda texto: None):
    """Faz todas as faixas. Devolve dict(etapas, fecha, veredito, junta).

    etapas: uma por bloco da tela, na ordem de cada faixa, com faixa e etapa (-1 = o
    começo). memoria: um dict que guarda os lançamentos já voados entre uma conta e outra.
    """
    memoria = {} if memoria is None else memoria
    nomes = [f["nome"].strip() for f in faixas]
    if not 1 <= len(faixas) <= MAX_FAIXAS:
        raise ValueError(f"A missão precisa ter de 1 a {MAX_FAIXAS} lançamentos.")
    if "" in nomes or len(set(nomes)) < len(nomes):
        raise ValueError("Cada nave precisa de um nome só dela.")
    naves, fazendo, prontas, feitas = {}, set(), set(), {n: [] for n in nomes}

    def bloco(nome, i, titulo, acao):
        """Faz uma etapa e anota. Devolve se deu certo."""
        nave = naves[nome]
        inicio, antes = nave.t, nave.massa
        estagios, carga = list(nave.estagios), nave.carga       # para abrir nas outras telas
        de, alt, inc = nave.corpo and nave.corpo.nome, nave.alt, nave.inc
        try:
            dv, falta, nota = acao()
        except Parou as erro:
            dv, falta, nota, problema = 0.0, 0.0, "", str(erro)
        else:
            problema = (f"{nota + '; ' if titulo == COMECOS[0] else ''}faltam {falta:.0f} m/s"
                        if falta > 1e-6 else "")
        prop, resta = nave.resta()
        feitas[nome].append(dict(
            faixa=nomes.index(nome), etapa=i, titulo=titulo, inicio=inicio,
            duracao=nave.t - inicio, dv=dv, antes=antes, depois=nave.massa, prop=prop,
            resta=resta, nota=nota, problema=problema, feita=True,
            estagios=estagios, carga=carga, de=(de, alt, inc),
            para=(nave.corpo and nave.corpo.nome, nave.alt, nave.inc),
            onde=(f"{nave.corpo.nome}, {nave.alt:g} km" if nave.corpo else
                  "a caminho da Lua" if faixas[nomes.index(nome)]["comeco"] == COMECOS[2]
                  else "no chão")))
        return not problema

    def fazer(nome):
        """A faixa inteira. A que é alvo de outra é feita antes dela."""
        if nome in prontas:
            return
        if nome in fazendo:
            raise Parou("as naves estão esperando uma pela outra.")
        fazendo.add(nome)
        seguir(nome)
        prontas.add(nome)

    def seguir(nome):
        faixa = faixas[nomes.index(nome)]
        avisar(f"Calculando {nome}...")
        try:
            naves[nome] = Nave(sim, faixa)
        except Parou as erro:
            feitas[nome].append(dict(faixa=nomes.index(nome), etapa=-1, titulo=faixa["comeco"],
                                     inicio=0.0, duracao=0.0, dv=0.0, antes=0.0, depois=0.0,
                                     prop=0.0, resta=0.0, nota="", problema=str(erro),
                                     feita=True, onde=""))
            return
        nave = naves[nome]
        if not bloco(nome, -1, faixa["comeco"], lambda: comecar(sim, faixa, nave, memoria)):
            return
        for i, etapa in enumerate(faixa["etapas"][:MAX_ETAPAS]):
            def acao(etapa=etapa):
                if etapa["soltar"]:
                    nave.soltar()
                if etapa["tipo"] != TIPOS[3]:
                    return FAZER[etapa["tipo"]](nave, etapa, None)
                alvo = etapa["alvo"]
                if alvo not in nomes or alvo == nome:
                    raise Parou("escolha com qual nave acoplar.")
                fazer(alvo)
                if feitas[alvo][-1]["problema"]:
                    raise Parou(f"{alvo} não chega até aqui.")
                if naves[alvo].acoplada_em:
                    raise Parou(f"{alvo} já está acoplada em {naves[alvo].acoplada_em}.")
                return acoplar(nave, etapa, naves[alvo])
            if not bloco(nome, i, etapa["tipo"], acao):
                return

    for nome in nomes:
        fazer(nome)

    etapas = [x for nome in nomes for x in feitas[nome]]
    for nome, faixa in zip(nomes, faixas):          # as que ficaram depois do problema
        for i in range(len(feitas[nome]) - 1, len(faixa["etapas"])):
            etapas.append(dict(faixa=nomes.index(nome), etapa=i, problema="", feita=False,
                               titulo=faixa["etapas"][i]["tipo"], nota="não chega até aqui"))
    etapas.sort(key=lambda x: (x["faixa"], x["etapa"]))
    ruins = [x for x in etapas if x["problema"]]
    # se uma para por causa da outra, a culpa é da que parou por conta própria
    culpada = next((x for x in ruins if "não chega até aqui" not in x["problema"]), None)
    juntas = {n: naves[n].acoplada_em for n in nomes if n in naves and naves[n].acoplada_em}
    if ruins:
        x = culpada or ruins[0]
        veredito = (f"Não fecha: {nomes[x['faixa']]}, etapa {x['etapa'] + 2} "
                    f"({x['titulo']}): {x['problema']}")
    else:
        sobras = ", ".join(f"{n}: {naves[n].resta()[1]:.0f} m/s" for n in nomes
                           if n not in juntas)
        veredito = f"Fecha. Δv que sobra em {sobras}"
    return dict(etapas=etapas, fecha=not ruins, veredito=veredito, juntas=juntas)
