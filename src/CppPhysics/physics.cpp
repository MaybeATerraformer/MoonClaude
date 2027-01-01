// Física do MOONCraude em C++: a "irmã" do physics.py.
//
// Faz exatamente as mesmas contas, só que muito mais rápido. O physics.py
// continua sendo a referência: se mudar uma fórmula lá, mude aqui também.
//
// Quem lê a PySpace é o Python. Ele entrega os números prontos para cá, então
// não existe nenhuma massa, empuxo ou constante da Terra repetida neste arquivo.
//
// Para compilar (gera a biblioteca libphysics.so):
//     g++ -std=c++17 -O2 -shared -fPIC physics.cpp -o libphysics.so
//
// Não tem main(): isto não é um programa, é uma biblioteca que o Python carrega.

#include <array>     // std::array: lista de tamanho fixo
#include <cmath>     // sin, cos, sqrt, exp, pow, atan, atan2, hypot...
#include <initializer_list>   // a lista {a, b, c} do laço das trocas da guiagem

// =============================================================================
// 1. As "structs": pacotes de dados (as @dataclass do Python)
// =============================================================================
// ATENÇÃO: a ORDEM e o TIPO dos campos têm de ser iguais aos do physics_cpp.py,
// porque o Python monta esses pacotes byte a byte na memória.

struct Estagio {
    double propelente;   // kg
    double estrutura;    // kg
    double emp_vac;      // N
    double emp_nm;       // N (nível do mar)
    double isp_vac;      // s
    double consumo;      // kg/s
    double minimo;       // menor potência (1 = não reduz)
};

const int MAX_ESTAGIOS = 8;              // igual ao do bridgepycpp.py
const int MAX_FASES = MAX_ESTAGIOS + 1;  // uma por estágio + motores desligados

// Um trecho do voo (ver a classe Fase no physics.py). Em vez de uma lista de
// estágios, cada um tem a sua posição fixa: 1 = sim, 0 = não.
struct Fase {
    double area;                 // área frontal, m^2
    double ate;                  // s de queima do "relogio", em potência máxima
    int relogio;                 // qual estágio marca o fim (-1 = não acaba)
    int corta;                   // pode desligar na velocidade da órbita?
    int ligado[MAX_ESTAGIOS];    // quem está queimando
    int solta[MAX_ESTAGIOS];     // quem é solto no fim
};

struct Voo {
    Estagio estagios[MAX_ESTAGIOS];   // de baixo para cima
    Fase fases[MAX_FASES];            // a última é a de motores desligados
    int n_estagios, n_fases;          // quantos valem de verdade
    double carga, perigeu, apogeu, t_separacao;
    double angulo_manobra, guia_a, guia_b, extra_virtual;
    double limite_g, q_reduz, pot_maxq;
};

struct Constantes {      // vêm do physics.py (que pega da PySpace)
    double g0, mu, raio, omega_local, cd, t_vertical, t_manobra;
    double cd_rarefeito, cd_base, cd_topo;
};

struct Info {            // o resumo do voo
    double t_evento[MAX_FASES];   // quando cada fase acabou; -1 = não aconteceu
    double t_final;               // corte final; -1 = não aconteceu
    double perigeu, apogeu, sobra;
    double corte[5];     // estado no corte final
    double queima[MAX_ESTAGIOS];  // s que cada um queimou, em potência máxima
    int fase_corte;               // em que fase foi o corte final (1, 2, 3...)
};

// O estado do foguete: r, theta, vr, vt, m (mesma ordem do Python).
using Estado = std::array<double, 5>;   // "using" dá um apelido a um tipo

const double PI = 3.14159265358979323846;

// =============================================================================
// 2. Atmosfera
// =============================================================================
struct Camada { double base, t_base, grad, p_base; };

const Camada CAMADAS[] = {
    {0,     288.15, -0.0065, 101325},
    {11000, 216.65,  0.0,    22632.1},
    {20000, 216.65,  0.001,  5474.89},
    {32000, 228.65,  0.0028, 868.019},
    {47000, 270.65,  0.0,    110.906},
    {51000, 270.65, -0.0028, 66.9389},
    {71000, 214.65, -0.002,  3.95642},
};
const double R_AR = 287.053;
const double TOPO_PADRAO = 84852;      // m: até aqui vale a atmosfera padrão de cima

