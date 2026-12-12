"""Baixa a base histórica do Portal de Dados Abertos do TSE (com retomada e verificação SHA-512).

Uso: python -m eleicao.prep.download [--ordem-2026] [--backtest]
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from eleicao.config import DATA_RAW, DOWNLOADS, USER_AGENT


def _get(url: str, dest: Path, tries: int = 6) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, tries + 1):
        try:
            have = tmp.stat().st_size if tmp.exists() else 0
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            if have:
                req.add_header("Range", f"bytes={have}-")
            with urllib.request.urlopen(req, timeout=60) as r:
                mode = "ab" if have and r.status == 206 else "wb"
                with open(tmp, mode) as f:
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
            tmp.rename(dest)
            return
        except Exception as e:  # noqa: BLE001 - rede instável: tenta de novo
            print(f"  ! {dest.name}: tentativa {attempt} falhou ({e})", flush=True)
            time.sleep(min(30, 2**attempt))
    raise RuntimeError(f"falha ao baixar {url}")


def _sha_ok(url: str, dest: Path) -> bool | None:
    """True/False se o TSE publica .sha512 para o arquivo; None se não publica."""
    try:
        req = urllib.request.Request(url + ".sha512", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            expected = r.read().decode().split()[0].strip().lower()
    except Exception:  # noqa: BLE001
        return None
    h = hashlib.sha512()
    with open(dest, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest() == expected


def baixar(url: str, dest: Path) -> str:
    if dest.exists():
        return f"ok (já existe) {dest.name}"
    _get(url, dest)
    ok = _sha_ok(url, dest)
    if ok is False:
        dest.unlink()
        raise RuntimeError(f"SHA-512 não confere: {dest.name}")
    return f"ok {dest.name} ({dest.stat().st_size/1e6:.1f} MB){' sha512 ✓' if ok else ''}"


CKAN = "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=resultados-{ano}-boletim-de-urna"


def listar_bweb(ano: int, turno: int) -> list:
    """URLs dos BWEB (boletins de urna, um zip por UF) direto do Portal de Dados Abertos do TSE."""
    req = urllib.request.Request(CKAN.format(ano=ano), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode())
    padrao = f"bweb_{turno}t_"
    return [x["url"] for x in d["result"]["resources"]
            if padrao in x["url"].lower() and x["url"].lower().endswith(".zip")]


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ordem-2026", action="store_true",
                    help="também baixa o BWEB do 1º turno de 2026 (~5 GB): ordem de chegada das seções")
    ap.add_argument("--backtest", action="store_true",
                    help="também baixa o BWEB do 1º turno de 2022 (~5 GB): validação do modelo")
    a = ap.parse_args()
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    jobs = [(u, DATA_RAW / n) for n, u in DOWNLOADS.items()]
    pastas = [(2018, 2, "bweb2018"), (2022, 2, "bweb2022")]
    if a.ordem_2026:
        pastas.append((2026, 1, "bweb2026"))
    if a.backtest:
        pastas.append((2022, 1, "bweb2022_1t"))
    for ano, turno, pasta in pastas:
        d = DATA_RAW / pasta
        d.mkdir(exist_ok=True)
        urls = listar_bweb(ano, turno)
        print(f"{ano} {turno}º turno: {len(urls)} arquivos BWEB", flush=True)
        jobs += [(u, d / u.rsplit("/", 1)[1]) for u in urls]
    falhas = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in [ex.submit(baixar, u, d) for u, d in jobs]:
            try:
                print(fut.result(), flush=True)
            except Exception as e:  # noqa: BLE001
                falhas += 1
                print(f"ERRO {e}", flush=True)
    print(f"concluído: {len(jobs) - falhas}/{len(jobs)} arquivos", flush=True)
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
