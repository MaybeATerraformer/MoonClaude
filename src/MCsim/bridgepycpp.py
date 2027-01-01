"""A ponte entre o Python e o C++ (physics.cpp).

Oferece um "simular" com a mesma entrada e a mesma saída do physics.simular,
mas quem faz a conta é a biblioteca libphysics.so.

Usa o ctypes, que já vem com o Python: nada para instalar.
Se rodar este arquivo sozinho, ele compara o C++ com o Python na Soyuz.
"""
import ctypes as ct
from pathlib import Path

import physics
from caminhos import EXTENSOES


def _achar_biblioteca():
    aqui = Path(__file__).resolve().parent
    # procura na mesma pasta e na CppPhysics, ao lado desta
    # aceita .dll (Windows) ou .so (Linux)
    for pasta in (aqui, aqui.parent / "CppPhysics"):
        for ext in EXTENSOES:
            caminho = pasta / ("libphysics" + ext)
            if caminho.exists():
                return caminho
    raise ImportError("libphysics.dll/.so nao encontrada: compile o physics.cpp")


# ---- os mesmos pacotes do C++, na MESMA ordem e com os mesmos tipos ----
class Estagio(ct.Structure):
    _fields_ = [(n, ct.c_double) for n in
                ("propelente", "estrutura", "emp_vac", "emp_nm", "isp_vac", "consumo",
                 "minimo")]


MAX_ESTAGIOS = 8            # igual ao do C++; mudar um pede mudar o outro
MAX_FASES = MAX_ESTAGIOS + 1


class Fase(ct.Structure):
    _fields_ = [("area", ct.c_double), ("ate", ct.c_double), ("relogio", ct.c_int),
                ("corta", ct.c_int), ("ligado", ct.c_int * MAX_ESTAGIOS),
                ("solta", ct.c_int * MAX_ESTAGIOS)]


class Voo(ct.Structure):
    _fields_ = ([("estagios", Estagio * MAX_ESTAGIOS), ("fases", Fase * MAX_FASES),
                 ("n_estagios", ct.c_int), ("n_fases", ct.c_int)]
                + [(n, ct.c_double) for n in
                   ("carga", "perigeu", "apogeu", "t_separacao",
                    "angulo_manobra", "guia_a", "guia_b", "extra_virtual",
                    "limite_g", "q_reduz", "pot_maxq")])


class Constantes(ct.Structure):
    _fields_ = [(n, ct.c_double) for n in
                ("g0", "mu", "raio", "omega_local", "cd", "t_vertical", "t_manobra",
                 "cd_rarefeito", "cd_base", "cd_topo")]


class Info(ct.Structure):
    _fields_ = ([("t_evento", ct.c_double * MAX_FASES)]
                + [(n, ct.c_double) for n in ("t_final", "perigeu", "apogeu", "sobra")]
                + [("corte", ct.c_double * 5), ("queima", ct.c_double * MAX_ESTAGIOS),
                   ("fase_corte", ct.c_int)])


_lib = ct.CDLL(str(_achar_biblioteca()))
# avisa ao ctypes os tipos da função, para ele converter certo
_lib.simular.argtypes = [ct.POINTER(Voo), ct.POINTER(Constantes), ct.c_double,
                         ct.c_double, ct.POINTER(ct.c_double), ct.c_int,
                         ct.POINTER(Info)]
_lib.simular.restype = ct.c_int

NOMES = ("t", "h", "v", "g", "twr", "q", "m", "x", "vr", "vt", "fase", "pot")

# uma libphysics.so antiga escreveria as colunas trocadas: melhor recusar
if (not hasattr(_lib, "versao") or _lib.versao() != 8
        or _lib.colunas() != len(NOMES)):
    raise ImportError("libphysics.so desatualizada: compile o physics.cpp de novo")


def _estagio(e):
    """physics.Estagio -> struct do C++."""
    return Estagio(*(getattr(e, nome) for nome, _ in Estagio._fields_))


def _fase(f, n):
    """physics.Fase -> struct do C++. Lá, "ligados" vira um 0 ou 1 por estágio."""
    marca = lambda quais: (ct.c_int * MAX_ESTAGIOS)(*(int(i in quais) for i in range(n)))
    return Fase(f.area, f.ate, f.relogio, int(f.corta), marca(f.ligados), marca(f.solta))


def simular(voo, duracao=None, dt=0.05):
    """Mesmo contrato do physics.simular: devolve (dados, info)."""
    duracao = duracao or voo.duracao_max
    n_est, n_fases = len(voo.estagios), len(voo.fases)
    if n_est > MAX_ESTAGIOS or n_fases > MAX_FASES:
        raise ValueError(f"O foguete passa de {MAX_ESTAGIOS} estagios.")
    v = Voo((Estagio * MAX_ESTAGIOS)(*map(_estagio, voo.estagios)),
            (Fase * MAX_FASES)(*(_fase(f, n_est) for f in voo.fases)),
            n_est, n_fases, voo.carga, voo.perigeu, voo.apogeu,
            voo.t_separacao, voo.angulo_manobra, voo.guia_a, voo.guia_b,
            voo.extra_virtual, voo.limite_g, voo.q_reduz, voo.pot_maxq)
    c = Constantes(physics.G0, physics.MU, physics.RAIO, physics.OMEGA_LOCAL,
                   physics.CD, physics.T_VERTICAL, physics.T_MANOBRA,
                   physics.CD_RAREFEITO, physics.CD_BASE, physics.CD_TOPO)

    capacidade = round(duracao / dt) + 10          # sobra para os eventos
    buffer = (ct.c_double * (capacidade * len(NOMES)))()     # memória para o C++
    info = Info()
    n = _lib.simular(v, c, duracao, dt, buffer, capacidade, info)
    if n < 0:
        raise RuntimeError("C++: faltou espaco para os dados")

    plano = buffer[:n * len(NOMES)]                # tudo em uma lista só
    # pega de 12 em 12: coluna 0 é o tempo, coluna 1 a altitude, ...
    dados = {nome: plano[i::len(NOMES)] for i, nome in enumerate(NOMES)}

    marcos = {f.evento: t for f, t in zip(voo.fases, info.t_evento) if t >= 0}
    cortou = info.t_final >= 0
    if cortou:
        marcos["Corte final"] = info.t_final
    return dados, dict(marcos=marcos,
                       orbita=(info.perigeu, info.apogeu) if cortou else None,
                       corte=list(info.corte) if cortou else None,
                       presos=voo.presos(info.fase_corte) if cortou else [],
                       queima=info.queima[:n_est],
                       sobra=info.sobra if cortou else None)


# ---------------- teste: C++ x Python ----------------
if __name__ == "__main__":
    from time import perf_counter

    import simulator as sim
    voo = sim.VOO                              # a Soyuz, montada ao importar

    t0 = perf_counter()
    d_py, i_py = physics.simular(voo, dt=0.05)
    t1 = perf_counter()
    d_cpp, i_cpp = simular(voo, dt=0.05)
    t2 = perf_counter()

    print(f"Linhas: Python {len(d_py['t'])} | C++ {len(d_cpp['t'])}")
    for nome in NOMES:
        maior = max(abs(a - b) for a, b in zip(d_py[nome], d_cpp[nome]))
        print(f"  maior diferenca em {nome:4}: {maior:.1e}")
    print("Eventos Python:", i_py["marcos"])
    print("Eventos C++:   ", i_cpp["marcos"])
    print(f"Tempo: Python {(t1 - t0) * 1000:.0f} ms | C++ {(t2 - t1) * 1000:.1f} ms")
