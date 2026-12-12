"""Orquestrador do dia da eleição: coleta → modelo → publicação (local e no R2), em laço.

Uso (dia 25/10):
  VPS (principal):  python -m eleicao.run --modo principal          (serviço systemd)
  Mac (reserva):    caffeinate -i python -m eleicao.run --modo reserva
Antes da noite real: python -m eleicao.run --zerar-historico --uma-vez
Ensaio com 2022:   python -m eleicao.replay.mock_tse --velocidade 30 &
                   python -m eleicao.run --eleicao backtest2022 --tse-base http://127.0.0.1:8765/oficial --ensaio

Variáveis de ambiente (arquivo .env):
  R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET   publicação no Cloudflare R2
  TSE_USER_AGENT  identificação com contato, por boa prática com o TSE
  PUBLICAR_CMD    alternativa ao R2: comando executado após cada publicação
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import time

from eleicao import config
from eleicao.config import BACKTEST_2018, BACKTEST_2022, LIVE_2026, SITE_DATA, SITE_DIR

log = logging.getLogger("run")

AVISO_ENSAIO = ("Ensaio técnico: reprodução da apuração real do 2º turno de 2022 em velocidade acelerada. "
                "A cobertura de 2026 começa em 25/10, às 17h.")


async def publicar_cmd(cmd: str) -> None:
    try:
        p = await asyncio.create_subprocess_shell(cmd, stdout=asyncio.subprocess.DEVNULL,
                                                  stderr=asyncio.subprocess.PIPE)
        _, err = await asyncio.wait_for(p.communicate(), timeout=60)
        if p.returncode:
            log.error("PUBLICAR_CMD falhou (%s): %s", p.returncode, err.decode()[-500:])
    except asyncio.TimeoutError:
        log.error("PUBLICAR_CMD excedeu 60 s")


class Envio:
    """Envio para o R2 sem sobreposição: no máximo um em andamento; o seguinte leva o estado mais novo."""

    def __init__(self, modo: str):
        from eleicao import nuvem

        self.nuvem = nuvem
        self.modo = modo
        self.eu = nuvem.identidade()
        self.r2 = nuvem.R2() if nuvem.configurado() else None
        self.tarefa: asyncio.Task | None = None
        self.publicando: bool | None = None
        if self.r2:
            log.info("publicação no R2: bucket '%s', modo %s (%s)", self.r2.bucket, modo, self.eu)
        else:
            log.warning("R2 não configurado (.env): publicando só em %s", SITE_DATA)

    async def ciclo(self) -> None:
        if not self.r2 or (self.tarefa and not self.tarefa.done()):
            return
        remoto = await asyncio.to_thread(self.r2.ler_status) if self.modo == "reserva" else None
        pode = self.nuvem.deve_publicar(self.modo, remoto, self.eu, time.time())
        if pode != self.publicando:
            if self.modo == "reserva":
                log.warning("RESERVA %s", "ASSUMIU a publicação (principal calado)" if pode
                            else "em espera: principal publicando normalmente")
            self.publicando = pode
        if pode:
            self.tarefa = asyncio.create_task(self._enviar())

    async def _enviar(self) -> None:
        try:
            r = await asyncio.to_thread(self.r2.sincronizar, SITE_DIR)
            if r.get("falhas"):
                log.error("envio ao R2 com %s falhas (tenta de novo no próximo ciclo)", r["falhas"])
        except Exception as e:  # noqa: BLE001
            log.exception("envio ao R2 falhou: %s", e)

    async def concluir(self) -> None:
        if self.tarefa:
            await self.tarefa


async def principal(args) -> None:
    from eleicao.live.coletor import Coletor
    from eleicao.model.base import carregar_base
    from eleicao.model.projecao import Hiper, projetar
    from eleicao.publicar import Publicador, escrever_status

    el = {"2026": LIVE_2026, "backtest2022": BACKTEST_2022, "backtest2018": BACKTEST_2018}[args.eleicao]
    log.info("carregando base histórica para %s", el.nome)
    base = carregar_base(el)
    hp = Hiper()
    hp.draws = args.draws
    if args.zerar_historico:
        (SITE_DATA / "historico.json").unlink(missing_ok=True)
        log.info("histórico zerado")
    pub = Publicador(base, SITE_DATA)
    aviso = AVISO_ENSAIO if args.ensaio else None
    envio = Envio(args.modo) if not args.sem_nuvem else None
    cmd = os.environ.get("PUBLICAR_CMD")
    parar = asyncio.Event()
    loop = asyncio.get_running_loop()
    for s in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(s, parar.set)

    ultimo_modelo, ultima_assinatura = 0.0, None
    async with Coletor(el, base, arquivar=not args.sem_arquivo) as col:
        while not parar.is_set():
            t0 = time.time()
            try:
                info = await col.ciclo()
                obs = col.obs()
                assinatura = (obs.n_rep.sum(), obs.v13.sum(), obs.v22.sum())
                if assinatura != ultima_assinatura or time.time() - ultimo_modelo > 120:
                    # modelo em thread separada para não travar a coleta
                    pj = await asyncio.to_thread(projetar, base, obs, hp)
                    pub.publicar(obs, pj, col.estado.nacional, col.estado.candidatos, col.estado.alertas,
                                 col.soma_confere(), info, aviso=aviso)
                    ultima_assinatura, ultimo_modelo = assinatura, time.time()
                    tse = col.estado.nacional or {}
                    t13, t22 = tse.get("votos_pt") or 0, tse.get("votos_pl") or 0
                    log.info("TSE %.2f%% seções, placar PT %.2f%% | nos municípios %.2f%% seções | projeção PT %.2f%% [%.2f–%.2f] | P(PT)=%.3f | %s",
                             100 * (tse.get("pct_secoes") or 0), 100 * t13 / max(t13 + t22, 1),
                             100 * pj.diag["pct_secoes_apuradas"],
                             100 * pj.fatia_pt["media"], 100 * pj.fatia_pt["q025"], 100 * pj.fatia_pt["q975"],
                             pj.p_vitoria_pt, info)
                    if cmd:
                        asyncio.create_task(publicar_cmd(cmd))
                escrever_status(SITE_DATA, {"ok": True, "ciclo": info, "erros_seguidos": col.estado.erros_seguidos,
                                            "publicador": envio.eu if envio else None, "modo": args.modo,
                                            "demo": bool(args.ensaio)})
            except Exception as e:  # noqa: BLE001 - o laço nunca pode morrer no dia
                log.exception("erro no ciclo: %s", e)
                escrever_status(SITE_DATA, {"ok": False, "erro": str(e)[:300],
                                            "publicador": envio.eu if envio else None, "modo": args.modo})
            if envio:
                await envio.ciclo()
            if args.uma_vez:
                break
            try:
                await asyncio.wait_for(parar.wait(), timeout=max(0.5, args.intervalo - (time.time() - t0)))
            except asyncio.TimeoutError:
                pass
    if envio:
        await envio.concluir()
    log.info("encerrado")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eleicao", default="2026", choices=["2026", "backtest2022", "backtest2018"])
    ap.add_argument("--modo", default="principal", choices=["principal", "reserva"],
                    help="reserva: só publica se o principal ficar mais de 60 s sem publicar")
    ap.add_argument("--tse-base", default=None, help="URL base da API (padrão: TSE oficial)")
    ap.add_argument("--intervalo", type=float, default=config.POLL_AB_SECONDS)
    ap.add_argument("--draws", type=int, default=config.MODEL_DRAWS)
    ap.add_argument("--uma-vez", action="store_true")
    ap.add_argument("--ensaio", action="store_true", help="mostra a faixa de ensaio técnico no site")
    ap.add_argument("--zerar-historico", action="store_true", help="começa o gráfico da noite do zero")
    ap.add_argument("--sem-nuvem", action="store_true", help="não envia ao R2 mesmo com .env configurado")
    ap.add_argument("--sem-arquivo", action="store_true", help="não arquivar payloads brutos")
    args = ap.parse_args()
    if args.tse_base:
        config.TSE_BASE = args.tse_base.rstrip("/")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(principal(args))


if __name__ == "__main__":
    main()
