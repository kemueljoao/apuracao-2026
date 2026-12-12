"""Monta uma cópia do site com a noite de 30/10/2022 reproduzida (para ensaio visual e demonstração).

Uso: python -m eleicao.demo --minuto 40            -> demo/ (as três páginas, servir com http.server)
     python -m eleicao.demo --minuto 40 --artefato -> demo_artefato/ (as duas páginas com CSS/JS embutidos
                                                     e só os arquivos de urna das capitais)
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

from eleicao.config import ROOT, SITE_DIR

CAPITAIS = {  # para a demonstração enxuta: só os arquivos de urna das capitais
    "ac": "RIO BRANCO", "al": "MACEIÓ", "am": "MANAUS", "ap": "MACAPÁ", "ba": "SALVADOR", "ce": "FORTALEZA",
    "df": "BRASÍLIA", "es": "VITÓRIA", "go": "GOIÂNIA", "ma": "SÃO LUÍS", "mg": "BELO HORIZONTE",
    "ms": "CAMPO GRANDE", "mt": "CUIABÁ", "pa": "BELÉM", "pb": "JOÃO PESSOA", "pe": "RECIFE", "pi": "TERESINA",
    "pr": "CURITIBA", "rj": "RIO DE JANEIRO", "rn": "NATAL", "ro": "PORTO VELHO", "rr": "BOA VISTA",
    "rs": "PORTO ALEGRE", "sc": "FLORIANÓPOLIS", "se": "ARACAJU", "sp": "SÃO PAULO", "to": "PALMAS",
}


def _py(*args) -> None:
    subprocess.run([sys.executable, "-W", "ignore", "-m", *args], check=True, cwd=ROOT)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minuto", type=float, default=40)
    ap.add_argument("--artefato", action="store_true")
    a = ap.parse_args()
    demo = ROOT / "demo"
    (demo / "data").mkdir(parents=True, exist_ok=True)
    for f in ("index.html", "analise.html", "mapa.html", "style.css"):
        shutil.copy(SITE_DIR / f, demo / f)
    for d in ("js", "geo"):
        if (demo / d).exists():
            shutil.rmtree(demo / d)
        shutil.copytree(SITE_DIR / d, demo / d)
    (demo / "app.js").unlink(missing_ok=True)  # versão antiga, de página única
    _py("eleicao.replay.snapshot", "--ano", "2022", "--minuto", str(a.minuto), "--destino", str(demo / "data"))
    bt = SITE_DIR / "data" / "backtest_2022.json"
    if bt.exists():
        shutil.copy(bt, demo / "data" / bt.name)
    if not (demo / "data" / "urnas" / "resumo.json").exists():
        _py("eleicao.secoes", "--teste-2022", "--destino", str(demo / "data" / "urnas"))
    print(f"demo pronta em {demo}")
    if not a.artefato:
        return

    art = ROOT / "demo_artefato"
    if art.exists():
        shutil.rmtree(art)
    (art / "data" / "urnas").mkdir(parents=True)
    css = (demo / "style.css").read_text(encoding="utf-8")
    comum = (demo / "js" / "comum.js").read_text(encoding="utf-8")

    def montar(nome_html: str, script: str, documento_completo: bool) -> str:
        """CSS e JS embutidos (a página do artefato não carrega arquivos de script próprios)."""
        html = (demo / nome_html).read_text(encoding="utf-8")
        head = re.search(r"<head>(.*?)</head>", html, re.S).group(1)
        body = re.search(r"<body>(.*?)</body>", html, re.S).group(1)
        titulo = re.search(r"<title>.*?</title>", head, re.S).group(0)
        fontes = "\n".join(re.findall(r'<link rel="(?:preconnect|stylesheet)" href="https://fonts[^>]*>', head))
        js = (demo / "js" / script).read_text(encoding="utf-8")
        miolo = (f"<style>\n{css}\n</style>\n{body}\n<script>\n{comum}\n</script>\n<script>\n{js}\n</script>\n")
        if documento_completo:
            return ('<!doctype html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
                    '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
                    f"{titulo}\n{fontes}\n</head>\n<body>\n{miolo}</body>\n</html>\n")
        return f'{titulo}\n<meta name="claude:viewport-fit-sides" content="cover">\n{fontes}\n{miolo}'

    (art / "index.html").write_text(montar("index.html", "apuracao.js", False), encoding="utf-8")
    (art / "analise.html").write_text(montar("analise.html", "analise.js", True), encoding="utf-8")
    for p in (demo / "data").glob("*.json"):
        shutil.copy(p, art / "data" / p.name)
    shutil.copytree(demo / "data" / "municipios", art / "data" / "municipios")
    shutil.copy(demo / "data" / "urnas" / "resumo.json", art / "data" / "urnas" / "resumo.json")
    import pandas as pd

    from eleicao.config import DATA_PROC
    mun = pd.read_parquet(DATA_PROC / "municipios.parquet", columns=["uf", "cd_mun", "nm_mun"])
    codigos = {u: int(c) for u, c, n in mun.itertuples(index=False) if CAPITAIS.get(u) == n}
    for uf, cd in codigos.items():
        src = demo / "data" / "urnas" / uf / f"{cd}.json"
        if src.exists():
            (art / "data" / "urnas" / uf).mkdir(exist_ok=True)
            shutil.copy(src, art / "data" / "urnas" / uf / src.name)
    n = sum(1 for _ in art.rglob("*") if _.is_file())
    print(f"artefato pronto em {art} ({n} arquivos)")


if __name__ == "__main__":
    main()