// Acima da atmosfera padrão: densidade exponencial por faixas (Vallado,
// tabela 8-4). {altitude da base m, densidade na base kg/m^3, altura de escala m}
struct Faixa { double base, rho, escala; };
const Faixa ALTA[] = {
    {90e3, 3.396e-6, 5382},    {100e3, 5.297e-7, 5877},   {110e3, 9.661e-8, 7263},
    {120e3, 2.438e-8, 9473},   {130e3, 8.484e-9, 12636},  {140e3, 3.845e-9, 16149},
    {150e3, 2.070e-9, 22523},  {180e3, 5.464e-10, 29740}, {200e3, 2.789e-10, 37105},
    {250e3, 7.248e-11, 45546}, {300e3, 2.418e-11, 53628}, {350e3, 9.518e-12, 53298},
    {400e3, 3.725e-12, 58515}, {450e3, 1.585e-12, 60828}, {500e3, 6.967e-13, 63822},
    {600e3, 1.454e-13, 71835}, {700e3, 3.614e-14, 88667}, {800e3, 1.170e-14, 124640},
    {900e3, 5.245e-15, 181050}, {1000e3, 3.019e-15, 268000},
};
const int N_ALTA = sizeof(ALTA) / sizeof(ALTA[0]);
const double RHO_TOPO = 6.957876e-6;   // kg/m^3 da atmosfera padrão em TOPO_PADRAO

// densidade acima de TOPO_PADRAO (ver densidade_alta no physics.py)
double densidade_alta(double h) {
    if (h < ALTA[0].base) {            // 84,852 a 90 km: liga as tabelas sem degrau
        double f = (h - TOPO_PADRAO) / (ALTA[0].base - TOPO_PADRAO);
        return RHO_TOPO * std::pow(ALTA[0].rho / RHO_TOPO, f);
    }
    int i = N_ALTA - 1;
    while (h < ALTA[i].base) --i;
    return ALTA[i].rho * std::exp(-(h - ALTA[i].base) / ALTA[i].escala);
}

struct Ar { double p, rho; };   // para devolver duas coisas de uma vez

Ar atmosfera(double h, const Constantes& c) {
    // "const Constantes&" = recebe o original (sem copiar) e promete não mexer
    if (h > TOPO_PADRAO) return {0.0, densidade_alta(h)};   // ar rarefeito
    if (h < 0) h = 0.0;

    int i = 6;                              // começa na camada mais alta
    while (h < CAMADAS[i].base) --i;        // desce até achar a certa
    const Camada& cam = CAMADAS[i];

    double t = cam.t_base + cam.grad * (h - cam.base);
    double p;
    if (cam.grad == 0)
        p = cam.p_base * std::exp(-c.g0 * (h - cam.base) / (R_AR * cam.t_base));
    else
        p = cam.p_base * std::pow(t / cam.t_base, -c.g0 / (cam.grad * R_AR));
    return {p, p / (R_AR * t)};
}

// =============================================================================
// 3. Forças
// =============================================================================
struct Motor { double empuxo, consumo; };

Motor motores(const Voo& voo, int fase, double h, const Constantes& c, double u = 1.0) {
    double p = atmosfera(h, c).p;
    Motor total = {0.0, 0.0};

    // uma "função dentro da função" que soma um estágio ao total
    auto somar = [&](const Estagio& e) {
        double f = std::fmax(u, e.minimo);
        total.empuxo += f * (e.emp_vac - (e.emp_vac - e.emp_nm) * p / 101325);
        total.consumo += f * e.consumo;
    };

    for (int i = 0; i < voo.n_estagios; ++i)
        if (voo.fases[fase - 1].ligado[i]) somar(voo.estagios[i]);
    return total;                            // ninguém ligado: tudo zero
}

// ramo = instante que decide QUAL trecho vale (ver inclinacao_nariz no physics.py)
double inclinacao_nariz(const Voo& voo, double t, const Estado& e, const Constantes& c,
                        double ramo) {
    double r = e[0], vr = e[2], vt = e[3];

    if (ramo < c.t_vertical)                                // sobe reto
        return PI / 2;
    if (ramo < c.t_vertical + c.t_manobra) {                // inclina aos poucos
        double fracao = (t - c.t_vertical) / c.t_manobra;
        return (90 - voo.angulo_manobra * fracao) * (PI / 180.0);   // graus -> rad
    }
    if (ramo < voo.t_separacao - 1e-9)                      // curva gravitacional
        return std::atan2(vr, vt - c.omega_local * r);
    return std::atan(voo.guia_a + voo.guia_b * (t - voo.t_separacao));  // tangente linear
}

struct Arrasto { double radial, tangencial, q; };

