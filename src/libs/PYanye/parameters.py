# ======= PYanye-Space Parameters =======
# Hey, this is a Python library that makes your life easier when dealing with astronomical and
# general parameters related to this same topic.

from dataclasses import dataclass

# ======== Universal parameters =======

UA = 149_597_870_700 # m
G = 6.6740e-11
ly = 9.461e+15 # m

class Gravities:
    # ========== Gravities of planets ==========

        # === Gravity Params (Planets -- m³/s²) ===
        sunG = 1.327e+20
        merG = 2.203e+13
        venG = 3.249e+14
        earG = 3.986e+14
        luaG = 4.9028e+12
        marG = 4.283e+13
        cerG = 6.263e+10
        jupG = 1.267e+17
        satG = 3.793e+16
        uraG = 5.794e+15
        nepG = 6.837e+15
        pluG = 8.710e+11
        hauG = 2.674e+11
        makG = 2.069e+11
        eriG = 1.108e+12

        # === Gravity Params (Planets - Equatorial gravity - m/s²) ===
        sung = 274 # ARGGGHHH I'M HEATING (sun)
        merg = 3.70 # mercury (ghost mane ref)
        veng = 8.87 # venere go venus
        earg = 9.80665 # ear dog brazil ref (bullshit planet - earth)
        marg = 3.71 # ill terraform ts shi (mars)
        cerg = 0.27 # ts is ceres
        jupg = 24.79 # big big big planet (jupiter, juno, whatever)
        satg = 10.44 # SONion RINGS (saturn)
        urag = 8.69 # SONion rings² (uranus)
        nepg = 11.15 # shi thats SONion ring³ (neptune)
        plug = 0.62 # pluto
        haug = 0.63 # haumea
        makg = 0.40 # makemake
        erig = 0.82 # eris
        orcg = 0.17 # Orcus (son im crine)
        quag = 0.25 # Quaoar (quagmire lol)
        gong = 0.31 # Gonggong (tf is ts body)
        sedg = 0.33 # Sedna (aprox.)

        # === Gravity Params (Natural sats - Equatorial gravity - m/s²) ===
        luag = 1.622 # THA MOON - Earth I
        iog = 1.796 # io io - Juno I
        eurg = 1.314 # LIFE IN EUROPE!! - Juno II
        gang = 1.428 # oushi (oh skedda!) - Juno III
        calg = 1.235 # HOPE Missions!! - Juno IV
        mimg = 0.0636 # THE DEATH STAR IN SOLAR SYSTEM!!!!! - Saturn I
        encg = 0.111 # there's life here? - Saturn II
        tetg = 0.145 # tedious moon - Saturn III
        diog = 0.231 # jojo reference?! - Saturn IV
        rheg = 0.264 # krakens home - Saturn V
        titg = 1.35 # there's life here too? - Saturn VI
        iapg = 0.22 # japetus - Saturn VIII
        mirg = 0.08 # miranda - Uranus V
        arig = 0.27 # ariel - Uranus I
        umbg = 0.23 # umbriel - Uranus II
        ttag = 0.39 # titania - Uranus III
        obeg = 0.35 # oberon - Uranus IV
        trig = 0.78 # Triton - Neptune I
        chag = 0.28 # Charon - Pluto I

class Radius:
    # Radius of planets
    earR = 6_378.1366
    luaR = 1_737.4

class MoonsDistances:
    EarLua = 384_400      # km

@dataclass(frozen=True)
class LqdPropellant:
    name: str
    abrev: str
    density: float # g/cm³
    meltpoint: float # , at sea level
    boilpoint: float # Celsius, at sea level
    mw: float # molecular weight g/mol

@dataclass(frozen=True)
class SldPropellant:
    name: str
    abrev: str
    density: float
    mass: float # WARNING: THIS IS MASS OF PROPELLANT IN **ONE (1) LITER** (g/L)

class ChemProp:
    # Chemical propellants (with exotics)
    class Liquids:
        lox = LqdPropellant("Liquid Oxygen", "LOX", 1.141, -218.79, -182.96, 31.9988)
        lh2 = LqdPropellant("Liquid Hydrogen", "LH2", 0.07085, -259.14, -252.87, 2.016)
        lch4 = LqdPropellant("Liquid Methane", "LCH4", 0.42, -182.6, -161.5, 16.043)
        rg1 = LqdPropellant("Naftil Rocket-Grade Kerosene", "RG1", 0.83, -48, 150, 171.2)
        rp1 = LqdPropellant("Rocket Propellant 1", "RP1", 0.81, -51, 60, 164.4)
        kero = LqdPropellant("Kerosene", "KER", 0.8, -20, 175, 170)
        nto = LqdPropellant("Nitrogen Tetroxide", "NTO", 1.44246, -11.2, 21.69, 92.010)
        udmh = LqdPropellant("Unsymmetrical dimethylhydrazine", "UDMH", 0.791, -57, 64, 60.10)
        aero50 = LqdPropellant("Aeronize 50", "AE50", 0.903, -8, 70, 92.14)
        mmh = LqdPropellant("Monometylhydrazine", "MMH", 0.875, -52, 87.5, 46.07)
        htp = LqdPropellant("High-Test Peroxide", "HTP", 1.44, -2.5, 139, 34.015)
        n2o = LqdPropellant("Nitrous Oxide", "N2O", 1.22, -90.86, -88.46, 44.013)
        e90 = LqdPropellant("Ethanol-90", "E90", 0.827, -112, 78, 46.07)
        dib6 = LqdPropellant("Diborane-6", "DBR", 1.131, -164.85, -92.49, 27.67)
        pbn9 = LqdPropellant("Pentaborane-9", "PTB", 0.618, -46.8, 58.4, 63.12)
        syn = LqdPropellant("Syntin", "SYN", 0.851, -70, 158, 136.238)

    class Solids:
        csp = SldPropellant("Composite solid propellant", "CSP", 1.716, 1.716)
        dbp = SldPropellant("Double base propellant", "DBP", 1.6, 1.540)

