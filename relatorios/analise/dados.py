"""Monta a tabela municipal: 2º turno final (arquivo do TSE mais recente no archive) + 1º turno 2026 + 2º turno 2022."""
import gzip, json, re, sys
from pathlib import Path
import numpy as np, pandas as pd
from eleicao.config import ROOT, LIVE_2026, REGIAO
from eleicao.model.base import carregar_base

arq = {}
for p in (ROOT / "data" / "archive").rglob("*-c0001-e006258-u-*.json.gz"):
    m = re.match(r"([a-z]{2})(\d{5})-c0001-e006258-u-(\d{6})\.json\.gz", p.name)
    if not m: continue
    chave = (m.group(1), int(m.group(2))); ordem = (p.parent.name, m.group(3))
    if chave not in arq or ordem > arq[chave][0]: arq[chave] = (ordem, p)
def i(x):
    try: return int(str(x).strip() or 0)
    except ValueError: return 0
lin = []
for (uf, cd), (_, p) in arq.items():
    d = json.loads(gzip.decompress(p.read_bytes()))
    s, e, v = d.get("s", {}), d.get("e", {}), d.get("v", {})
    votos = {}
    for carg in d.get("carg", []):
        for agr in carg.get("agr", []):
            for par in agr.get("par", []):
                for c in par.get("cand", []):
                    votos[i(c.get("n"))] = i(c.get("vap"))
    lin.append(dict(uf=uf, cd=cd, st=i(s.get("st")), ts=i(s.get("ts")), te2=i(e.get("te")), c2=i(e.get("c")), a2=i(e.get("a")),
                    l2=votos.get(13, 0), f2=votos.get(22, 0), b2=i(v.get("vb")), n2=i(v.get("tvn", v.get("vn")))))
t2 = pd.DataFrame(lin)
b = carregar_base(LIVE_2026, n_terceiros=8)
c1, c22 = b.cen["26T1"], b.cen["22T2"]
df = pd.DataFrame({"uf": [b.ufs[g] for g in b.g_uf], "cd": b.cd_mun.astype(int), "nome": b.nome,
                   "l1": c1["pt"], "f1": c1["dir"], "val1": c1["val"], "c1": c1["tot"], "apt1": c1["aptos"],
                   "l22": c22["pt"], "b22": c22["dir"], "c22": c22["tot"], "apt22": c22["aptos"]})
for j, n in enumerate(b.terceiros):
    df[f"t{n}"] = b.Q[:, j] * c1["val"]
df["outros1"] = b.Q[:, -1] * c1["val"] if b.Q.shape[1] > len(b.terceiros) else 0.0
df = df.merge(t2, on=["uf", "cd"], how="left")
df["regiao"] = df.uf.map(REGIAO)
print("municípios", len(df), "sem 2T:", df.l2.isna().sum(), "incompletos:", (df.st < df.ts).sum(), file=sys.stderr)
print("terceiros", b.terceiros, "Q cols", b.Q.shape, file=sys.stderr)
df.to_parquet(sys.argv[1])
