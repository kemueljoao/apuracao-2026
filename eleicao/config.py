"""Configuração central: endpoints do TSE, códigos de eleição e cenários de comparação."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def carregar_env(caminho: Path = ROOT / ".env") -> None:
    """Lê KEY=VALOR do .env sem sobrescrever o ambiente (o systemd também injeta as variáveis)."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        k, v = linha.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


carregar_env()
DATA_RAW = ROOT / "data" / "raw"
DATA_PROC = ROOT / "data" / "proc"
SITE_DIR = Path(os.environ.get("APURACAO_SITE", ROOT / "site"))  # outra pasta só para testes locais
SITE_DATA = SITE_DIR / "data"
ARCHIVE_DIR = ROOT / "data" / "archive"

UFS = [
    "ac", "al", "am", "ap", "ba", "ce", "df", "es", "go", "ma", "mg", "ms", "mt", "pa",
    "pb", "pe", "pi", "pr", "rj", "rn", "ro", "rr", "rs", "sc", "se", "sp", "to", "zz",
]

REGIAO = {
    "ac": "N", "am": "N", "ap": "N", "pa": "N", "ro": "N", "rr": "N", "to": "N",
    "al": "NE", "ba": "NE", "ce": "NE", "ma": "NE", "pb": "NE", "pe": "NE", "pi": "NE", "rn": "NE", "se": "NE",
    "df": "CO", "go": "CO", "ms": "CO", "mt": "CO",
    "es": "SE", "mg": "SE", "rj": "SE", "sp": "SE",
    "pr": "S", "rs": "S", "sc": "S",
    "zz": "EX",
}

PT = 13


@dataclass(frozen=True)
class Cenario:
    """Uma eleição histórica usada como base de comparação (dicotomia PT x PL/PSL)."""

    key: str
    rotulo: str
    ano: int
    turno: int
    num_direita: int  # 17 (PSL, 2018) ou 22 (PL, 2022/2026)


CENARIOS = {
    "26T1": Cenario("26T1", "1º turno 2026", 2026, 1, 22),
    "22T2": Cenario("22T2", "2º turno 2022", 2022, 2, 22),
    "22T1": Cenario("22T1", "1º turno 2022", 2022, 1, 22),
    "18T2": Cenario("18T2", "2º turno 2018", 2018, 2, 17),
    # Usados apenas no backtest de 2018:
    "18T1": Cenario("18T1", "1º turno 2018", 2018, 1, 17),
}


@dataclass(frozen=True)
class Eleicao:
    """Eleição acompanhada ao vivo (ou reproduzida no backtest)."""

    nome: str
    ciclo: str
    cd_eleicao: str
    num_direita: int
    base_1t: str           # 1º turno da mesma eleição: base principal do modelo
    base_2t_anterior: str | None  # 2º turno anterior: covariável do modelo
    comparacoes: tuple[str, ...]  # cenários exibidos no painel
    ordem_ref: str | None = None  # ordem de chegada de referência (1º turno do mesmo ano)


LIVE_2026 = Eleicao(
    nome="2º turno 2026",
    ciclo="ele2026",
    cd_eleicao="6258",
    num_direita=22,
    base_1t="26T1",
    base_2t_anterior="22T2",
    comparacoes=("26T1", "22T2", "22T1", "18T2"),
    ordem_ref="26T1",
)

BACKTEST_2022 = Eleicao(
    nome="2º turno 2022 (backtest)",
    ciclo="ele2022",
    cd_eleicao="545",
    num_direita=22,
    base_1t="22T1",
    base_2t_anterior="18T2",
    comparacoes=("22T1", "18T2"),
    ordem_ref="22T1",
)

BACKTEST_2018 = Eleicao(
    nome="2º turno 2018 (backtest)",
    ciclo="ele2018",
    cd_eleicao="296",
    num_direita=17,
    base_1t="18T1",
    base_2t_anterior=None,
    comparacoes=("18T1",),
    ordem_ref="22T1",  # 2018 não tem horário de BU; usa a ordem do 1º turno de 2022 (aproximação)
)

TSE_BASE = os.environ.get("TSE_BASE", "https://resultados.tse.jus.br/oficial")
USER_AGENT = os.environ.get(
    "TSE_USER_AGENT", "apuracao-2026-monitor/1.0 (+contato: configure TSE_USER_AGENT)"
)

# Intervalos (segundos)
POLL_AB_SECONDS = float(os.environ.get("POLL_AB_SECONDS", "10"))
MAX_CONCURRENCY = int(os.environ.get("TSE_MAX_CONCURRENCY", "12"))
MODEL_DRAWS = int(os.environ.get("MODEL_DRAWS", "4000"))

DOWNLOADS = {
    "votacao_secao_2018_BR.zip": "https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_secao/votacao_secao_2018_BR.zip",
    "votacao_secao_2022_BR.zip": "https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_secao/votacao_secao_2022_BR.zip",
    "votacao_secao_2026_BR.zip": "https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_secao/votacao_secao_2026_BR.zip",
}


def url_ab(ciclo: str, eleicao: str, uf: str) -> str:
    return f"{TSE_BASE}/{ciclo}/{eleicao}/dados/{uf}/{uf}-e{int(eleicao):06d}-ab.json"


def url_mun(ciclo: str, eleicao: str, uf: str, cd_mun: str, cargo: int = 1) -> str:
    return f"{TSE_BASE}/{ciclo}/{eleicao}/dados/{uf}/{uf}{cd_mun}-c{cargo:04d}-e{int(eleicao):06d}-u.json"


def url_uf(ciclo: str, eleicao: str, uf: str, cargo: int = 1) -> str:
    return f"{TSE_BASE}/{ciclo}/{eleicao}/dados/{uf}/{uf}-c{cargo:04d}-e{int(eleicao):06d}-u.json"


def url_br(ciclo: str, eleicao: str, cargo: int = 1) -> str:
    return f"{TSE_BASE}/{ciclo}/{eleicao}/dados/br/br-c{cargo:04d}-e{int(eleicao):06d}-u.json"


def url_config_mun(ciclo: str, eleicao: str) -> str:
    return f"{TSE_BASE}/{ciclo}/{eleicao}/config/mun-e{int(eleicao):06d}-cm.json"