@dataclass(frozen=True)
class pairs:
    fuel: LqdPropellant
    oxidizer: LqdPropellant

    # FUELS + OXIDIZERS
rg1_lox = pairs(ChemProp.Liquids.rg1, ChemProp.Liquids.lox)
e90_lox = pairs(ChemProp.Liquids.e90, ChemProp.Liquids.lox)
rp1_lox = pairs(ChemProp.Liquids.rp1, ChemProp.Liquids.lox)
lh2_lox = pairs(ChemProp.Liquids.lh2, ChemProp.Liquids.lox)
kero_lox = pairs(ChemProp.Liquids.kero, ChemProp.Liquids.lox)
udmh_nto = pairs(ChemProp.Liquids.udmh, ChemProp.Liquids.nto)
pbn9_nto = pairs(ChemProp.Liquids.pbn9, ChemProp.Liquids.nto)

@dataclass(frozen=True)
class Engine:
    slisp: float # seconds
    vcisp: float # seconds
    slthr: float # Kilo Newtons
    vcthr: float # Kilo Newtons
    mass: float  # kg
    cchamp: float# psi
    comb: pairs | ChemProp         # er... things?

class ChemEngines:
    # None parameters mean that it was not found
    class Russia:
        nk9 = Engine(280, 327, 360, 441, 1021, 1580, rg1_lox) # without a single damn reliable source
        nk9v = Engine(312, 340, None, 441.3, 998, 1580, rg1_lox) # without a single damn reliable source, again...
        nk33 = Engine(297, 331, 1510, 1680, 1240, 2151, rg1_lox)
        nk43 = Engine(246, 346, None, 1755, 1396, 2151, rg1_lox)
        rd0105 = Engine(None, 316, None, 49.4, 454, 650, rg1_lox)
        rd0109 = Engine(None, 323.5, None, 54.5, 121, 650, rg1_lox)
        rd0110 = Engine(None, 325.3, None, 298.03, 408.5, 990, rg1_lox)
        rd0120 = Engine(354, 455, 1526, 1961.3, 3450, 3180, lh2_lox)
        rd0124 = Engine(None, 359, None, 294.3, 572, 2280, rg1_lox)
        rd0124a = Engine(None, 359, None, 294.3, 548, 2280, rg1_lox)
        rd0146 = Engine(None, 463, None, 98.1, 242, 1150, lh2_lox)
        rd0203 = Engine(278, None, 559, None, 1525, 990, udmh_nto)
        rd0210 = Engine(None, 326.5, None, 582, 566, 2130, udmh_nto)
        rd0212 = Engine(None, 325, None, 613, 544, 2130, udmh_nto)
        rd107a = Engine(263.3, 320.2, 839.48, 1019.93, 1075, 870, rg1_lox)
        rd108a = Engine(257.7, 320.6, 792.41, 990.2, 1075, 789, rg1_lox)
        rd57 = Engine(None, 457, None, 392, 840, 1609, lh2_lox)
        rd57m = Engine(None, 461, None, 412, 874, 1667, lh2_lox)
        rd111 = Engine(275, 317, 1628, None, 1492, 1422, rg1_lox)
        rd120 = Engine(None, 350, None, 912, 1125, 2581.67, rg1_lox)
        rd170 = Engine(309, 337, 7250, 7900, 9750, 3556, rg1_lox)
        rd180 = Engine(311, 338, 3830, 4150, 5480, 3870, rp1_lox)
        rd191 = Engine(310.7, 337, 1920, 2090, 2290, 3740, rg1_lox)
        rd215 = Engine(246, 289, 740, 887, 575, 1066, udmh_nto) # initially, uses ak27, but udmh is the only avaliable
        rd219 = Engine(None, 293, None, 883, 1230, 2213, udmh_nto) # same thing of rd215
        rd253 = Engine(285, 316, 1470, 1630, 1080, 2130, udmh_nto)
        rd270 = Engine(301, 322, 6270, 6713, 3370, 3790, udmh_nto)
        rd270m = Engine(340, 365, 6713, 7159, 3370, 3790, pbn9_nto)
        rd275 = Engine(287, 316, 1590, 1750, 2280, 1070, udmh_nto)
        rd275m = Engine(288, 315.8, 1671, 1832, 1070, 2390, udmh_nto)
        s592 = Engine(None, 327, None, 19.61, 75, 1394, udmh_nto)

    class Brazil:
        l5 = Engine(195, 290, 3.2, 5, 32, 512, e90_lox) # without a single damn reliable source
        l15 = Engine(195, 240, 11, 15, 99, 1023, e90_lox) # without a single damn reliable source
        l75 = Engine(260, 306, 67.1, 75.5, 270.2, 870.2, e90_lox) # SAME THING AGAIN
        l300 = Engine(262, 312, 266.9, 304.1, 1079, 870.2, e90_lox) # im leaving this shi

class NucEngine:
    vcisp: float
    vcthr: float
    mass: float
    cchamp: float
    coreTemp: float
    fuel: ChemProp

class NucEngines: 
    class US:
        nervanrx = (825, 330, 2300, 3860, 2376, None)
