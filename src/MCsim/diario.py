"""Diario de voo, voo em CSV e missao em arquivo. Aqui nao tem tela nem fisica.

Diario: lista de (instante em s, nivel, texto), em ordem de tempo.
CSV:    o voo inteiro em tabela, para o notebook ler com pd.read_csv.
Missao: tudo o que foi digitado, em JSON (um arquivo de texto facil de ler).
"""
import csv
import json
import math
from bisect import bisect_right

import jacobi
import planetas

NORMAL, AVISO, ALERTA = "normal", "aviso", "alerta"
NIVEIS = (NORMAL, AVISO, ALERTA)            # do mais calmo ao mais grave
VERSAO = 1                                  # do arquivo de missao


def num(valor, casas=0):
    """Numero do jeito brasileiro: 3.825,4"""
    return f"{valor:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def nome_evento(nome):
    """O nome usado nas contas (sem acento) do jeito que aparece na tela."""
    for de, para in (("Separacao", "Separação"), ("nucleo", "núcleo"), ("o estagio", "º estágio")):
        nome = nome.replace(de, para)
    return nome


def _nivel(valor, aviso, alerta):
    """Quanto maior o valor, pior."""
    return ALERTA if valor > alerta else AVISO if valor > aviso else NORMAL


def indice(tempos, t):
    """Linha que vale no instante t: a ultima que ja aconteceu (igual a tela)."""
    return max(bisect_right(tempos, t + 1e-6) - 1, 0)


# =============================================================================
# 1. O diario de cada modo
# =============================================================================
def do_lancamento(voo, subida, info, resolveu, sobra, avisos, mostrado):
    """subida: dados ate depois do corte (alertas). mostrado: o que vai para a tela."""
    d, marcos = subida, info["marcos"]
    fim = mostrado["t"][-1]

    def onde(t):
        i = indice(d["t"], t)
        return (f"a {num(d['h'][i], 1)} km de altitude e "
                f"{num(math.hypot(d['vr'][i], d['vt'][i]))} m/s")

    twr = d["twr"][0]
    lista = [(0.0, ALERTA if twr < 1.1 else AVISO if twr < 1.2 else NORMAL,
              f"Decolagem: {num(d['m'][0], 1)} t, TWR {num(twr, 2)}")]
    lista += [(0.0, AVISO, a) for a in sorted(set(avisos)) if not a.startswith("ALERTA")]

    i = max(range(len(d["q"])), key=d["q"].__getitem__)
    lista.append((d["t"][i], _nivel(d["q"][i], 50, 60),
                  f"Max Q: {num(d['q'][i], 1)} kPa a {num(d['h'][i], 1)} km de altitude"))
    i = max(range(len(d["g"])), key=d["g"].__getitem__)
    teto = voo.limite_g or 6
    lista.append((d["t"][i], _nivel(d["g"][i], teto * 1.001, teto * 1.01),
                  f"Maior aceleração: {num(d['g'][i], 1)} g (limite {num(teto, 1)} g)"))
    for h, t in zip(d["h"], d["t"]):
        if h >= 100:
            lista.append((t, NORMAL, "Passa de 100 km: chegou ao espaço"))
            break

    for nome, t in marcos.items():
        texto = "Separação dos boosters" if nome == "Separacao" else nome_evento(nome)
        lista.append((t, NORMAL, f"{texto}, {onde(t)}"))

    corte = marcos.get("Corte final")
    if corte is None:
        lista.append((fim, ALERTA, "Não houve corte: o voo acabou sem chegar em órbita"))
    else:
        perigeu, apogeu = info["orbita"]
        if perigeu < 100:
            lista.append((corte, ALERTA, "Trajetória balística: vai voltar para a atmosfera"))
        else:
            erro = max(abs(perigeu - voo.perigeu), abs(apogeu - voo.apogeu))
            lista.append((corte, _nivel(erro, 5, 20),
                          f"Em órbita: {num(perigeu)} x {num(apogeu)} km"))
    final = fim if corte is None else corte
    if not resolveu:
        lista.append((final, ALERTA, "Não achei trajetória: esta é a melhor tentativa"))
    elif sobra < 0:
        lista.append((final, ALERTA, f"Não chega: faltam cerca de {num(-sobra)} m/s"))
    else:
        lista.append((final, AVISO if sobra < 100 else NORMAL, f"Sobram {num(sobra)} m/s"))

    # voo longo, pedido em "Simular ate": pode voltar
    if corte is not None:
        for h, antes, t in zip(mostrado["h"][1:], mostrado["h"], mostrado["t"][1:]):
            if t > corte and antes >= 100 > h:
                lista.append((t, AVISO, "Volta para a atmosfera (abaixo de 100 km)"))
        if mostrado["h"][-1] < 0.05:            # a simulacao para quando toca o chao
            lista.append((fim, ALERTA, "Chega ao chão"))
    return _em_ordem(lista, mostrado["t"][0], fim)


