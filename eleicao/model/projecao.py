"""Modelo de projeção ao vivo do 2º turno (PT x PL), atualizado a cada nova leva de urnas.

Ideia central
-------------
Para cada município i, o resultado final é  (votos já apurados) + (votos que faltam).
O que falta é previsto por dois componentes, ambos em "desvio em relação ao 1º turno":

  fatia:          logit(fatia PT na parte não apurada) = L1_i + t_i
  comparecimento: log(votos válidos por eleitor na parte não apurada) = lr1_i + t'_i

Cada componente segue um modelo hierárquico (município → UF → região → nacional):

  delta_i = X_i·beta + u_regiao + u_UF + eps_i,      eps_i ~ N(0, A + B/w_i)

estimado ao vivo com os municípios já apurados. Municípios PARCIALMENTE apurados entram com a
incerteza correta de "amostra sem reposição" (o TSE não informa quais seções chegaram). Usamos a
ordem de chegada das mesmas seções no 1º turno para prever QUAIS chegaram (Dp) e o viés residual
de ordem (centro antes da periferia), ambos calibrados na apuração real de 2022 e reestimados ao vivo:

  observado:   y_i = delta_i + D_i,   D_i = gamma·Dp_i + lam·(1-f)·S_i + e_i,
                                       e_i ~ N(0, (1-f)·S_i²·(kappa/n + c/(f·Z_i + 1)))
  falta:       t_i = delta_i - rho_i·D_i,   rho_i = f/(1-f)      (a média do município é fixa)

O condicionamento gaussiano de t_i em y_i é exato e fechado. A incerteza dos parâmetros globais
(beta, efeitos de UF/região, gamma, lam) é propagada por Monte Carlo com distribuição t multivariada,
somada a erros sistemáticos nacional e por UF, maiores no começo da noite (pouca amostra, pouco
representativa). Tudo vetorizado em numpy: ~0,5 s por atualização.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np

from eleicao.config import DATA_PROC
from eleicao.model.base import Base


def expit(x):
    return 0.5 * (1.0 + np.tanh(0.5 * x))


@dataclass
class Obs:
    """Estado municipal ao vivo, alinhado ao índice da Base."""

    N_tot: np.ndarray   # seções totais
    n_rep: np.ndarray   # seções totalizadas
    E_tot: np.ndarray   # eleitorado total
    e_rep: np.ndarray   # eleitorado das seções totalizadas
    c_rep: np.ndarray   # comparecimento nas seções totalizadas
    v13: np.ndarray
    v22: np.ndarray
    vb: np.ndarray
    vn: np.ndarray

    @classmethod
    def vazio(cls, M: int) -> "Obs":
        z = lambda: np.zeros(M)  # noqa: E731
        return cls(z(), z(), z(), z(), z(), z(), z(), z(), z())


@dataclass
class Desvio:
    """Parâmetros do desvio das seções já apuradas em relação ao município inteiro.

    Medido em 2018 e 2022: depois de usar a ordem do 1º turno, o viés residual é ~0 em todas as faixas
    de tamanho, e a ordem prevê menos nas cidades muito grandes (peso 0,3–0,4 contra 0,5–0,7).
    """

    gamma0: float    # peso do perfil previsto pela ordem do 1º turno (prior; reestimado ao vivo)
    gamma_sd: float
    gamma_grande0: float  # idem para cidades com 1.500+ seções
    gamma_grande_sd: float
    lam0: float      # viés residual de ordem (prior; reestimado ao vivo)
    lam_sd: float
    kappa: float     # inflação da variância amostral (ordem não aleatória)
    c: float         # conglomerado: zonas chegam em blocos -> c / (f·nº de zonas + 1)


def _calibracao() -> dict:
    try:
        return json.loads((DATA_PROC / "calibracao_ordem.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def desvio_padrao(com_ordem: bool, componente: str, folga: float = 1.2) -> Desvio:
    """Parâmetros calibrados em 2022 (com folga de variância para eleições diferentes)."""
    cal = _calibracao()
    if com_ordem:
        k = cal.get(f"{componente}_ordem")
        # Pesos da ordem praticamente fixos nos valores medidos (2018 e 2022, por faixa de tamanho):
        # estimá-los ao vivo os faz absorver diferenças entre cidades grandes e pequenas (falso sinal).
        if k:
            return Desvio(min(k["beta"], 0.55), 0.05, 0.30, 0.05, 0.0, 0.02, folga * k["kappa"], folga * k["c"])
        return Desvio(0.50, 0.05, 0.30, 0.05, 0.0, 0.02, 2.2, 0.055)
    # Sem a ordem do 1º turno: só o viés médio de ordem e variância maior
    k = cal.get(componente)
    lam = 0.5 * k["lam"] if k else -0.10
    return Desvio(0.0, 1e-6, 0.0, 1e-6, lam, 0.12, 3.5, 0.09)


@dataclass
class Hiper:
    desvio_fatia: Desvio | None = None      # None = escolhe pela disponibilidade da ordem do 1º turno
    desvio_comp: Desvio | None = None
    A0_fatia: float = 0.002
    B0_fatia: float = 10.0
    A0_comp: float = 0.002
    B0_comp: float = 10.0
    n_prior_var: float = 50.0
    tau_uf0: float = 0.05
    tau_reg0: float = 0.03
    nu_tau: float = 4.0
    sigma_sys: float = 0.010       # erro sistemático nacional (logit) na parte não apurada
    sigma_sys_comp: float = 0.010
    sigma_sys_uf: float = 0.015    # erro sistemático por UF (independente entre UFs)
    sigma_sys_uf_comp: float = 0.015
    sigma_inicio: float = 0.003    # cautela extra no começo: sigma_inicio / sqrt(fração apurada)
    tau_zz: float = 0.30           # exterior: efeito próprio, não informa o país
    tau_reg_ex: float = 0.01
    nu_t: float = 5.0
    draws: int = 4000
    lote: int = 500
    huber: float = 3.5


def _prior_sd(nomes: list) -> np.ndarray:
    sd = []
    for n in nomes:
        if n == "intercepto":
            sd.append(0.3)
        elif n.startswith("Q_"):
            sd.append(2.0)
        elif n in ("Qtot*L1", "Qtot"):
            sd.append(1.0)
        elif n.startswith("L") and n.endswith("-L1"):
            sd.append(0.5)
        elif n == "L1":
            sd.append(0.3)
        else:  # logN
            sd.append(0.1)
    return np.array(sd)


@dataclass
class Ajuste:
    theta: np.ndarray
    cov: np.ndarray
    p: int
    R: int
    G: int
    A: float
    B: float
    tau_reg: float
    tau_uf: float
    n: int
    nomes: list

    @property
    def i_gamma(self) -> int:
        return self.p

    @property
    def i_gamma_grande(self) -> int:
        return self.p + 1

    @property
    def i_bias(self) -> int:
        return self.p + 2

    def se(self) -> np.ndarray:
        return np.sqrt(np.diag(self.cov))


NB = 3  # colunas de desvio: [Dp em cidades < 1.500 seções (gamma), Dp nas maiores (gamma_grande), (1-f)·S (lam)]
GRANDE = 1500


def ajustar(y, X, Bd, VD, w, g_reg, g_uf, R, G, nomes, dv: Desvio, A0, B0, hp: Hiper,
            uf_fixo: dict | None = None, reg_fixo: dict | None = None) -> Ajuste:
    """Regressão hierárquica bayesiana (efeitos aleatórios de região e UF) com EM para as variâncias.

    Bd: (n, 3) regressores do desvio das seções apuradas (zero em municípios completos).
    uf_fixo/reg_fixo: grupos com desvio-padrão a priori fixo (ex.: exterior, que não deve
    contaminar a estimativa nacional nos primeiros minutos, quando só ele chegou).
    """
    uf_fixo, reg_fixo = uf_fixo or {}, reg_fixo or {}
    n, p = X.shape
    P = p + NB + R + G
    Z = np.zeros((n, P))
    Z[:, :p] = X
    Z[:, p:p + NB] = Bd
    if n:
        Z[np.arange(n), p + NB + g_reg] = 1.0
        Z[np.arange(n), p + NB + R + g_uf] = 1.0
    m0 = np.zeros(P)
    m0[p], m0[p + 1], m0[p + 2] = dv.gamma0, dv.gamma_grande0, dv.lam0
    psd = _prior_sd(nomes)
    livres_r = np.array([r not in reg_fixo for r in range(R)], dtype=bool)
    livres_g = np.array([g not in uf_fixo for g in range(G)], dtype=bool)
    fix_r = np.array([reg_fixo.get(r, 0.0) for r in range(R)]) ** 2
    fix_g = np.array([uf_fixo.get(g, 0.0) for g in range(G)]) ** 2

    def _prior_var(tr2, tu2):
        return np.concatenate([psd**2, [dv.gamma_sd**2, dv.gamma_grande_sd**2, dv.lam_sd**2], np.where(livres_r, tr2, fix_r),
                               np.where(livres_g, tu2, fix_g)])

    A, B = A0, B0
    tr2, tu2 = hp.tau_reg0**2, hp.tau_uf0**2
    infl = np.ones(n)
    th, C = m0.copy(), np.diag(_prior_var(tr2, tu2))
    completo = VD <= 0
    wq = np.quantile(w, np.linspace(0.05, 0.95, 10)) if n else np.array([1e3, 1e4, 1e5])
    xp = 1.0 / wq
    ep = A0 + B0 * xp
    wp = np.full(len(wq), hp.n_prior_var / len(wq)) / ep**2
    o = p + NB
    for _ in range(8 if n else 0):
        prec0 = 1.0 / _prior_var(tr2, tu2)
        var0 = A + B / w + VD
        Wt = 1.0 / (var0 * infl)
        ZW = Z * Wt[:, None]
        C = np.linalg.inv(ZW.T @ Z + np.diag(prec0))
        C = 0.5 * (C + C.T)
        th = C @ (ZW.T @ y + prec0 * m0)
        r = y - Z @ th
        h = np.einsum("ij,jk,ik->i", Z, C, Z)
        infl = np.maximum(1.0, (np.abs(r / np.sqrt(var0)) / hp.huber) ** 2)
        Cd = np.diag(C)
        ur, ug = th[o:o + R], th[o + R:]
        cr, cg = Cd[o:o + R], Cd[o + R:]
        tr2 = (np.sum((ur**2 + cr)[livres_r]) + hp.nu_tau * hp.tau_reg0**2) / (livres_r.sum() + hp.nu_tau)
        tu2 = (np.sum((ug**2 + cg)[livres_g]) + hp.nu_tau * hp.tau_uf0**2) / (livres_g.sum() + hp.nu_tau)
        # Curva de variância idiossincrática A + B/w: só municípios 100% apurados (sem ruído amostral),
        # pesos fixos pela curva a priori (evita o colapso para zero) + pseudo-observações a priori.
        e = (r**2 + h)[completo]
        x1 = 1.0 / w[completo]
        ww = 1.0 / ((A0 + B0 * x1) ** 2 * infl[completo])
        Xv = np.concatenate([np.column_stack([np.ones(len(x1)), x1]), np.column_stack([np.ones(len(wq)), xp])])
        ev = np.concatenate([e, ep])
        wv = np.concatenate([ww, wp])
        coef = np.linalg.solve((Xv * wv[:, None]).T @ Xv, (Xv * wv[:, None]).T @ ev)
        A, B = max(coef[0], 0.1 * A0), max(coef[1], 0.1 * B0)
    return Ajuste(th, C, p, R, G, A, B, float(np.sqrt(tr2)), float(np.sqrt(tu2)), n, nomes)


def _design_completo(X, g_reg, g_uf, R, G) -> np.ndarray:
    """Design de todos os municípios SEM as colunas de desvio (tratadas à parte na simulação)."""
    M, p = X.shape
    Z = np.zeros((M, p + NB + R + G))
    Z[:, :p] = X
    Z[np.arange(M), p + NB + g_reg] = 1.0
    Z[np.arange(M), p + NB + R + g_uf] = 1.0
    return Z


def _sorteia_theta(fit: Ajuste, B: int, nu: float, rng) -> np.ndarray:
    L = np.linalg.cholesky(fit.cov + 1e-12 * np.eye(len(fit.theta)))
    z = rng.standard_normal((B, len(fit.theta)))
    escala = np.sqrt(nu / rng.chisquare(nu, size=B))[:, None]
    return fit.theta[None, :] + (z @ L.T) * escala


@dataclass
class Projecao:
    p_vitoria_pt: float
    fatia_pt: dict            # média e quantis da fatia PT nos válidos
    margem_votos: dict        # PT - PL em votos
    votos_pt: float
    votos_pl: float
    uf: list                  # por UF
    mun_media: np.ndarray     # fatia final projetada por município
    mun_dp: np.ndarray
    mun_votos_pt: np.ndarray
    mun_votos_pl: np.ndarray
    ajuste_fatia: Ajuste
    ajuste_comp: Ajuste
    diag: dict
    falta: dict = field(default_factory=dict)  # votos que faltam e fatia PT projetada neles
    regiao: list = field(default_factory=list)  # projeção por região (das mesmas simulações)


def projetar(base: Base, obs: Obs, hp: Hiper | None = None, seed: int = 2026) -> Projecao:
    hp = hp or Hiper()
    rng = np.random.default_rng(seed)
    M, R, G = base.M, len(base.regs), len(base.ufs)
    com_ordem = base.ordem is not None
    dv_f = hp.desvio_fatia or desvio_padrao(com_ordem, "fatia")
    dv_c = hp.desvio_comp or desvio_padrao(com_ordem, "comparecimento")

    E = np.where(obs.E_tot >= 0.9 * base.E1, obs.E_tot, np.maximum(base.E1, obs.E_tot))
    completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot)
    v2 = obs.v13 + obs.v22
    rep = (obs.n_rep > 0) & (v2 > 0)
    f = np.clip(np.where(E > 0, obs.e_rep / np.maximum(E, 1), 0.0), 0.0, 1.0)
    f = np.where(completo, 1.0, np.minimum(f, 0.999))
    parcial = rep & ~completo
    Eu = np.where(completo, 0.0, np.maximum(E - obs.e_rep, 0.0))
    w_exp = np.maximum(np.exp(base.lr1) * E, 50.0)
    n_eff = np.maximum(obs.n_rep * base.neff, 1.0)
    rho = np.where(parcial, f / (1.0 - f), 0.0)
    uf_fixo = {base.ufs.index("zz"): hp.tau_zz} if "zz" in base.ufs else {}
    reg_fixo = {base.regs.index("EX"): hp.tau_reg_ex} if "EX" in base.regs else {}

    # Perfil previsto das seções já apuradas (ordem de chegada do 1º turno)
    Dp_f, Dp_c = np.zeros(M), np.zeros(M)
    if com_ordem:
        o = base.ordem
        k = np.where(obs.N_tot > 0, obs.n_rep / np.maximum(obs.N_tot, 1), 0.0) * o.n
        Lk, lrk = o.perfil(np.maximum(k, 1))
        Lt, lrt = o.total()
        Dp_f = np.where(parcial & (o.n > 0), Lk - Lt, 0.0)
        Dp_c = np.where(parcial & (o.n > 0), lrk - lrt, 0.0)

    # Covariáveis da parte apurada (R) e da que falta (U): dentro de uma cidade, o centro tem outro
    # perfil de 3ª via que a periferia, então migra diferente no 2º turno. Sem a ordem, R = U = município.
    Xs_R, Xs_U, Xt_R, Xt_U = base.Xs.copy(), base.Xs.copy(), base.Xt.copy(), base.Xt.copy()
    if com_ordem:
        pr = o.partes(np.maximum(k, 1))
        mm = parcial & (o.n > 0) & (pr["val_U"] > 0) & (pr["val_R"] > 0)
        c1 = base.cen[base.eleicao.base_1t]
        q_i = np.clip(1 - (c1["pt"] + c1["dir"]) / np.maximum(c1["val"], 1), 1e-6, 1)
        for X_R, X_U, nomes in ((Xs_R, Xs_U, base.xs_nomes), (Xt_R, Xt_U, base.xt_nomes)):
            for j, nm in enumerate(nomes):
                if nm.startswith("Q_"):
                    X_R[mm, j] *= (pr["Q_R"] / q_i)[mm]
                    X_U[mm, j] *= (pr["Q_U"] / q_i)[mm]
                elif nm == "Qtot*L1":
                    X_R[mm, j] = (pr["Q_R"] * pr["L_R"])[mm]
                    X_U[mm, j] = (pr["Q_U"] * pr["L_U"])[mm]
                elif nm == "Qtot":
                    X_R[mm, j] = pr["Q_R"][mm]
                    X_U[mm, j] = pr["Q_U"][mm]
                elif nm == "L1":
                    X_R[mm, j] = pr["L_R"][mm]
                    X_U[mm, j] = pr["L_U"][mm]

    # Cautela extra no começo da noite: o que chegou primeiro é pouco representativo
    cobertura = float(v2.sum() / max((np.exp(base.lr1) * E).sum(), 1.0))
    s_inicio = hp.sigma_inicio / np.sqrt(cobertura + 1e-3)

    comps = {}
    for nome, y_obs, S2, X_R, X_U, dv, A0, B0, nomes, Dp in (
        ("fatia", np.log((obs.v13 + 0.5) / (obs.v22 + 0.5)) - base.L1, base.S2, Xs_R, Xs_U, dv_f,
         hp.A0_fatia, hp.B0_fatia, base.xs_nomes, Dp_f),
        ("comp", np.log((v2 + 0.5) / np.maximum(obs.e_rep, 1.0)) - base.lr1, base.S2t, Xt_R, Xt_U, dv_c,
         hp.A0_comp, hp.B0_comp, base.xt_nomes, Dp_c),
    ):
        VD = np.where(parcial, (1 - f) * S2 * (dv.kappa / n_eff + dv.c / (f * base.nz + 1)), 0.0)
        grande = obs.N_tot >= GRANDE
        Bd = np.column_stack([np.where(grande, 0.0, Dp), np.where(grande, Dp, 0.0),
                              np.where(parcial, (1 - f) * np.sqrt(S2), 0.0)])
        fit = ajustar(y_obs[rep], X_R[rep], Bd[rep], VD[rep], w_exp[rep], base.g_reg[rep], base.g_uf[rep],
                      R, G, nomes, dv, A0, B0, hp, uf_fixo=uf_fixo, reg_fixo=reg_fixo)
        s2 = fit.A + fit.B / w_exp
        g = np.where(parcial, (s2 - rho * VD) / (s2 + VD), 0.0)
        Vc = np.where(parcial, (1 + rho) ** 2 * s2 * VD / (s2 + VD), s2)
        comps[nome] = dict(y=np.where(rep, y_obs, 0.0), Bd=Bd, g=g, Vc=Vc, fit=fit,
                           ZR=_design_completo(X_R, base.g_reg, base.g_uf, R, G),
                           ZU=_design_completo(X_U, base.g_reg, base.g_uf, R, G))

    U = np.flatnonzero(Eu > 0)
    G1 = np.zeros((len(U), G))
    G1[np.arange(len(U)), base.g_uf[U]] = 1.0
    O13, O22 = obs.v13.sum(), obs.v22.sum()
    uf13_obs = np.bincount(base.g_uf, obs.v13, G)
    uf22_obs = np.bincount(base.g_uf, obs.v22, G)

    F13, F22, UF13, UF22 = [], [], [], []
    s_sum = np.zeros(len(U))
    s_sq = np.zeros(len(U))
    u13_sum = np.zeros(len(U))
    u22_sum = np.zeros(len(U))
    n_draws = 0
    while n_draws < hp.draws:
        Bn = min(hp.lote, hp.draws - n_draws)
        res = {}
        for nome, sig_sys, sig_uf in (("fatia", hp.sigma_sys, hp.sigma_sys_uf),
                                      ("comp", hp.sigma_sys_comp, hp.sigma_sys_uf_comp)):
            c = comps[nome]
            fit = c["fit"]
            TH = _sorteia_theta(fit, Bn, hp.nu_t, rng)
            if len(U) == 0:
                res[nome] = np.zeros((Bn, 0))
                continue
            sis = np.sqrt(sig_sys**2 + (s_inicio if nome == "fatia" else 0.5 * s_inicio) ** 2)
            comum = rng.normal(0.0, sis, (Bn, 1)) + rng.normal(0.0, sig_uf, (Bn, G))[:, base.g_uf[U]]
            mu_R = TH @ c["ZR"][U].T + comum   # swing esperado da parte apurada (perfil dela)
            mu_U = TH @ c["ZU"][U].T + comum   # swing esperado da parte que falta
            # desvio esperado das seções já apuradas, por sorteio: gamma·Dp + lam·(1-f)S
            vies = TH[:, fit.p:fit.p + NB] @ c["Bd"][U].T
            t = (mu_U - rho[U] * vies + c["g"][U] * (c["y"][U][None, :] - vies - mu_R)
                 + np.sqrt(c["Vc"][U]) * rng.standard_normal((Bn, len(U))))
            res[nome] = t
        T_U = Eu[U] * np.exp(base.lr1[U] + res["comp"])
        U13 = expit(base.L1[U] + res["fatia"]) * T_U
        U22 = T_U - U13
        F13.append(O13 + U13.sum(1))
        F22.append(O22 + U22.sum(1))
        UF13.append(uf13_obs + U13 @ G1)
        UF22.append(uf22_obs + U22 @ G1)
        sh = (obs.v13[U] + U13) / (v2[U] + T_U)
        s_sum += sh.sum(0)
        s_sq += (sh**2).sum(0)
        u13_sum += U13.sum(0)
        u22_sum += U22.sum(0)
        n_draws += Bn

    F13, F22 = np.concatenate(F13), np.concatenate(F22)
    UF13, UF22 = np.vstack(UF13), np.vstack(UF22)
    share = F13 / (F13 + F22)
    qs = [0.025, 0.1, 0.5, 0.9, 0.975]

    def _resumo(x):
        q = np.quantile(x, qs)
        return {"media": float(x.mean()), "dp": float(x.std()), "q025": float(q[0]), "q10": float(q[1]),
                "q50": float(q[2]), "q90": float(q[3]), "q975": float(q[4])}

    # Votos válidos que faltam e a fatia de Lula projetada neles (mesmas simulações, sem sorteio extra)
    resto = (F13 - O13) + (F22 - O22)
    falta = {"votos": float(resto.mean()), "votos_q": _resumo(resto), "apurados_pt": float(O13),
             "apurados_pl": float(O22), "fatia_pt": None, "fatia_pt_q": None}
    if resto.mean() >= 1:
        fr = (F13 - O13) / np.maximum(resto, 1)
        falta["fatia_pt"] = float(fr.mean())
        falta["fatia_pt_q"] = _resumo(fr)

    uf_out = []
    for gi, uf in enumerate(base.ufs):
        su = UF13[:, gi] / np.maximum(UF13[:, gi] + UF22[:, gi], 1)
        m = base.g_uf == gi
        uf_out.append({
            "uf": uf, "p_vitoria_pt": float(np.mean(su > 0.5)), "fatia_pt": _resumo(su),
            "votos_pt": float(UF13[:, gi].mean()), "votos_pl": float(UF22[:, gi].mean()),
            "pct_eleitorado_apurado": float(obs.e_rep[m].sum() / max(E[m].sum(), 1)),
        })

    # Regiões: soma das UFs em cada simulação (coerente com o total nacional)
    reg_out = []
    uf_reg = np.array([base.g_reg[np.flatnonzero(base.g_uf == gi)[0]] for gi in range(G)])
    for ri, reg in enumerate(base.regs):
        cols = np.flatnonzero(uf_reg == ri)
        r13, r22 = UF13[:, cols].sum(1), UF22[:, cols].sum(1)
        sr = r13 / np.maximum(r13 + r22, 1)
        m = base.g_reg == ri
        reg_out.append({
            "regiao": reg, "p_vitoria_pt": float(np.mean(sr > 0.5)), "fatia_pt": _resumo(sr),
            "votos_pt": float(r13.mean()), "votos_pl": float(r22.mean()),
            "pct_eleitorado_apurado": float(obs.e_rep[m].sum() / max(E[m].sum(), 1)),
            "pct_secoes": float(obs.n_rep[m].sum() / max(obs.N_tot[m].sum(), 1)),
        })

    mun_media = np.where(v2 > 0, obs.v13 / np.maximum(v2, 1), np.nan)
    mun_dp = np.zeros(M)
    mv13, mv22 = obs.v13.astype(float).copy(), obs.v22.astype(float).copy()
    if len(U):
        mm = s_sum / n_draws
        mun_media[U] = mm
        mun_dp[U] = np.sqrt(np.maximum(s_sq / n_draws - mm**2, 0))
        mv13[U] += u13_sum / n_draws
        mv22[U] += u22_sum / n_draws

    diag = {
        "municipios_com_dados": int(rep.sum()),
        "municipios_completos": int(completo.sum()),
        "municipios_parciais": int(parcial.sum()),
        "pct_eleitorado_apurado": float(obs.e_rep.sum() / max(E.sum(), 1)),
        "pct_secoes_apuradas": float(obs.n_rep.sum() / max(obs.N_tot.sum(), 1)),
        "cobertura_votos": cobertura,
        "sigma_inicio": float(s_inicio),
        "usa_ordem_1t": bool(com_ordem),
        "draws": int(n_draws),
    }
    return Projecao(
        p_vitoria_pt=float(np.mean(F13 > F22)), fatia_pt=_resumo(share), margem_votos=_resumo(F13 - F22),
        votos_pt=float(F13.mean()), votos_pl=float(F22.mean()), uf=uf_out, mun_media=mun_media, mun_dp=mun_dp,
        mun_votos_pt=mv13, mun_votos_pl=mv22, ajuste_fatia=comps["fatia"]["fit"], ajuste_comp=comps["comp"]["fit"],
        diag=diag, falta=falta, regiao=reg_out,
    )
