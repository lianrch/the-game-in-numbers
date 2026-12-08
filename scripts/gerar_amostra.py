"""Gera um bronze de AMOSTRA em data/amostra/bronze, no mesmo formato da coleta real.

Serve para rodar e testar o dbt sem credenciais e sem baixar dados reais.
Os dados imitam o formato da API v4 do football-data.org, com números do
Short 01 (Pedro × Viveros). IDs e demais valores são ilustrativos.

Dois dias de coleta: no segundo, Pedro marca mais um gol e o Flamengo vence,
o que permite testar o histórico de leituras.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from coleta.destino import DestinoLocal  # noqa: E402
from coleta.football_data import SCHEMA_BRONZE, Resposta, chave_bronze, montar_linha  # noqa: E402

COMPETICAO = {"id": 2013, "name": "Campeonato Brasileiro Série A", "code": "BSA", "type": "LEAGUE"}
TEMPORADA = {"id": 2500, "startDate": "2026-01-28", "endDate": "2026-12-02", "currentMatchday": 38}

TIMES = {
    1783: ("CR Flamengo", "Flamengo", "FLA", 1895),
    1768: ("CA Paranaense", "Athletico-PR", "CAP", 1924),
    1837: ("Associação Chapecoense de Futebol", "Chapecoense", "CHA", 1973),
    1765: ("Fluminense FC", "Fluminense", "FLU", 1902),
}

ATLETAS = {
    # id: (nome, nascimento, nacionalidade, posição, time)
    1001: ("Pedro", "1997-06-20", "Brazil", "Offence", 1783),
    1002: ("Kevin Viveros", "1998-01-17", "Colombia", "Offence", 1768),
    1003: ("Gabriel Barbosa", "1996-08-30", "Brazil", "Offence", 1765),
}


def time_json(time_id: int) -> dict:
    nome, curto, sigla, _ = TIMES[time_id]
    return {"id": time_id, "name": nome, "shortName": curto, "tla": sigla, "crest": ""}


def payload_teams() -> dict:
    times = []
    for time_id, (nome, curto, sigla, fundacao) in TIMES.items():
        elenco = [
            {"id": a_id, "name": a[0], "position": a[3], "dateOfBirth": a[1], "nationality": a[2]}
            for a_id, a in ATLETAS.items() if a[4] == time_id
        ]
        times.append({**time_json(time_id), "founded": fundacao, "squad": elenco})
    return {"count": len(times), "competition": COMPETICAO, "season": TEMPORADA, "teams": times}


def payload_scorers(dia: int) -> dict:
    # (gols, assistências, pênaltis, jogos)
    numeros = {1001: (20 + dia, 6, 1, 34 + dia), 1002: (21, 3, 4, 33), 1003: (16, 2, 3, 30)}
    artilheiros = []
    for a_id, (gols, assist, pen, jogos) in numeros.items():
        nome, nascimento, nac, pos, time_id = ATLETAS[a_id]
        artilheiros.append({
            "player": {"id": a_id, "name": nome, "dateOfBirth": nascimento,
                       "nationality": nac, "section": pos},
            "team": time_json(time_id),
            "playedMatches": jogos, "goals": gols, "assists": assist, "penalties": pen,
        })
    return {"count": len(artilheiros), "competition": COMPETICAO, "season": TEMPORADA,
            "scorers": artilheiros}


def payload_matches(dia: int) -> dict:
    final = dia == 2
    partidas = [
        {"id": 5001, "utcDate": "2026-11-26T22:00:00Z", "status": "FINISHED", "matchday": 37,
         "homeTeam": time_json(1768), "awayTeam": time_json(1783),
         "score": {"winner": "DRAW", "fullTime": {"home": 1, "away": 1}}},
        {"id": 5002, "utcDate": "2026-12-03T00:30:00Z",
         "status": "FINISHED" if final else "TIMED", "matchday": 38,
         "homeTeam": time_json(1783), "awayTeam": time_json(1837),
         "score": {"winner": "HOME_TEAM" if final else None,
                   "fullTime": {"home": 2 if final else None, "away": 0 if final else None}}},
    ]
    return {"competition": COMPETICAO, "resultSet": {"count": len(partidas)}, "matches": partidas}


def payload_standings(dia: int) -> dict:
    linhas = [
        (1783, 1, 37 + (dia - 1), 79 + 3 * (dia - 1)),
        (1765, 2, 38, 70),
        (1768, 3, 38, 61),
        (1837, 20, 37 + (dia - 1), 25),
    ]
    tabela = [{"position": pos, "team": time_json(t), "playedGames": j, "points": p,
               "won": p // 3, "draw": p % 3, "lost": j - p // 3 - p % 3,
               "goalsFor": 50, "goalsAgainst": 30, "goalDifference": 20}
              for t, pos, j, p in linhas]
    return {"competition": COMPETICAO, "season": TEMPORADA,
            "standings": [{"stage": "REGULAR_SEASON", "type": "TOTAL", "table": tabela}]}


def main(raiz: str = "data/amostra") -> None:
    destino = DestinoLocal(raiz)
    for dia, quando in ((1, datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)),
                        (2, datetime(2026, 12, 3, 9, 17, tzinfo=timezone.utc))):
        payloads = {"teams": payload_teams(), "scorers": payload_scorers(dia),
                    "matches": payload_matches(dia), "standings": payload_standings(dia)}
        for endpoint, payload in payloads.items():
            resposta = Resposta(url=f"amostra://{endpoint}", status=200, texto=json.dumps(payload))
            linha = montar_linha(endpoint, "BSA", 2026, {"season": 2026}, resposta, quando)
            destino.gravar_parquet(chave_bronze(endpoint, "BSA", 2026, quando),
                                   pa.Table.from_pylist([linha], schema=SCHEMA_BRONZE))
    print(f"amostra gravada em {Path(raiz).resolve()}")


if __name__ == "__main__":
    main(*sys.argv[1:])