def da_orbita(r, avisos=()):
    """r: o resultado de qualquer destino do modo Em orbita."""
    d = r["series"]
    fim = d["t"][-1]
    lua, lag = r.get("lua"), r.get("lag")
    inter = r.get("inter")
    onde = ("em órbita da Terra" if inter else f"a {num(d['dist'][0])} km de {r['nome']}" if lag and not r["viagem"]
            else f"a {num(d['h'][0])} km de altitude")
    lista = [(0.0, NORMAL, f"Começo do voo, {onde}, com {num(d['prop'][0], 1)} t de propelente")]
    lista += [(0.0, AVISO, a) for a in sorted(set(avisos))]

    for i, (t, dv, q) in enumerate(zip(r["queimas"], r["dvs"], r["detalhes"])):
        if r.get("nomes"):
            nome = r["nomes"][i]
        else:
            nome = ("Ida (TLI)", "Captura (LOI)")[i] if lua else f"Queima {i + 1}"
        varias = lag and nome.endswith("correções")         # cada uma vem logo abaixo
        if not varias:
            lista.append((t, NORMAL, f"{nome}: queima de {num(dv, 1)} m/s"))
        if q["duracao"] > 0.1 * r["periodo_inicial"]:
            lista.append((t, AVISO, f"{nome}: queima de {num(q['duracao'] / 60)} min, longa "
                                    "para a conta instantânea; o Δv real será maior"))
        if q["descartado"] > 1:
            lista.append((t, AVISO, f"Solta {num(q['descartado'] / 1000, 2)} t de propelente "
                                    "sem usar"))
        if q["falta"] > 1e-6:
            lista.append((t, ALERTA, f"{nome}: o propelente acaba, faltam {num(q['falta'], 1)} m/s"))
    for i, (t, dv) in enumerate(r.get("correcoes", ()), 1):
        lista.append((t, NORMAL, f"Correção {i}: {num(dv, 2)} m/s"))

    for nome, t, raio in r.get("passagens", ()):
        altura = (raio - planetas.raio_de(nome)) / 1000
        lista.append((t, NORMAL, f"Passa a {num(altura)} km de altura sobre {nome}"))
    for antes, agora, t in zip(d["estagio"], d["estagio"][1:], d["t"][1:]):
        if agora > antes:
            lista.append((t, NORMAL, f"Passa para o {agora + 1}º estágio"))
    if lua:
        ref = _referencias(r)
        if "Lua" in ref:
            lista.append((d["t"][ref.index("Lua")], NORMAL,
                          "Entra na vizinhança da Lua: altitude e velocidade passam a ser "
                          "em relação a ela"))
    if lag:
        if r["viagem"]:                 # a Lua fica parada neste mapa, que gira com ela
            chegou = indice(d["t"], r["inicio"])
            perto, t = min((math.hypot(x + r["x"] - r["D"], y) - r["raio_lua"], t)
                           for x, y, t in zip(d["gx"][:chegou + 1], d["gy"], d["t"]))
            if t < r["inicio"] - 1:     # senao o mais perto e o proprio ponto
                lista.append((t, NORMAL, f"Passa mais perto da Lua: {num(perto / 1000)} km "
                                         "de altitude"))
        estadia = [(x, t) for x, t in zip(d["dist"], d["t"]) if t >= r["inicio"]]
        longe, t = max(estadia)
        lista.append((t, AVISO if longe > 1000 else NORMAL,
                      f"Maior distância de {r['nome']}: {num(longe)} km"))

    if "jacobi" in d:
        # antes da viagem a nave so espera em volta da Terra: ali nada e integrado
        voando = [x for x in jacobi.conferir(d["jacobi"], d["gasto"])
                  if d["gasto"][x[0]] > 0 or (lag and not r["viagem"])]
        # as correcoes em L1/L2 quase nao mudam C: so as queimas da viagem ganham linha
        for a, _, c, _ in voando[:2 if lua or r["viagem"] else 1]:
            lista.append((d["t"][a], NORMAL, f"Constante de Jacobi: {num(c, 5)}"))
        pior = max(x[3] for x in voando)
        ruim = pior > jacobi.LIMITE
        lista.append((fim, ALERTA if ruim else NORMAL,
                      f"Com o motor desligado, a constante de Jacobi mudou no máximo "
                      f"{'menos de 0,001' if pior < 1e-9 else num(pior * 1e6, 3)} partes por milhão: "
                      + ("conta suspeita, não confie neste voo" if ruim else "conta conferida")))
    elif lua:
        lista.append((fim, NORMAL, "Constante de Jacobi: só existe com a \"Trajetória precisa\", "
                                   "que tem Terra e Lua puxando juntas"))

    if r.get("fim"):
        lista.append((fim, ALERTA, "A nave escapou do ponto" if r["fim"] == "fugiu"
                      else f"A nave bateu na {r['fim']}"))
    elif r["sobra"] >= 0:
        lista.append((fim, NORMAL, f"Fim do voo calculado: sobram {num(r['sobra'])} m/s"))
    else:
        lista.append((fim, ALERTA, f"Não chega: faltam {num(-r['sobra'])} m/s"))
    return _em_ordem(lista, 0.0, fim)


