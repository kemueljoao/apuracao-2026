"""Servidor que imita a API de resultados do TSE, reproduzindo uma apuração histórica em tempo acelerado.

Serve exatamente os mesmos caminhos e formato JSON que o coletor consome no dia da eleição, a partir
dos boletins de urna reais (ordem real de chegada de 2022). Permite ensaiar o sistema inteiro
(coletor → modelo → publicação → site) antes do dia 25/10.

Uso: python -m eleicao.replay.mock_tse --ano 2022 --velocidade 20 --porta 8765
     python -m eleicao.run --eleicao backtest2022 --tse-base http://127.0.0.1:8765/oficial
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time

import numpy as np
from aiohttp import web

from eleicao.config import BACKTEST_2018, BACKTEST_2022
from eleicao.model.base import carregar_base
from eleicao.replay.dados import carregar_replay

NOMES = {2022: {13: "LULA", 22: "JAIR BOLSONARO"}, 2018: {13: "FERNANDO HADDAD", 17: "JAIR BOLSONARO"}}


def _s(x) -> str:
    return str(int(round(x)))


def _pct(a, b) -> str:
    return f"{100 * a / b:.2f}".replace(".", ",") if b else "0,00"


class Simulador:
    def __init__(self, ano: int, velocidade: float, atraso_ini: float):
        el = BACKTEST_2022 if ano == 2022 else BACKTEST_2018
        self.el, self.ano = el, ano
        self.base = carregar_base(el)
        self.rp = carregar_replay(self.base, ano)
        self.vel = velocidade
        self.t0 = time.time() + atraso_ini
        self.num_dir = el.num_direita
        self._cache = {}

    def segundos(self) -> float:
        return max(0.0, (time.time() - self.t0) * self.vel)

    def obs(self):
        # quantiza em passos de 5 s simulados para o ETag mudar só quando há dado novo
        seg = np.floor(self.segundos() / 5) * 5
        if seg not in self._cache:
            self._cache = {seg: self.rp.obs(seg)}
        return seg, self._cache[seg]

    def _hora(self, seg):
        return time.strftime("%H:%M:%S", time.gmtime(17 * 3600 + seg))

    def _cand(self, v13, v22):
        tot = v13 + v22
        cands = []
        for n, v in ((13, v13), (self.num_dir, v22)):
            cands.append({"n": str(n), "nmu": NOMES[self.ano][n], "vap": _s(v), "pvap": _pct(v, tot)})
        return [{"cd": "1", "agr": [{"par": [{"n": c["n"], "cand": [c]}]} for c in cands]}]

    def _bloco(self, n_tot, n_rep, e_tot, e_rep, comp, v13, v22, vb, vn, seg):
        return {
            "dt": "30/10/2022", "ht": self._hora(seg),
            "s": {"ts": _s(n_tot), "st": _s(n_rep), "pst": _pct(n_rep, n_tot)},
            "e": {"te": _s(e_tot), "est": _s(e_rep), "c": _s(comp), "a": _s(max(e_rep - comp, 0))},
            "v": {"vb": _s(vb), "tvn": _s(vn), "vv": _s(v13 + v22)},
        }

    def ab(self, uf: str) -> dict | None:
        seg, o = self.obs()
        b = self.base
        if uf not in b.ufs:
            return None
        idx = np.flatnonzero(b.uf == uf)
        abr = []
        for i in idx:
            blk = self._bloco(o.N_tot[i], o.n_rep[i], o.E_tot[i], o.e_rep[i], o.c_rep[i], 0, 0, 0, 0, seg)
            abr.append({"tpabr": "mun", "cdabr": f"{b.cd_mun[i]:05d}", "s": blk["s"], "e": blk["e"]})
        return {"ele": self.el.cd_eleicao, "t": "2", "dg": "30/10/2022", "hg": self._hora(seg), "abr": abr}

    def mun(self, uf: str, cd: int) -> dict | None:
        seg, o = self.obs()
        i = self.base.idx.get((uf, cd))
        if i is None:
            return None
        d = self._bloco(o.N_tot[i], o.n_rep[i], o.E_tot[i], o.e_rep[i], o.c_rep[i], o.v13[i], o.v22[i], o.vb[i],
                        o.vn[i], seg)
        d.update({"ele": self.el.cd_eleicao, "tpabr": "mu", "cdabr": f"{cd:05d}", "carg": self._cand(o.v13[i], o.v22[i])})
        return d

    def br(self) -> dict:
        seg, o = self.obs()
        d = self._bloco(o.N_tot.sum(), o.n_rep.sum(), o.E_tot.sum(), o.e_rep.sum(), o.c_rep.sum(), o.v13.sum(),
                        o.v22.sum(), o.vb.sum(), o.vn.sum(), seg)
        d.update({"ele": self.el.cd_eleicao, "tpabr": "br", "carg": self._cand(o.v13.sum(), o.v22.sum()),
                  "dg": "30/10/2022", "hg": self._hora(seg)})
        return d


RX_AB = re.compile(r"/dados/(\w\w)/\1-e\d+-ab\.json$")
RX_MUN = re.compile(r"/dados/(\w\w)/\1(\d{5})-c0001-e\d+-u\.json$")
RX_BR = re.compile(r"/dados/br/br-c0001-e\d+-u\.json$")


def app(sim: Simulador) -> web.Application:
    async def handler(req: web.Request):
        p = req.path
        if (m := RX_BR.search(p)):
            d = sim.br()
        elif (m := RX_AB.search(p)):
            d = sim.ab(m.group(1))
        elif (m := RX_MUN.search(p)):
            d = sim.mun(m.group(1), int(m.group(2)))
        else:
            d = None
        if d is None:
            return web.Response(status=404)
        corpo = json.dumps(d, ensure_ascii=False).encode()
        etag = '"' + hashlib.md5(corpo).hexdigest() + '"'
        if req.headers.get("If-None-Match") == etag:
            return web.Response(status=304, headers={"ETag": etag})
        resp = web.Response(body=corpo, content_type="application/json", headers={"ETag": etag})
        resp.enable_compression()
        return resp

    a = web.Application()
    a.router.add_get("/{tail:.*}", handler)
    return a


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ano", type=int, default=2022, choices=[2018, 2022])
    ap.add_argument("--velocidade", type=float, default=20.0, help="segundos simulados por segundo real")
    ap.add_argument("--atraso", type=float, default=5.0, help="segundos reais antes de começar a apuração")
    ap.add_argument("--porta", type=int, default=8765)
    a = ap.parse_args()
    sim = Simulador(a.ano, a.velocidade, a.atraso)
    print(f"TSE simulado ({a.ano}) em http://127.0.0.1:{a.porta}/oficial  velocidade {a.velocidade}x", flush=True)
    web.run_app(app(sim), host="127.0.0.1", port=a.porta, print=None, access_log=None)


if __name__ == "__main__":
    main()
