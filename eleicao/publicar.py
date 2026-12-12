"""Gera os JSON estáticos lidos pelo site (escrita atômica) e, opcionalmente, envia para a CDN.

O site é 100% estático: nenhum servidor responde a visitantes, só arquivos JSON cacheáveis.
Isso aguenta qualquer pico de acesso (a CDN absorve) e reduz a superfície de ataque a zero
lógica de servidor exposta.
"""
from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from eleicao import ranking
from eleicao.config import CENARIOS, REGIAO, SITE_DATA
from eleicao.model.base import Base
from eleicao.model.comparacao import comparar, destaques, transferencias
from eleicao.model.projecao import Obs, Projecao

BRT = timezone(timedelta(hours=-3))

NOMES_REGIAO = {"N": "Norte", "NE": "Nordeste", "CO": "Centro-Oeste", "SE": "Sudeste", "S": "Sul", "EX": "Exterior"}

NOMES_UF = {
    "ac": "Acre", "al": "Alagoas", "am": "Amazonas", "ap": "Amapá", "ba": "Bahia", "ce": "Ceará",
    "df": "Distrito Federal", "es": "Espírito Santo", "go": "Goiás", "ma": "Maranhão", "mg": "Minas Gerais",
    "ms": "Mato Grosso do Sul", "mt": "Mato Grosso", "pa": "Pará", "pb": "Paraíba", "pe": "Pernambuco",
    "pi": "Piauí", "pr": "Paraná", "rj": "Rio de Janeiro", "rn": "Rio Grande do Norte", "ro": "Rondônia",
    "rr": "Roraima", "rs": "Rio Grande do Sul", "sc": "Santa Catarina", "se": "Sergipe", "sp": "São Paulo",
    "to": "Tocantins", "zz": "Exterior",
}


NOMES_TERCEIROS = {
    "26T1": {70: "Augusto Cury", 14: "Renan Santos", 55: "Ronaldo Caiado", 30: "Romeu Zema"},
    "22T1": {15: "Simone Tebet", 12: "Ciro Gomes", 44: "Soraya Thronicke", 30: "Felipe d'Avila"},
    "18T1": {12: "Ciro Gomes", 45: "Geraldo Alckmin", 30: "João Amoêdo", 19: "Alvaro Dias"},
}


# grafia de exibição quando o TSE publica sem acento
EXIBICAO = {"FLAVIO BOLSONARO": "FLÁVIO BOLSONARO", "LUIZ INACIO LULA DA SILVA": "LULA"}

ROMANOS = {"ii", "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii"}


def nome_proprio(s: str) -> str:
    """'FLÁVIO BOLSONARO' -> 'Flávio Bolsonaro'; preposições em minúsculas; 'PEDRO II' -> 'Pedro II'."""
    menores = {"da", "de", "do", "das", "dos", "e"}
    out = []
    for i, p in enumerate(str(s).lower().split()):
        out.append(p.upper() if p in ROMANOS else p if (i and p in menores) else p.capitalize())
    return " ".join(out)


def nome_municipio(s: str) -> str:
    """'SANTA BÁRBARA D'OESTE' -> "Santa Bárbara d'Oeste"; 'SÃO JOÃO DEL-REI' -> 'São João del-Rei'."""
    menores = {"da", "de", "do", "das", "dos", "e", "del"}

    def parte(p: str, primeira: bool) -> str:
        if "." in p:
            return p.upper()                                  # abreviações (cidades do exterior)
        if p in ROMANOS:
            return p.upper()
        if p.startswith("d'") and len(p) > 2:
            return "d'" + p[2:].capitalize()                  # d'Oeste, d'Água, d'Arco
        if "'" in p:
            return "'".join(x.capitalize() for x in p.split("'"))  # Sant'Ana
        return p if (not primeira and p in menores) else p.capitalize()

    out = []
    for i, w in enumerate(str(s).lower().split()):
        pedacos = w.split("-")
        out.append("-".join(parte(x, i == 0 and j == 0) if j == 0 else parte(x, False).capitalize()
                            if x not in menores else x for j, x in enumerate(pedacos)))
    return " ".join(out)


def _limpo(x):
    """Converte numpy/NaN para tipos JSON seguros."""
    if isinstance(x, dict):
        return {str(k): _limpo(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_limpo(v) for v in x]
    if isinstance(x, (np.floating, float)):
        f = float(x)
        return None if math.isnan(f) or math.isinf(f) else round(f, 6)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.ndarray):
        return _limpo(x.tolist())
    return x


