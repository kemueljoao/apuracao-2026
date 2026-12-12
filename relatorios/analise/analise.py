import json, sys
import numpy as np, pandas as pd
d = pd.read_parquet(sys.argv[1])
T = ["t70", "t14", "t55", "t30", "t80", "t16", "t27", "t21"]
d["terc1"] = d[T].sum(axis=1) + d["outros1"]
d["bn1"] = d.c1 - d.val1; d["abs1"] = d.apt1 - d.c1
d["val2"] = d.l2 + d.f2; d["bn2"] = d.b2 + d.n2; d["abs2"] = d.te2 - d.c2
br = d.select_dtypes("number").sum()
R = {}
R["nacional"] = {k: float(br[k]) for k in ["l1", "f1", "l2", "f2", "terc1", "bn1", "abs1", "bn2", "abs2", "c1", "c2", "apt1", "te2", "val1", "val2"] + T + ["outros1"]}
# transferências (Goodman ponderado), alvo inclui abstenção e branco/nulo do 2º turno
X = d[["l1", "f1"] + T + ["outros1", "bn1", "abs1"]].to_numpy(float)
nomes = ["Lula", "Flávio", "Cury", "Renan", "Caiado", "Zema", "c80", "c16", "c27", "c21", "outros", "branco/nulo", "abstenção"]
w = 1 / np.sqrt(np.maximum(d.apt1.to_numpy(float), 1))
def reg(Xm, dm, wm):
    out = {}
    for alvo in ("l2", "f2", "bn2", "abs2"):
        coef = np.linalg.lstsq(Xm * wm[:, None], dm[alvo].to_numpy(float) * wm, rcond=None)[0]
        out[alvo] = coef
    M = np.clip(np.column_stack([out[a] for a in ("l2", "f2", "bn2", "abs2")]), 0, None)
    M = M / np.maximum(M.sum(1, keepdims=True), 1e-9)
    return M
br_ = d.regiao != "EX"
M = reg(X[br_.to_numpy()], d[br_], w[br_.to_numpy()])
R["transf"] = {n: [round(float(x), 3) for x in M[j]] for j, n in enumerate(nomes)}
R["transf_por_regiao"] = {}
for rg, g in d[br_].groupby("regiao"):
    m = g.index.to_numpy()
    Mr = reg(X[m], g, w[m])
    R["transf_por_regiao"][rg] = {n: [round(float(x), 3) for x in Mr[j]] for j, n in enumerate(nomes) if n in ("Cury", "Renan", "Caiado", "Zema", "branco/nulo", "abstenção")}
# por estado
def resumo(g):
    s = g.select_dtypes("number").sum()
    return pd.Series({"l1": s.l1, "f1": s.f1, "l2": s.l2, "f2": s.f2, "terc1": s.terc1, "apt": s.apt1, "c1": s.c1, "c2": s.c2,
        "fatia1": s.l1 / (s.l1 + s.f1), "fatia2": s.l2 / (s.l2 + s.f2), "abs1": 1 - s.c1 / s.apt1, "abs2": 1 - s.c2 / s.te2,
        "dl": s.l2 - s.l1, "df": s.f2 - s.f1, "dmargem": (s.l2 - s.f2) - (s.l1 - s.f1), "terc_pct": s.terc1 / s.val1,
        "fatia22": s.l22 / (s.l22 + s.b22)})
est = d.groupby("uf").apply(resumo); reg_ = d.groupby("regiao").apply(resumo)
R["estados"] = est.round(5).reset_index().to_dict("records"); R["regioes"] = reg_.round(5).reset_index().to_dict("records")
# força do candidato no 1º turno: quem venceu o município no 1T (entre os dois)
d["lado1"] = np.where(d.l1 >= d.f1, "Lula venceu no 1º", "Flávio venceu no 1º")
d["fat1"] = d.l1 / (d.l1 + d.f1)
d["faixa"] = pd.cut(d.fat1, [0, .3, .4, .5, .6, .7, 1.0], labels=["<30%", "30–40%", "40–50%", "50–60%", "60–70%", ">70%"])
def grupo(g):
    s = g.select_dtypes("number").sum()
    return pd.Series({"municipios": len(g), "eleitores": s.apt1, "abs1": 1 - s.c1 / s.apt1, "abs2": 1 - s.c2 / s.te2, "dcomp": s.c2 - s.c1,
        "dl": s.l2 - s.l1, "df": s.f2 - s.f1, "terc1": s.terc1, "bn1": s.bn1, "bn2": s.bn2})
