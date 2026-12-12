"""Base municipal alinhada (arrays numpy) usada pelo modelo e pelas comparações."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from eleicao.config import CENARIOS, DATA_PROC, REGIAO, Eleicao

ESPECIAIS = {95, 96, 97}


@dataclass
class Base:
    eleicao: Eleicao
    uf: np.ndarray
    cd_mun: np.ndarray
    nome: np.ndarray
    ufs: list
    regs: list
    g_uf: np.ndarray
    g_reg: np.ndarray
    L1: np.ndarray          # logit da fatia PT/(PT+DIR) no 1º turno-base
    lr1: np.ndarray         # log(votos válidos 1º turno / eleitorado)
    E1: np.ndarray          # eleitorado de referência (reserva se o feed não trouxer)
    Xs: np.ndarray          # covariáveis da fatia
    xs_nomes: list
    Xt: np.ndarray          # covariáveis do comparecimento
    xt_nomes: list
    S2: np.ndarray          # variância entre seções do logit da fatia (intra-município)
    S2t: np.ndarray         # idem para log(válidos/eleitor)
    neff: np.ndarray        # razão n_efetivo/n de seções
    nz: np.ndarray          # nº de zonas eleitorais (as urnas chegam em blocos por zona)
    terceiros: list         # candidatos de 3ª via usados como covariáveis
    Q: np.ndarray           # (M, K) fatias dos terceiros
    cen: dict = field(default_factory=dict)  # cenários de comparação por município
    idx: dict = field(default_factory=dict)  # (uf, cd_mun) -> i
    ordem: "OrdemChegada | None" = None      # ordem de chegada do 1º turno (preditor das seções apuradas)

    @property
    def M(self) -> int:
        return len(self.uf)


@dataclass
class OrdemChegada:
    """Seções de cada município ordenadas pela chegada no 1º turno, com somas acumuladas.

    Para um município com k seções apuradas, as k primeiras desta ordem são a melhor previsão de
    QUAIS seções chegaram; as somas acumuladas dão o perfil (1º turno) desse conjunto previsto.
    """

    ptr: np.ndarray      # início de cada município nos arrays acumulados
    n: np.ndarray        # nº de seções-base de cada município
    pt: np.ndarray       # acumulados ao longo da ordem
    dr: np.ndarray
    val: np.ndarray
    aptos: np.ndarray

    def perfil(self, k: np.ndarray):
        """(logit PT×PL, log válidos/eleitor) das k primeiras seções de cada município (k>=1)."""
        k = np.clip(np.round(k).astype(int), 1, np.maximum(self.n, 1))
        j = np.minimum(self.ptr + k - 1, len(self.pt) - 1)  # municípios sem seções-base são mascarados depois
        L = np.log((self.pt[j] + 0.5) / (self.dr[j] + 0.5))
        lr = np.log((self.val[j] + 0.5) / (self.aptos[j] + 0.5))
        return L, lr

    def total(self):
        return self.perfil(self.n.astype(float))

    def partes(self, k: np.ndarray) -> dict:
        """Perfil (1º turno) da parte apurada prevista (k primeiras seções) e da parte que falta."""
        k = np.clip(np.round(k).astype(int), 1, np.maximum(self.n, 1))
        j = np.minimum(self.ptr + k - 1, len(self.pt) - 1)
        jt = np.minimum(self.ptr + np.maximum(self.n, 1) - 1, len(self.pt) - 1)
        out = {}
        for nome, a, b, v, ap in (("R", self.pt[j], self.dr[j], self.val[j], self.aptos[j]),
                                  ("U", self.pt[jt] - self.pt[j], self.dr[jt] - self.dr[j],
                                   self.val[jt] - self.val[j], self.aptos[jt] - self.aptos[j])):
            out[f"L_{nome}"] = np.log((a + 0.5) / (b + 0.5))
            out[f"lr_{nome}"] = np.log((v + 0.5) / (ap + 0.5))
            out[f"Q_{nome}"] = np.clip(1 - (a + b) / np.maximum(v, 1), 0, 1)
            out[f"val_{nome}"] = v
        return out


def _carregar_ordem(el: Eleicao, mun: pd.DataFrame, idx: dict):
    from eleicao.config import DATA_PROC as DP

    if not el.ordem_ref or not (DP / f"ordem_{el.ordem_ref}.parquet").exists():
        return None
    K = ["uf", "cd_mun", "zona", "secao"]
    sec = pd.read_parquet(DP / f"secoes_{el.base_1t}.parquet", columns=K + ["pt", "dir", "val"])
    ref = pd.read_parquet(DP / f"ordem_{el.ordem_ref}.parquet", columns=K + ["t_rec", "aptos"])
    if el.ordem_ref == el.base_1t:
        sec = sec.merge(ref, on=K, how="left")
    else:
        sec = sec.merge(ref[K + ["t_rec"]], on=K, how="left")
        ano2 = f"{el.base_1t[:2]}T2"
        apt = pd.read_parquet(DP / f"secoes_{ano2}.parquet", columns=K + ["aptos"])
        sec = sec.merge(apt, on=K, how="left")
    sec["i"] = [idx.get((u, int(c)), -1) for u, c in zip(sec["uf"], sec["cd_mun"])]
    sec = sec[sec["i"] >= 0].copy()
    # seção sem par na referência: posição neutra (mediana do município)
    sec["seg"] = (sec["t_rec"] - sec["t_rec"].min()).dt.total_seconds()
    sec["seg"] = sec["seg"].fillna(sec.groupby("i")["seg"].transform("median")).fillna(sec["seg"].median())
    sec["aptos"] = sec["aptos"].fillna(sec.groupby("i")["aptos"].transform("median")).fillna(300)
    sec = sec.sort_values(["i", "seg"], kind="mergesort")
    M = len(mun)
    n = np.bincount(sec["i"].to_numpy(), minlength=M)
    ptr = np.concatenate([[0], np.cumsum(n)[:-1]])
    g = sec.groupby("i", sort=False)
    return OrdemChegada(
        ptr=ptr, n=n,
        pt=g["pt"].cumsum().to_numpy(float), dr=g["dir"].cumsum().to_numpy(float),
        val=g["val"].cumsum().to_numpy(float), aptos=g["aptos"].cumsum().to_numpy(float),
    )


def _logit_votos(pt, dr):
    return np.log((np.asarray(pt, float) + 0.5) / (np.asarray(dr, float) + 0.5))


def _var_intramun(sec: pd.DataFrame, valor: np.ndarray, w: np.ndarray) -> pd.DataFrame:
    df = pd.DataFrame({"uf": sec["uf"].to_numpy(), "cd_mun": sec["cd_mun"].to_numpy(), "w": w, "wv": w * valor,
                       "wv2": w * valor * valor})
    df = df[df["w"] > 0]
    g = df.groupby(["uf", "cd_mun"]).agg(n=("w", "size"), sw=("w", "sum"), swv=("wv", "sum"), swv2=("wv2", "sum"))
    mean = g["swv"] / g["sw"]
    var = (g["swv2"] / g["sw"] - mean**2).clip(lower=0) * g["n"] / (g["n"] - 1).clip(lower=1)
    return var.rename("S2t").reset_index()


def carregar_base(el: Eleicao, n_terceiros: int = 3) -> Base:
    mun = pd.read_parquet(DATA_PROC / "municipios.parquet")
    b = el.base_1t
    if el.base_1t == "26T1":
        # todo município com eleitorado em 2026 entra, mesmo sem voto no 1º turno (ex.: cidades do
        # exterior sem seção instalada), para a soma municipal sempre bater com o total do TSE
        mun = mun[mun["te_t1"].notna()].copy()
        for c in ("pt", "dir", "val", "tot", "branco", "nulo"):
            mun[f"{b}_{c}"] = mun[f"{b}_{c}"].fillna(0)
        E1 = mun["te_t1"].to_numpy(float)
    else:
        mun = mun[mun[f"{b}_pt"].notna()].copy()
        ano2 = f"{b[:2]}T2"
        E1 = mun[f"{ano2}_aptos"].to_numpy(float)
        ok = np.isfinite(E1) & (E1 > 0)
        mun, E1 = mun[ok], E1[ok]
    mun = mun.sort_values(["uf", "cd_mun"]).reset_index(drop=True)

    pt, dr, val = (mun[f"{b}_{c}"].to_numpy(float) for c in ("pt", "dir", "val"))
    L1 = _logit_votos(pt, dr)
    lr1 = np.log((val + 1.0) / (E1 + 1.0))
    Qtot = 1 - (pt + dr) / np.maximum(val, 1)

    # Terceira via: candidatos com mais votos (exceto PT, direita, brancos/nulos)
    cand = pd.read_parquet(DATA_PROC / f"mun_cand_{b}.parquet")
    cen = CENARIOS[b]
    outros = cand[~cand["nr"].isin([13, cen.num_direita, *ESPECIAIS])]
    top = outros.groupby("nr")["votos"].sum().sort_values(ascending=False).index[:n_terceiros].tolist()
    piv = outros.pivot_table(index=["uf", "cd_mun"], columns="nr", values="votos", aggfunc="sum").fillna(0)
    piv = piv.reindex(pd.MultiIndex.from_frame(mun[["uf", "cd_mun"]])).fillna(0)
    Q = np.column_stack([piv[c].to_numpy(float) for c in top] +
                        [piv.drop(columns=top).sum(axis=1).to_numpy(float)]) / np.maximum(val, 1)[:, None]

    logN = np.log(val + 1.0)
    logN -= np.average(logN, weights=val)
    cols_s = [np.ones(len(mun))] + [Q[:, k] for k in range(Q.shape[1])] + [Qtot * L1]
    nomes_s = ["intercepto"] + [f"Q_{c}" for c in top] + ["Q_outros", "Qtot*L1"]
    if el.base_2t_anterior:
        p2 = el.base_2t_anterior
        Lp = _logit_votos(mun[f"{p2}_pt"].fillna(0), mun[f"{p2}_dir"].fillna(0))
        tem = mun[f"{p2}_pt"].notna().to_numpy() & ((mun[f"{p2}_pt"] + mun[f"{p2}_dir"]).fillna(0).to_numpy() > 0)
        cols_s.append(np.where(tem, Lp - L1, 0.0))
        nomes_s.append(f"L{p2}-L1")
    cols_s.append(logN)
    nomes_s.append("logN")
    Xs = np.column_stack(cols_s)
    Xt = np.column_stack([np.ones(len(mun)), Qtot, L1, logN])
    nomes_t = ["intercepto", "Qtot", "L1", "logN"]

    # Variância intramunicipal da fatia (1º turno-base) e do comparecimento (2º turno anterior com aptos)
    med = np.nanmedian(mun[f"{b}_s2"])
    S2 = mun[f"{b}_s2"].fillna(med).to_numpy(float)
    neff = mun[f"{b}_neff_ratio"].fillna(0.8).clip(0.05, 1).to_numpy(float)
    ref_t = "22T2" if b in ("26T1", "18T1") else "18T2"
    st = pd.read_parquet(DATA_PROC / f"secoes_{ref_t}.parquet", columns=["uf", "cd_mun", "val", "aptos"])
    st = st[st["aptos"] > 0]
    vt = _var_intramun(st, np.log((st["val"].to_numpy() + 0.5) / st["aptos"].to_numpy()), st["aptos"].to_numpy(float))
    S2t = mun[["uf", "cd_mun"]].merge(vt, on=["uf", "cd_mun"], how="left")["S2t"]
    S2t = S2t.fillna(S2t.median()).to_numpy(float)

    zonas = pd.read_parquet(DATA_PROC / f"secoes_{b}.parquet", columns=["uf", "cd_mun", "zona"])
    nz = mun[["uf", "cd_mun"]].merge(zonas.groupby(["uf", "cd_mun"])["zona"].nunique().rename("nz").reset_index(),
                                     on=["uf", "cd_mun"], how="left")["nz"].fillna(1).to_numpy(float)

    ufs = sorted(mun["uf"].unique())
    regs = sorted({REGIAO[u] for u in ufs})
    g_uf = np.array([ufs.index(u) for u in mun["uf"]])
    g_reg = np.array([regs.index(REGIAO[u]) for u in mun["uf"]])

    cenarios = {}
    for k in el.comparacoes:
        d = {c: mun[f"{k}_{c}"].fillna(0).to_numpy(float) for c in ("pt", "dir", "val", "tot")}
        if f"{k}_aptos" in mun:
            d["aptos"] = mun[f"{k}_aptos"].fillna(0).to_numpy(float)
        elif k == "26T1":
            d["aptos"] = mun["te_t1"].fillna(0).to_numpy(float)
        cenarios[k] = d

    base = Base(
        eleicao=el, uf=mun["uf"].to_numpy(), cd_mun=mun["cd_mun"].to_numpy(int), nome=mun["nm_mun"].fillna("").to_numpy(),
        ufs=ufs, regs=regs, g_uf=g_uf, g_reg=g_reg, L1=L1, lr1=lr1, E1=E1, Xs=Xs, xs_nomes=nomes_s, Xt=Xt,
        xt_nomes=nomes_t, S2=S2, S2t=S2t, neff=neff, nz=nz, terceiros=top, Q=Q, cen=cenarios,
    )
    base.idx = {(u, int(c)): i for i, (u, c) in enumerate(zip(base.uf, base.cd_mun))}
    base.ordem = _carregar_ordem(el, mun, base.idx)
    return base
