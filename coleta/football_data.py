"""Coleta do football-data.org (API v4) para a camada bronze.

Uso:
    python -m coleta.football_data                     # Brasileirão, temporada do ano atual
    python -m coleta.football_data --temporada 2025
    python -m coleta.football_data --endpoints scorers standings

Regras da camada bronze (decisões 5 e 10):
- o payload é guardado exatamente como a API devolveu, em JSON, dentro de um Parquet;
- cada execução grava em uma partição `coletado_em=AAAA-MM-DD` (data em UTC);
- rodar duas vezes no mesmo dia sobrescreve o arquivo daquele dia em vez de duplicar
  (idempotente); dias diferentes nunca se sobrescrevem, então o histórico fica completo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import pyarrow as pa
import requests

from coleta.destino import Destino, destino_do_ambiente, freio_acionado

FONTE = "football_data"
URL_BASE = "https://api.football-data.org/v4"

# Endpoints por competição. `limit` em scorers: a API devolve só 10 artilheiros por padrão.
ENDPOINTS: dict[str, dict] = {
    "matches": {"caminho": "/competitions/{competicao}/matches", "params": {}},
    "scorers": {"caminho": "/competitions/{competicao}/scorers", "params": {"limit": 100}},
    "standings": {"caminho": "/competitions/{competicao}/standings", "params": {}},
    "teams": {"caminho": "/competitions/{competicao}/teams", "params": {}},
}

# O plano gratuito limita as chamadas por minuto; um intervalo fixo entre chamadas evita o 429.
INTERVALO_ENTRE_CHAMADAS_S = 6.5
MAX_TENTATIVAS = 4

SCHEMA_BRONZE = pa.schema(
    [
        ("fonte", pa.string()),
        ("endpoint", pa.string()),
        ("competicao", pa.string()),
        ("temporada", pa.int32()),
        ("url", pa.string()),
        ("parametros", pa.string()),
        ("status_http", pa.int16()),
        ("coletado_em", pa.timestamp("us", tz="UTC")),
        ("payload_sha256", pa.string()),
        ("payload", pa.string()),
    ]
)

log = logging.getLogger("coleta.football_data")


class FreioAcionado(RuntimeError):
    """O monitor do R2 ligou o freio de emergência: nada pode ser gravado."""


@dataclass
class Resposta:
    url: str
    status: int
    texto: str


def chamar_api(
    sessao: requests.Session,
    url: str,
    params: dict,
    dormir=time.sleep,
) -> Resposta:
    """GET com nova tentativa em 429 e erros 5xx. Erros 4xx de configuração falham na hora."""
    for tentativa in range(1, MAX_TENTATIVAS + 1):
        resposta = sessao.get(url, params=params, timeout=30)
        if resposta.status_code == 200:
            return Resposta(url=resposta.url, status=200, texto=resposta.text)
        if resposta.status_code == 429 or resposta.status_code >= 500:
            espera = int(resposta.headers.get("X-RequestCounter-Reset", 0) or 0) or 15 * tentativa
            log.warning("HTTP %s em %s, nova tentativa em %ss (%s/%s)",
                        resposta.status_code, url, espera, tentativa, MAX_TENTATIVAS)
            dormir(espera)
            continue
        # 400/403/404: token errado, competição fora do plano, temporada inexistente.
        raise RuntimeError(f"HTTP {resposta.status_code} em {url}: {resposta.text[:300]}")
    raise RuntimeError(f"Desisti de {url} depois de {MAX_TENTATIVAS} tentativas")


def montar_linha(endpoint: str, competicao: str, temporada: int, params: dict,
                 resposta: Resposta, coletado_em: datetime) -> dict:
    json.loads(resposta.texto)  # garante que é JSON válido antes de guardar
    return {
        "fonte": FONTE,
        "endpoint": endpoint,
        "competicao": competicao,
        "temporada": temporada,
        "url": resposta.url,
        "parametros": json.dumps(params, sort_keys=True),
        "status_http": resposta.status,
        "coletado_em": coletado_em,
        "payload_sha256": hashlib.sha256(resposta.texto.encode()).hexdigest(),
        "payload": resposta.texto,
    }


def chave_bronze(endpoint: str, competicao: str, temporada: int, coletado_em: datetime) -> str:
    dia = coletado_em.strftime("%Y-%m-%d")
    return (f"bronze/{FONTE}/{endpoint}/coletado_em={dia}/"
            f"{competicao.lower()}_{temporada}.parquet")


def coletar(
    destino: Destino,
    sessao: requests.Session,
    competicao: str = "BSA",
    temporada: int | None = None,
    endpoints: list[str] | None = None,
    agora=lambda: datetime.now(timezone.utc),
    dormir=time.sleep,
) -> list[str]:
    """Coleta os endpoints pedidos e devolve as chaves gravadas."""
    if freio_acionado(destino):
        raise FreioAcionado("Freio de emergência ligado (_controle/FREIO existe): nada foi gravado.")

    temporada = temporada or agora().year
    endpoints = endpoints or list(ENDPOINTS)
    gravadas: list[str] = []

    for i, endpoint in enumerate(endpoints):
        if i > 0:
            dormir(INTERVALO_ENTRE_CHAMADAS_S)
        config = ENDPOINTS[endpoint]
        url = URL_BASE + config["caminho"].format(competicao=competicao)
        params = {**config["params"], "season": temporada}

        resposta = chamar_api(sessao, url, params, dormir=dormir)
        coletado_em = agora()
        linha = montar_linha(endpoint, competicao, temporada, params, resposta, coletado_em)
        tabela = pa.Table.from_pylist([linha], schema=SCHEMA_BRONZE)

        chave = chave_bronze(endpoint, competicao, temporada, coletado_em)
        destino.gravar_parquet(chave, tabela)
        gravadas.append(chave)
        log.info("gravado %s (%s bytes de payload)", chave, len(resposta.texto))

    return gravadas


def nova_sessao(token: str) -> requests.Session:
    sessao = requests.Session()
    sessao.headers.update({"X-Auth-Token": token, "Accept": "application/json"})
    return sessao


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Coleta do football-data.org para o bronze")
    parser.add_argument("--competicao", default="BSA", help="código da competição (BSA = Brasileirão Série A)")
    parser.add_argument("--temporada", type=int, help="ano de início da temporada; padrão: ano atual")
    parser.add_argument("--endpoints", nargs="+", choices=list(ENDPOINTS), help="padrão: todos")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    token = os.getenv("FOOTBALL_DATA_TOKEN")
    if not token:
        log.error("Defina FOOTBALL_DATA_TOKEN (no .env local ou nos Secrets do GitHub).")
        return 1

    destino = destino_do_ambiente()
    log.info("destino: %s", destino.descricao)
    try:
        coletar(destino, nova_sessao(token), args.competicao, args.temporada, args.endpoints)
    except FreioAcionado as erro:
        log.error(str(erro))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
