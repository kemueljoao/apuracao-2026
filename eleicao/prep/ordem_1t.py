"""Extrai dos BWEB do 1º turno o horário de chegada de cada seção, aptos e comparecimento.

A ordem em que as urnas de cada município chegaram no 1º turno (mesmos locais, mesmas juntas,
mesmos pontos de transmissão) é o melhor preditor de QUAIS seções já chegaram quando o TSE informa
apenas "37% das seções do município". Saída: data/proc/ordem_<AA>T1.parquet

Uso: python -m eleicao.prep.ordem_1t 2026     (dia da eleição: ordem do 1º turno de 2026)
     python -m eleicao.prep.ordem_1t 2022     (backtest: ordem do 1º turno de 2022)
"""
from __future__ import annotations

import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from eleicao.config import DATA_PROC, DATA_RAW

COLS = {
    "SG_UF": pa.string(), "CD_MUNICIPIO": pa.int32(), "NR_ZONA": pa.int16(), "NR_SECAO": pa.int16(),
    "CD_CARGO_PERGUNTA": pa.int16(), "DT_BU_RECEBIDO": pa.string(), "QT_APTOS": pa.int32(),
    "QT_COMPARECIMENTO": pa.int32(),
}


def ler(f: Path) -> pd.DataFrame:
    z = zipfile.ZipFile(f)
    nome = [n for n in z.namelist() if n.lower().endswith(".csv")][0]
    reader = pacsv.open_csv(
        z.open(nome),
        read_options=pacsv.ReadOptions(encoding="latin1", block_size=64 << 20),
        parse_options=pacsv.ParseOptions(delimiter=";"),
        convert_options=pacsv.ConvertOptions(include_columns=list(COLS), column_types=COLS),
    )
    partes = []
    for batch in reader:
        t = pa.Table.from_batches([batch])
        t = t.filter(pc.equal(t["CD_CARGO_PERGUNTA"], 1))
        if t.num_rows:
            partes.append(t.drop(["CD_CARGO_PERGUNTA"]).to_pandas().drop_duplicates(["CD_MUNICIPIO", "NR_ZONA", "NR_SECAO"]))
    df = pd.concat(partes).drop_duplicates(["CD_MUNICIPIO", "NR_ZONA", "NR_SECAO"])
    # 2026 usa ISO (2026-10-04 18:25:49); anos anteriores, dd/mm/aaaa. Horário de Brasília.
    t = pd.to_datetime(df["DT_BU_RECEBIDO"], format="ISO8601", errors="coerce")
    df["t_rec"] = t.fillna(pd.to_datetime(df["DT_BU_RECEBIDO"], format="%d/%m/%Y %H:%M:%S", errors="coerce"))
    out = pd.DataFrame({
        "uf": df["SG_UF"].str.lower(), "cd_mun": df["CD_MUNICIPIO"], "zona": df["NR_ZONA"], "secao": df["NR_SECAO"],
        "t_rec": df["t_rec"], "aptos": df["QT_APTOS"], "comp": df["QT_COMPARECIMENTO"],
    })
    print(f"  {f.name}: {len(out):,} seções", flush=True)
    return out


def main() -> None:
    ano = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    pasta = DATA_RAW / ("bweb2026" if ano == 2026 else f"bweb{ano}_1t")
    arquivos = sorted(pasta.glob("bweb_1t_*.zip"), key=lambda p: -p.stat().st_size)
    with ThreadPoolExecutor(max_workers=4) as ex:
        dfs = list(ex.map(ler, arquivos))
    df = pd.concat(dfs, ignore_index=True)
    nome = f"ordem_{str(ano)[2:]}T1"
    df.to_parquet(DATA_PROC / f"{nome}.parquet", index=False)
    print(f"{nome}: {len(df):,} seções, aptos={df.aptos.sum():,}, sem horário={df.t_rec.isna().sum():,}")
    print(df.t_rec.describe())


if __name__ == "__main__":
    main()
