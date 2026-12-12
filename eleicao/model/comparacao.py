"""Comparação "mesmas urnas" com os cenários históricos + geração de destaques (insights).

Regra de exatidão (ao vivo o TSE só publica o agregado municipal):
  * município 100% apurado  -> comparação EXATA do total municipal (o município inteiro nos dois pleitos;
                               não é correspondência seção a seção, que pode mudar entre eleições);
  * município parcial       -> ESTIMADA: cenário × fração do eleitorado já apurado;
  * quando os boletins por seção forem publicados, eleicao/secoes.py faz a comparação urna a urna.
Dicotomia: PT (13) × PL (22) — em 2018, PSL (17).
"""
from __future__ import annotations

import numpy as np

from eleicao.config import CENARIOS
from eleicao.model.base import Base
from eleicao.model.projecao import Obs


def _fatia(a, b):
    s = a + b
    return float(a / s) if s > 0 else None


def _bloco(v13, v22, c13, c22, comp=None, elei=None, ccomp=None, captos=None, cval=None) -> dict:
    atual, cen = _fatia(v13, v22), _fatia(c13, c22)
    d = {
        "votos_pt": float(v13), "votos_pl": float(v22), "cen_votos_pt": float(c13), "cen_votos_pl": float(c22),
        "fatia_pt": atual, "cen_fatia_pt": cen,
        "delta_pp": None if atual is None or cen is None else 100 * (atual - cen),
        "delta_votos_pt": float(v13 - c13), "delta_votos_pl": float(v22 - c22),
        "delta_margem": float((v13 - v22) - (c13 - c22)),
    }
    if cval:
        # % de TODOS os votos válidos do cenário (no 1º turno difere da fatia entre PT e PL)
        d["cen_validos"] = float(cval)
        d["cen_pt_validos"] = float(c13 / cval)
        d["cen_pl_validos"] = float(c22 / cval)
    if comp is not None and elei and captos:
        d["comparecimento"] = float(comp / elei)
        d["cen_comparecimento"] = float(ccomp / captos)
        d["delta_comparecimento_pp"] = 100 * (d["comparecimento"] - d["cen_comparecimento"])
    return d


def comparar(base: Base, obs: Obs) -> dict:
    E = np.where(obs.E_tot > 0, obs.E_tot, base.E1)
    completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot)
    parcial = (obs.n_rep > 0) & ~completo
    f = np.where(completo, 1.0, np.where(parcial, obs.e_rep / np.maximum(E, 1), 0.0))
    G = len(base.ufs)
    res = {"n_completos": int(completo.sum()), "n_parciais": int(parcial.sum()), "cenarios": {}}
    for k, c in base.cen.items():
        aptos = c.get("aptos")
        tem_aptos = aptos is not None and aptos.sum() > 0
        cen = CENARIOS[k]
        out = {"rotulo": cen.rotulo, "num_direita": cen.num_direita}
        m = completo
        out["exato"] = _bloco(
            obs.v13[m].sum(), obs.v22[m].sum(), c["pt"][m].sum(), c["dir"][m].sum(),
            obs.c_rep[m].sum(), obs.e_rep[m].sum(), c["tot"][m].sum(), aptos[m].sum() if tem_aptos else None,
            cval=c["val"][m].sum(),
        )
        m2 = completo | parcial
        out["total"] = _bloco(
            obs.v13[m2].sum(), obs.v22[m2].sum(), (c["pt"] * f)[m2].sum(), (c["dir"] * f)[m2].sum(),
            obs.c_rep[m2].sum(), obs.e_rep[m2].sum(), (c["tot"] * f)[m2].sum(),
            (aptos * f)[m2].sum() if tem_aptos else None, cval=(c["val"] * f)[m2].sum(),
        )
        # cobertura: municípios apurados sem dado comparável nesse cenário (ex.: cidade nova no exterior)
        sem = m2 & ((c["pt"] + c["dir"]) <= 0)
        out["cobertura"] = {
            "municipios_exatos": int((completo & ~sem).sum()), "municipios_estimados": int((parcial & ~sem).sum()),
            "municipios_indisponiveis": int(sem.sum()),
            "votos_indisponiveis": float((obs.v13 + obs.v22)[sem].sum()),
        }
        out["frac_exata"] = float(obs.v13[completo].sum() + obs.v22[completo].sum()) / max(
            float(obs.v13.sum() + obs.v22.sum()), 1.0)
        # por UF (exato + estimado)
        uf = []
        for g in range(G):
            mg = m2 & (base.g_uf == g)
            if not mg.any():
                continue
            b = _bloco(obs.v13[mg].sum(), obs.v22[mg].sum(), (c["pt"] * f)[mg].sum(), (c["dir"] * f)[mg].sum(),
                       obs.c_rep[mg].sum(), obs.e_rep[mg].sum(), (c["tot"] * f)[mg].sum(),
                       (aptos * f)[mg].sum() if tem_aptos else None, cval=(c["val"] * f)[mg].sum())
            b["uf"] = base.ufs[g]
            b["exato"] = bool(completo[base.g_uf == g].all())
            b["municipios_completos"] = int((completo & (base.g_uf == g)).sum())
            b["municipios_parciais"] = int((parcial & (base.g_uf == g)).sum())
            uf.append(b)
        out["uf"] = uf
        res["cenarios"][k] = out
    return res


