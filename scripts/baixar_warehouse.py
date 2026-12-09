"""Baixa o warehouse publicado (warehouse/tgin.duckdb) do R2 para data/tgin.duckdb."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from coleta.destino import destino_do_ambiente  # noqa: E402
from scripts.publicar_warehouse import CHAVE  # noqa: E402


def main(caminho: str = "data/tgin.duckdb") -> int:
    destino = destino_do_ambiente()
    destino.baixar_arquivo(CHAVE, caminho)
    print(f"warehouse baixado de {destino.descricao} para {caminho}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
