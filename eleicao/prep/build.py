"""Constrói a base histórica por seção (urna) e por município a partir dos arquivos do TSE.

Saídas em data/proc/:
  secoes_<CEN>.parquet   uma linha por seção: votos PT, direita (PL/PSL), válidos, total, brancos, nulos
                         (+ aptos/comparecimento/horário de recebimento do BU nos 2º turnos via BWEB)
  municipios.parquet     agregados por município para cada cenário + variância entre seções
  eleitorado_2026.parquet eleitorado por município (1º e 2º turno de 2026) direto da API do TSE

Uso: python -m eleicao.prep.build
"""
from __future__ import annotations

import json
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv

from eleicao.config import DATA_PROC, DATA_RAW, UFS, USER_AGENT, url_ab

KEYS = ["uf", "cd_mun", "zona", "secao"]

# NR_VOTAVEL especiais no cargo Presidente: 95 branco, 96 nulo, 97 anulado (apuração em separado)
BRANCO, NULO, ANULADO = 95, 96, 97


def _csv_member(z: zipfile.ZipFile) -> str:
    return [n for n in z.namelist() if n.lower().endswith(".csv")][0]


def _agrega_votos(df: pd.DataFrame, num_dir: int) -> pd.DataFrame:
    v = df["NR_VOTAVEL"].to_numpy()
    q = df["QT_VOTOS"].to_numpy().astype(np.int64)
    out = pd.DataFrame(
        {
            "turno": df["NR_TURNO"].to_numpy(),
            "uf": df["SG_UF"].str.lower().to_numpy(),
            "cd_mun": df["CD_MUNICIPIO"].to_numpy(),
            "zona": df["NR_ZONA"].to_numpy(),
            "secao": df["NR_SECAO"].to_numpy(),
            "pt": np.where(v == 13, q, 0),
            "dir": np.where(v == num_dir, q, 0),
            "val": np.where((v != BRANCO) & (v != NULO) & (v != ANULADO), q, 0),
            "branco": np.where(v == BRANCO, q, 0),
            "nulo": np.where((v == NULO) | (v == ANULADO), q, 0),
            "tot": q,
        }
    )
    return out.groupby(["turno"] + KEYS, sort=False).sum().reset_index()


def ler_votacao_secao(path: Path, num_dir: int):
    """Lê votacao_secao_<ano>_BR.zip em streaming.

    Retorna (votos por seção, local por seção, nomes de municípios, votos por candidato e município)."""
    cols = {
        "NR_TURNO": pa.int8(), "SG_UF": pa.string(), "CD_MUNICIPIO": pa.int32(), "NM_MUNICIPIO": pa.string(),
        "NR_ZONA": pa.int16(), "NR_SECAO": pa.int16(), "CD_CARGO": pa.int16(), "NR_VOTAVEL": pa.int32(),
        "QT_VOTOS": pa.int32(), "NR_LOCAL_VOTACAO": pa.int32(), "NM_LOCAL_VOTACAO": pa.string(),
    }
    z = zipfile.ZipFile(path)
    reader = pacsv.open_csv(
        z.open(_csv_member(z)),
        read_options=pacsv.ReadOptions(encoding="latin1", block_size=64 << 20),
        parse_options=pacsv.ParseOptions(delimiter=";"),
        convert_options=pacsv.ConvertOptions(include_columns=list(cols), column_types=cols),
    )
    partes, locais, nomes, cands = [], [], {}, []
    for batch in reader:
        df = batch.to_pandas()
        df = df[df["CD_CARGO"] == 1]
        if df.empty:
            continue
        partes.append(_agrega_votos(df, num_dir))
        cands.append(
            df.groupby(["NR_TURNO", "SG_UF", "CD_MUNICIPIO", "NR_VOTAVEL"], sort=False)["QT_VOTOS"].sum().reset_index()
        )
        loc = df.drop_duplicates(["NR_TURNO", "SG_UF", "CD_MUNICIPIO", "NR_ZONA", "NR_SECAO"])
        locais.append(
            pd.DataFrame(
                {
                    "turno": loc["NR_TURNO"].to_numpy(), "uf": loc["SG_UF"].str.lower().to_numpy(),
                    "cd_mun": loc["CD_MUNICIPIO"].to_numpy(), "zona": loc["NR_ZONA"].to_numpy(),
                    "secao": loc["NR_SECAO"].to_numpy(), "local": loc["NR_LOCAL_VOTACAO"].to_numpy(),
                    "nm_local": loc["NM_LOCAL_VOTACAO"].to_numpy(),
                }
            )
        )
        for (uf, cd, nm) in df[["SG_UF", "CD_MUNICIPIO", "NM_MUNICIPIO"]].drop_duplicates().itertuples(index=False):
            nomes[(uf.lower(), int(cd))] = nm
        print(f"    {path.name}: {sum(len(p) for p in partes):,} linhas agregadas", end="\r", flush=True)
    print()
    votos = pd.concat(partes).groupby(["turno"] + KEYS, sort=False).sum().reset_index()
    locais_df = pd.concat(locais).drop_duplicates(["turno"] + KEYS)
    nomes_df = pd.DataFrame([(k[0], k[1], v) for k, v in nomes.items()], columns=["uf", "cd_mun", "nm_mun"])
    cand = pd.concat(cands).groupby(["NR_TURNO", "SG_UF", "CD_MUNICIPIO", "NR_VOTAVEL"])["QT_VOTOS"].sum().reset_index()
    cand.columns = ["turno", "uf", "cd_mun", "nr", "votos"]
    cand["uf"] = cand["uf"].str.lower()
    return votos, locais_df, nomes_df, cand


