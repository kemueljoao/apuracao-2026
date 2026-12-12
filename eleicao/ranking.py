"""Ranking da apuração por município: estágio da apuração e duas ordens fixas.

Usa só o que o TSE já totalizou (seções e votos de 13 e 22 lidos dos arquivos municipais);
nada vem da projeção. As ordens são calculadas aqui, uma vez por ciclo, para o Brasil inteiro.
O site só filtra: restringir uma ordem total a um subconjunto (região, estado, estágio, busca)
preserva a ordem, então todas as telas mostram a mesma classificação.
"""
from __future__ import annotations

import unicodedata

import numpy as np

ESTAGIOS = ("concluido", "andamento", "nao_iniciado", "indisponivel")
# comparação histórica do município em cada cenário (mesma regra de eleicao/model/comparacao.py)
COMPARACAO = {"x": "exata", "e": "estimada", "i": "indisponivel", "-": "sem_votos"}


def estagio(st: int, ts: int) -> str:
    """Sem total de seções conhecido não há progresso confiável: isso não é 0%."""
    if ts <= 0:
        return "indisponivel"
    if st >= ts:
        return "concluido"
    return "andamento" if st > 0 else "nao_iniciado"


def comparacao(est: str, st: int, tem_cenario: bool) -> str:
    """Exata = município inteiro apurado contra o município inteiro no cenário (não é seção a seção)."""
    if st <= 0:
        return "-"
    if not tem_cenario:
        return "i"
    return "x" if est == "concluido" else "e"


def chave_nome(nome: str) -> str:
    sem = unicodedata.normalize("NFD", nome or "")
    return "".join(ch for ch in sem if not unicodedata.combining(ch)).casefold()


def ordens(st, ts, votos, nomes, ids) -> tuple[np.ndarray, np.ndarray]:
    """Posição de cada município (0 = primeiro) nos dois modos.

    Percentual apurado: maior % de seções totalizadas, depois mais votos apurados, depois nome.
    Votos apurados: mais votos apurados, depois maior % de seções, depois nome.
    Sem informação de progresso fica depois de todos os que têm (inclusive os de 0%).
    `ids` (UF + código) só desempata nomes repetidos em estados diferentes.
    """
    st, ts, votos = (np.asarray(x, dtype=float) for x in (st, ts, votos))
    frac = np.where(ts > 0, np.minimum(st / np.maximum(ts, 1), 1.0), -1.0)
    nome = [chave_nome(n) for n in nomes]
    n = len(nome)
    por_pct = sorted(range(n), key=lambda i: (-frac[i], -votos[i], nome[i], ids[i]))
    por_votos = sorted(range(n), key=lambda i: (-votos[i], -frac[i], nome[i], ids[i]))
    pos_pct, pos_votos = np.empty(n, dtype=int), np.empty(n, dtype=int)
    pos_pct[por_pct] = np.arange(n)
    pos_votos[por_votos] = np.arange(n)
    return pos_pct, pos_votos


def tabela(ufs, cds, nomes, st, ts, v13, v22, tem_cenario: dict) -> dict:
    """Arquivo compacto do Brasil inteiro (linhas em listas; os nomes dos campos vão no cabeçalho)."""
    st, ts, v13, v22 = (np.asarray(x, dtype=np.int64) for x in (st, ts, v13, v22))
    ids = [f"{u}{int(c):05d}" for u, c in zip(ufs, cds)]
    pos_pct, pos_votos = ordens(st, ts, v13 + v22, nomes, ids)
    cen = list(tem_cenario)
    linhas = []
    for i in range(len(ids)):
        est = estagio(int(st[i]), int(ts[i]))
        comp = "".join(comparacao(est, int(st[i]), bool(tem_cenario[k][i])) for k in cen)
        linhas.append([ufs[i], int(cds[i]), nomes[i], int(st[i]), int(ts[i]), int(v13[i]), int(v22[i]),
                       ESTAGIOS.index(est), int(pos_pct[i]), int(pos_votos[i]), comp])
    return {
        "campos": ["uf", "cd", "nome", "st", "ts", "v13", "v22", "estagio", "ordem_pct", "ordem_votos", "comparacao"],
        "estagios": list(ESTAGIOS),
        "cenarios": cen,
        "comparacao": COMPARACAO,
        "votos": "votos válidos apurados = votos de 13 + votos do adversário já totalizados pelo TSE",
        "linhas": linhas,
    }
