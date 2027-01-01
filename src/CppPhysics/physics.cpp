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

struct Voo {
    Estagio nucleo, superior, booster;
    int tem_booster;     // 1 = sim, 0 = não (C++ não tem "None")
    double area, carga, perigeu, apogeu, t_separacao;
    double angulo_manobra, guia_a, guia_b, extra_virtual;
    double limite_g, q_reduz, pot_maxq;
};

struct Constantes {      // vêm do physics.py (que pega da PySpace)
    double g0, mu, raio, omega_local, cd, t_vertical, t_manobra;
};

struct Info {            // o resumo do voo
    double t_separacao;  // instantes dos eventos; -1 = não aconteceu
    double t_nucleo;
    double t_final;
    double perigeu, apogeu, sobra;
    double corte[5];     // estado no corte final
    double queima_nucleo;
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

struct Ar { double p, rho; };   // para devolver duas coisas de uma vez

Ar atmosfera(double h, const Constantes& c) {
    // "const Constantes&" = recebe o original (sem copiar) e promete não mexer
    if (h > 84852) return {0.0, 0.0};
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

    if (fase == 1) { somar(voo.booster); somar(voo.nucleo); }
    else if (fase == 2) somar(voo.nucleo);
    else if (fase == 3) somar(voo.superior);
    return total;                            // fase 4: tudo zero
}

double inclinacao_nariz(const Voo& voo, double t, const Estado& e, const Constantes& c) {
    double r = e[0], vr = e[2], vt = e[3];

    if (t < c.t_vertical)                                   // sobe reto
        return PI / 2;
    if (t < c.t_vertical + c.t_manobra) {                   // inclina aos poucos
        double fracao = (t - c.t_vertical) / c.t_manobra;
        return (90 - voo.angulo_manobra * fracao) * (PI / 180.0);   // graus -> rad
    }
    if (t < voo.t_separacao)                                // curva gravitacional
        return std::atan2(vr, vt - c.omega_local * r);
    return std::atan(voo.guia_a + voo.guia_b * (t - voo.t_separacao));  // tangente linear
}

struct Arrasto { double radial, tangencial, q; };

Arrasto arrasto(const Voo& voo, const Estado& e, const Constantes& c) {
    double r = e[0], vr = e[2], vt = e[3];
    double rho = atmosfera(r - c.raio, c).rho;
    double ur = vr, ut = vt - c.omega_local * r;     // velocidade em relação ao ar
    double v = std::hypot(ur, ut);
    double k = 0.5 * rho * c.cd * voo.area * v;
    return {-k * ur, -k * ut, 0.5 * rho * v * v};
}

// quanto os motores devem entregar agora (ver potencia() no physics.py)
double potencia(const Voo& voo, int fase, double t, const Estado& y, const Constantes& c) {
    if (fase == 4 || (voo.limite_g <= 0 && voo.q_reduz <= 0)) return 1.0;
    double r = y[0], m = y[4];
    Arrasto arr = arrasto(voo, y, c);
    double u = 1.0;
    if (voo.q_reduz > 0) {                        // entra aos poucos, sem "piscar"
        double entrada = std::fmin(std::fmax((arr.q / 1000 / voo.q_reduz - 0.9) / 0.1, 0.0), 1.0);
        u = 1 - (1 - voo.pot_maxq) * entrada;
    }
    if (voo.limite_g <= 0) return u;

    double ang = inclinacao_nariz(voo, t, y, c);
    double nd = std::sin(ang) * arr.radial + std::cos(ang) * arr.tangencial;
    double am = voo.limite_g * c.g0 * m;
    double disc = nd * nd - (arr.radial * arr.radial + arr.tangencial * arr.tangencial) + am * am;
    double teto = -nd + std::sqrt(std::fmax(disc, 0.0));

    const Estagio* lig[2];
    int n = 0;
    if (fase == 1) { lig[n++] = &voo.booster; lig[n++] = &voo.nucleo; }
    else if (fase == 2) lig[n++] = &voo.nucleo;
    else lig[n++] = &voo.superior;

    double p = atmosfera(r - c.raio, c).p;
    double cheio[2], soma = 0.0;
    for (int i = 0; i < n; ++i) {
        cheio[i] = lig[i]->emp_vac - (lig[i]->emp_vac - lig[i]->emp_nm) * p / 101325;
        soma += cheio[i] * std::fmax(u, lig[i]->minimo);
    }
    if (soma <= teto) return u;

    bool preso[2] = {false, false};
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
                 double u) {
    double r = e[0], vr = e[2], vt = e[3], m = e[4];
    Motor mot = motores(voo, fase, r - c.raio, c, u);
    Arrasto arr = arrasto(voo, e, c);
    double ang = inclinacao_nariz(voo, t, e, c);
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

Estado rk4(const Voo& voo, double t, const Estado& y, double dt, int fase, const Constantes& c,
           double u) {
    Estado k1 = derivadas(voo, t, y, fase, c, u);
    Estado k2 = derivadas(voo, t + dt / 2, somar_passo(y, dt / 2, k1), fase, c, u);
    Estado k3 = derivadas(voo, t + dt / 2, somar_passo(y, dt / 2, k2), fase, c, u);
    Estado k4 = derivadas(voo, t + dt, somar_passo(y, dt, k3), fase, c, u);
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
    Arrasto arr = arrasto(voo, y, c);
    double ang = inclinacao_nariz(voo, t, y, c);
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
extern "C" int versao() { return 4; }   // muda quando a física muda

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

    double massa = voo.nucleo.propelente + voo.nucleo.estrutura
                 + voo.superior.propelente + voo.superior.estrutura + voo.carga;
    if (voo.tem_booster) massa += voo.booster.propelente + voo.booster.estrutura;
    Estado y = {c.raio, 0.0, 0.0, c.omega_local * c.raio, massa};

    *info = {-1, -1, -1, 0, 0, 0, {0, 0, 0, 0, 0}, 0};
    double atraso_b = 0, atraso_n = 0, atraso_s = 0;   // ver physics.py
    int fase = voo.tem_booster ? 1 : 2;     // condição ? se_sim : se_não
    int n = 0;                              // linhas escritas

    double fim_nucleo = voo.nucleo.propelente / voo.nucleo.consumo;
    double fim_superior = fim_nucleo
        + (voo.superior.propelente + voo.extra_virtual) / voo.superior.consumo;

    // velocidade alvo (vis-viva)
    double rp = c.raio + voo.perigeu * 1000;
    double a_alvo = c.raio + (voo.perigeu + voo.apogeu) * 500;
    double v_alvo = std::sqrt(c.mu * (2 / rp - 1 / a_alvo));

    int passos = static_cast<int>(std::nearbyint(duracao / dt));
    for (int i = 0; i <= passos; ++i) {
        double t = i * dt;
        if (n + 2 > capacidade) return -1;   // nunca escrever fora da memória

        // --- 1) aconteceu algum evento? ---
        int proxima = fase;
        double solta = 0.0;
        if (fase == 1 && t - atraso_b >= voo.t_separacao - 1e-9) {
            proxima = 2;
            info->t_separacao = t;          // "->" é o "." para ponteiros
            double queima = voo.booster.propelente / voo.booster.consumo;
            solta = voo.booster.propelente + voo.booster.estrutura
                    - voo.booster.consumo * std::fmin(t - atraso_b, queima);
        } else if (fase == 2 && t - atraso_n >= fim_nucleo) {
            proxima = 3;
            info->t_nucleo = t;
            solta = voo.nucleo.estrutura;
        } else if (((fase == 2 || fase == 3) && y[3] >= v_alvo - 1e-6)
                   || (fase == 3 && t - atraso_n - atraso_s >= fim_superior)) {
            proxima = 4;
            info->t_final = t;
            // órbita que o foguete ficou
            double r = y[0], vr = y[2], vt = y[3];
            double energia = (vr * vr + vt * vt) / 2 - c.mu / r;
            double a = -c.mu / (2 * energia);
            double h2 = (r * vt) * (r * vt);
            double e = std::sqrt(std::fmax(1 + 2 * energia * h2 / (c.mu * c.mu), 0.0));
            info->perigeu = (a * (1 - e) - c.raio) / 1000;
            info->apogeu = (a * (1 + e) - c.raio) / 1000;
            info->sobra = y[4] - voo.carga - voo.superior.estrutura;
            if (fase == 2) info->sobra -= voo.nucleo.estrutura;   // núcleo ainda preso
            for (int j = 0; j < 5; ++j) info->corte[j] = y[j];
        }

        if (proxima != fase) {
            registrar(voo, dados + COLUNAS * n++, t, y, fase, c);   // instante ANTES
            y[4] -= solta;
            fase = proxima;
        }

        // --- 2) anota o instante atual ---
        registrar(voo, dados + COLUNAS * n++, t, y, fase, c);

        // --- 3) avança um passo ---
        if (i < passos) {
            Estado antes = y;               // em C++ isto já é uma cópia
            double u = potencia(voo, fase, t, y, c);
            y = rk4(voo, t, y, dt, fase, c, u);
            if (fase == 1) atraso_b += (1 - std::fmax(u, voo.booster.minimo)) * dt;
            if (fase == 1 || fase == 2) atraso_n += (1 - std::fmax(u, voo.nucleo.minimo)) * dt;
            if (fase == 3) atraso_s += (1 - std::fmax(u, voo.superior.minimo)) * dt;
            if ((fase == 2 || fase == 3) && antes[3] < v_alvo && v_alvo < y[3]) {   // ponto exato
                double f = (v_alvo - antes[3]) / (y[3] - antes[3]);
                for (int j = 0; j < 5; ++j) y[j] = antes[j] + f * (y[j] - antes[j]);
            }
        }
        if (y[0] < c.raio - 1) break;       // caiu no chão
    }
    info->queima_nucleo = (info->t_final >= 0 ? info->t_final : 0) - atraso_n;
    return n;
}