def _em_ordem(lista, inicio, fim):
    # sorted nao troca a ordem de quem empata no tempo
    return sorted((e for e in lista if inicio - 1e-6 <= e[0] <= fim + 1e-6),
                  key=lambda e: e[0])


# =============================================================================
# 2. O voo em CSV
# =============================================================================
# chave usada no codigo -> nome da coluna, que ja diz a unidade
COLUNAS_LANCAMENTO = {
    "t": "tempo_s", "h": "altitude_km", "v": "velocidade_ms", "g": "aceleracao_g",
    "q": "pressao_dinamica_kpa", "m": "massa_t", "twr": "twr", "x": "distancia_chao_km",
    "vr": "vel_vertical_ms", "vt": "vel_horizontal_inercial_ms", "pot": "potencia",
    "fase": "fase"}
COLUNAS_MANUAL = {"t": "tempo_s", "x": "acima_do_alvo_m", "y": "a_frente_do_alvo_m",
                  "vx": "vel_para_cima_ms", "vy": "vel_para_frente_ms", "gasto": "dv_gasto_ms"}


def _referencias(r):
    """Na viagem a Lua: de quem cada linha mede a altitude e a velocidade."""
    d = r["series"]
    return ["Lua" if abs(math.hypot(x, y) - r["raio_lua"] - h * 1000) < 1 else "Terra"
            for x, y, h in zip(d["qx"], d["qy"], d["h"])]


def tabela_lancamento(dados):
    return {nome: dados[chave] for chave, nome in COLUNAS_LANCAMENTO.items()}


def tabela_manual(historia):
    return {nome: historia[chave] for chave, nome in COLUNAS_MANUAL.items()}


