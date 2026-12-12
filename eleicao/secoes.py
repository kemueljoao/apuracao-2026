"""Análise urna a urna (seção por seção), exata, contra os quatro cenários históricos.

Ao vivo o TSE só publica o agregado por município. Os boletins de cada urna saem depois, em lote
(no 1º turno de 2026: AC às 21h, SP às 23h, BA à 0h50, MG/RJ no dia seguinte) e, completos, no Portal
de Dados Abertos (BWEB, um CSV por UF, publicado em ~1 dia). Este módulo baixa o BWEB do 2º turno
assim que ele aparece e gera, para cada seção, zona e local de votação, a fatia PT×PL de hoje e nas
mesmas urnas em cada cenário — a comparação "entre urnas" exata.

Uso:
  python -m eleicao.secoes --ano 2026            # procura o BWEB do 2º turno de 2026, baixa e processa
  python -m eleicao.secoes --teste-2022          # ensaio com o 2º turno de 2022 (cenários 22T1 e 18T2)
Saída: site/data/urnas/resumo.json e site/data/urnas/<uf>/<municipio>.json
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from eleicao.config import CENARIOS, DATA_PROC, DATA_RAW, SITE_DATA
from eleicao.prep.build import ler_bweb
from eleicao.prep.download import baixar, listar_bweb
from eleicao.publicar import escrever_json, nome_proprio

K = ["uf", "cd_mun", "zona", "secao"]
MIN_VOTOS = 50  # urnas com poucos votos geram variações enormes sem significado


def descobrir_bweb_2t(ano: int) -> list:
    return listar_bweb(ano, 2)


def _cenario_secoes(chave: str) -> pd.DataFrame:
    s = pd.read_parquet(DATA_PROC / f"secoes_{chave}.parquet")
    cols = K + ["pt", "dir"] + [c for c in ("aptos", "comp", "tot", "local", "nm_local") if c in s.columns]
    s = s[cols].copy()
    if "aptos" not in s.columns:
        o = DATA_PROC / f"ordem_{chave}.parquet"
        if o.exists():
            s = s.merge(pd.read_parquet(o, columns=K + ["aptos", "comp"]), on=K, how="left")
    return s


def analisar(atual: pd.DataFrame, cenarios: list, nome_pt: str, nome_pl: str) -> tuple:
    """Junta as seções de hoje com cada cenário pela chave (UF, município, zona, seção)."""
    df = atual.copy()
    df["v2"] = df["pt"] + df["dir"]
    df["fatia"] = np.where(df["v2"] > 0, df["pt"] / df["v2"].clip(lower=1), np.nan)
    df["comparec"] = np.where(df["aptos"] > 0, df["comp"] / df["aptos"].clip(lower=1), np.nan)
    for k in cenarios:
        c = _cenario_secoes(k).rename(columns={"pt": f"pt_{k}", "dir": f"dir_{k}", "aptos": f"aptos_{k}",
                                               "comp": f"comp_{k}", "tot": f"tot_{k}", "local": f"local_{k}"})
        keep = K + [x for x in (f"pt_{k}", f"dir_{k}", f"aptos_{k}", f"comp_{k}", f"tot_{k}", f"local_{k}")
                    if x in c.columns]
        if "nm_local" in c.columns and "nm_local" not in df.columns:
            keep.append("nm_local")
        df = df.merge(c[keep], on=K, how="left")
        v2k = df[f"pt_{k}"] + df[f"dir_{k}"]
        df[f"fatia_{k}"] = np.where(v2k > 0, df[f"pt_{k}"] / v2k.clip(lower=1), np.nan)
        df[f"d_{k}"] = 100 * (df["fatia"] - df[f"fatia_{k}"])
        comp_k = df[f"comp_{k}"] if f"comp_{k}" in df else df.get(f"tot_{k}")
        if comp_k is not None and f"aptos_{k}" in df:
            df[f"dc_{k}"] = 100 * (df["comparec"] - comp_k / df[f"aptos_{k}"].clip(lower=1))
        # "Mesma urna" de verdade: mesmo local de votação e eleitorado parecido (seções renumeradas,
        # agregadas ou que mudaram de escola entre eleições geram variações falsas)
        mesmo_local = (df[f"local_{k}"] == df["local"]) if f"local_{k}" in df else True
        razao = df["aptos"] / df[f"aptos_{k}"].clip(lower=1) if f"aptos_{k}" in df else 1.0
        df[f"comparavel_{k}"] = df[f"d_{k}"].notna() & mesmo_local & (razao > 0.7) & (razao < 1.43)

    def agrega(chaves):
        cols = ["pt", "dir", "aptos", "comp"] + [c for k in cenarios for c in (f"pt_{k}", f"dir_{k}") if c in df]
        g = df.groupby(chaves, dropna=False)[cols].sum(min_count=1).reset_index()
        g["n_secoes"] = df.groupby(chaves, dropna=False).size().to_numpy()
        g["fatia"] = g["pt"] / (g["pt"] + g["dir"]).clip(lower=1)
        for k in cenarios:
            v2k = g[f"pt_{k}"] + g[f"dir_{k}"]
            g[f"d_{k}"] = 100 * (g["fatia"] - g[f"pt_{k}"] / v2k.where(v2k > 0))
        return g

    zonas = agrega(["uf", "cd_mun", "zona"])
    locais = agrega(["uf", "cd_mun", "zona", "local"])
    if "nm_local" in df.columns:
        nomes = df.dropna(subset=["nm_local"]).drop_duplicates(["uf", "cd_mun", "zona", "local"])[
            ["uf", "cd_mun", "zona", "local", "nm_local"]]
        locais = locais.merge(nomes, on=["uf", "cd_mun", "zona", "local"], how="left")
    return df, zonas, locais


def destaques_urnas(df, zonas, locais, cenarios, nomes_mun, nome_pt, nome_pl, n=15) -> dict:
    out = {"cenarios": {}}
    base_ok = df["v2"] >= MIN_VOTOS
    for k in cenarios:
        dk = f"d_{k}"
        sub = df[base_ok & df[f"comparavel_{k}"] & ((df[f"pt_{k}"] + df[f"dir_{k}"]) >= MIN_VOTOS)]
        if sub.empty:
            continue
        mel = (sub[dk] > 0).mean()

        def linhas(d, campo, asc):
            d = d.sort_values(campo, ascending=asc).head(n)
            res = []
            for r in d.itertuples(index=False):
                r = r._asdict()
                res.append({
                    "uf": r["uf"], "cd_mun": int(r["cd_mun"]), "municipio": nomes_mun.get((r["uf"], int(r["cd_mun"])), ""),
                    "zona": int(r["zona"]), "secao": int(r["secao"]) if r.get("secao") is not None else None,
                    "local": str(r.get("nm_local") or "") if "nm_local" in r else None,
                    "fatia": r["fatia"], "fatia_cen": r[f"fatia_{k}"] if f"fatia_{k}" in r else None, "delta": r[campo],
                    "votos": int(r["pt"] + r["dir"]),
                })
            return res

        zz = zonas[(zonas["pt"] + zonas["dir"]) >= 2000].dropna(subset=[dk])
        ll = locais[(locais["pt"] + locais["dir"]) >= 500].dropna(subset=[dk])
        out["cenarios"][k] = {
            "rotulo": CENARIOS[k].rotulo,
            "secoes_comparadas": int(len(sub)),
            "secoes_total": int(len(df)),
            "pct_secoes_pt_melhorou": float(mel),
            "mediana_delta": float(sub[dk].median()),
            "urnas_pt": linhas(sub, dk, False), "urnas_pl": linhas(sub, dk, True),
            "zonas_pt": linhas(zz.assign(secao=None), dk, False)[:10],
            "zonas_pl": linhas(zz.assign(secao=None), dk, True)[:10],
            "locais_pt": linhas(ll.assign(secao=None), dk, False)[:10],
            "locais_pl": linhas(ll.assign(secao=None), dk, True)[:10],
        }
    return out


def publicar(df, zonas, locais, cenarios, destino: Path, nome_pt, nome_pl, nome_eleicao: str) -> None:
    mun = pd.read_parquet(DATA_PROC / "municipios.parquet", columns=["uf", "cd_mun", "nm_mun"])
    nomes_mun = {(u, int(c)): nome_proprio(n) for u, c, n in mun.itertuples(index=False)}
    res = destaques_urnas(df, zonas, locais, cenarios, nomes_mun, nome_pt, nome_pl)
    res.update({"disponivel": True, "eleicao": nome_eleicao, "secoes": int(len(df)),
                "candidatos": {"pt": nome_pt, "pl": nome_pl}})
    escrever_json(destino / "resumo.json", res)
    r1 = lambda x: None if pd.isna(x) else round(float(x), 2)  # noqa: E731
    for (uf, cd), g in df.groupby(["uf", "cd_mun"]):
        z = zonas[(zonas["uf"] == uf) & (zonas["cd_mun"] == cd)]
        lo = locais[(locais["uf"] == uf) & (locais["cd_mun"] == cd)]
        escrever_json(destino / uf / f"{int(cd)}.json", {
            "uf": uf, "cd_mun": int(cd), "municipio": nomes_mun.get((uf, int(cd)), ""), "cenarios": cenarios,
            "zonas": [{"zona": int(r.zona), "secoes": int(r.n_secoes), "pt": int(r.pt), "pl": int(r.dir),
                       **{f"d_{k}": r1(getattr(r, f"d_{k}")) for k in cenarios}} for r in z.itertuples()],
            "locais": [{"zona": int(r.zona), "local": int(r.local), "nome": str(getattr(r, "nm_local", "") or ""),
                        "secoes": int(r.n_secoes), "pt": int(r.pt), "pl": int(r.dir),
                        **{f"d_{k}": r1(getattr(r, f"d_{k}")) for k in cenarios}} for r in lo.itertuples()],
            "secoes": [{"zona": int(r.zona), "secao": int(r.secao), "local": int(r.local), "pt": int(r.pt),
                        "pl": int(r.dir), "aptos": int(r.aptos), "comp": int(r.comp),
                        **{f"d_{k}": (r1(getattr(r, f"d_{k}")) if getattr(r, f"comparavel_{k}") else None)
                           for k in cenarios}} for r in g.itertuples()],
        })


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ano", type=int, default=2026)
    ap.add_argument("--teste-2022", action="store_true", help="ensaio com o BWEB do 2º turno de 2022")
    ap.add_argument("--destino", default=str(SITE_DATA / "urnas"))
    a = ap.parse_args()
    destino = Path(a.destino)
    if a.teste_2022:
        pasta, cenarios, num_dir, nomes, rotulo = DATA_RAW / "bweb2022", ["22T1", "18T2"], 22, ("Lula", "Jair Bolsonaro"), \
            "2º turno 2022 (ensaio)"
    else:
        pasta = DATA_RAW / f"bweb{a.ano}_2t"
        pasta.mkdir(parents=True, exist_ok=True)
        urls = descobrir_bweb_2t(a.ano)
        if not urls:
            print("O TSE ainda não publicou o BWEB do 2º turno. Tente de novo mais tarde.")
            return
        for u in urls:
            print(baixar(u, pasta / u.rsplit("/", 1)[1]), flush=True)
        cenarios, num_dir, nomes, rotulo = ["26T1", "22T2", "22T1", "18T2"], 22, ("Lula", "Flávio Bolsonaro"), \
            f"2º turno {a.ano}"
    print(f"lendo boletins em {pasta} ...", flush=True)
    atual = ler_bweb(pasta, num_dir)
    df, zonas, locais = analisar(atual, cenarios, *nomes)
    publicar(df, zonas, locais, cenarios, destino, *nomes, rotulo)
    for k in cenarios:
        ok = df[f"d_{k}"].notna()
        print(f"  {k}: {ok.sum():,} seções comparadas ({100 * ok.mean():.1f}%), mediana Δ {df.loc[ok, f'd_{k}'].median():+.2f} p.p.")
    print(f"publicado em {destino}")


if __name__ == "__main__":
    main()
