"""Backtest: reproduz a apuração do 2º turno (2022 real; 2018 com ordem de 2022) e mede o modelo.

Métricas por instante: erro da fatia projetada vs. resultado final, cobertura dos intervalos de
80% e 95% (nacional e por UF), P(vitória) e escore de Brier das UFs. Compara com dois métodos
ingênuos: "placar atual" e "swing uniforme" (aplica a variação observada a todo o país).

Uso: python -m eleicao.backtest [2022|2018] [--draws N] [--json caminho]
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np

from eleicao.config import BACKTEST_2018, BACKTEST_2022, SITE_DATA
from eleicao.model.base import carregar_base
from eleicao.model.projecao import Hiper, projetar
from eleicao.replay.dados import carregar_replay

MINUTOS = [3, 5, 7, 10, 12, 15, 18, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100, 105, 110,
           115, 120, 130, 140, 150, 165, 180, 210, 240]


def swing_uniforme(base, obs) -> float:
    """Método ingênuo: variação logit média (ponderada) dos municípios apurados aplicada aos demais."""
    rep = obs.v13 + obs.v22 > 0
    if not rep.any():
        return float("nan")
    y = np.log((obs.v13[rep] + 0.5) / (obs.v22[rep] + 0.5)) - base.L1[rep]
    sw = np.average(y, weights=obs.v13[rep] + obs.v22[rep])
    w = np.exp(base.lr1) * np.maximum(obs.E_tot, base.E1)
    s = 1 / (1 + np.exp(-(base.L1 + sw)))
    falta = np.maximum(obs.E_tot - obs.e_rep, 0) / np.maximum(obs.E_tot, 1)
    v13 = obs.v13 + falta * w * s
    v22 = obs.v22 + falta * w * (1 - s)
    return float(v13.sum() / (v13.sum() + v22.sum()))


def rodar(ano: int, draws: int, hp: Hiper | None = None, verbose: bool = True) -> dict:
    el = BACKTEST_2022 if ano == 2022 else BACKTEST_2018
    base = carregar_base(el)
    rp = carregar_replay(base, ano)
    fin = rp.final()
    verdade = fin.v13.sum() / (fin.v13.sum() + fin.v22.sum())
    uf_verdade = np.bincount(base.g_uf, fin.v13, len(base.ufs)) / np.maximum(
        np.bincount(base.g_uf, fin.v13 + fin.v22, len(base.ufs)), 1)
    hp = hp or Hiper()
    hp.draws = draws
    linhas = []
    if verbose:
        print(f"== Backtest {el.nome}: resultado real PT = {verdade:.4%}")
        print(" min  %seções  placar    swingUnif  projeção [IC95%]                P(PT)   erro(pp)  cob95_UF  t(s)")
    for minuto in MINUTOS:
        obs = rp.obs(minuto * 60)
        t0 = time.perf_counter()
        pj = projetar(base, obs, hp)
        dt = time.perf_counter() - t0
        placar = obs.v13.sum() / max(obs.v13.sum() + obs.v22.sum(), 1)
        su = swing_uniforme(base, obs)
        f = pj.fatia_pt
        uf_q = np.array([[u["fatia_pt"]["q025"], u["fatia_pt"]["q975"], u["fatia_pt"]["q10"], u["fatia_pt"]["q90"],
                          u["p_vitoria_pt"], u["fatia_pt"]["media"]] for u in pj.uf])
        cob95_uf = float(np.mean((uf_verdade >= uf_q[:, 0]) & (uf_verdade <= uf_q[:, 1])))
        cob80_uf = float(np.mean((uf_verdade >= uf_q[:, 2]) & (uf_verdade <= uf_q[:, 3])))
        brier_uf = float(np.mean((uf_q[:, 4] - (uf_verdade > 0.5)) ** 2))
        z_uf = (uf_verdade - uf_q[:, 5]) / np.maximum((uf_q[:, 1] - uf_q[:, 0]) / 3.92, 1e-6)
        linha = {
            "minuto": minuto, "pct_secoes": pj.diag["pct_secoes_apuradas"], "placar": placar, "swing_uniforme": su,
            "media": f["media"], "q025": f["q025"], "q10": f["q10"], "q90": f["q90"], "q975": f["q975"],
            "p_pt": pj.p_vitoria_pt, "erro_pp": 100 * (f["media"] - verdade),
            "cob95": bool(f["q025"] <= verdade <= f["q975"]), "cob80": bool(f["q10"] <= verdade <= f["q90"]),
            "cob95_uf": cob95_uf, "cob80_uf": cob80_uf, "brier_uf": brier_uf, "z_uf_sd": float(np.std(z_uf)),
            "segundos": dt, "lam": float(pj.ajuste_fatia.theta[pj.ajuste_fatia.i_bias]),
        }
        linhas.append(linha)
        if verbose:
            print(f"{minuto:4d}  {100*linha['pct_secoes']:6.2f}  {100*placar:7.3f}  {100*su:8.3f}   "
                  f"{100*f['media']:7.3f} [{100*f['q025']:.2f}, {100*f['q975']:.2f}]  "
                  f"{pj.p_vitoria_pt:6.3f}  {linha['erro_pp']:+7.3f}   {cob95_uf:5.2f}   {dt:4.1f}")
    erros = np.array([x["erro_pp"] for x in linhas])
    resumo = {
        "eleicao": el.nome, "verdade_pt": verdade, "linhas": linhas,
        "erro_medio_abs_pp": float(np.mean(np.abs(erros))),
        "cobertura95_nacional": float(np.mean([x["cob95"] for x in linhas])),
        "cobertura80_nacional": float(np.mean([x["cob80"] for x in linhas])),
        "cobertura95_uf": float(np.mean([x["cob95_uf"] for x in linhas])),
        "cobertura80_uf": float(np.mean([x["cob80_uf"] for x in linhas])),
        "brier_uf_medio": float(np.mean([x["brier_uf"] for x in linhas])),
    }
    if verbose:
        print(f"erro médio |pp| = {resumo['erro_medio_abs_pp']:.3f}  cobertura 95%: nacional "
              f"{resumo['cobertura95_nacional']:.0%}, UFs {resumo['cobertura95_uf']:.0%} | 80%: nacional "
              f"{resumo['cobertura80_nacional']:.0%}, UFs {resumo['cobertura80_uf']:.0%} | Brier UF "
              f"{resumo['brier_uf_medio']:.4f}")
    return resumo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ano", nargs="?", type=int, default=2022, choices=[2018, 2022])
    ap.add_argument("--draws", type=int, default=2000)
    ap.add_argument("--json", default=None, help="salvar resultado (ex.: site/data/backtest_2022.json)")
    a = ap.parse_args()
    res = rodar(a.ano, a.draws)
    if a.json:
        out = a.json if a.json != "site" else str(SITE_DATA / f"backtest_{a.ano}.json")
        with open(out, "w") as fh:
            json.dump(res, fh, ensure_ascii=False)
        print("salvo em", out)


if __name__ == "__main__":
    main()