R["por_lado"] = d[br_].groupby("lado1").apply(grupo).reset_index().to_dict("records")
R["por_faixa"] = d[br_].groupby("faixa", observed=True).apply(grupo).reset_index().to_dict("records")
# porte
d["porte"] = pd.cut(d.apt1, [0, 10e3, 50e3, 200e3, 1e6, 1e9], labels=["até 10 mil", "10–50 mil", "50–200 mil", "200 mil–1 mi", "mais de 1 mi"])
R["por_porte"] = d[br_].groupby("porte", observed=True).apply(lambda g: pd.concat([grupo(g), resumo(g)[["fatia1", "fatia2"]]])).reset_index().to_dict("records")
# municípios
d["dmargem"] = (d.l2 - d.f2) - (d.l1 - d.f1); d["fat2"] = d.l2 / (d.l2 + d.f2)
d["dabs_pp"] = 100 * ((1 - d.c2 / d.te2) - (1 - d.c1 / d.apt1))
cols = ["uf", "nome", "apt1", "l1", "f1", "l2", "f2", "dmargem", "fat1", "fat2", "dabs_pp", "terc1"]
R["top_margem_lula"] = d[br_].nlargest(15, "dmargem")[cols].round(4).to_dict("records")
R["top_margem_flavio"] = d[br_].nsmallest(10, "dmargem")[cols].round(4).to_dict("records")
R["viradas"] = {"para_lula": int(((d.l1 < d.f1) & (d.l2 > d.f2)).sum()), "para_flavio": int(((d.l1 > d.f1) & (d.l2 < d.f2)).sum()),
                "eleitores_para_lula": float(d.apt1[(d.l1 < d.f1) & (d.l2 > d.f2)].sum()), "eleitores_para_flavio": float(d.apt1[(d.l1 > d.f1) & (d.l2 < d.f2)].sum())}
R["top_viradas_lula"] = d[br_ & (d.l1 < d.f1) & (d.l2 > d.f2)].nlargest(12, "apt1")[cols].round(4).to_dict("records")
# correlações: ganho de fatia de Lula x peso dos terceiros, x mudança de comparecimento
d["dfat_pp"] = 100 * (d.fat2 - d.fat1)
g = d[br_ & (d.apt1 > 5000)]
R["corr"] = {"dfat_vs_terc": float(np.corrcoef(g.terc1 / g.val1, g.dfat_pp)[0, 1]),
             "dfat_vs_dabs": float(np.corrcoef(g.dabs_pp, g.dfat_pp)[0, 1]),
             "dfat_vs_cury": float(np.corrcoef(g.t70 / g.val1, g.dfat_pp)[0, 1]),
             "dfat_vs_caiado": float(np.corrcoef(g.t55 / g.val1, g.dfat_pp)[0, 1]),
             "dfat_vs_zema": float(np.corrcoef(g.t30 / g.val1, g.dfat_pp)[0, 1]),
             "dfat_vs_renan": float(np.corrcoef(g.t14 / g.val1, g.dfat_pp)[0, 1])}
# onde os terceiros eram fortes
for n, nome in (("t70", "Cury"), ("t55", "Caiado"), ("t30", "Zema"), ("t14", "Renan")):
    d[f"p_{n}"] = d[n] / d.val1
    q = d[br_].nlargest(300, f"p_{n}")
    s = q.select_dtypes("number").sum()
    R.setdefault("redutos", {})[nome] = {"pct_medio": float(s[n] / s.val1), "dl": float(s.l2 - s.l1), "df": float(s.f2 - s.f1), "terc": float(s[n]),
        "fat1": float(s.l1 / (s.l1 + s.f1)), "fat2": float(s.l2 / (s.l2 + s.f2)), "ufs": q.uf.value_counts().head(3).to_dict()}
json.dump(R, open(sys.argv[2], "w"), ensure_ascii=False, default=float, indent=1)