// Cd na altitude h: curva em S entre cd e cd_rarefeito (ver physics.py)
double coef_arrasto(double h, const Constantes& c) {
    double f = std::fmin(std::fmax((h - c.cd_base) / (c.cd_topo - c.cd_base), 0.0), 1.0);
    return c.cd + (c.cd_rarefeito - c.cd) * f * f * (3 - 2 * f);
}

Arrasto arrasto(const Voo& voo, int fase, const Estado& e, const Constantes& c) {
    double r = e[0], vr = e[2], vt = e[3];
    double rho = atmosfera(r - c.raio, c).rho;
    double ur = vr, ut = vt - c.omega_local * r;     // velocidade em relação ao ar
    double v = std::hypot(ur, ut);
    double k = 0.5 * rho * coef_arrasto(r - c.raio, c) * voo.fases[fase - 1].area * v;
    return {-k * ur, -k * ut, 0.5 * rho * v * v};
}

// quanto os motores devem entregar agora (ver potencia() no physics.py)
double potencia(const Voo& voo, int fase, double t, const Estado& y, const Constantes& c) {
    if (fase == voo.n_fases || (voo.limite_g <= 0 && voo.q_reduz <= 0)) return 1.0;
    double r = y[0], m = y[4];
    Arrasto arr = arrasto(voo, fase, y, c);
    double u = 1.0;
    if (voo.q_reduz > 0) {                        // entra aos poucos, sem "piscar"
        double entrada = std::fmin(std::fmax((arr.q / 1000 / voo.q_reduz - 0.9) / 0.1, 0.0), 1.0);
        u = 1 - (1 - voo.pot_maxq) * entrada;
    }
    if (voo.limite_g <= 0) return u;

    double ang = inclinacao_nariz(voo, t, y, c, t);
    double nd = std::sin(ang) * arr.radial + std::cos(ang) * arr.tangencial;
    double am = voo.limite_g * c.g0 * m;
    double disc = nd * nd - (arr.radial * arr.radial + arr.tangencial * arr.tangencial) + am * am;
    double teto = -nd + std::sqrt(std::fmax(disc, 0.0));

    const Estagio* lig[MAX_ESTAGIOS];
    int n = 0;
    for (int i = 0; i < voo.n_estagios; ++i)
        if (voo.fases[fase - 1].ligado[i]) lig[n++] = &voo.estagios[i];

    double p = atmosfera(r - c.raio, c).p;
    double cheio[MAX_ESTAGIOS], soma = 0.0;
    for (int i = 0; i < n; ++i) {
        cheio[i] = lig[i]->emp_vac - (lig[i]->emp_vac - lig[i]->emp_nm) * p / 101325;
        soma += cheio[i] * std::fmax(u, lig[i]->minimo);
    }
    if (soma <= teto) return u;

    bool preso[MAX_ESTAGIOS] = {};              // {} = todos começam em false
    double fixo, livre;
    auto somar = [&]() {
        fixo = livre = 0.0;
        for (int i = 0; i < n; ++i) {
            if (preso[i]) fixo += cheio[i] * lig[i]->minimo;
            else livre += cheio[i];
        }
    };
    for (int volta = 0; volta < n; ++volta) {
        somar();
        if (livre == 0) break;
        double g = (teto - fixo) / livre;
        for (int i = 0; i < n; ++i) preso[i] = lig[i]->minimo >= g;
    }
    somar();
    if (livre == 0) return 0.0;
    return std::fmin(u, std::fmax((teto - fixo) / livre, 0.0));
}

// =============================================================================
// 4. Equações do movimento e RK4
// =============================================================================
Estado derivadas(const Voo& voo, double t, const Estado& e, int fase, const Constantes& c,
                 double u, double ramo) {
    double r = e[0], vr = e[2], vt = e[3], m = e[4];
    Motor mot = motores(voo, fase, r - c.raio, c, u);
    Arrasto arr = arrasto(voo, fase, e, c);
    double ang = inclinacao_nariz(voo, t, e, c, ramo);
    return {
        vr,
        vt / r,
        vt * vt / r - c.mu / (r * r) + (mot.empuxo * std::sin(ang) + arr.radial) / m,
        -vr * vt / r + (mot.empuxo * std::cos(ang) + arr.tangencial) / m,
        -mot.consumo,
    };
}

// devolve y + h * k (o que no Python era a "list comprehension" com zip)
Estado somar_passo(const Estado& y, double h, const Estado& k) {
    Estado s;
    for (int i = 0; i < 5; ++i) s[i] = y[i] + h * k[i];
    return s;
}

