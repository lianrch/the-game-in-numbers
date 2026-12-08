"""Envia o warehouse DuckDB construído pelo dbt para o R2 (warehouse/tgin.duckdb).

Assim, as camadas silver e gold ficam disponíveis fora do GitHub Actions: para as
fichas dos vídeos, para consultas no seu PC e, na Fase 2, para o Airflow.
Respeita o freio de custo: com _controle/FREIO no bucket, não envia nada.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from coleta.destino import destino_do_ambiente, freio_acionado  # noqa: E402

CHAVE = "warehouse/tgin.duckdb"


def main(caminho: str = "data/tgin.duckdb") -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    arquivo = Path(caminho)
    if not arquivo.exists():
        logging.error("%s não existe: rode o dbt build antes.", arquivo)
        return 1
    destino = destino_do_ambiente()
    if freio_acionado(destino):
        logging.error("Freio de emergência ligado: warehouse não enviado.")
        return 2
    destino.gravar_arquivo(CHAVE, arquivo)
    logging.info("warehouse enviado para %s (%s, %.1f MB)", CHAVE, destino.descricao,
                 arquivo.stat().st_size / 1e6)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
