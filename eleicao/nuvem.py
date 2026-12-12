"""Publicação do site no Cloudflare R2 (API compatível com S3) e failover principal/reserva.

O público só acessa a Cloudflare, que serve os arquivos do bucket. As máquinas que rodam o coletor
(VPS principal e Mac de reserva) apenas ENVIAM arquivos: não recebem conexões de ninguém.

Failover: cada publicador grava em data/status.json quem é e quando publicou. A reserva lê esse
arquivo direto do bucket a cada ciclo e só publica se o principal ficar mais de 60 s calado; quando
o principal volta, a reserva percebe e para sozinha.

Credenciais (arquivo .env na raiz do projeto, nunca no código nem no git):
  R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET

Uso: python -m eleicao.nuvem testar     confere credenciais e permissões no bucket
     python -m eleicao.nuvem enviar     envia o que mudou em site/ (inclui as urnas, depois da eleição)
     python -m eleicao.nuvem status     mostra quem está publicando
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import socket
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from eleicao.config import SITE_DIR, carregar_env

log = logging.getLogger("nuvem")
warnings.filterwarnings("ignore", message=".*no longer support Python 3.9.*")

TIPOS = {
    ".json": "application/json; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
}
CACHE_DADOS = "public, max-age=5, s-maxage=5, stale-while-revalidate=30, stale-if-error=600"
CACHE_URNAS = "public, max-age=300, s-maxage=300, stale-if-error=3600"
CACHE_PAGINA = "public, max-age=60, s-maxage=60, stale-if-error=3600"
CACHE_GEO = "public, max-age=86400, s-maxage=86400, stale-if-error=604800"  # malhas do IBGE: não mudam na noite
ULTIMOS = ("data/resumo.json", "data/status.json")  # vão por último: nunca apontam para dado ainda não enviado
SILENCIO_MAX = 60  # segundos sem publicar até a reserva assumir
VARIAVEIS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


def configurado() -> bool:
    carregar_env()
    return all(os.environ.get(v) for v in VARIAVEIS)


def cabecalhos(chave: str) -> dict:
    ext = os.path.splitext(chave)[1].lower()
    if chave.startswith("data/urnas/"):
        cache = CACHE_URNAS
    elif chave.startswith("data/"):
        cache = CACHE_DADOS
    elif chave.startswith("geo/"):
        cache = CACHE_GEO
    else:
        cache = CACHE_PAGINA
    return {"ContentType": TIPOS.get(ext, "application/octet-stream"), "CacheControl": cache}


def identidade() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def deve_publicar(modo: str, status_remoto: dict | None, eu: str, agora: float) -> bool:
    """Regra do failover. O principal sempre publica; a reserva só quando o principal está calado."""
    if modo == "principal":
        return True
    if not status_remoto:
        return True
    outro = status_remoto.get("publicador")
    if not outro or outro == eu:
        return True
    return agora - float(status_remoto.get("epoch", 0)) > SILENCIO_MAX


class R2:
    def __init__(self, cliente=None, bucket: str | None = None):
        carregar_env()
        self.bucket = bucket or os.environ.get("R2_BUCKET", "")
        if cliente is None:
            import boto3
            from botocore.config import Config

            # R2_ENDPOINT: só para testes com um S3 local ou outro provedor compatível
            endpoint = os.environ.get("R2_ENDPOINT") or f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
            cliente = boto3.client(
                "s3",
                endpoint_url=endpoint,
                aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
                aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
                region_name="auto",
                config=Config(
                    retries={"max_attempts": 5, "mode": "standard"}, connect_timeout=5, read_timeout=20,
                    max_pool_connections=32,
                    # o R2 não aceita os novos checksums automáticos do boto3 em todos os casos
                    request_checksum_calculation="when_required", response_checksum_validation="when_required",
                ),
            )
        self.c = cliente
        self.enviados: dict[str, tuple] = {}   # chave -> (mtime_ns, tamanho, md5)
        self._trava = threading.Lock()

    # ------------------------------------------------------------------ envio
    def _put(self, chave: str, corpo: bytes) -> None:
        self.c.put_object(Bucket=self.bucket, Key=chave, Body=corpo, **cabecalhos(chave))

    def pendentes(self, raiz: Path) -> list:
        """Arquivos novos ou alterados desde o último envio (mtime/tamanho e, se mudaram, md5)."""
        mudou = []
        for p in sorted(raiz.rglob("*")):
            if not p.is_file() or p.name.startswith(".") or p.suffix == ".tmp":
                continue
            chave = p.relative_to(raiz).as_posix()
            st = p.stat()
            ant = self.enviados.get(chave)
            if ant and ant[0] == st.st_mtime_ns and ant[1] == st.st_size:
                continue
            md5 = hashlib.md5(p.read_bytes()).hexdigest()
            if ant and ant[2] == md5:
                self.enviados[chave] = (st.st_mtime_ns, st.st_size, md5)
                continue
            mudou.append((chave, p, (st.st_mtime_ns, st.st_size, md5)))
        return mudou

    def sincronizar(self, raiz: Path = SITE_DIR, paralelo: int = 16) -> dict:
        """Envia o que mudou. Se já houver um envio em andamento, não espera: o próximo ciclo pega."""
        if not self._trava.acquire(blocking=False):
            return {"pulado": True}
        t0 = time.time()
        try:
            lista = self.pendentes(raiz)
            primeiro = [x for x in lista if x[0] not in ULTIMOS]
            depois = sorted((x for x in lista if x[0] in ULTIMOS), key=lambda x: ULTIMOS.index(x[0]))
            falhas = 0

            def envia(item):
                chave, caminho, assinatura = item
                self._put(chave, caminho.read_bytes())
                return chave, assinatura

            # 1) dados em paralelo; 2) resumo e status, um de cada vez e nessa ordem (status é o "estou vivo")
            if primeiro:
                with ThreadPoolExecutor(max_workers=paralelo) as ex:
                    for fut in [ex.submit(envia, x) for x in primeiro]:
                        try:
                            chave, assinatura = fut.result()
                            self.enviados[chave] = assinatura
                        except Exception as e:  # noqa: BLE001 - tenta de novo no próximo ciclo
                            falhas += 1
                            log.warning("envio falhou: %s", e)
            if not falhas:  # não publica resumo/status apontando para dados que não subiram
                for item in depois:
                    try:
                        chave, assinatura = envia(item)
                        self.enviados[chave] = assinatura
                    except Exception as e:  # noqa: BLE001
                        falhas += 1
                        log.warning("envio falhou: %s", e)
                        break
            return {"enviados": len(lista) - falhas, "falhas": falhas, "segundos": round(time.time() - t0, 2)}
        finally:
            self._trava.release()

    # ------------------------------------------------------------------ failover e diagnóstico
    def ler_status(self) -> dict | None:
        try:
            r = self.c.get_object(Bucket=self.bucket, Key="data/status.json")
            return json.loads(r["Body"].read().decode("utf-8"))
        except Exception:  # noqa: BLE001 - bucket vazio ou rede: a reserva trata como "sem principal"
            return None

    def testar(self) -> list:
        passos = []
        chave = f"_teste/{socket.gethostname()}-{int(time.time())}.txt"
        self.c.put_object(Bucket=self.bucket, Key=chave, Body=b"ok", ContentType="text/plain")
        passos.append("escrita ok")
        corpo = self.c.get_object(Bucket=self.bucket, Key=chave)["Body"].read()
        passos.append("leitura ok" if corpo == b"ok" else "leitura devolveu conteúdo diferente")
        self.c.delete_object(Bucket=self.bucket, Key=chave)
        passos.append("remoção ok")
        return passos


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("acao", choices=["testar", "enviar", "status"])
    a = ap.parse_args()
    if not configurado():
        faltam = [v for v in VARIAVEIS if not os.environ.get(v)]
        raise SystemExit(f"Faltam no .env: {', '.join(faltam)}. Veja PUBLICACAO.md.")
    r2 = R2()
    if a.acao == "testar":
        for p in r2.testar():
            print(" -", p)
        print(f"bucket '{r2.bucket}' pronto para publicar.")
    elif a.acao == "enviar":
        print(r2.sincronizar(SITE_DIR))
    else:
        st = r2.ler_status()
        if not st:
            print("ninguém publicou ainda")
        else:
            idade = time.time() - float(st.get("epoch", 0))
            print(f"publicador: {st.get('publicador')} ({st.get('modo', '?')}), última publicação há {idade:.0f} s")


if __name__ == "__main__":
    main()
