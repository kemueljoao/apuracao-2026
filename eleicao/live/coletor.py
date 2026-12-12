"""Coletor ao vivo da API pública de resultados do TSE.

Estratégia (leve para o TSE e para nós):
  1. a cada ciclo, baixa os 28 arquivos de abrangência por UF ({uf}-e{eleicao}-ab.json), que trazem,
     para cada município, seções totalizadas, eleitorado apurado e comparecimento;
  2. só para os municípios cujo progresso mudou, baixa o arquivo municipal de resultado
     ({uf}{mun}-c0001-e{eleicao}-u.json), com concorrência limitada;
  3. baixa o total nacional (br-c0001-...-u.json) para conferir a soma (checagem de integridade).
Requisições condicionais (ETag / If-Modified-Since), gzip, timeout, novas tentativas com backoff e
validação de consistência. Cada payload recebido é arquivado (gzip) para auditoria e replay.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

import aiohttp
import numpy as np

from eleicao.config import ARCHIVE_DIR, MAX_CONCURRENCY, UFS, USER_AGENT, Eleicao, url_ab, url_br, url_mun, url_uf
from eleicao.model.base import Base
from eleicao.model.projecao import Obs

log = logging.getLogger("coletor")


def _int(x, default=0) -> int:
    try:
        return int(str(x).strip() or default)
    except (TypeError, ValueError):
        return default


@dataclass
class EstadoMun:
    st: int = 0           # seções totalizadas
    ts: int = 0           # seções totais
    est: int = 0          # eleitorado das seções totalizadas
    te: int = 0           # eleitorado total
    c: int = 0            # comparecimento
    v13: int = 0
    v22: int = 0
    vb: int = 0
    vn: int = 0
    hora: str = ""
    pendente: bool = False


@dataclass
class Estado:
    mun: dict = field(default_factory=dict)          # (uf, cd) -> EstadoMun
    progresso_ab: dict = field(default_factory=dict)  # (uf, cd) -> (st, est, c)
    nacional: dict = field(default_factory=dict)
    ufs_tse: dict = field(default_factory=dict)       # uf -> seções totalizadas no arquivo da UF
    varridas: dict = field(default_factory=dict)      # uf -> (hora, total da UF, intervalo) da última varredura
    candidatos: dict = field(default_factory=dict)    # numero -> nome de urna
    ultima_mudanca: float = 0.0
    ultimo_ciclo: float = 0.0
    erros_seguidos: int = 0
    alertas: list = field(default_factory=list)


class ClienteHTTP:
    def __init__(self, sessao: aiohttp.ClientSession, arquivo: Path | None):
        self.s = sessao
        self.cache: dict[str, tuple[str | None, str | None, dict]] = {}  # url -> (etag, last-mod, json)
        self.sem = asyncio.Semaphore(MAX_CONCURRENCY)
        self.arquivo = arquivo
        self.n_req = 0
        self.n_304 = 0

    async def get_json(self, url: str, tentativas: int = 4) -> tuple[dict | None, bool]:
        """Retorna (json, mudou). Em 304 devolve o json em cache e mudou=False."""
        etag, lm, antigo = self.cache.get(url, (None, None, None))
        hdr = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
        if etag:
            hdr["If-None-Match"] = etag
        if lm:
            hdr["If-Modified-Since"] = lm
        for k in range(tentativas):
            try:
                async with self.sem:
                    self.n_req += 1
                    async with self.s.get(url, headers=hdr, timeout=aiohttp.ClientTimeout(total=20)) as r:
                        if r.status == 304:
                            self.n_304 += 1
                            return antigo, False
                        if r.status == 404:
                            return None, False
                        if r.status in (429, 500, 502, 503, 504):
                            raise aiohttp.ClientResponseError(r.request_info, (), status=r.status)
                        r.raise_for_status()
                        corpo = await r.read()
                        d = json.loads(corpo.decode("utf-8"))
                        self.cache[url] = (r.headers.get("ETag"), r.headers.get("Last-Modified"), d)
                        if self.arquivo is not None:
                            self._arquivar(url, corpo)
                        return d, True
            except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as e:
                espera = min(8.0, 0.5 * 2**k) * (0.5 + random.random())
                log.warning("falha %s (%s), nova tentativa em %.1fs", url.rsplit("/", 1)[-1], e, espera)
                await asyncio.sleep(espera)
        return antigo, False

    def _arquivar(self, url: str, corpo: bytes) -> None:
        nome = url.rsplit("/", 1)[-1].replace(".json", "")
        d = self.arquivo / time.strftime("%Y%m%d")
        d.mkdir(parents=True, exist_ok=True)
        with gzip.open(d / f"{nome}-{time.strftime('%H%M%S')}.json.gz", "wb") as fh:
            fh.write(corpo)


class Coletor:
    def __init__(self, el: Eleicao, base: Base, arquivar: bool = True, ufs: list | None = None):
        self.el = el
        self.base = base
        self.ufs = ufs or [u for u in UFS if u in base.ufs]
        self.estado = Estado()
        self.arquivar = arquivar
        self.http: ClienteHTTP | None = None
        self._sessao: aiohttp.ClientSession | None = None

    async def __aenter__(self):
        conn = aiohttp.TCPConnector(limit=MAX_CONCURRENCY * 2, ttl_dns_cache=300)
        self._sessao = aiohttp.ClientSession(connector=conn)
        self.http = ClienteHTTP(self._sessao, ARCHIVE_DIR if self.arquivar else None)
        return self

    async def __aexit__(self, *a):
        await self._sessao.close()

    # ---------------------------------------------------------------- parsing
    def _ler_ab(self, uf: str, d: dict) -> list:
        mudaram = []
        for a in d.get("abr", []):
            if a.get("tpabr") != "mun":
                continue
            chave = (uf, _int(a.get("cdabr")))
            s, e = a.get("s", {}), a.get("e", {})
            prog = (_int(s.get("st")), _int(e.get("est")), _int(e.get("c")))
            m = self.estado.mun.setdefault(chave, EstadoMun())
            m.ts, m.te = _int(s.get("ts")), _int(e.get("te"))
            if self.estado.progresso_ab.get(chave) != prog:
                self.estado.progresso_ab[chave] = prog
                if prog[0] > 0:
                    mudaram.append(chave)
        return mudaram

    def _ler_mun(self, chave: tuple, d: dict) -> None:
        m = self.estado.mun.setdefault(chave, EstadoMun())
        s, e, v = d.get("s", {}), d.get("e", {}), d.get("v", {})
        votos = {}
        for carg in d.get("carg", []):
            for agr in carg.get("agr", []):
                for par in agr.get("par", []):
                    for c in par.get("cand", []):
                        n = _int(c.get("n"))
                        votos[n] = _int(c.get("vap"))
                        if n not in self.estado.candidatos:
                            self.estado.candidatos[n] = c.get("nmu", str(n))
        novo = EstadoMun(
            st=_int(s.get("st")), ts=_int(s.get("ts")), est=_int(e.get("est")), te=_int(e.get("te")),
            c=_int(e.get("c")), v13=votos.get(13, 0), v22=votos.get(self.el.num_direita, 0),
            vb=_int(v.get("vb")), vn=_int(v.get("tvn", v.get("vn"))), hora=f"{d.get('dt', '')} {d.get('ht', '')}",
        )
        problema = self._valida(chave, m, novo)
        if problema:
            self.estado.alertas.append({"t": time.time(), "mun": f"{chave[0]}{chave[1]:05d}", "msg": problema})
            self.estado.alertas = self.estado.alertas[-50:]
            log.warning("validação %s: %s", chave, problema)
            if "inconsistente" in problema:
                m.pendente = True
                return
        prog_ab = self.estado.progresso_ab.get(chave, (0, 0, 0))
        novo.pendente = novo.st < prog_ab[0]  # CDN ainda servindo versão antiga: tenta de novo no próximo ciclo
        self.estado.mun[chave] = novo
        self.estado.ultima_mudanca = time.time()

    @staticmethod
    def _valida(chave, antigo: EstadoMun, novo: EstadoMun) -> str | None:
        if novo.st > novo.ts > 0 or novo.est > novo.te > 0:
            return "inconsistente: apurado > total"
        if novo.v13 + novo.v22 + novo.vb + novo.vn > novo.c > 0:
            return "inconsistente: votos > comparecimento"
        if novo.st < antigo.st or novo.v13 < antigo.v13 or novo.v22 < antigo.v22:
            return "retificação: contagem diminuiu (aceita, valor oficial do TSE)"
        return None

    # ---------------------------------------------------------------- ciclo
    async def ciclo(self) -> dict:
        t0 = time.time()
        el = self.el
        abs_ = await asyncio.gather(*(self.http.get_json(url_ab(el.ciclo, el.cd_eleicao, uf)) for uf in self.ufs))
        mudaram = []
        for uf, (d, _) in zip(self.ufs, abs_):
            if d:
                mudaram += self._ler_ab(uf, d)
        pend = [k for k, m in self.estado.mun.items() if m.pendente and k not in mudaram]
        alvo = mudaram + pend
        res = await asyncio.gather(*(self.http.get_json(url_mun(el.ciclo, el.cd_eleicao, uf, f"{cd:05d}"))
                                     for uf, cd in alvo))
        for chave, (d, _) in zip(alvo, res):
            if d:
                self._ler_mun(chave, d)
        dbr, _ = await self.http.get_json(url_br(el.ciclo, el.cd_eleicao))
        if dbr:
            self.estado.nacional = self._resumo_br(dbr)
        varridos = await self._conferir_ufs()
        self.estado.ultimo_ciclo = time.time()
        ok = sum(1 for d, _ in abs_ if d)
        self.estado.erros_seguidos = 0 if ok == len(self.ufs) else self.estado.erros_seguidos + 1
        return {"municipios_atualizados": len(alvo) + varridos, "ufs_ok": ok, "segundos": round(time.time() - t0, 2),
                "requisicoes": self.http.n_req, "nao_modificados": self.http.n_304}

    def ufs_atrasadas(self) -> list:
        """UFs em que o total publicado pelo TSE tem mais seções do que a soma dos municípios que já lemos."""
        soma = {}
        for (uf, _), m in self.estado.mun.items():
            soma[uf] = soma.get(uf, 0) + m.st
        return [uf for uf, st in self.estado.ufs_tse.items() if st > soma.get(uf, 0)]

    async def _conferir_ufs(self, intervalo: float = 30.0) -> int:
        """Rede de segurança: o arquivo de progresso por UF (`ab`) às vezes atrasa em relação aos arquivos de
        resultado. Lê o total de cada UF (requisição condicional, quase sempre 304) e, se ele mostrar mais
        seções do que a soma dos municípios, relê os municípios daquela UF (no máximo a cada 30 s)."""
        el = self.el
        res = await asyncio.gather(*(self.http.get_json(url_uf(el.ciclo, el.cd_eleicao, uf)) for uf in self.ufs))
        for uf, (d, _) in zip(self.ufs, res):
            if d and isinstance(d.get("s"), dict):
                self.estado.ufs_tse[uf] = _int(d["s"].get("st"))
        agora = time.time()
        alvo = []
        for uf in self.ufs_atrasadas():
            # (hora da última varredura, total da UF naquela hora, intervalo atual): se o total da UF não mudou
            # desde a última varredura, o atraso é do próprio TSE e o intervalo dobra (30 s → 5 min)
            ultima, st_antes, espera = self.estado.varridas.get(uf, (0.0, -1, intervalo))
            st_uf = self.estado.ufs_tse.get(uf, 0)
            espera = intervalo if st_uf != st_antes else min(300.0, espera * 2)
            if agora - ultima < (intervalo if st_uf != st_antes else espera / 2):
                continue
            self.estado.varridas[uf] = (agora, st_uf, espera)
            alvo += [(uf, int(cd)) for cd in self.base.cd_mun[self.base.uf == uf]]
        if not alvo:
            return 0
        log.info("varrendo %d municípios de %s (total da UF à frente do arquivo de progresso)", len(alvo),
                 sorted({u for u, _ in alvo}))
        res = await asyncio.gather(*(self.http.get_json(url_mun(el.ciclo, el.cd_eleicao, uf, f"{cd:05d}"))
                                     for uf, cd in alvo))
        for chave, (d, _) in zip(alvo, res):
            if d:
                self._ler_mun(chave, d)
        return len(alvo)

    def _resumo_br(self, d: dict) -> dict:
        s, e, v = d.get("s", {}), d.get("e", {}), d.get("v", {})
        votos = {}
        for carg in d.get("carg", []):
            for agr in carg.get("agr", []):
                for par in agr.get("par", []):
                    for c in par.get("cand", []):
                        n = _int(c.get("n"))
                        votos[n] = _int(c.get("vap"))
                        if c.get("nmu"):
                            self.estado.candidatos.setdefault(n, c["nmu"])
        return {
            "secoes_totalizadas": _int(s.get("st")), "secoes_total": _int(s.get("ts")),
            "pct_secoes": _int(s.get("st")) / max(_int(s.get("ts")), 1),
            "eleitorado": _int(e.get("te")), "eleitorado_apurado": _int(e.get("est")),
            "comparecimento": _int(e.get("c")), "abstencao": _int(e.get("a")),
            "votos_pt": votos.get(13, 0), "votos_pl": votos.get(self.el.num_direita, 0),
            "brancos": _int(v.get("vb")), "nulos": _int(v.get("tvn", v.get("vn"))),
            "hora_tse": f"{d.get('dt', '')} {d.get('ht', '')}", "dg": f"{d.get('dg', '')} {d.get('hg', '')}",
        }

    # ---------------------------------------------------------------- saída para o modelo
    def obs(self) -> Obs:
        b = self.base
        o = Obs.vazio(b.M)
        o.E_tot = b.E1.copy()
        for (uf, cd), m in self.estado.mun.items():
            i = b.idx.get((uf, cd))
            if i is None:
                continue
            o.N_tot[i], o.n_rep[i] = m.ts, m.st
            o.E_tot[i] = m.te if m.te > 0 else b.E1[i]
            o.e_rep[i], o.c_rep[i] = m.est, m.c
            o.v13[i], o.v22[i], o.vb[i], o.vn[i] = m.v13, m.v22, m.vb, m.vn
        # municípios do feed que não existem na base histórica (raro): registrados como alerta
        faltam = [k for k in self.estado.mun if k not in b.idx and self.estado.mun[k].st > 0]
        if faltam:
            self.estado.alertas.append({"t": time.time(), "msg": f"{len(faltam)} municípios sem base histórica"})
        return o

    def soma_confere(self) -> dict:
        """Compara a soma municipal com o total nacional publicado pelo TSE."""
        nac = self.estado.nacional
        if not nac:
            return {}
        s13 = sum(m.v13 for m in self.estado.mun.values())
        s22 = sum(m.v22 for m in self.estado.mun.values())
        return {"soma_pt": s13, "soma_pl": s22, "tse_pt": nac.get("votos_pt", 0), "tse_pl": nac.get("votos_pl", 0),
                "diferenca_pt": nac.get("votos_pt", 0) - s13, "diferenca_pl": nac.get("votos_pl", 0) - s22}