// o trecho da guiagem é o do começo do passo (ramo = t)
Estado rk4(const Voo& voo, double t, const Estado& y, double dt, int fase, const Constantes& c,
           double u) {
    Estado k1 = derivadas(voo, t, y, fase, c, u, t);
    Estado k2 = derivadas(voo, t + dt / 2, somar_passo(y, dt / 2, k1), fase, c, u, t);
    Estado k3 = derivadas(voo, t + dt / 2, somar_passo(y, dt / 2, k2), fase, c, u, t);
    Estado k4 = derivadas(voo, t + dt, somar_passo(y, dt, k3), fase, c, u, t);
    Estado novo;
    for (int i = 0; i < 5; ++i)
        novo[i] = y[i] + dt / 6 * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]);
    return novo;
}

// =============================================================================
// 5. Registro dos dados
// =============================================================================
const int COLUNAS = 12;     // t, h, v, g, twr, q, m, x, vr, vt, fase, pot

// "linha" é um ponteiro: o endereço onde escrever os 11 números deste instante
void registrar(const Voo& voo, double* linha, double t, const Estado& y, int fase,
               const Constantes& c) {
    double r = y[0], theta = y[1], vr = y[2], vt = y[3], m = y[4];
    double u = potencia(voo, fase, t, y, c);
    Motor mot = motores(voo, fase, r - c.raio, c, u);
    Arrasto arr = arrasto(voo, fase, y, c);
    double ang = inclinacao_nariz(voo, t, y, c, t);
    double sentida = std::hypot(mot.empuxo * std::sin(ang) + arr.radial,
                                mot.empuxo * std::cos(ang) + arr.tangencial);
    linha[0] = t;
    linha[1] = (r - c.raio) / 1000;
    linha[2] = std::hypot(vr, vt - c.omega_local * r);
    linha[3] = sentida / m / c.g0;
    linha[4] = mot.empuxo / (m * c.mu / (r * r));
    linha[5] = arr.q / 1000;
    linha[6] = m / 1000;
    linha[7] = (theta - c.omega_local * t) * c.raio / 1000;
    linha[8] = vr;                          // para o balanço de delta-v
    linha[9] = vt;
    linha[10] = fase;
    linha[11] = u;
}

// o Python pergunta isto para saber se a biblioteca compilada está em dia
extern "C" int colunas() { return COLUNAS; }
extern "C" int versao() { return 8; }   // muda quando a física muda

