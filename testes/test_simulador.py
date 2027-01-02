"""Testes automáticos: refazem voos conhecidos e avisam se algum número mudou.

Para rodar, na pasta do projeto:
    python -m unittest discover testes -v

Há dois tipos de conferência aqui:
    com a realidade : livro, NASA e as datas em que a Voyager 2 passou de verdade;
    com ontem       : números que o próprio simulador dava. Se um deles mudar por uma
                      melhoria de propósito, troque o número esperado aqui e diga por quê.
"""
import contextlib
import io
import sys
import unittest
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src" / "MCsim"))

import numpy as np                       # noqa: E402

import bridgepycpp                       # noqa: E402
import comparar                          # noqa: E402
import estilingue                        # noqa: E402
import foguetes                          # noqa: E402
import interplanetario                   # noqa: E402
import jacobi                            # noqa: E402
import lagrange                          # noqa: E402
import physics                           # noqa: E402
import planejador                        # noqa: E402
import planetas                          # noqa: E402
import rendezvous                        # noqa: E402
import rotas                             # noqa: E402
import simulator                         # noqa: E402

DIA = 86400
NAVE = [dict(prop=20e3, seca=2.5e3, isp=359, empuxo=294300)]


class Lancamento(unittest.TestCase):
    # quanto Δv sobra (m/s) em cada foguete pronto
    SOBRA = {"Soyuz-2.1a": 126, "Soyuz-2.1b": 828, "Proton-M": 354, "Zenit-2": 560,
             "Energia": 518}

    def campos(self, nome):
        campos, extras, _ = foguetes.FOGUETES[nome]
        campos = dict(campos, inicio="0", fim="")
        for i, estagio in enumerate(extras, 3):
            campos.update({f"e{i}_{k}": v for k, v in estagio.items()})
        return campos

    def voar(self, nome):
        campos = self.campos(nome)
        with contextlib.redirect_stdout(io.StringIO()):
            return simulator.calcular_missao(campos, simulator.ler_campos(campos))[2]

    def test_foguetes_prontos(self):
        self.assertEqual(set(self.SOBRA), set(foguetes.FOGUETES))
        for nome, sobra in self.SOBRA.items():
            with self.subTest(nome):
                titulo = self.voar(nome)
                self.assertTrue(titulo.startswith(nome + ": VIAVEL: sobram "), titulo)
                achado = float(titulo.split("sobram ")[1].split()[0])
                self.assertAlmostEqual(achado, sobra, delta=5)

    def test_carga_maxima(self):
        """Com a carga máxima do modo Comparar, o Zenit-2 chega com os tanques vazios."""
        campos = self.campos("Zenit-2")
        with contextlib.redirect_stdout(io.StringIO()):
            maxima = comparar.carga_maxima(simulator, campos, comparar.voar(simulator, campos))
            no_limite = comparar.voar(simulator, campos, maxima)
        self.assertAlmostEqual(maxima, 18060, delta=100)
        self.assertTrue(no_limite["chegou"])
        self.assertLess(no_limite["sobra"], 15)

    def test_python_igual_ao_cpp(self):
        self.voar("Soyuz-2.1a")
        um, _ = physics.simular(simulator.VOO, 600, 0.2)
        outro, _ = bridgepycpp.simular(simulator.VOO, 600, 0.2)
        for serie in ("h", "v", "g", "q"):
            np.testing.assert_allclose(um[serie], outro[serie], rtol=1e-6, atol=1e-6)


class Lagrange(unittest.TestCase):
    def conferir(self, ponto, constante, total):
        # C de cada ponto: Koon, Lo, Marsden e Ross, "Dynamical Systems, the Three-Body
        # Problem and Space Mission Design"
        p = lagrange.Ponto(ponto)
        self.assertAlmostEqual(
            float(jacobi.constante(p.x, 0, 0, 0, p.mu_l, p.D, p.w)), constante, places=3)
        r = lagrange.planejar(ponto, 100, 60, True, 3, 1, NAVE, 3e3, (), 200)
        self.assertAlmostEqual(r["total"], total, delta=3)
        trechos = jacobi.conferir(r["series"]["jacobi"], r["series"]["gasto"])
        self.assertTrue(trechos)
        for trecho in trechos:                  # com o motor desligado, C não pode mudar
            self.assertLess(trecho[3], jacobi.LIMITE)

    def test_l1(self):
        self.conferir("L1", 3.188, 3824.5)

    def test_l2(self):
        self.conferir("L2", 3.172, 4054.5)


