"""Testes do monitor do R2 com API do Cloudflare e Telegram falsos."""

from datetime import datetime, timezone

from coleta.destino import CHAVE_FREIO, DestinoLocal
from monitor.uso_r2 import (Uso, avaliar, classificar_operacoes, consultar_uso,
                            formatar_relatorio, nivel)

AGORA = datetime(2026, 12, 8, 19, 0, tzinfo=timezone.utc)


class RespostaFalsa:
    def __init__(self, corpo):
        self.corpo = corpo
        self.status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return self.corpo


def corpo_graphql(payload=600_000, objetos=4, operacoes=None):
    operacoes = operacoes or {"PutObject": 8, "HeadObject": 2, "GetObject": 5, "DeleteObject": 1}
    return {"data": {"viewer": {"accounts": [{
        "armazenamento": [{"max": {"payloadSize": payload, "metadataSize": 1000,
                                   "objectCount": objetos},
                           "dimensions": {"datetime": "2026-12-08T18:00:00Z"}}],
        "operacoes": [{"sum": {"requests": n}, "dimensions": {"actionType": t}}
                      for t, n in operacoes.items()],
    }]}}}


def test_classifica_operacoes_e_ignora_gratuitas():
    assert classificar_operacoes({"PutObject": 8, "ListObjects": 2, "GetObject": 5,
                                  "HeadObject": 2, "DeleteObject": 9}) == (10, 7)


def test_tipo_desconhecido_conta_como_classe_a():
    assert classificar_operacoes({"OperacaoNova": 3}) == (3, 0)


def test_consulta_soma_bytes_e_operacoes():
    chamadas = []

    def post(url, json, headers, timeout):
        chamadas.append(json["variables"])
        return RespostaFalsa(corpo_graphql())

    uso = consultar_uso("token", "conta", "bucket", AGORA, post=post)
    assert uso == Uso(armazenamento_bytes=601_000, objetos=4, classe_a=8, classe_b=7)
    assert chamadas[0]["inicio"].startswith("2026-12-01")  # operações contam desde o dia 1


def test_niveis():
    assert nivel(0.69) == "ok"
    assert nivel(0.70) == "alerta"
    assert nivel(0.90) == "freio"


def test_abaixo_de_90_nao_liga_freio(tmp_path):
    destino = DestinoLocal(tmp_path)
    uso = Uso(armazenamento_bytes=7_500_000_000, objetos=10, classe_a=0, classe_b=0)
    assert avaliar(uso, destino) == ("alerta", False)
    assert not (tmp_path / CHAVE_FREIO).exists()


def test_acima_de_90_liga_freio(tmp_path):
    destino = DestinoLocal(tmp_path)
    uso = Uso(armazenamento_bytes=1_000, objetos=10, classe_a=950_000, classe_b=0)
    assert avaliar(uso, destino) == ("freio", True)
    assert "FREIO LIGADO" in (tmp_path / CHAVE_FREIO).read_text(encoding="utf-8")


def test_relatorio_legivel():
    uso = Uso(armazenamento_bytes=601_000, objetos=4, classe_a=8, classe_b=7)
    texto = formatar_relatorio(uso, freio_ligado=False)
    assert texto.startswith("✅")
    assert "601,00 KB de 10,00 GB (0,0%)" in texto
    assert "8 de 1.000.000" in texto


def test_atraso_alerta_depois_de_26h(tmp_path):
    import os
    from datetime import timedelta
    from monitor.uso_r2 import verificar_atraso

    destino = DestinoLocal(tmp_path)
    assert "vazio" in verificar_atraso(destino, AGORA)

    arquivo = tmp_path / "bronze" / "football_data" / "x.parquet"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_bytes(b"x")
    for horas, esperado in ((10, None), (30, "atrasada")):
        momento = (AGORA - timedelta(hours=horas)).timestamp()
        os.utime(arquivo, (momento, momento))
        resultado = verificar_atraso(destino, AGORA)
        assert resultado is None if esperado is None else esperado in resultado