// =============================================================================
// 6. A simulação (a função principal que o Python usa)
// =============================================================================
// extern "C" mantém o nome da função sem "enfeites", para o Python encontrar.
//
// O Python reserva a memória de "dados" (capacidade linhas x 11 colunas) e o
// C++ só preenche. Devolve quantas linhas escreveu, ou -1 se não couber.
extern "C" int simular(const Voo* voo_ptr, const Constantes* c_ptr, double duracao,
                       double dt, double* dados, int capacidade, Info* info) {
    const Voo& voo = *voo_ptr;          // * = "o que está nesse endereço"
    const Constantes& c = *c_ptr;

    double massa = voo.carga;
    for (int i = 0; i < voo.n_estagios; ++i)
        massa += voo.estagios[i].propelente + voo.estagios[i].estrutura;
    Estado y = {c.raio, 0.0, 0.0, c.omega_local * c.raio, massa};

    *info = {};                             // tudo zero...
    info->t_final = -1;                     // ...menos o que significa "não aconteceu"
    for (double& t_ev : info->t_evento) t_ev = -1;
    double* queima = info->queima;          // s queimados por estágio (ver physics.py)
    int fase = 1;
    const int final = voo.n_fases;          // a fase de motores desligados
    int n = 0;                              // linhas escritas

    // velocidade alvo (vis-viva)
    double rp = c.raio + voo.perigeu * 1000;
    double a_alvo = c.raio + (voo.perigeu + voo.apogeu) * 500;
    double v_alvo = std::sqrt(c.mu * (2 / rp - 1 / a_alvo));

    // queima que falta para a fase acabar e a rapidez com que ela passa
    // (ver relogio() no physics.py)
    auto relogio = [&](const Fase& f, double u, double& ritmo) {
        ritmo = 1.0;
        if (f.relogio < 0) return HUGE_VAL;     // "infinito": nunca acaba
        const Estagio& e = voo.estagios[f.relogio];
        ritmo = std::fmax(u, e.minimo);
        double ate = f.ate;
        if (fase == final - 1) ate += voo.extra_virtual / e.consumo;
        return ate - queima[f.relogio];
    };
    bool solto[MAX_ESTAGIOS] = {};
    // marca os estágios soltos no fim da fase e devolve a massa que vai embora
    auto soltar = [&](const Fase& f) {
        double total = 0.0;
        for (int i = 0; i < voo.n_estagios; ++i) {
            if (!f.solta[i]) continue;
            const Estagio& e = voo.estagios[i];
            solto[i] = true;
            total += e.propelente + e.estrutura - std::fmin(e.consumo * queima[i], e.propelente);
        }
        return total;
    };
    // registra antes e depois, descarta a massa e troca de fase
    bool estourou = false;                  // faltou memória para os dados?
    auto evento = [&](double agora, Estado& y, int proxima, double solta) {
        if (n + 2 > capacidade) estourou = true;        // nunca escrever fora
        else registrar(voo, dados + COLUNAS * n++, agora, y, fase, c);   // ANTES
        y[4] -= solta;
        fase = proxima;
        if (!estourou) registrar(voo, dados + COLUNAS * n++, agora, y, fase, c);  // DEPOIS
    };
    auto corte_final = [&](double agora, Estado& y) {
        info->t_final = agora;
        double r = y[0], vr = y[2], vt = y[3];
        double energia = (vr * vr + vt * vt) / 2 - c.mu / r;
        double a = -c.mu / (2 * energia);
        double h2 = (r * vt) * (r * vt);
        double e = std::sqrt(std::fmax(1 + 2 * energia * h2 / (c.mu * c.mu), 0.0));
        info->perigeu = (a * (1 - e) - c.raio) / 1000;
        info->apogeu = (a * (1 + e) - c.raio) / 1000;
        info->sobra = y[4] - voo.carga;
        for (int j = 0; j < voo.n_estagios; ++j)
            if (!solto[j]) info->sobra -= voo.estagios[j].estrutura;
        info->fase_corte = fase;
        for (int j = 0; j < 5; ++j) info->corte[j] = y[j];
        evento(agora, y, final, 0.0);
    };

    int passos = static_cast<int>(std::nearbyint(duracao / dt));
    for (int i = 0; i <= passos; ++i) {
        double t = i * dt;
        if (estourou || n + 1 > capacidade) return -1;   // nunca escrever fora da memória
        registrar(voo, dados + COLUNAS * n++, t, y, fase, c);      // instante atual
        if (i == passos) break;

        // --- avança de t até t + dt, parando EXATAMENTE em cada evento ---
        double agora = t, resta = dt;
        while (resta > 1e-12) {
            const Fase& f = voo.fases[fase - 1];
            if (f.corta && y[3] >= v_alvo - 1e-6) {
                corte_final(agora, y);          // já chegou na velocidade
                continue;
            }
            double u = potencia(voo, fase, agora, y, c);
            double ritmo;
            double falta = relogio(f, u, ritmo);
            // o sub-passo também para nas trocas de trecho da guiagem
            double limite = resta;
            for (double tg : {c.t_vertical, c.t_vertical + c.t_manobra, voo.t_separacao})
                if (tg - agora > 1e-12) limite = std::fmin(limite, tg - agora);
            double h = std::fmin(limite, std::fmax(falta, 0.0) / ritmo);
            bool bateu_relogio = falta / ritmo <= limite;   // o evento cai aqui
            Estado novo = h > 0 ? rk4(voo, agora, y, h, fase, c, u) : y;

            bool cruzou = f.corta && y[3] < v_alvo && v_alvo <= novo[3];
            if (cruzou) {                       // instante exato: método de Newton
                h = h * (v_alvo - y[3]) / (novo[3] - y[3]);
                for (int k = 0; k < 3; ++k) {
                    novo = rk4(voo, agora, y, h, fase, c, u);
                    double acel = derivadas(voo, agora + h, novo, fase, c, u, agora)[3];
                    h -= (novo[3] - v_alvo) / acel;
                }
                novo = rk4(voo, agora, y, h, fase, c, u);
            }

            for (int j = 0; j < voo.n_estagios; ++j)
                if (f.ligado[j]) queima[j] += std::fmax(u, voo.estagios[j].minimo) * h;
            y = novo;
            agora += h;
            resta -= h;

            if (cruzou || (bateu_relogio && fase == final - 1)) {
                corte_final(agora, y);          // chegou na velocidade ou secou
            } else if (bateu_relogio) {
                info->t_evento[fase - 1] = agora;
                evento(agora, y, fase + 1, soltar(f));
            }
        }
        if (y[0] < c.raio - 1) break;       // caiu no chão
    }
    if (estourou) return -1;
    return n;
}