class Planetas(unittest.TestCase):
    def test_lambert_refaz_uma_orbita(self):
        """Lambert tem de devolver a mesma velocidade da órbita de onde saíram os pontos."""
        r1, v1 = planetas.estado("Marte", 0.0)
        orbita = rotas.Orbita(r1, v1, 0.0, planetas.MU_SOL)
        for dias in (60, 200, 400, 600):        # antes e depois de meia volta
            y = np.ravel(orbita.em(np.array([dias * DIA])))
            va, vb = rotas.lambert(r1, y[:3], dias * DIA, np.cross(r1, v1), planetas.MU_SOL)
            np.testing.assert_allclose(va, v1, atol=0.01)
            np.testing.assert_allclose(vb, y[3:], atol=0.01)

    def test_marte_como_a_nasa(self):
        """C3 de quatro janelas: https://ntrs.nasa.gov/citations/20100037210"""
        for sai, chega, c3 in ((datetime(2026, 10, 31), datetime(2027, 8, 19), 9.144),
                               (datetime(2028, 12, 2), datetime(2029, 10, 16), 8.928),
                               (datetime(2031, 2, 23), datetime(2032, 1, 9), 8.237),
                               (datetime(2033, 4, 28), datetime(2034, 1, 27), 7.781)):
            datas = [planetas.segundos(sai), planetas.segundos(chega)]
            (v, _), = estilingue.pernas(("Terra", "Marte"), datas)
            self.assertAlmostEqual(float(v @ v) / 1e6, c3, delta=0.15)

    def test_marte_a_partir_de_2027(self):
        r = interplanetario.planejar(
            "Marte", (), datetime(2027, 1, 1), None, 200, 51.6, 250, None, True, True,
            "Gastar menos", NAVE, 3e3, (), None, None)
        self.assertTrue(r["precisa"])
        self.assertAlmostEqual(r["total"], 5887, delta=5)
        self.assertAlmostEqual(r["transferencia"] / DIA, 300, delta=3)


class Voyager2(unittest.TestCase):
    CAMINHO = ("Terra", "Júpiter", "Saturno", "Urano", "Netuno")

    def test_datas_reais(self):
        """Nas datas em que ela passou de verdade, o estilingue quase não gasta nada."""
        datas = [planetas.segundos(datetime(*d)) for d in (
            (1977, 8, 20), (1979, 7, 9), (1981, 8, 26), (1986, 1, 24), (1989, 8, 25))]
        trechos = estilingue.pernas(self.CAMINHO, datas)
        for planeta, (_, chega), (sai, _) in zip(self.CAMINHO[1:], trechos, trechos[1:]):
            with self.subTest(planeta):
                _, dv, falta = estilingue.sobrevoo(chega, sai, planeta)
                self.assertLess(float(dv), 100)
                self.assertLess(float(falta), 1)

    def test_busca_completa(self):
        """A missão de missoes/voyager-2.json, com todos os planetas puxando."""
        r = interplanetario.planejar(
            "Netuno", self.CAMINHO[1:-1], datetime(1977, 6, 1), 0.6, 200, 51.6, 5000, None,
            False, True, "Gastar menos", NAVE, 800, (), None, None)
        self.assertTrue(r["precisa"])
        self.assertLess(r["total"], 7350)               # a busca dá perto de 7250
        self.assertGreater(r["total"], 7000)


