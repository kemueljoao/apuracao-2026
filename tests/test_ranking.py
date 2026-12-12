"""Testes do ranking da apuração (eleicao/ranking.py) e do arquivo publicado data/ranking_municipios.json.

Uso: python -m unittest tests.test_ranking -v
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from eleicao import ranking
from eleicao.config import BACKTEST_2022
from eleicao.model.base import carregar_base
from eleicao.model.projecao import Hiper, projetar
from eleicao.publicar import Publicador
from eleicao.replay.dados import carregar_replay


def _tab(muns, cen=None):
    """muns: lista de (uf, cd, nome, st, ts, v13, v22)."""
    uf, cd, nome, st, ts, v13, v22 = (list(x) for x in zip(*muns))
    cen = cen or {"26T1": np.ones(len(muns), dtype=bool)}
    return ranking.tabela(uf, cd, nome, st, ts, v13, v22, cen)


def _ordem(t, modo, filtro=None):
    c = t["campos"]
    linhas = [dict(zip(c, r)) for r in t["linhas"]]
    if filtro:
        linhas = [x for x in linhas if filtro(x)]
    return [x["nome"] for x in sorted(linhas, key=lambda x: x[f"ordem_{modo}"])]


# exemplo do enunciado: A 100% 150 mil, B 100% 12 mil, C 85% 500 mil, D 15% 1,2 milhão
EXEMPLO = [
    ("sp", 1, "B", 100, 100, 6_000, 6_000),
    ("sp", 2, "D", 15, 100, 600_000, 600_000),
    ("sp", 3, "A", 100, 100, 75_000, 75_000),
    ("sp", 4, "C", 85, 100, 250_000, 250_000),
]


class Ordenacao(unittest.TestCase):
    def test_dois_concluidos_mais_votos_primeiro(self):
        t = _tab(EXEMPLO)
        self.assertEqual(_ordem(t, "pct")[:2], ["A", "B"])

    def test_modo_decide_entre_concluido_pequeno_e_parcial_grande(self):
        t = _tab(EXEMPLO)
        self.assertEqual(_ordem(t, "pct"), ["A", "B", "C", "D"])
        self.assertEqual(_ordem(t, "votos"), ["D", "C", "A", "B"])

    def test_nome_so_desempata(self):
        t = _tab([("sp", 1, "Óleo", 50, 100, 10, 10), ("sp", 2, "Ilhabela", 50, 100, 10, 10),
                  ("sp", 3, "Bauru", 50, 100, 10, 11)])
        self.assertEqual(_ordem(t, "pct"), ["Bauru", "Ilhabela", "Óleo"])   # Bauru tem mais votos
        self.assertEqual(_ordem(t, "votos"), ["Bauru", "Ilhabela", "Óleo"])  # nome sem acento: I < O

    def test_zero_por_cento_nao_e_concluido(self):
        t = _tab([("ba", 1, "Zero", 0, 40, 0, 0), ("ba", 2, "Cheio", 40, 40, 900, 100)])
        est = {r[2]: ranking.ESTAGIOS[r[7]] for r in t["linhas"]}
        self.assertEqual(est, {"Zero": "nao_iniciado", "Cheio": "concluido"})

    def test_sem_dados_nao_vira_zero_por_cento(self):
        t = _tab([("am", 1, "Sem arquivo", 0, 0, 0, 0), ("am", 2, "Zero", 0, 30, 0, 0),
                  ("am", 3, "Andando", 3, 30, 50, 40)])
        est = {r[2]: ranking.ESTAGIOS[r[7]] for r in t["linhas"]}
        self.assertEqual(est["Sem arquivo"], "indisponivel")
        self.assertEqual(est["Zero"], "nao_iniciado")
        self.assertEqual(est["Andando"], "andamento")
        # sem informação fica depois de quem tem 0% conhecido, nos dois modos
        self.assertEqual(_ordem(t, "pct"), ["Andando", "Zero", "Sem arquivo"])
        self.assertEqual(_ordem(t, "votos"), ["Andando", "Zero", "Sem arquivo"])

    def test_ordem_acompanha_novas_atualizacoes(self):
        antes = [("mg", 1, "Quase", 99, 100, 5_000, 5_000), ("mg", 2, "Pronto", 50, 50, 1_000, 1_000),
                 ("mg", 3, "Capital", 10, 1000, 20_000, 20_000)]
        t1 = _tab(antes)
        self.assertEqual(_ordem(t1, "pct"), ["Pronto", "Quase", "Capital"])
        concl = lambda x: ranking.ESTAGIOS[x["estagio"]] == "concluido"  # noqa: E731
        self.assertEqual(_ordem(t1, "pct", concl), ["Pronto"])
        depois = [("mg", 1, "Quase", 100, 100, 5_100, 5_000), ("mg", 2, "Pronto", 50, 50, 1_000, 1_000),
                  ("mg", 3, "Capital", 20, 1000, 40_000, 40_000)]
        t2 = _tab(depois)
        self.assertEqual(_ordem(t2, "pct", concl), ["Quase", "Pronto"])     # 99% -> 100% entra nos concluídos
        self.assertEqual(_ordem(t2, "votos"), ["Capital", "Quase", "Pronto"])

    def test_filtro_territorial_preserva_a_ordem(self):
        rng = np.random.default_rng(7)
        muns = []
        for i in range(300):
            ts = int(rng.integers(0, 60))
            st = int(rng.integers(0, ts + 1)) if ts else 0
            v = int(rng.integers(0, 50_000)) if st else 0
            muns.append((["sp", "rj", "mg"][i % 3], i, f"M{i:03d}", st, ts, v, v // 2))
        t = _tab(muns)
        for modo in ("pct", "votos"):
            so_rj = _ordem(t, modo, lambda x: x["uf"] == "rj")
            refeito = _ordem(_tab([m for m in muns if m[0] == "rj"]), modo)
            self.assertEqual(so_rj, refeito)

    def test_comparacao_exata_estimada_indisponivel(self):
        muns = [("pe", 1, "Completo", 10, 10, 50, 50), ("pe", 2, "Parcial", 5, 10, 20, 20),
                ("pe", 3, "Novo", 10, 10, 30, 30), ("pe", 4, "Parado", 0, 10, 0, 0)]
        cen = {"26T1": np.array([True, True, False, True]), "22T2": np.array([True, False, False, True])}
        t = _tab(muns, cen)
        comp = {r[2]: r[10] for r in t["linhas"]}
        self.assertEqual(t["cenarios"], ["26T1", "22T2"])
        self.assertEqual(comp["Completo"], "xx")   # exata nos dois cenários
        self.assertEqual(comp["Parcial"], "ei")    # estimada; indisponível onde o cenário não tem dado
        self.assertEqual(comp["Novo"], "ii")       # 100% apurado não basta: sem dado no cenário, indisponível
        self.assertEqual(comp["Parado"], "--")     # sem votos ainda, sem comparação


class Publicado(unittest.TestCase):
    """Arquivo real publicado a partir do replay de 2022: usa só votos oficiais e bate com os arquivos por UF."""

    @classmethod
    def setUpClass(cls):
        cls.base = carregar_base(BACKTEST_2022)
        cls.rp = carregar_replay(cls.base, 2022)
        cls.hp = Hiper()
        cls.hp.draws = 200

    def _publica(self, destino: Path, minuto: int):
        obs = self.rp.obs(minuto * 60)
        pj = projetar(self.base, obs, self.hp)
        Publicador(self.base, destino).publicar(obs, pj, {}, {13: "LULA", 22: "JAIR BOLSONARO"}, [], {}, {})
        rk = json.loads((destino / "ranking_municipios.json").read_text())
        res = json.loads((destino / "resumo.json").read_text())
        return obs, pj, rk, res

    def test_ranking_usa_votos_oficiais_e_versao_do_ciclo(self):
        with tempfile.TemporaryDirectory() as tmp:
            obs, pj, rk, res = self._publica(Path(tmp), 40)
            self.assertEqual(rk["atualizado_em"], res["atualizado_em"])
            c = rk["campos"]
            linhas = [dict(zip(c, r)) for r in rk["linhas"]]
            self.assertEqual(len(linhas), self.base.M)
            # votos no arquivo = apurados (obs), nunca a projeção
            por_votos = sorted(linhas, key=lambda x: x["ordem_votos"])
            votos = [x["v13"] + x["v22"] for x in por_votos]
            self.assertEqual(votos, sorted(votos, reverse=True))
            self.assertEqual(sum(votos), int(obs.v13.sum() + obs.v22.sum()))
            proj = pj.mun_votos_pt + pj.mun_votos_pl
            self.assertGreater(proj.sum(), sum(votos) * 1.5)  # a projeção é bem maior a 40 min: não foi usada
            # percentual: não crescente ao longo da ordem
            por_pct = sorted(linhas, key=lambda x: x["ordem_pct"])
            fr = [x["st"] / x["ts"] if x["ts"] else -1 for x in por_pct]
            self.assertTrue(all(a >= b - 1e-12 for a, b in zip(fr, fr[1:])))

    def test_arquivos_por_estado_trazem_o_mesmo_estagio_e_ordem(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, rk, res = self._publica(Path(tmp), 60)
            c = rk["campos"]
            por_id = {(r[0], r[1]): dict(zip(c, r)) for r in rk["linhas"]}
            uf = json.loads((Path(tmp) / "municipios" / "pe.json").read_text())
            self.assertEqual(uf["atualizado_em"], rk["atualizado_em"])
            for m in uf["municipios"]:
                r = por_id[("pe", m["cd"])]
                self.assertEqual(m["estagio"], ranking.ESTAGIOS[r["estagio"]])
                self.assertEqual((m["ordem_pct"], m["ordem_votos"]), (r["ordem_pct"], r["ordem_votos"]))
                self.assertEqual(m["completo"], m["estagio"] == "concluido")
                # mesma regra de comparação da tabela de municípios do site
                k = rk["cenarios"].index("22T1")
                esperado = "-" if m["st"] == 0 else "i" if m["base"]["22T1"] is None else "x" if m["completo"] else "e"
                self.assertEqual(r["comparacao"][k], esperado)


if __name__ == "__main__":
    unittest.main()
