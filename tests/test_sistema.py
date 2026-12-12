"""Testes de integridade da base, do modelo, do coletor e das comparações.

Uso: python -m unittest discover -s tests -v
(Precisa da base processada em data/proc: python -m eleicao.prep.build)
"""
from __future__ import annotations

import unittest

import numpy as np

from eleicao.config import BACKTEST_2022, LIVE_2026
from eleicao.live.coletor import Coletor, EstadoMun
from eleicao.model.base import carregar_base
from eleicao.model.comparacao import comparar
from eleicao.model.projecao import Hiper, Obs, projetar
from eleicao.replay.dados import carregar_replay


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b26 = carregar_base(LIVE_2026)
        cls.b22 = carregar_base(BACKTEST_2022)

    def test_totais_oficiais_1t_2026(self):
        c = self.b26.cen["26T1"]
        self.assertEqual(int(c["pt"].sum()), 53_879_538)       # Lula, 1º turno 2026 (TSE)
        self.assertEqual(int(c["dir"].sum()), 56_104_503)      # Flávio Bolsonaro
        self.assertAlmostEqual(self.b26.E1.sum() / 158_745_502, 1.0, places=3)

    def test_totais_oficiais_2t_2022(self):
        import pandas as pd

        from eleicao.config import DATA_PROC
        m = pd.read_parquet(DATA_PROC / "municipios.parquet")
        self.assertEqual(int(m["22T2_pt"].sum()), 60_345_999)    # Lula, 2º turno 2022 (TSE)
        self.assertEqual(int(m["22T2_dir"].sum()), 58_206_354)   # Bolsonaro
        self.assertEqual(int(m["18T2_pt"].sum()), 47_040_906)    # Haddad, 2º turno 2018
        self.assertEqual(int(m["18T2_dir"].sum()), 57_797_847)   # Bolsonaro

    def test_base_2026_inclui_todo_o_eleitorado(self):
        import pandas as pd

        from eleicao.config import DATA_PROC
        el = pd.read_parquet(DATA_PROC / "eleitorado_2026.parquet")
        self.assertEqual(self.b26.M, int(el["te_t1"].notna().sum()))

    def test_ordem_de_chegada_bate_com_total_municipal(self):
        o = self.b26.ordem
        self.assertIsNotNone(o)
        L, _ = o.total()
        tem = o.n > 0
        self.assertLess(np.max(np.abs(L[tem] - self.b26.L1[tem])), 0.02)

    def test_variancias_validas(self):
        for b in (self.b26, self.b22):
            self.assertTrue(np.all(np.isfinite(b.S2)) and np.all(b.S2 >= 0))
            self.assertTrue(np.all(b.nz >= 1))


class Modelo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = carregar_base(BACKTEST_2022)
        cls.rp = carregar_replay(cls.base, 2022)
        cls.hp = Hiper()
        cls.hp.draws = 500

    def test_apuracao_completa_reproduz_o_resultado(self):
        fin = self.rp.final()
        pj = projetar(self.base, fin, self.hp)
        real = fin.v13.sum() / (fin.v13.sum() + fin.v22.sum())
        self.assertAlmostEqual(pj.fatia_pt["media"], real, places=6)
        self.assertEqual(pj.p_vitoria_pt, 1.0)

    def test_sem_dados_eh_incerto_e_finito(self):
        pj = projetar(self.base, Obs.vazio(self.base.M), self.hp)
        self.assertTrue(0.2 < pj.p_vitoria_pt < 0.95)
        self.assertGreater(pj.fatia_pt["q975"] - pj.fatia_pt["q025"], 0.05)

    def test_intervalo_cobre_resultado_no_meio_da_noite(self):
        fin = self.rp.final()
        real = fin.v13.sum() / (fin.v13.sum() + fin.v22.sum())
        for minuto in (30, 60, 90):
            pj = projetar(self.base, self.rp.obs(minuto * 60), self.hp)
            self.assertLessEqual(pj.fatia_pt["q025"], real)
            self.assertGreaterEqual(pj.fatia_pt["q975"], real)

    def test_votos_projetados_nunca_menores_que_apurados(self):
        obs = self.rp.obs(45 * 60)
        pj = projetar(self.base, obs, self.hp)
        self.assertTrue(np.all(pj.mun_votos_pt >= obs.v13 - 1e-6))
        self.assertTrue(np.all(pj.mun_votos_pl >= obs.v22 - 1e-6))

    def test_comparacao_exata_usa_so_municipios_completos(self):
        obs = self.rp.obs(60 * 60)
        comp = comparar(self.base, obs)
        completo = (obs.N_tot > 0) & (obs.n_rep >= obs.N_tot)
        c = self.base.cen["22T1"]
        esperado = c["pt"][completo].sum() / (c["pt"][completo].sum() + c["dir"][completo].sum())
        self.assertAlmostEqual(comp["cenarios"]["22T1"]["exato"]["cen_fatia_pt"], esperado, places=9)


class ColetorParsing(unittest.TestCase):
    def setUp(self):
        self.base = carregar_base(BACKTEST_2022)
        self.col = Coletor(BACKTEST_2022, self.base, arquivar=False)

    def _mun(self, st, ts, v13, v22, c):
        return {"s": {"st": str(st), "ts": str(ts)}, "e": {"est": "1000", "te": "2000", "c": str(c)},
                "v": {"vb": "10", "tvn": "5"}, "dt": "30/10/2022", "ht": "18:00:00",
                "carg": [{"agr": [{"par": [{"cand": [{"n": "13", "vap": str(v13), "nmu": "LULA"},
                                                    {"n": "22", "vap": str(v22), "nmu": "JAIR"}]}]}]}]}

    def test_le_municipio_e_gera_obs(self):
        chave = ("ac", 1392)
        self.col._ler_mun(chave, self._mun(5, 10, 300, 200, 600))
        o = self.col.obs()
        i = self.base.idx[chave]
        self.assertEqual((o.v13[i], o.v22[i], o.n_rep[i], o.N_tot[i]), (300, 200, 5, 10))
        self.assertEqual(self.col.estado.candidatos[13], "LULA")

    def test_rejeita_dado_inconsistente(self):
        chave = ("ac", 1392)
        self.col._ler_mun(chave, self._mun(5, 10, 300, 200, 100))  # votos > comparecimento
        self.assertTrue(self.col.estado.mun[chave].pendente)
        self.assertEqual(self.col.estado.mun[chave].v13, 0)

    def test_detecta_uf_com_progresso_atrasado(self):
        self.col._ler_mun(("pa", 4057), self._mun(45, 99, 6761, 2704, 9600))
        self.col.estado.ufs_tse = {"pa": 179, "ba": 0, "sp": 0}
        self.assertEqual(self.col.ufs_atrasadas(), ["pa"])
        self.col.estado.ufs_tse["pa"] = 45
        self.assertEqual(self.col.ufs_atrasadas(), [])

    def test_valida_contagem_que_diminui(self):
        msg = Coletor._valida(("ac", 1), EstadoMun(st=5, v13=100), EstadoMun(st=4, ts=10, v13=90, c=0))
        self.assertIn("retificação", msg)


if __name__ == "__main__":
    unittest.main()