class Missao(unittest.TestCase):
    """O planejador: a massa de uma etapa é o começo da próxima."""
    LUA = planejador.COMECOS[2]

    def faixa(self, nome, estagio, carga, etapas, **mais):
        motor, qtd, prop, seca = estagio
        etapas = [dict(planejador.ETAPA, tipo=t, **campos) for t, campos in etapas]
        return dict(planejador.FAIXA, nome=nome, carga=carga, etapas=etapas, estagios=[
            dict(motor=motor, qtd=qtd, prop=prop, seca=seca)], **mais)

    def chinesa(self, altura_da_nave="100"):
        return [self.faixa("Lanyue", ("s592", "1", "13", "1,5"), "12500",
                           [("Ir para a Lua", dict(alt="200"))], comeco=self.LUA),
                self.faixa("Mengzhou", ("s592", "2", "11,5", "2,5"), "13000",
                           [("Ir para a Lua", dict(alt=altura_da_nave)),
                            ("Acoplar", dict(alvo="Lanyue"))], comeco=self.LUA, dia="14")]

    def test_acoplar_na_lua(self):
        r = planejador.planejar(simulator, self.chinesa())
        self.assertTrue(r["fecha"], r["veredito"])
        self.assertEqual(r["juntas"], {"Lanyue": "Mengzhou"})
        pousador, nave, junta = r["etapas"][1], r["etapas"][3], r["etapas"][4]
        gasto = nave["prop"] - junta["prop"]
        self.assertAlmostEqual(junta["depois"], nave["depois"] + pousador["depois"] - gasto,
                               delta=0.01)
        # a ordem dos lançamentos na tela não muda a conta
        outra = planejador.planejar(simulator, self.chinesa()[::-1])
        self.assertAlmostEqual(outra["etapas"][2]["resta"], junta["resta"], places=6)

    def test_rendezvous_na_lua(self):
        """Chega mesmo no alvo, gastando pouco mais que o mínimo teórico (Hohmann)."""
        r = rendezvous.planejar((100, 100, 0), (200, 200, 0), 90, 0, "Gastar menos",
                                NAVE, 3e3, corpo=rendezvous.LUA)
        minimo = sum(planejador.hohmann(rendezvous.LUA, 100, 0, 200, 0)[0])
        self.assertLess(r["series"]["dist"][-1], 1)
        self.assertGreater(r["total"], minimo - 0.5)
        self.assertLess(r["total"], 1.1 * minimo)

    def test_diz_por_que_nao_fecha(self):
        r = planejador.planejar(simulator, self.chinesa(altura_da_nave="200"))
        self.assertFalse(r["fecha"])
        self.assertIn("perto demais", r["veredito"])
        r = planejador.planejar(simulator, [self.faixa(
            "Sonda", ("s592", "1", "5", "1"), "60000", [("Ir para a Lua", dict(alt="100")),
                                                       ("Esperar", {})], comeco=self.LUA),
            self.faixa("A", ("s592", "1", "5", "1"), "1", [("Acoplar", dict(alvo="B"))],
                       comeco=planejador.COMECOS[1]),
            self.faixa("B", ("s592", "1", "5", "1"), "1", [("Acoplar", dict(alvo="A"))],
                       comeco=planejador.COMECOS[1])])
        self.assertIn("faltam", r["etapas"][1]["problema"])
        self.assertFalse(r["etapas"][2]["feita"])           # parou antes da espera
        self.assertIn("esperando uma pela outra", " ".join(
            x.get("problema", "") for x in r["etapas"]))

    def test_lancar_e_seguir(self):
        """Dois foguetes, encontro em órbita da Terra, e o último estágio que segue junto."""
        def pronto(nome):
            campos, extras, _ = foguetes.FOGUETES[nome]
            return dict(foguete=nome, campos=campos, extras=extras)
        modulo = self.faixa("Módulo", ("s592", "1", "4", "1"), "15000",
                            [("Mudar de órbita", dict(alt="350"))], **pronto("Proton-M"))
        soyuz = self.faixa("Soyuz", ("s592", "1", "0,9", "1"), "5000",
                           [("Acoplar", dict(alvo="Módulo"))], dia="2", **pronto("Soyuz-2.1a"))
        memoria = {}
        with contextlib.redirect_stdout(io.StringIO()):
            r = planejador.planejar(simulator, [modulo, soyuz], memoria)
            junto = planejador.planejar(simulator, [dict(modulo, levar=True)], memoria)
        self.assertTrue(r["fecha"], r["veredito"])
        self.assertAlmostEqual(r["etapas"][1]["dv"], 87.3, delta=0.5)
        self.assertAlmostEqual(r["etapas"][3]["resta"], 88, delta=5)
        # a nave com o estágio junto fica com a massa dele a mais
        antes, depois = junto["etapas"][0]["antes"], junto["etapas"][0]["depois"]
        self.assertGreater(depois - antes, 4185)


if __name__ == "__main__":
    unittest.main()
