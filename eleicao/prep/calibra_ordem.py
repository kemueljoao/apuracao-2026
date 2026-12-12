"""Calibra o viés de ordem de chegada das urnas DENTRO de um município (apuração real de 2022).

Problema: ao vivo o TSE só informa o agregado do município (ex.: 37% das seções). Não sabemos
QUAIS seções chegaram. Se a ordem fosse aleatória, a média das seções apuradas diferiria da média
do município por D ~ N(0, (1-f) S²/n). Na prática, a ordem não é aleatória (o centro chega
primeiro), então medimos, na noite real de 2022:

    D = base(seções apuradas) - base(município)        [base = logit da fatia PT no 1º turno]
    E[D]   = lam * (1-f) * S
    Var[D] = (1-f) * S² * (kappa / n_eff + c * (1-f))

e o mesmo para o comparecimento (log votos válidos por eleitor).
Saída: data/proc/calibracao_ordem.json

Uso: python -m eleicao.prep.calibra_ordem
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from eleicao.config import DATA_PROC

K = ["uf", "cd_mun", "zona", "secao"]
INICIO = np.datetime64("2022-10-30T17:00:00")


def _momentos(s: pd.DataFrame, valor: np.ndarray, w: np.ndarray, t: np.ndarray, tempos) -> pd.DataFrame:
    mid = s["mid"].to_numpy()
    M = mid.max() + 1
    N = np.bincount(mid, minlength=M)
    sw = np.bincount(mid, w, M)
    sw2 = np.bincount(mid, w * w, M)
    swl = np.bincount(mid, w * valor, M)
    swl2 = np.bincount(mid, w * valor * valor, M)
    mean = swl / np.maximum(sw, 1e-9)
    S2 = np.maximum(swl2 / np.maximum(sw, 1e-9) - mean**2, 0) * N / np.maximum(N - 1, 1)
    neff_ratio = (sw**2 / np.maximum(sw2, 1e-9)) / np.maximum(N, 1)
    linhas = []
    for q in tempos:
        m = t <= q
        n = np.bincount(mid[m], minlength=M)
        rw = np.bincount(mid[m], w[m], M)
        rwl = np.bincount(mid[m], (w * valor)[m], M)
        ok = (n > 0) & (n < N) & (N >= 5) & (S2 > 0)
        f = rw[ok] / sw[ok]
        D = rwl[ok] / rw[ok] - mean[ok]
        linhas.append(
            pd.DataFrame(
                {"t": q, "f": f, "D": D, "S2": S2[ok], "n_eff": n[ok] * neff_ratio[ok], "N": N[ok]}
            )
        )
    return pd.concat(linhas, ignore_index=True)


def _ajusta(df: pd.DataFrame) -> dict:
    S = np.sqrt(df["S2"].to_numpy())
    f = df["f"].to_numpy()
    D = df["D"].to_numpy()
    # viés: D ≈ lam*(1-f)*S  (mínimos quadrados ponderados pela variância aproximada)
    xb = (1 - f) * S
    wgt = 1.0 / ((1 - f) * df["S2"].to_numpy() * (1 / df["n_eff"].to_numpy() + 0.1 * (1 - f)) + 1e-8)
    lam = float(np.sum(wgt * xb * D) / np.sum(wgt * xb * xb))
    r2 = (D - lam * xb) ** 2
    # variância: r² ≈ (1-f) S² (kappa/n_eff + c (1-f))  -> regressão sem intercepto em 2 regressores
    a1 = (1 - f) * df["S2"].to_numpy() / df["n_eff"].to_numpy()
    a2 = (1 - f) ** 2 * df["S2"].to_numpy()
    A = np.column_stack([a1, a2])
    pesos = 1.0 / (A @ np.array([3.0, 0.05]) + 1e-8) ** 2  # aproximação de Fisher para variâncias
    coef = np.linalg.lstsq(A * np.sqrt(pesos)[:, None], r2 * np.sqrt(pesos), rcond=None)[0]
    kappa, c = (float(max(coef[0], 1.0)), float(max(coef[1], 0.0)))
    var = A @ np.array([kappa, c])
    z = (D - lam * xb) / np.sqrt(var)
    return {"lam": lam, "kappa": kappa, "c": c, "z_sd": float(np.std(z)), "z_mean": float(np.mean(z)), "n": int(len(df))}


def main() -> None:
    s2 = pd.read_parquet(DATA_PROC / "secoes_22T2.parquet")
    s1 = pd.read_parquet(DATA_PROC / "secoes_22T1.parquet")
    s = s2[K + ["t_rec", "aptos"]].merge(
        s1[K + ["pt", "dir", "val"]], on=K, how="inner"
    )
    s = s[(s["pt"] + s["dir"] > 0) & (s["aptos"] > 0)].copy()
    s["mid"] = s.groupby(["uf", "cd_mun"]).ngroup()
    t = np.maximum(s["t_rec"].to_numpy(), INICIO)
    tempos = [np.datetime64(f"2022-10-30T{h}") for h in
              ("17:20", "17:30", "17:40", "17:50", "18:00", "18:15", "18:30", "18:45", "19:00", "19:20", "19:40")]

    w_share = (s["pt"] + s["dir"]).to_numpy(float)
    L1 = np.log((s["pt"].to_numpy() + 0.5) / (s["dir"].to_numpy() + 0.5))
    share = _momentos(s, L1, w_share, t, tempos)

    w_turn = s["aptos"].to_numpy(float)
    lr = np.log((s["val"].to_numpy() + 0.5) / s["aptos"].to_numpy())
    turn = _momentos(s, lr, w_turn, t, tempos)

    out = {"fatia": _ajusta(share), "comparecimento": _ajusta(turn)}
    for nome, df in (("fatia", share), ("comparecimento", turn)):
        big = df[df["N"] >= 300]
        out[nome]["grandes"] = _ajusta(big) if len(big) > 50 else None
    (DATA_PROC / "calibracao_ordem.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))




# ---------------------------------------------------------------------------------------------
# Versão com preditor: a ordem de chegada do 1º turno do mesmo ano indica QUAIS seções chegaram.
#   D = beta * Dp + lam * (1-f) * S + e,   Var(e) = (1-f) S² (kappa/n_eff + c/(f·Z + 1))
# Z = nº de zonas eleitorais do município: as urnas chegam em blocos por zona, então o erro de
# "conglomerado" encolhe com o nº de zonas já apuradas (validado: desvio padronizado ~1 em todos
# os tamanhos de cidade; a forma c(1-f) superestimava a incerteza das capitais).
# onde Dp = perfil (1º turno) das k primeiras seções na ordem de referência - perfil do município.
# ---------------------------------------------------------------------------------------------

def _agg_logit(a, b):
    return np.log((a + 0.5) / (b + 0.5))


def calibra_com_ordem(ref: str = "22T1") -> dict:
    s2 = pd.read_parquet(DATA_PROC / "secoes_22T2.parquet", columns=K + ["t_rec", "pt", "dir", "val", "aptos"])
    s1 = pd.read_parquet(DATA_PROC / "secoes_22T1.parquet", columns=K + ["pt", "dir", "val"]).rename(
        columns={"pt": "pt1", "dir": "dir1", "val": "val1"})
    o = pd.read_parquet(DATA_PROC / f"ordem_{ref}.parquet", columns=K + ["t_rec", "aptos"]).rename(
        columns={"t_rec": "tref", "aptos": "aptos1"})
    s = s2.merge(s1, on=K).merge(o, on=K, how="left")
    s = s[(s["aptos"] > 0)].copy()
    s["aptos1"] = s["aptos1"].fillna(s["aptos"])
    s["mid"] = s.groupby(["uf", "cd_mun"]).ngroup()
    s["tref"] = s["tref"].fillna(s.groupby("mid")["tref"].transform("median")).fillna(s["tref"].median())
    s["rref"] = s.groupby("mid")["tref"].rank(method="first")
    mid = s["mid"].to_numpy()
    M = mid.max() + 1
    N = np.bincount(mid, minlength=M)
    Zn = s.groupby("mid")["zona"].nunique().reindex(range(M)).fillna(1).to_numpy(float)
    bc = lambda v, m=None: np.bincount(mid if m is None else mid[m], v if m is None else v[m], M)  # noqa: E731
    pt1, dr1, val1, ap1 = (s[c].to_numpy(float) for c in ("pt1", "dir1", "val1", "aptos1"))
    pt2, dr2, val2, ap2 = (s[c].to_numpy(float) for c in ("pt", "dir", "val", "aptos"))
    # perfis municipais
    Lm1, Lm2 = _agg_logit(bc(pt1), bc(dr1)), _agg_logit(bc(pt2), bc(dr2))
    Tm1, Tm2 = np.log((bc(val1) + .5) / (bc(ap1) + .5)), np.log((bc(val2) + .5) / (bc(ap2) + .5))
    # variâncias intramunicipais (1º turno) da fatia e do comparecimento
    w = pt1 + dr1
    l1 = _agg_logit(pt1, dr1)
    mu = bc(w * l1) / np.maximum(bc(w), 1e-9)
    S2 = np.maximum(bc(w * l1 * l1) / np.maximum(bc(w), 1e-9) - mu**2, 0) * N / np.maximum(N - 1, 1)
    tl = np.log((val1 + .5) / (ap1 + .5))
    mut = bc(ap1 * tl) / np.maximum(bc(ap1), 1e-9)
    S2t = np.maximum(bc(ap1 * tl * tl) / np.maximum(bc(ap1), 1e-9) - mut**2, 0) * N / np.maximum(N - 1, 1)
    neff = (bc(w) ** 2 / np.maximum(bc(w * w), 1e-9)) / np.maximum(N, 1)
    inicio = np.datetime64("2022-10-30T17:00:00")
    t = np.maximum(s["t_rec"].to_numpy(), inicio)
    rr = s["rref"].to_numpy()
    linhas = []
    for minuto in (15, 20, 25, 30, 40, 50, 60, 75, 90, 110, 130):
        m = t <= inicio + np.timedelta64(minuto, "m")
        n = np.bincount(mid[m], minlength=M)
        ok = (n > 0) & (n < N) & (N >= 5) & (S2 > 0) & (S2t > 0)
        mp = rr <= n[mid]
        f = (bc(ap2, m) / np.maximum(bc(ap2), 1))[ok]
        linhas.append(pd.DataFrame({
            "f": f, "n_eff": (n * neff)[ok], "N": N[ok], "Z": Zn[ok], "S2": S2[ok], "S2t": S2t[ok],
            "D": (_agg_logit(bc(pt2, m), bc(dr2, m)) - Lm2)[ok],
            "Dp": (_agg_logit(bc(pt1, mp), bc(dr1, mp)) - Lm1)[ok],
            "Dt": (np.log((bc(val2, m) + .5) / (bc(ap2, m) + .5)) - Tm2)[ok],
            "Dtp": (np.log((bc(val1, mp) + .5) / (bc(ap1, mp) + .5)) - Tm1)[ok],
        }))
    df = pd.concat(linhas, ignore_index=True)
    out = {}
    for nome, D, Dp, S2c in (("fatia_ordem", "D", "Dp", "S2"), ("comparecimento_ordem", "Dt", "Dtp", "S2t")):
        f, S2v, ne = df["f"].to_numpy(), df[S2c].to_numpy(), df["n_eff"].to_numpy()
        y, xp, xb = df[D].to_numpy(), df[Dp].to_numpy(), (1 - f) * np.sqrt(S2v)
        a1, a2 = (1 - f) * S2v / ne, (1 - f) * S2v / (f * df["Z"].to_numpy() + 1)
        kappa, c = 3.0, 0.05
        for _ in range(4):  # mínimos quadrados ponderados iterados (média e variância)
            var = kappa * a1 + c * a2 + 1e-8
            X = np.column_stack([xp, xb])
            coef = np.linalg.solve((X / var[:, None]).T @ X, (X / var[:, None]).T @ y)
            r2 = (y - X @ coef) ** 2
            A = np.column_stack([a1, a2])
            pw = 1 / var**2
            kc = np.linalg.lstsq(A * np.sqrt(pw)[:, None], r2 * np.sqrt(pw), rcond=None)[0]
            kappa, c = max(kc[0], 0.5), max(kc[1], 0.0)
        z = (y - X @ coef) / np.sqrt(kappa * a1 + c * a2)
        por_tamanho = {f"N>={lo}": float(np.std(z[(df["N"] >= lo).to_numpy() & (df["N"] < hi).to_numpy()]))
                       for lo, hi in ((5, 50), (50, 300), (300, 2000), (2000, 10**9))}
        out[nome] = {"beta": float(coef[0]), "lam": float(coef[1]), "kappa": float(kappa), "c": float(c),
                     "forma": "kappa/n_eff + c/(f*Z+1)", "z_sd": float(np.std(z)), "z_sd_por_tamanho": por_tamanho,
                     "n": int(len(y)), "ref": ref}
    return out


def main_ordem() -> None:
    caminho = DATA_PROC / "calibracao_ordem.json"
    atual = json.loads(caminho.read_text()) if caminho.exists() else {}
    atual.update(calibra_com_ordem("22T1"))
    caminho.write_text(json.dumps(atual, indent=2))
    print(json.dumps({k: v for k, v in atual.items() if k.endswith("_ordem")}, indent=2))


if __name__ == "__main__":
    main()        # sem a ordem do 1º turno (reserva)
    main_ordem()  # com a ordem do 1º turno de 2022 prevendo o 2º turno de 2022