def ler_bweb(pasta: Path, num_dir: int) -> pd.DataFrame:
    """Lê os BWEB (boletins de urna) do 2º turno: votos + aptos + comparecimento + horário do BU."""
    partes = []
    for f in sorted(pasta.glob("*.zip")):
        z = zipfile.ZipFile(f)
        df = pd.read_csv(z.open(_csv_member(z)), sep=";", encoding="latin1", dtype=str)
        df.columns = [c.upper().replace(" ", "") for c in df.columns]
        df = df[df["CD_CARGO_PERGUNTA"] == "1"]
        # Alguns arquivos trazem NR_VOTAVEL = "#NULO#"; nesse caso o tipo do votável decide.
        tipo = pd.to_numeric(df["CD_TIPO_VOTAVEL"], errors="coerce").fillna(-1).astype(int)
        v = pd.to_numeric(df["NR_VOTAVEL"], errors="coerce")
        v = v.fillna(tipo.map({2: BRANCO, 3: NULO}).fillna(ANULADO)).astype(int).to_numpy()
        q = df["QT_VOTOS"].astype(np.int64).to_numpy()
        tem_t = "DT_BU_RECEBIDO" in df.columns
        out = pd.DataFrame(
            {
                "uf": df["SG_UF"].str.lower().to_numpy(),
                "cd_mun": df["CD_MUNICIPIO"].astype(np.int32).to_numpy(),
                "zona": df["NR_ZONA"].astype(np.int16).to_numpy(),
                "secao": df["NR_SECAO"].astype(np.int16).to_numpy(),
                "local": df["NR_LOCAL_VOTACAO"].astype(np.int32).to_numpy(),
                "aptos": df["QT_APTOS"].astype(np.int32).to_numpy(),
                "comp": df["QT_COMPARECIMENTO"].astype(np.int32).to_numpy(),
                "t_rec": pd.to_datetime(df["DT_BU_RECEBIDO"], format="%d/%m/%Y %H:%M:%S").to_numpy()
                if tem_t else np.datetime64("NaT"),
                "t_enc": pd.to_datetime(df["DT_ENCERRAMENTO"], format="%d/%m/%Y %H:%M:%S", errors="coerce").to_numpy(),
                "agregadas": (df["DS_AGREGADAS"] != "#NULO#").to_numpy(),
                "pt": np.where(v == 13, q, 0),
                "dir": np.where(v == num_dir, q, 0),
                "val": np.where((v != BRANCO) & (v != NULO) & (v != ANULADO), q, 0),
                "branco": np.where(v == BRANCO, q, 0),
                "nulo": np.where((v == NULO) | (v == ANULADO), q, 0),
                "tot": q,
            }
        )
        g = out.groupby(KEYS, sort=False)
        firsts = g[["local", "aptos", "comp", "t_rec", "t_enc", "agregadas"]].first()
        somas = g[["pt", "dir", "val", "branco", "nulo", "tot"]].sum()
        partes.append(firsts.join(somas).reset_index())
        print(f"    {f.name}: {len(partes[-1]):,} seções", end="\r", flush=True)
    print()
    return pd.concat(partes, ignore_index=True)


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def eleitorado_2026() -> pd.DataFrame:
    """Eleitorado e nº de seções por município (1º e 2º turno 2026), da API de resultados."""
    linhas = []
    for eleicao, col in (("6257", "t1"), ("6258", "t2")):
        for uf in UFS:
            d = _get_json(url_ab("ele2026", eleicao, uf))
            for a in d["abr"]:
                if a["tpabr"] != "mun":
                    continue
                linhas.append(
                    {"uf": uf, "cd_mun": int(a["cdabr"]), "turno": col,
                     "te": int(a["e"]["te"]), "ts": int(a["s"]["ts"])}
                )
    df = pd.DataFrame(linhas).pivot_table(index=["uf", "cd_mun"], columns="turno", values=["te", "ts"])
    df.columns = [f"{a}_{b}" for a, b in df.columns]
    return df.reset_index()


