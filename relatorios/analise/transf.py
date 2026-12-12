import json, sys
import numpy as np, pandas as pd
import itertools
def nnls(A, b):
    n = A.shape[1]; AtA = A.T @ A; Atb = A.T @ b; melhor = (np.inf, np.zeros(n))
    for r in range(1, n + 1):
        for S in itertools.combinations(range(n), r):
            S = list(S); x = np.linalg.solve(AtA[np.ix_(S, S)] + 1e-9 * np.eye(r), Atb[S])
            if (x < 0).any(): continue
            z = np.zeros(n); z[S] = x; res = np.sum((A @ z - b) ** 2)
            if res < melhor[0]: melhor = (res, z)
    return melhor[1], melhor[0]
d = pd.read_parquet(sys.argv[1]); d = d[d.regiao != "EX"].reset_index(drop=True)
d["out1"] = d[["t30", "t80", "t16", "t27", "t21", "outros1"]].sum(axis=1)
d["bn1"] = d.c1 - d.val1; d["abs1"] = d.apt1 - d.c1; d["bn2"] = d.b2 + d.n2; d["abs2"] = d.te2 - d.c2
G = ["l1", "f1", "t70", "t14", "t55", "out1", "bn1", "abs1"]
N = ["Lula", "Flávio", "Cury", "Renan", "Caiado", "Zema e outros", "Branco/nulo", "Abstenção"]
Y = ["l2", "f2", "bn2", "abs2"]
def ajusta(g):
    X = g[G].to_numpy(float); w = 1 / np.sqrt(np.maximum(g.apt1.to_numpy(float), 1))
    M = np.column_stack([nnls(X * w[:, None], g[y].to_numpy(float) * w)[0] for y in Y])
    return M / np.maximum(M.sum(1, keepdims=True), 1e-9)
M = ajusta(d); rng = np.random.default_rng(1); B = []
for _ in range(60):
    B.append(ajusta(d.iloc[rng.integers(0, len(d), len(d))]))
B = np.array(B); lo, hi = np.percentile(B, 5, axis=0), np.percentile(B, 95, axis=0)
out = {}
for j, n in enumerate(N):
    out[n] = {"vol": float(d[G[j]].sum()), "para": {y: [round(float(M[j, k]), 3), round(float(lo[j, k]), 3), round(float(hi[j, k]), 3)] for k, y in enumerate(Y)}}
    print(f"{n:14s} {d[G[j]].sum()/1e6:6.2f} mi | Lula {M[j,0]:.2f} [{lo[j,0]:.2f}-{hi[j,0]:.2f}] Flávio {M[j,1]:.2f} [{lo[j,1]:.2f}-{hi[j,1]:.2f}] BN {M[j,2]:.2f} Abst {M[j,3]:.2f}")
# votos implícitos para cada um vindos de cada grupo
for k, y in enumerate(Y[:2]):
    print(y, {N[j]: round(M[j, k] * d[G[j]].sum() / 1e6, 2) for j in range(len(G))}, "soma", round(sum(M[j, k] * d[G[j]].sum() for j in range(len(G))) / 1e6, 2), "real", round(d[y].sum() / 1e6, 2))
json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