def escrever_json(caminho: Path, dados) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(_limpo(dados), fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, caminho)


def status_projecao(pj: Projecao, pct_secoes: float) -> str:
    p = max(pj.p_vitoria_pt, 1 - pj.p_vitoria_pt)
    if pct_secoes < 0.01:
        return "aguardando"
    if pct_secoes < 0.05:
        return "preliminar"
    if p >= 0.995 and pct_secoes >= 0.10:
        return "definido"
    return "em_andamento"


class Publicador:
    def __init__(self, base: Base, destino: Path = SITE_DATA):
        self.base = base
        self.destino = destino
        self.historico: list = []
        h = destino / "historico.json"
        if h.exists():
            try:
                self.historico = json.loads(h.read_text())
            except json.JSONDecodeError:
                self.historico = []

    def publicar(self, obs: Obs, pj: Projecao, tse: dict, candidatos: dict, alertas: list, integridade: dict,
                 coleta: dict, aviso: str | None = None) -> dict:
        b = self.base
        agora = datetime.now(BRT)
        comp = comparar(b, obs)
        transf = transferencias(b, obs)
        nomes = {n: EXIBICAO.get(v, v) for n, v in
                 {13: candidatos.get(13, "PT"), b.eleicao.num_direita: candidatos.get(b.eleicao.num_direita, "PL")}.items()}
        nomes_d = {13: nome_proprio(nomes[13]), 22: nome_proprio(nomes[b.eleicao.num_direita])}
        dest = destaques(b, obs, comp, nomes_d)
        pct_secoes = tse.get("pct_secoes") if tse else pj.diag["pct_secoes_apuradas"]
        pct_secoes = pct_secoes if pct_secoes is not None else pj.diag["pct_secoes_apuradas"]
        # placar exibido = total nacional oficial do TSE; a soma dos municípios lidos fica como diagnóstico
        placar_mun = obs.v13.sum() / max(obs.v13.sum() + obs.v22.sum(), 1)
        t13, t22 = (tse or {}).get("votos_pt") or 0, (tse or {}).get("votos_pl") or 0
        placar_pt = t13 / (t13 + t22) if t13 + t22 > 0 else placar_mun

        ufs = []
        cmp_uf = {k: {u["uf"]: u for u in c["uf"]} for k, c in comp["cenarios"].items()}
        for u in pj.uf:
            g = b.ufs.index(u["uf"])
            m = b.g_uf == g
            v13, v22 = obs.v13[m].sum(), obs.v22[m].sum()
            ufs.append({
                "uf": u["uf"], "nome": NOMES_UF.get(u["uf"], u["uf"].upper()), "regiao": REGIAO.get(u["uf"]),
                "st": int(obs.n_rep[m].sum()), "ts": int(obs.N_tot[m].sum()),
                "eleitorado": float(np.where(obs.E_tot > 0, obs.E_tot, b.E1)[m].sum()),
                "pct_secoes": float(obs.n_rep[m].sum() / max(obs.N_tot[m].sum(), 1)),
                "votos_pt": v13, "votos_pl": v22, "fatia_pt": v13 / (v13 + v22) if v13 + v22 else None,
                "proj": u["fatia_pt"], "p_pt": u["p_vitoria_pt"],
                "delta": {k: cmp_uf[k].get(u["uf"], {}).get("delta_pp") for k in cmp_uf},
            })

        fs = pj.ajuste_fatia
        modelo = {
            "coeficientes": [{"nome": n, "valor": float(fs.theta[j]), "ep": float(np.sqrt(fs.cov[j, j]))}
                             for j, n in enumerate(fs.nomes)],
            "vies_ordem": float(fs.theta[fs.i_bias]), "A": fs.A, "B": fs.B, "tau_uf": fs.tau_uf,
            "tau_regiao": fs.tau_reg, "n": fs.n, "diag": pj.diag,
        }
        proj = {
            "p_pt": pj.p_vitoria_pt, "p_pl": 1 - pj.p_vitoria_pt, "fatia_pt": pj.fatia_pt,
            "margem_votos": pj.margem_votos, "votos_pt": pj.votos_pt, "votos_pl": pj.votos_pl,
            "status": status_projecao(pj, pct_secoes), "falta": pj.falta,
            "regioes": [dict(r, nome=NOMES_REGIAO.get(r["regiao"], r["regiao"])) for r in pj.regiao],
        }
        ponto = {"t": agora.isoformat(timespec="seconds"), "pct_secoes": pct_secoes, "placar_pt": placar_pt,
                 "media": pj.fatia_pt["media"], "q025": pj.fatia_pt["q025"], "q975": pj.fatia_pt["q975"],
                 "q10": pj.fatia_pt["q10"], "q90": pj.fatia_pt["q90"], "p_pt": pj.p_vitoria_pt}
        if not self.historico or self.historico[-1]["pct_secoes"] != pct_secoes:
            self.historico.append(ponto)
        resumo = {
            "versao": 1,
            "atualizado_em": agora.isoformat(timespec="seconds"),
            "eleicao": {"nome": b.eleicao.nome, "num_direita": b.eleicao.num_direita,
                        "candidatos": {"pt": nomes[13], "pl": nomes[b.eleicao.num_direita]},
                        "cenarios": {k: CENARIOS[k].rotulo for k in b.cen},
                        "terceiros": {str(n): NOMES_TERCEIROS.get(b.eleicao.base_1t, {}).get(n, f"Candidato {n}")
                                      for n in b.terceiros}},
            "tse": tse or {}, "placar_pt": placar_pt, "placar_municipios": placar_mun, "pct_secoes": pct_secoes,
            "projecao": proj, "uf": ufs, "comparacoes": comp, "destaques": dest, "transferencias": transf,
            "modelo": modelo, "integridade": integridade, "alertas": alertas[-10:], "coleta": coleta,
            "historico": self.historico[-400:],
        }
        if aviso:
            resumo["demo"] = {"texto": aviso}
        # municípios e ranking antes do resumo: quem lê o resumo novo já encontra os arquivos do mesmo ciclo
        self._municipios(obs, pj, agora)
        escrever_json(self.destino / "resumo.json", resumo)
        escrever_json(self.destino / "historico.json", self.historico)
        urnas = self.destino / "urnas" / "resumo.json"
        if not urnas.exists():  # marcador: boletins por seção ainda não publicados (evita 404 nas páginas)
            escrever_json(urnas, {"disponivel": False})
        return resumo

    def _municipios(self, obs: Obs, pj: Projecao, agora: datetime) -> None:
        b = self.base
        completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot)
        versao = agora.isoformat(timespec="seconds")  # mesma marca (atualizado_em) do resumo deste ciclo
        nomes = [nome_municipio(n) for n in b.nome]
        rk = ranking.tabela([b.ufs[g] for g in b.g_uf], b.cd_mun, nomes, obs.n_rep, obs.N_tot, obs.v13, obs.v22,
                            {k: (c["pt"] + c["dir"]) > 0 for k, c in b.cen.items()})
        escrever_json(self.destino / "ranking_municipios.json", {"atualizado_em": versao, **rk})
        for g, uf in enumerate(b.ufs):
            idx = np.flatnonzero(b.g_uf == g)
            linhas = []
            for i in idx:
                v2 = obs.v13[i] + obs.v22[i]
                delta = {}
                for k, c in b.cen.items():
                    c2 = c["pt"][i] + c["dir"][i]
                    if v2 > 0 and c2 > 0:
                        delta[k] = round(100 * (obs.v13[i] / v2 - c["pt"][i] / c2), 2)
                r = rk["linhas"][i]
                linhas.append({
                    "cd": int(b.cd_mun[i]), "nome": nomes[i],
                    "st": int(obs.n_rep[i]), "ts": int(obs.N_tot[i]), "v13": int(obs.v13[i]), "v22": int(obs.v22[i]),
                    "fatia": obs.v13[i] / v2 if v2 else None, "proj": pj.mun_media[i], "proj_dp": pj.mun_dp[i],
                    "completo": bool(completo[i]), "estagio": ranking.ESTAGIOS[r[7]], "ordem_pct": r[8], "ordem_votos": r[9],
                    "delta": delta,
                    "base": {k: (b.cen[k]["pt"][i] / (b.cen[k]["pt"][i] + b.cen[k]["dir"][i])
                                 if b.cen[k]["pt"][i] + b.cen[k]["dir"][i] else None) for k in b.cen},
                })
            escrever_json(self.destino / "municipios" / f"{uf}.json",
                          {"uf": uf, "atualizado_em": versao, "municipios": linhas})


def escrever_status(destino: Path, info: dict) -> None:
    info = dict(info)
    info["agora"] = datetime.now(BRT).isoformat(timespec="seconds")
    info["epoch"] = time.time()
    escrever_json(destino / "status.json", info)
