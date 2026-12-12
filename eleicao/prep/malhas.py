"""Malhas do IBGE -> contornos SVG compactos para a página Mapa Eleitoral (site/geo/).

Entrada (baixada uma vez, ver PUBLICACAO.md):
  brasil_ufs.json          API de malhas v3 do IBGE, país com divisão por UF, qualidade mínima
  uf_{código IBGE}.json    uma por estado, com divisão por município, qualidade mínima
  mun-e006258-cm.json      configuração de municípios do TSE (traz o código IBGE "cdi" de cada um)

Saída: site/geo/brasil.json (estados) e site/geo/{uf}.json (municípios do estado, já com o código do TSE).
Coordenadas projetadas uma vez aqui (equiretangular com correção de cos 15° S, 1 unidade ≈ 0,001°), em
inteiros e com deslocamentos relativos no caminho SVG, para o navegador só desenhar.

Autossuficiente (sem importar o projeto) para rodar isolado sobre arquivos baixados:
  python -I eleicao/prep/malhas.py data/raw/ibge site/geo
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

K = 1000.0                      # unidades por grau
LON0, LAT0 = -74.5, 5.5         # canto noroeste: tudo fica positivo
COS = math.cos(math.radians(15.0))
LON_OCEANICAS = -30.0           # Trindade e Martim Vaz (ES): desenhadas, mas fora dos enquadramentos

UF_IBGE = {
    "11": "ro", "12": "ac", "13": "am", "14": "rr", "15": "pa", "16": "ap", "17": "to", "21": "ma", "22": "pi",
    "23": "ce", "24": "rn", "25": "pb", "26": "pe", "27": "al", "28": "se", "29": "ba", "31": "mg", "32": "es",
    "33": "rj", "35": "sp", "41": "pr", "42": "sc", "43": "rs", "50": "ms", "51": "mt", "52": "go", "53": "df",
}


def proj(lon: float, lat: float) -> tuple[int, int]:
    return round((lon - LON0) * COS * K), round((LAT0 - lat) * K)


def poligonos(geom: dict) -> list:
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return geom["coordinates"]
    return []


def anel(coords: list) -> list:
    pts = []
    for lon, lat in coords:
        p = proj(lon, lat)
        if not pts or p != pts[-1]:
            pts.append(p)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    return pts if len(set(pts)) >= 3 else []


def area(pts: list) -> float:
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2


def centro(pts: list) -> list:
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-9:
        return [round(sum(x for x, _ in pts) / len(pts)), round(sum(y for _, y in pts) / len(pts))]
    return [round(cx / (3 * a)), round(cy / (3 * a))]


def caixa(listas: list) -> list:
    xs = [x for pts in listas for x, _ in pts]
    ys = [y for pts in listas for _, y in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def caminho(aneis: list) -> str:
    """'M x y l dx dy ...z' por anel; o sinal de menos já separa números."""
    partes = []
    for pts in aneis:
        x0, y0 = pts[0]
        nums = []
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            nums += [xb - xa, yb - ya]
        txt = f"M{x0} {y0}"
        if nums:
            txt += "l" + " ".join(str(n) for n in nums).replace(" -", "-")
        partes.append(txt + "z")
    return "".join(partes)


def forma(geom: dict) -> dict | None:
    """Caminho de todos os anéis; enquadramento e centro do maior polígono (ilhas distantes não puxam o zoom)."""
    exteriores, todos = [], []
    for poly in poligonos(geom):
        aneis = [a for a in (anel(r) for r in poly) if a]
        if not aneis:
            continue
        exteriores.append(aneis[0])
        todos += aneis
    if not exteriores:
        return None
    maior = max(exteriores, key=area)
    return {"d": caminho(todos), "caixa": caixa([maior]), "c": centro(maior), "_ext": exteriores}


def foco(exteriores: list) -> list:
    """Enquadramento de um estado: polígonos com pelo menos 1% do maior, sem as ilhas oceânicas."""
    a_max = max(area(p) for p in exteriores)
    lim = (LON_OCEANICAS - LON0) * COS * K
    sel = [p for p in exteriores if area(p) >= 0.01 * a_max and min(x for x, _ in p) < lim] or exteriores
    return caixa(sel)


def main(origem: Path, destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    cm = json.loads((origem / "mun-e006258-cm.json").read_text(encoding="utf-8"))
    tse = {m["cdi"]: (a["cd"], int(m["cd"]), m["nm"]) for a in cm["abr"] for m in a["mu"] if m.get("cdi")}
    total = sem_par = 0
    for cod, uf in UF_IBGE.items():
        g = json.loads((origem / f"uf_{cod}.json").read_text(encoding="utf-8"))
        muns, ext_uf = [], []
        for f in g["features"]:
            cdi = str(f["properties"]["codarea"])
            par = tse.get(cdi)
            fm = forma(f["geometry"])
            if fm is None:
                continue
            ext_uf += fm.pop("_ext")
            if par is None or par[0] != uf:
                sem_par += 1
                print(f"aviso: município IBGE {cdi} sem par no TSE em {uf}", file=sys.stderr)
                continue
            muns.append({"cd": par[1], "ibge": int(cdi), "nome": par[2], **fm})
        muns.sort(key=lambda m: m["cd"])
        total += len(muns)
        (destino / f"{uf}.json").write_text(json.dumps({"uf": uf, "caixa": foco(ext_uf), "municipios": muns},
                                                       ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    br = json.loads((origem / "brasil_ufs.json").read_text(encoding="utf-8"))
    ufs, ext_br = [], []
    for f in br["features"]:
        uf = UF_IBGE.get(str(f["properties"]["codarea"]))
        fm = forma(f["geometry"]) if uf else None
        if fm is None:
            continue
        ext = fm.pop("_ext")
        fm["caixa"] = foco(ext)
        lim = (LON_OCEANICAS - LON0) * COS * K
        ext_br += [p for p in ext if min(x for x, _ in p) < lim]
        ufs.append({"uf": uf, **fm})
    ufs.sort(key=lambda u: u["uf"])
    (destino / "brasil.json").write_text(json.dumps({"caixa": caixa(ext_br), "ufs": ufs},
                                                    ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{total} municípios em {len(UF_IBGE)} estados; {len(ufs)} estados no mapa nacional; {sem_par} sem par no TSE")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
