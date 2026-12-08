"""Testes da coleta sem chamar a API de verdade (a sessão HTTP é falsa)."""

import json
from datetime import datetime, timezone

import pyarrow.parquet as pq
import pytest

from coleta.destino import CHAVE_FREIO, DestinoLocal
from coleta.football_data import FreioAcionado, coletar


class RespostaFalsa:
    def __init__(self, status, corpo, url="https://api.football-data.org/v4/x", headers=None):
        self.status_code = status
        self.text = json.dumps(corpo)
        self.url = url
        self.headers = headers or {}


class SessaoFalsa:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def get(self, url, params=None, timeout=None):
        self.chamadas.append((url, params))
        return self.respostas.pop(0)


DIA_1 = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
DIA_2 = datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)
ARTILHARIA = {"scorers": [{"player": {"name": "Pedro"}, "goals": 21, "penalties": 1}]}


def rodar(tmp_path, respostas, quando=DIA_1, endpoints=("scorers",)):
    destino = DestinoLocal(tmp_path)
    sessao = SessaoFalsa(respostas)
    chaves = coletar(destino, sessao, temporada=2026, endpoints=list(endpoints),
                     agora=lambda: quando, dormir=lambda s: None)
    return destino, sessao, chaves


def test_grava_payload_cru_na_particao_do_dia(tmp_path):
    _, sessao, chaves = rodar(tmp_path, [RespostaFalsa(200, ARTILHARIA)])

    assert chaves == ["bronze/football_data/scorers/coletado_em=2026-12-01/bsa_2026.parquet"]
    linha = pq.read_table(tmp_path / chaves[0]).to_pylist()[0]
    assert json.loads(linha["payload"]) == ARTILHARIA  # exatamente como a API devolveu
    assert linha["temporada"] == 2026 and linha["status_http"] == 200
    assert sessao.chamadas[0][1] == {"limit": 100, "season": 2026}


def test_mesmo_dia_sobrescreve_dias_diferentes_acumulam(tmp_path):
    rodar(tmp_path, [RespostaFalsa(200, ARTILHARIA)], quando=DIA_1)
    rodar(tmp_path, [RespostaFalsa(200, ARTILHARIA)], quando=DIA_1)
    rodar(tmp_path, [RespostaFalsa(200, ARTILHARIA)], quando=DIA_2)

    arquivos = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.parquet"))
    assert arquivos == [
        "bronze/football_data/scorers/coletado_em=2026-12-01/bsa_2026.parquet",
        "bronze/football_data/scorers/coletado_em=2026-12-02/bsa_2026.parquet",
    ]


def test_tenta_de_novo_depois_de_429(tmp_path):
    _, sessao, chaves = rodar(tmp_path, [RespostaFalsa(429, {}), RespostaFalsa(200, ARTILHARIA)])
    assert len(sessao.chamadas) == 2 and len(chaves) == 1


def test_erro_de_configuracao_falha_sem_gravar(tmp_path):
    with pytest.raises(RuntimeError, match="HTTP 403"):
        rodar(tmp_path, [RespostaFalsa(403, {"message": "token inválido"})])
    assert not list(tmp_path.rglob("*.parquet"))


def test_freio_impede_qualquer_gravacao(tmp_path):
    (tmp_path / CHAVE_FREIO).parent.mkdir(parents=True)
    (tmp_path / CHAVE_FREIO).write_text("90% do armazenamento")

    with pytest.raises(FreioAcionado):
        rodar(tmp_path, [RespostaFalsa(200, ARTILHARIA)])
    assert not list(tmp_path.rglob("*.parquet"))
