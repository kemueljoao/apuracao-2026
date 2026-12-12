"""Reconstrói, a partir dos boletins de urna, o que o TSE publicava em cada instante da apuração.

2022: horário real de recebimento de cada BU (DT_BU_RECEBIDO) — validado contra o histórico oficial
      de totalização (diferença < 0,2 p.p. na fatia e ~1 min no nº de seções).
2018: o BWEB não traz horário; usamos o horário da MESMA seção em 2022 (a logística de transmissão
      é estável entre eleições). Serve como teste de robustez, não como replay fiel.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from eleicao.config import DATA_PROC
from eleicao.model.base import Base
from eleicao.model.projecao import Obs

K = ["uf", "cd_mun", "zona", "secao"]


@dataclass
class Replay:
    base: Base
    mid: np.ndarray       # índice do município (na Base) de cada seção
    t: np.ndarray         # instante (segundos desde 17:00) em que a seção entra na apuração
    aptos: np.ndarray
    comp: np.ndarray
    v13: np.ndarray
    v22: np.ndarray
    vb: np.ndarray
    vn: np.ndarray
    N_tot: np.ndarray
    E_tot: np.ndarray
    inicio: np.datetime64

    def obs(self, seg: float) -> Obs:
        M = self.base.M
        m = self.t <= seg
        mid = self.mid[m]
        bc = lambda w: np.bincount(mid, w[m], M)  # noqa: E731
        return Obs(
            N_tot=self.N_tot.astype(float), n_rep=np.bincount(mid, minlength=M).astype(float),
            E_tot=self.E_tot.astype(float), e_rep=bc(self.aptos), c_rep=bc(self.comp),
            v13=bc(self.v13), v22=bc(self.v22), vb=bc(self.vb), vn=bc(self.vn),
        )

    def final(self) -> Obs:
        return self.obs(np.inf)


def carregar_replay(base: Base, ano: int) -> Replay:
    sec = pd.read_parquet(DATA_PROC / f"secoes_{str(ano)[2:]}T2.parquet")
    inicio = np.datetime64(f"{'2022-10-30' if ano == 2022 else '2018-10-28'}T17:00:00")
    if ano == 2022:
        t = (np.maximum(sec["t_rec"].to_numpy(), np.datetime64("2022-10-30T17:00:00")) - np.datetime64(
            "2022-10-30T17:00:00")) / np.timedelta64(1, "s")
    else:
        ref = pd.read_parquet(DATA_PROC / "secoes_22T2.parquet", columns=K + ["t_rec"])
        ref["seg"] = (np.maximum(ref["t_rec"].to_numpy(), np.datetime64("2022-10-30T17:00:00"))
                      - np.datetime64("2022-10-30T17:00:00")) / np.timedelta64(1, "s")
        sec = sec.merge(ref[K + ["seg"]], on=K, how="left")
        med_mun = ref.groupby(["uf", "cd_mun"])["seg"].median().rename("seg_mun")
        med_uf = ref.groupby("uf")["seg"].median().rename("seg_uf")
        sec = sec.join(med_mun, on=["uf", "cd_mun"]).join(med_uf, on="uf")
        t = sec["seg"].fillna(sec["seg_mun"]).fillna(sec["seg_uf"]).fillna(3600.0).to_numpy()
    keys = list(zip(sec["uf"], sec["cd_mun"].astype(int)))
    mid = np.array([base.idx.get(k, -1) for k in keys])
    ok = mid >= 0
    sec, t, mid = sec[ok], np.asarray(t)[ok], mid[ok]
    M = base.M
    return Replay(
        base=base, mid=mid, t=t, aptos=sec["aptos"].to_numpy(float), comp=sec["comp"].to_numpy(float),
        v13=sec["pt"].to_numpy(float), v22=sec["dir"].to_numpy(float), vb=sec["branco"].to_numpy(float),
        vn=sec["nulo"].to_numpy(float), N_tot=np.bincount(mid, minlength=M),
        E_tot=np.bincount(mid, sec["aptos"].to_numpy(float), M), inicio=inicio,
    )
