"""Foguetes prontos, para simular sem digitar nada.

Só entram motores que já estão na PySpace. Massas em toneladas; cada foguete diz
de onde vieram os números e o que é estimativa.
"""

def _estagio(motor, qtd, diametro, propelente, seca):
    return dict(motor=motor, qtd=str(qtd), diam=str(diametro), alt="", cap="", un="kL",
                prop=str(propelente), seca=str(seca))


def _foguete(nucleo, superiores, boosters=None, **voo):
    """Os campos da tela de Lançamento e a lista de estágios além do 2º."""
    campos = dict(perigeu="200", apogeu="200", tripulado="0", limite_g="8",
                  maxq="0", maxq_kpa="", maxq_pot="72", limite_t="")
    # sem boosters, a seção deles mostra os da Soyuz com quantidade zero
    boosters = boosters or _estagio("rd107a", 0, 2.68, 39.16, 5.253)
    for pref, estagio in (("b", boosters), ("n", nucleo), ("s", superiores[0])):
        campos.update({f"{pref}_{k}": v for k, v in estagio.items()})
    campos.update(voo)
    return campos, superiores[1:]


# nome: (campos, extras, observação mostrada na tela)
FOGUETES = {
    "Soyuz-2.1a": (*_foguete(
        _estagio("rd108a", 1, 2.95, 90.1, 9.665),
        [_estagio("rd0110", 1, 2.66, 25.4, 2.355)],
        _estagio("rd107a", 4, 2.68, 39.16, 5.253), carga="7200"),
        "Soyuz-2.1a com 7,2 t."),

    # massas e carga: https://spaceflight101.com/spacerockets/?p=1172
    "Soyuz-2.1b": (*_foguete(
        _estagio("rd108a", 1, 2.95, 90.1, 6.545),
        [_estagio("rd0124", 1, 2.66, 25.4, 2.355)],
        _estagio("rd107a", 4, 2.68, 39.16, 3.784), carga="7800"),
        "Soyuz-2.1b com a carga máxima publicada, 7,8 t."),

    # o mesmo foguete de missoes/proton-m.json
    "Proton-M": (*_foguete(
        _estagio("rd275m", 6, 7.4, 419.4, 31),
        [_estagio("rd0210", 4, 4.1, 156.113, 11.715),
         _estagio("rd0212", 1, 4.1, 46.562, 4.185)],
        carga="22000", perigeu="180", apogeu="180"),
        "Proton-M com 22 t, até 180 km."),

    # massas: https://spaceflight101.com/spacerockets/?p=1048
    # carga: https://space.skyrocket.de/doc_lau_det/zenit-2.htm
    # O RD-171 entra como RD-170 (a mesma família) e o pequeno RD-8, que ajuda o
    # RD-120 no 2º estágio, ficou de fora: nenhum dos dois está na PySpace.
    "Zenit-2": (*_foguete(
        _estagio("rd170", 1, 3.9, 326.786, 27.564),
        [_estagio("rd120", 1, 3.9, 81.74, 8.307)], carga="13740"),
        "Zenit-2 com a carga máxima publicada, 13,7 t. Usa o RD-170 no lugar do RD-171 e "
        "não tem o RD-8."),

    # massas: https://www.buran-energia.com/energia/energia-carac.php
    # (a seca é o total menos o propelente, e a dos boosters inclui a recuperação)
    # limite de 3 g: a mesma página. Carga de 105 t, com o Buran:
    # https://space.skyrocket.de/doc_lau/energiya.htm
    # O Energia soltava a carga quase em órbita, e ela terminava o serviço. Por isso o
    # 2º estágio aqui é parte das 105 t: 14 t de propelente e 2 t de massa seca são
    # ESTIMATIVA, e os dois RD-0105 fazem o papel dos motores do Buran, que não estão
    # na PySpace.
    "Energia": (*_foguete(
        _estagio("rd0120", 4, 7.75, 703.643, 72.557),
        [_estagio("rd0105", 2, 5.5, 14, 2)],
        _estagio("rd170", 4, 3.92, 307, 65.6), carga="89000", limite_g="3"),
        "Energia com 105 t, o peso do Buran: 89 t de carga mais 16 t do estágio que termina "
        "de entrar em órbita, que é estimativa."),
}


def nome_de(campos):
    """O nome do foguete pronto que está nos campos, ou None se alguém mudou algo."""
    extras = sorted(k[:2] for k in campos if k[0] == "e" and k.endswith("_motor"))
    for nome, (prontos, mais, _) in FOGUETES.items():
        if len(mais) != len(extras):
            continue
        iguais = {k: v for k, v in prontos.items() if k[:2] in ("b_", "n_", "s_")}
        if prontos["b_qtd"] == "0":              # sem boosters, o resto deles não conta
            iguais = {k: v for k, v in iguais.items() if k[:2] != "b_" or k == "b_qtd"}
        for pref, estagio in zip(extras, mais):
            iguais.update({f"{pref}_{k}": v for k, v in estagio.items()})
        if all(campos[k].strip().lower().replace(",", ".") == v.lower()
               for k, v in iguais.items()):
            return nome
    return None