def tabela_orbita(r):
    d = r["series"]
    lua, rdv, lag = r.get("lua"), r.get("rdv"), r.get("lag")
    if r.get("inter"):
        t = {"tempo_s": d["t"],
             "data": [planetas.data_de(r["zero"] + x).strftime("%Y-%m-%d %H:%M") for x in d["t"]],
             "distancia_sol_milhoes_km": d["h"], "velocidade_sol_kms": d["v"],
             "distancia_destino_milhoes_km": d["dist"],
             "distancia_terra_milhoes_km": d["terra"], "propelente_t": d["prop"],
             "dv_gasto_ms": d["gasto"], "dv_restante_ms": d["dv"],
             "estagio": [k + 1 for k in d["estagio"]],
             "posicao_x_m": d["px"], "posicao_y_m": d["py"], "posicao_z_m": d["pz"]}
        return t
    t = {"tempo_s": d["t"], "altitude_km": d["h"],
         "velocidade_rel_ponto_ms" if lag else "velocidade_ms": d["v"],
         "propelente_t": d["prop"], "dv_gasto_ms": d["gasto"], "dv_restante_ms": d["dv"],
         "estagio": [k + 1 for k in d["estagio"]]}
    if lag:
        t.update(distancia_ponto_km=d["dist"], desvio_x_m=d["gx"], desvio_y_m=d["gy"],
                 jacobi=d["jacobi"])
    elif rdv:
        t.update(inclinacao_graus=d["inc"], distancia_alvo_m=d["dist"], acima_do_alvo_m=d["rx"],
                 a_frente_do_alvo_m=d["ry"], ao_lado_do_alvo_m=d["rz"],
                 posicao_x_m=d["px"], posicao_y_m=d["py"], posicao_z_m=d["pz"])
    else:
        t.update(posicao_x_m=d["px"], posicao_y_m=d["py"])
        if lua:
            t.update(lua_x_m=d["lx"], lua_y_m=d["ly"], referencia=_referencias(r))
            if "jacobi" in d:
                t["jacobi"] = d["jacobi"]
        else:
            t["inclinacao_graus"] = d["inc"]
    return t


def salvar_csv(caminho, tabela, diario):
    """Uma linha por instante. O que o diario anotou vai nas colunas evento e nivel."""
    tempos = tabela["tempo_s"]
    eventos = {}
    for t, nivel, texto in diario:
        eventos.setdefault(indice(tempos, t), []).append((nivel, texto))
    # virgula separa as colunas e o decimal e ponto: o padrao do pandas
    with open(caminho, "w", newline="", encoding="utf-8") as arquivo:
        escrever = csv.writer(arquivo)
        escrever.writerow(list(tabela) + ["evento", "nivel"])
        for i, linha in enumerate(zip(*tabela.values())):
            notas = eventos.get(i, [])
            escrever.writerow(
                [f"{v:.10g}" if isinstance(v, float) else v for v in linha]
                + [" | ".join(texto for _, texto in notas),
                   max((n for n, _ in notas), key=NIVEIS.index, default="")])


# =============================================================================
# 3. A missao em arquivo
# =============================================================================
def salvar_missao(caminho, missao):
    with open(caminho, "w", encoding="utf-8") as arquivo:
        json.dump(dict(moonclaude=VERSAO, **missao), arquivo, ensure_ascii=False, indent=2)


