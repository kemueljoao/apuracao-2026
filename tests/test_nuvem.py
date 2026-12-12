"""Testes do envio ao R2 e da regra de failover (sem rede: cliente S3 falso em memória)."""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from eleicao import nuvem


class S3Falso:
    def __init__(self, falhar: set | None = None):
        self.obj, self.ordem, self.falhar = {}, [], falhar or set()

    def put_object(self, Bucket, Key, Body, ContentType, CacheControl):  # noqa: N803 - assinatura do boto3
        if Key in self.falhar:
            raise ConnectionError("falha simulada")
        self.obj[Key] = {"Body": Body, "ContentType": ContentType, "CacheControl": CacheControl}
        self.ordem.append(Key)

    def get_object(self, Bucket, Key):  # noqa: N803
        return {"Body": io.BytesIO(self.obj[Key]["Body"])}

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.obj.pop(Key, None)


def _site(raiz: Path):
    for rel, txt in {"index.html": "<p>", "app.js": "//", "data/municipios/sp.json": "{}",
                     "data/historico.json": "[]", "data/resumo.json": '{"a":1}',
                     "data/status.json": '{"epoch":1}', "data/urnas/sp/1.json": "{}"}.items():
        p = raiz / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt)


class Envio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self.tmp.name)
        _site(self.raiz)

    def tearDown(self):
        self.tmp.cleanup()

    def test_envia_tudo_uma_vez_e_resumo_status_por_ultimo(self):
        s3 = S3Falso()
        r2 = nuvem.R2(cliente=s3, bucket="b")
        r = r2.sincronizar(self.raiz)
        self.assertEqual(r["enviados"], 7)
        self.assertEqual(s3.ordem[-2:], ["data/resumo.json", "data/status.json"])
        self.assertEqual(r2.sincronizar(self.raiz)["enviados"], 0)  # nada mudou

    def test_so_reenvia_o_que_mudou(self):
        s3 = S3Falso()
        r2 = nuvem.R2(cliente=s3, bucket="b")
        r2.sincronizar(self.raiz)
        (self.raiz / "data/resumo.json").write_text('{"a":2}')
        s3.ordem.clear()
        r2.sincronizar(self.raiz)
        self.assertEqual(s3.ordem, ["data/resumo.json"])

    def test_cabecalhos_por_tipo(self):
        s3 = S3Falso()
        nuvem.R2(cliente=s3, bucket="b").sincronizar(self.raiz)
        self.assertEqual(s3.obj["data/resumo.json"]["CacheControl"], nuvem.CACHE_DADOS)
        self.assertEqual(s3.obj["data/urnas/sp/1.json"]["CacheControl"], nuvem.CACHE_URNAS)
        self.assertEqual(s3.obj["index.html"]["CacheControl"], nuvem.CACHE_PAGINA)
        self.assertTrue(s3.obj["index.html"]["ContentType"].startswith("text/html"))
        self.assertTrue(s3.obj["data/resumo.json"]["ContentType"].startswith("application/json"))

    def test_falha_segura_resumo_ate_os_dados_subirem(self):
        s3 = S3Falso(falhar={"data/municipios/sp.json"})
        r2 = nuvem.R2(cliente=s3, bucket="b")
        r = r2.sincronizar(self.raiz)
        self.assertEqual(r["falhas"], 1)
        self.assertNotIn("data/resumo.json", s3.obj)
        self.assertNotIn("data/status.json", s3.obj)
        s3.falhar.clear()
        r2.sincronizar(self.raiz)
        self.assertIn("data/municipios/sp.json", s3.obj)
        self.assertEqual(s3.ordem[-1], "data/status.json")

    def test_nao_sobrepoe_envios(self):
        r2 = nuvem.R2(cliente=S3Falso(), bucket="b")
        r2._trava.acquire()
        try:
            self.assertEqual(r2.sincronizar(self.raiz), {"pulado": True})
        finally:
            r2._trava.release()

    def test_le_status_publicado(self):
        s3 = S3Falso()
        r2 = nuvem.R2(cliente=s3, bucket="b")
        self.assertIsNone(r2.ler_status())
        r2.sincronizar(self.raiz)
        self.assertEqual(r2.ler_status(), {"epoch": 1})


class SiteTresPaginas(unittest.TestCase):
    def test_paginas_e_scripts_reais_vao_para_o_bucket(self):
        from eleicao.config import SITE_DIR
        s3 = S3Falso()
        r2 = nuvem.R2(cliente=s3, bucket="b")
        r2.sincronizar(SITE_DIR)
        for chave, tipo in (("index.html", "text/html"), ("analise.html", "text/html"), ("mapa.html", "text/html"),
                            ("style.css", "text/css"), ("js/comum.js", "text/javascript"),
                            ("js/apuracao.js", "text/javascript"), ("js/analise.js", "text/javascript"),
                            ("js/mapa.js", "text/javascript")):
            self.assertIn(chave, s3.obj, chave)
            self.assertTrue(s3.obj[chave]["ContentType"].startswith(tipo), chave)
            self.assertEqual(s3.obj[chave]["CacheControl"], nuvem.CACHE_PAGINA)
        self.assertNotIn("app.js", s3.obj)  # a versão de página única não existe mais
        # malhas do mapa: todos os estados, JSON, cache longo
        geo = [k for k in s3.obj if k.startswith("geo/")]
        self.assertEqual(len(geo), 28, geo)  # brasil.json + 27 estados
        self.assertTrue(s3.obj["geo/sp.json"]["ContentType"].startswith("application/json"))
        self.assertEqual(s3.obj["geo/brasil.json"]["CacheControl"], nuvem.CACHE_GEO)


class Failover(unittest.TestCase):
    def test_regras(self):
        agora = 1000.0
        self.assertTrue(nuvem.deve_publicar("principal", {"publicador": "vps", "epoch": agora}, "mac", agora))
        self.assertTrue(nuvem.deve_publicar("reserva", None, "mac", agora))
        self.assertFalse(nuvem.deve_publicar("reserva", {"publicador": "vps", "epoch": agora - 5}, "mac", agora))
        self.assertTrue(nuvem.deve_publicar("reserva", {"publicador": "vps", "epoch": agora - 61}, "mac", agora))
        self.assertTrue(nuvem.deve_publicar("reserva", {"publicador": "mac", "epoch": agora - 5}, "mac", agora))


if __name__ == "__main__":
    unittest.main()
