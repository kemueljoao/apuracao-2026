"""Gera os JSON do site para um instante da apuração reproduzida (demonstração e testes visuais).

Uso: python -m eleicao.replay.snapshot --ano 2022 --minuto 40 [--destino site/data]
Publica a sequência de instantes até o minuto pedido, para o gráfico da noite ter histórico.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from eleicao.config import BACKTEST_2018, BACKTEST_2022, SITE_DATA
from eleicao.model.base import carregar_base
from eleicao.model.projecao import Hiper, projetar
from eleicao.publicar import Publicador, escrever_status
from eleicao.replay.dados import carregar_replay

NOMES = {2022: {13: "LULA", 22: "JAIR BOLSONARO"}, 2018: {13: "FERNANDO HADDAD", 17: "JAIR BOLSONARO"}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ano", type=int, default=2022, choices=[2018, 2022])
    ap.add_argument("--minuto", type=float, default=40)
    ap.add_argument("--destino", default=str(SITE_DATA))
    ap.add_argument("--draws", type=int, default=1500)
    a = ap.parse_args()
    el = BACKTEST_2022 if a.ano == 2022 else BACKTEST_2018
    base = carregar_base(el)
    rp = carregar_replay(base, a.ano)
    destino = Path(a.destino)
    (destino / "historico.json").unlink(missing_ok=True)
    pub = Publicador(base, destino)
    hp = Hiper()
    hp.draws = a.draws
    marcos = [m for m in (3, 6, 9, 12, 15, 18, 21, 24, 27, 30, 33, 36, 40, 45, 50, 55, 60, 70, 80, 90, 100, 110, 120,
                          135, 150, 180, 210, 240) if m < a.minuto] + [a.minuto]
    for m in marcos:
        obs = rp.obs(m * 60)
        pj = projetar(base, obs, hp)
        tse = {
            "secoes_totalizadas": int(obs.n_rep.sum()), "secoes_total": int(obs.N_tot.sum()),
            "pct_secoes": float(obs.n_rep.sum() / obs.N_tot.sum()), "eleitorado": float(obs.E_tot.sum()),
            "eleitorado_apurado": float(obs.e_rep.sum()), "comparecimento": float(obs.c_rep.sum()),
            "votos_pt": float(obs.v13.sum()), "votos_pl": float(obs.v22.sum()), "brancos": float(obs.vb.sum()),
            "nulos": float(obs.vn.sum()),
            "hora_tse": f"30/10/2022 {17 + int(m // 60):02d}:{int(m % 60):02d}:00",
        }
        res = pub.publicar(obs, pj, tse, NOMES[a.ano], [], {"diferenca_pt": 0, "diferenca_pl": 0},
                           {"demo": True})
        print(f"{m:6.1f} min  {100 * tse['pct_secoes']:6.2f}% seções  P(PT)={pj.p_vitoria_pt:.3f}  "
              f"proj={100 * pj.fatia_pt['media']:.2f}%")
    res["demo"] = {"texto": f"Demonstração com dados de {a.ano}: reprodução da apuração real do 2º turno de {a.ano}, "
                            f"{int(a.minuto)} minutos depois do fechamento das urnas. No dia 25/10/2026 esta página "
                            "acompanha Lula × Flávio Bolsonaro ao vivo."}
    from eleicao.publicar import escrever_json
    escrever_json(destino / "resumo.json", res)
    escrever_status(destino, {"ok": True, "demo": True})


if __name__ == "__main__":
    main()