def abrir_missao(caminho, padrao, opcoes):
    """Le e confere o arquivo todo antes de a tela mudar qualquer campo.

    padrao: a missao inicial do programa. Ela diz o que pode existir e preenche o
    que faltar (um arquivo de antes de um campo novo, por exemplo).
    opcoes: {"motores", "motores_orbita", "unidades", "destinos", "cenarios",
    "max_estagios", "max_extras", "criterios", "criterios_p", "planetas", "estilingues"}.
    """
    from planejador import (            # aqui dentro: só abrir missão precisa dele
        COMECOS, ESTAGIO, ETAPA, FAIXA, MAX_ETAPAS, MAX_FAIXAS, TIPOS, MAX_ESTAGIOS as MAX_NAVE)
    ruim = ValueError("Este arquivo não é uma missão do MOONCraude.")
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            lido = json.load(arquivo)
    except (ValueError, RecursionError):
        raise ruim
    if not isinstance(lido, dict) or not isinstance(lido.get("moonclaude"), int):
        raise ruim
    if lido["moonclaude"] > VERSAO:
        raise ValueError("Esta missão é de uma versão mais nova do simulador.")

    def juntar(base, novo, nome):
        """Copia da base com os valores do arquivo, se forem do mesmo tipo."""
        if not isinstance(novo, dict):
            raise ruim
        junto = dict(base)
        for chave in base:
            if chave in novo:
                if type(novo[chave]) is not type(base[chave]):
                    raise ValueError(f"Missão com valor estranho ({nome}: {chave}).")
                junto[chave] = novo[chave]
        return junto

    m = juntar(padrao, lido, "missão")
    m["lancamento"] = juntar(padrao["lancamento"], m["lancamento"], "lançamento")
    # os estágios do lançamento além do 2º têm os mesmos campos dele
    modelo = {k[2:]: v for k, v in padrao["lancamento"].items() if k.startswith("s_")}
    m["extras"] = [juntar(modelo, e, "estágios do lançamento") for e in m["extras"]]
    if len(m["extras"]) > opcoes["max_extras"]:
        raise ValueError("A missão tem estágios demais no lançamento.")
    m["orbita"] = o = juntar(padrao["orbita"], m["orbita"], "em órbita")
    o["campos"] = juntar(padrao["orbita"]["campos"], o["campos"], "em órbita")
    modelo = padrao["orbita"]["estagios"][0]
    o["estagios"] = [juntar(modelo, e, "estágios") for e in o["estagios"]]
    if not 1 <= len(o["estagios"]) <= opcoes["max_estagios"]:
        raise ValueError(f"A missão precisa ter de 1 a {opcoes['max_estagios']} estágios.")

    def existe(valor, lista, nome):
        if valor not in lista:
            raise ValueError(f"{nome} \"{valor}\" não existe neste simulador.")

    for chave, valor in m["lancamento"].items():
        if chave.endswith("_motor"):
            existe(valor, opcoes["motores"], "O motor")
        elif chave.endswith("_un"):
            existe(valor, opcoes["unidades"], "A unidade")
    for e in m["extras"]:
        existe(e["motor"], opcoes["motores"], "O motor")
        existe(e["un"], opcoes["unidades"], "A unidade")
    for e in o["estagios"]:
        existe(e["motor"], opcoes["motores_orbita"], "O motor")
        existe(e["un"], opcoes["unidades"], "A unidade")
    existe(o["criterio"], opcoes["criterios"], "O critério")
    existe(o["criterio_p"], opcoes["criterios_p"], "O critério")
    existe(o["planeta"], opcoes["planetas"], "O planeta")
    if len(o["estilingues"]) != 3:
        raise ruim
    for nome in o["estilingues"]:
        existe(nome, opcoes["estilingues"], "O planeta")
    existe(o["destino"], opcoes["destinos"], "O destino")
    existe(m["cenario"], opcoes["cenarios"], "O cenário")
    existe(m["modo"], (0, 1, 2, 3), "O modo")
    m["plano"] = [juntar(FAIXA, f, "lançamento da missão") for f in m["plano"]]
    if not 1 <= len(m["plano"]) <= MAX_FAIXAS:
        raise ValueError(f"A missão precisa ter de 1 a {MAX_FAIXAS} lançamentos.")
    modelo = {k[2:]: v for k, v in padrao["lancamento"].items() if k.startswith("s_")}
    for f in m["plano"]:
        f["campos"] = juntar(padrao["lancamento"], f["campos"], "foguete da missão")
        f["extras"] = [juntar(modelo, e, "foguete da missão") for e in f["extras"]]
        f["estagios"] = [juntar(ESTAGIO, e, "nave da missão") for e in f["estagios"]]
        f["etapas"] = [juntar(ETAPA, e, "etapas da missão") for e in f["etapas"]]
        if not (1 <= len(f["estagios"]) <= MAX_NAVE and len(f["etapas"]) <= MAX_ETAPAS
                and len(f["extras"]) <= opcoes["max_extras"]):
            raise ValueError("A missão tem estágios ou etapas demais.")
        existe(f["comeco"], COMECOS, "O começo")
        for e in f["etapas"]:
            existe(e["tipo"], TIPOS, "A etapa")
        for e in f["estagios"]:
            existe(e["motor"], opcoes["motores_orbita"], "O motor")
        for motor in [v for k, v in f["campos"].items() if k.endswith("_motor")] + [
                e["motor"] for e in f["extras"]]:
            existe(motor, opcoes["motores"], "O motor")
    # 0 = automatico; o resto e o numero do estagio
    o["escolhas"] = [k if type(k) is int and 0 <= k <= len(o["estagios"]) else 0
                     for k in o["escolhas"]]
    return m