def stats_intramunicipio(sec: pd.DataFrame, prefixo: str) -> pd.DataFrame:
    """Variância (ponderada por votos) do logit da fatia PT entre seções de cada município.

    É o que permite tratar um município parcialmente apurado de forma estatisticamente correta:
    sem saber QUAIS seções chegaram, a média das já apuradas difere da média do município
    com variância ~ (1-f) * S² / n.
    """
    w = (sec["pt"] + sec["dir"]).to_numpy(dtype=float)
    lg = np.log((sec["pt"].to_numpy() + 0.5) / (sec["dir"].to_numpy() + 0.5))
    df = pd.DataFrame({"uf": sec["uf"], "cd_mun": sec["cd_mun"], "w": w, "wl": w * lg, "wl2": w * lg * lg, "w2": w * w})
    df = df[df["w"] > 0]
    g = df.groupby(["uf", "cd_mun"]).agg(n=("w", "size"), sw=("w", "sum"), swl=("wl", "sum"), swl2=("wl2", "sum"), sw2=("w2", "sum"))
    mean = g["swl"] / g["sw"]
    var = (g["swl2"] / g["sw"] - mean**2).clip(lower=0) * g["n"] / (g["n"] - 1).clip(lower=1)
    n_eff = g["sw"] ** 2 / g["sw2"]
    return pd.DataFrame(
        {f"{prefixo}_s2": var, f"{prefixo}_nsec": g["n"], f"{prefixo}_neff_ratio": n_eff / g["n"]}
    ).reset_index()


def main() -> None:
    DATA_PROC.mkdir(parents=True, exist_ok=True)
    nomes_all = []
    for ano, num_dir in ((2018, 17), (2022, 22), (2026, 22)):
        print(f"[votacao_secao {ano}]")
        votos, locais, nomes, cand = ler_votacao_secao(DATA_RAW / f"votacao_secao_{ano}_BR.zip", num_dir)
        nomes_all.append(nomes)
        for turno in sorted(votos["turno"].unique()):
            key = f"{str(ano)[2:]}T{turno}"
            cand[cand["turno"] == turno].drop(columns="turno").to_parquet(
                DATA_PROC / f"mun_cand_{key}.parquet", index=False
            )
            v = votos[votos["turno"] == turno].drop(columns="turno")
            loc = locais[locais["turno"] == turno].drop(columns="turno")
            v = v.merge(loc, on=KEYS, how="left")
            if key in ("18T2", "22T2"):
                continue  # 2º turnos vêm do BWEB (que tem aptos e horário do BU)
            v.to_parquet(DATA_PROC / f"secoes_{key}.parquet", index=False)
            print(f"  -> secoes_{key}: {len(v):,} seções, PT={v.pt.sum():,} DIR={v.dir.sum():,} válidos={v.val.sum():,}")

    for ano, num_dir in ((2018, 17), (2022, 22)):
        print(f"[bweb 2º turno {ano}]")
        b = ler_bweb(DATA_RAW / f"bweb{ano}", num_dir)
        key = f"{str(ano)[2:]}T2"
        b.to_parquet(DATA_PROC / f"secoes_{key}.parquet", index=False)
        print(f"  -> secoes_{key}: {len(b):,} seções, PT={b.pt.sum():,} DIR={b.dir.sum():,} aptos={b.aptos.sum():,}")

    print("[eleitorado 2026 via API do TSE]")
    el = eleitorado_2026()
    el.to_parquet(DATA_PROC / "eleitorado_2026.parquet", index=False)
    print(f"  -> {len(el):,} municípios, eleitorado 2º turno = {el.te_t2.sum():,.0f}")

    print("[municípios]")
    nomes = pd.concat(nomes_all).drop_duplicates(["uf", "cd_mun"], keep="last")
    mun = nomes.copy()
    for key in ("18T1", "18T2", "22T1", "22T2", "26T1"):
        s = pd.read_parquet(DATA_PROC / f"secoes_{key}.parquet")
        cols = ["pt", "dir", "val", "tot", "branco", "nulo"] + (["aptos", "comp"] if "aptos" in s else [])
        agg = s.groupby(["uf", "cd_mun"])[cols].sum()
        agg.columns = [f"{key}_{c}" for c in agg.columns]
        mun = mun.merge(agg.reset_index(), on=["uf", "cd_mun"], how="outer")
        if key.endswith("T1") or key == "22T2":
            mun = mun.merge(stats_intramunicipio(s, key), on=["uf", "cd_mun"], how="left")
    mun = mun.merge(el, on=["uf", "cd_mun"], how="outer")
    mun.to_parquet(DATA_PROC / "municipios.parquet", index=False)
    print(f"  -> municipios: {len(mun):,} linhas")
    for key in ("18T2", "22T1", "22T2", "26T1"):
        pt, dr = mun[f"{key}_pt"].sum(), mun[f"{key}_dir"].sum()
        print(f"     {key}: PT {pt:,.0f}  DIR {dr:,.0f}  PT/(PT+DIR) = {pt/(pt+dr):.4%}")


if __name__ == "__main__":
    main()