def por_municipio(base: Base, obs: Obs, idx: np.ndarray) -> list:
    """Linhas municipais (para o JSON por UF) com delta vs. cada cenário."""
    E = np.where(obs.E_tot > 0, obs.E_tot, base.E1)
    completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot)
    f = np.where(completo, 1.0, obs.e_rep / np.maximum(E, 1))
    linhas = []
    for i in idx:
        v2 = obs.v13[i] + obs.v22[i]
        d = {}
        for k, c in base.cen.items():
            c2 = c["pt"][i] + c["dir"][i]
            if v2 > 0 and c2 > 0:
                d[k] = round(100 * (obs.v13[i] / v2 - c["pt"][i] / c2), 2)
        linhas.append(d)
    return linhas


def transferencias(base: Base, obs: Obs, min_municipios: int = 300) -> dict | None:
    """Estimativa ecológica (Goodman, mínimos quadrados ponderados) de para onde foram os votos do 1º turno.

    Só usa municípios 100% apurados. É uma ESTIMATIVA agregada (falácia ecológica: não descreve
    eleitores individuais), útil como destaque, não como dado oficial.
    """
    b1 = base.eleicao.base_1t
    if b1 not in base.cen:
        return None
    completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot) & (obs.v13 + obs.v22 > 0)
    if completo.sum() < min_municipios:
        return None
    c = base.cen[b1]
    val = c["val"]
    terc = base.Q[:, :-1] * val[:, None]
    outros = base.Q[:, -1] * val
    E1 = base.E1
    nao_valido = np.maximum(E1 - val, 0)  # abstenção + brancos + nulos no 1º turno
    X = np.column_stack([c["pt"], c["dir"], terc, outros, nao_valido])[completo]
    nomes = ["PT", "PL"] + [str(x) for x in base.terceiros] + ["outros", "abst/branco/nulo"]
    w = 1.0 / np.sqrt(np.maximum(E1[completo], 1))
    res = {}
    for alvo, y in (("lula", obs.v13), ("pl", obs.v22)):
        coef = np.linalg.lstsq(X * w[:, None], y[completo] * w, rcond=None)[0]
        res[alvo] = np.clip(coef, 0, 1)
    out = []
    for j, nome in enumerate(nomes):
        out.append({"grupo": nome, "para_pt": float(res["lula"][j]), "para_pl": float(res["pl"][j]),
                    "outros": float(max(0.0, 1 - res["lula"][j] - res["pl"][j]))})
    return {"n_municipios": int(completo.sum()), "grupos": out}


def br(x: float, dec: int = 1) -> str:
    """Número no padrão brasileiro: 1.234.567,8"""
    s = f"{x:,.{dec}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def _fmt_pp(x):
    return f"{'+' if x >= 0 else '−'}{br(abs(x))} p.p."


def destaques(base: Base, obs: Obs, comp: dict, nomes_cand: dict, max_itens: int = 12) -> list:
    """Frases curtas e verificáveis para o painel."""
    out = []
    completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot)
    n_c = int(completo.sum())
    pt_nome, pl_nome = nomes_cand.get(13, "PT"), nomes_cand.get(22, "PL")
    if n_c == 0:
        return out
    for k, c in comp["cenarios"].items():
        ex = c["exato"]
        if ex["delta_pp"] is None:
            continue
        lado = pt_nome if ex["delta_pp"] > 0 else pl_nome
        out.append({
            "tipo": "nacional", "cenario": k, "lado": "pt" if ex["delta_pp"] > 0 else "pl",
            "texto": (f"Nos {br(n_c, 0)} municípios 100% apurados, {pt_nome} tem {br(100 * ex['fatia_pt'])}% "
                      f"(PT×PL). Nas mesmas urnas, o PT teve {br(100 * ex['cen_fatia_pt'])}% no {c['rotulo']}: "
                      f"{_fmt_pp(abs(ex['delta_pp']))} a favor de {lado}."),
        })
    # maiores variações municipais (só municípios completos e com tamanho relevante)
    v2 = obs.v13 + obs.v22
    elegiveis = completo & (v2 >= 20000)
    if elegiveis.sum() >= 5:
        for k in comp["cenarios"]:
            c = base.cen[k]
            c2 = c["pt"] + c["dir"]
            ok = elegiveis & (c2 > 0)
            if ok.sum() < 5:
                continue
            delta = np.full(base.M, np.nan)
            delta[ok] = 100 * (obs.v13[ok] / v2[ok] - c["pt"][ok] / c2[ok])
            rot = CENARIOS[k].rotulo
            for i, partido, d in ((int(np.nanargmax(delta)), "PT", None), (int(np.nanargmin(delta)), "PL", None)):
                d = delta[i] if partido == "PT" else -delta[i]
                if d <= 0:
                    continue
                out.append({"tipo": "municipio", "cenario": k, "uf": base.uf[i], "cd_mun": int(base.cd_mun[i]),
                            "lado": partido.lower(),
                            "texto": f"Maior avanço do {partido} vs {rot}: {base.nome[i].title()} "
                                     f"({base.uf[i].upper()}) {_fmt_pp(d)} (100% apurado, mesmas urnas)."})
    # comparecimento vs 1º turno-base
    b1 = base.eleicao.base_1t
    ex = comp["cenarios"].get(b1, {}).get("exato", {})
    if "delta_comparecimento_pp" in ex:
        out.append({"tipo": "comparecimento", "cenario": b1, "lado": None,
                    "texto": f"Comparecimento nos municípios completos: {br(100 * ex['comparecimento'])}% "
                             f"({_fmt_pp(ex['delta_comparecimento_pp'])} vs {CENARIOS[b1].rotulo}, mesmas urnas)."})
    return out[:max_itens]
