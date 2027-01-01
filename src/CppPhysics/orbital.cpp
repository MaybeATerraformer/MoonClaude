// Propagador do MOONCraude: a nave sob a gravidade da Terra E da Lua ao mesmo tempo.
//
// Sistema centrado na Terra, sem girar. A Lua anda em circulo:
//     angulo(t) = theta0 + w*t
//
// Compilar (na pasta do projeto):
//     g++ -std=c++17 -O2 -shared -fPIC CppPhysics/orbital.cpp -o CppPhysics/liborbital.so
#include <algorithm>
#include <cmath>

struct Estado { double x, y, vx, vy; };
struct Sistema { double muT, muL, D, w, raioL, theta0; };

// derivada do estado: (velocidade, aceleracao)
static Estado derivada(const Sistema& s, double t, const Estado& e) {
    double ang = s.theta0 + s.w * t;
    double lx = s.D * std::cos(ang), ly = s.D * std::sin(ang);
    double r = std::hypot(e.x, e.y);
    double dx = e.x - lx, dy = e.y - ly;
    double d = std::hypot(dx, dy);
    double kt = s.muT / (r * r * r), kl = s.muL / (d * d * d);
    // o ultimo termo: a Terra tambem e puxada pela Lua, e a origem esta nela
    double ki = s.muL / (s.D * s.D * s.D);
    return {e.vx, e.vy,
            -kt * e.x - kl * dx - ki * lx,
            -kt * e.y - kl * dy - ki * ly};
}

// e + h * (a soma ponderada das derivadas k)
static Estado combina(const Estado& e, double h, const Estado* k, const double* c, int n) {
    Estado r = e;
    for (int i = 0; i < n; i++) {
        r.x += h * c[i] * k[i].x;   r.y += h * c[i] * k[i].y;
        r.vx += h * c[i] * k[i].vx; r.vy += h * c[i] * k[i].vy;
    }
    return r;
}

// Um passo de Dormand-Prince (Runge-Kutta 4/5). 'erro' diz se o passo foi bom.
static Estado passo(const Sistema& s, double t, const Estado& e, double h, double& erro) {
    static const double c[7] = {0, 1.0/5, 3.0/10, 4.0/5, 8.0/9, 1, 1};
    static const double a[7][6] = {
        {0},
        {1.0/5},
        {3.0/40, 9.0/40},
        {44.0/45, -56.0/15, 32.0/9},
        {19372.0/6561, -25360.0/2187, 64448.0/6561, -212.0/729},
        {9017.0/3168, -355.0/33, 46732.0/5247, 49.0/176, -5103.0/18656},
        {35.0/384, 0, 500.0/1113, 125.0/192, -2187.0/6784, 11.0/84}};
    // diferenca entre a solucao de ordem 5 e a de ordem 4
    static const double dif[7] = {71.0/57600, 0, -71.0/16695, 71.0/1920,
                                  -17253.0/339200, 22.0/525, -1.0/40};
    Estado k[7], novo = e;
    for (int i = 0; i < 7; i++) {
        novo = combina(e, h, k, a[i], i);
        k[i] = derivada(s, t + c[i] * h, novo);
    }
    Estado zero = {0, 0, 0, 0};
    Estado d = combina(zero, h, k, dif, 7);
    erro = std::max(std::hypot(d.x, d.y) / 0.1,         // tolerancia de 10 cm por passo
                    std::hypot(d.vx, d.vy) / 0.0001);   // e de 0,1 mm/s
    return novo;                                        // a solucao de ordem 5
}

// distancia a Lua e velocidade de afastamento (negativa = chegando)
static void ate_a_lua(const Sistema& s, double t, const Estado& e, double& d, double& vr) {
    double ang = s.theta0 + s.w * t;
    double dx = e.x - s.D * std::cos(ang), dy = e.y - s.D * std::sin(ang);
    double vx = e.vx + s.D * s.w * std::sin(ang), vy = e.vy - s.D * s.w * std::cos(ang);
    d = std::hypot(dx, dy);
    vr = (dx * vx + dy * vy) / d;
}

extern "C" {

int versao_orbital() { return 1; }

// ini = {x, y, vx, vy}; sis = {muT, muL, D, w, raioL, theta0}
// saida recebe linhas [t, x, y, vx, vy]. Devolve o numero de linhas.
// parar = 1: para no ponto mais perto da Lua (ou se for bater nela).
int propagar(const double* ini, double t, double t_fim, const double* sis,
             int parar, double* saida, int max_linhas) {
    Sistema s = {sis[0], sis[1], sis[2], sis[3], sis[4], sis[5]};
    Estado e = {ini[0], ini[1], ini[2], ini[3]};
    double h = 10.0, d, vr, erro;
    int n = 0;
    auto grava = [&]() {
        double* l = saida + 5 * n++;
        l[0] = t; l[1] = e.x; l[2] = e.y; l[3] = e.vx; l[4] = e.vy;
    };
    grava();
    while (t < t_fim && n < max_linhas) {
        double usado = std::min(h, t_fim - t);
        Estado novo = passo(s, t, e, usado, erro);
        // passo adaptativo: longe de tudo anda muito, perto anda pouco
        double fator = std::clamp(0.9 * std::pow(erro + 1e-12, -0.2), 0.2, 4.0);
        h = std::min(usado * fator, 1800.0);            // no maximo meia hora
        if (erro > 1.0 && usado > 1e-3) continue;       // ruim: refaz menor

        double vr_antes;
        ate_a_lua(s, t, e, d, vr_antes);
        ate_a_lua(s, t + usado, novo, d, vr);
        if (parar && d < 0.2 * s.D && vr_antes < 0 && vr >= 0) {
            // passou do ponto mais baixo: acha o instante exato por bissecao
            double a = 0, b = usado;
            for (int i = 0; i < 40; i++) {
                double m = (a + b) / 2;
                Estado meio = passo(s, t, e, m, erro);
                ate_a_lua(s, t + m, meio, d, vr);
                (vr < 0 ? a : b) = m;
            }
            e = passo(s, t, e, a, erro);
            t += a;
            grava();
            break;
        }
        t += usado;
        e = novo;
        grava();
        if (parar && d < 0.8 * s.raioL) break;          // rumo a uma batida
    }
    return n;
}

}  // extern "C"
