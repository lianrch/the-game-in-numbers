"""Testes do exportador de fichas com um warehouse mínimo montado na hora."""

import json
from datetime import datetime, timezone

import duckdb
import pytest
import yaml

from fichas.exportar import PautaInvalida, exportar

AGORA = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def warehouse(tmp_path):
    caminho = tmp_path / "w.duckdb"
    con = duckdb.connect(str(caminho))
    con.execute("create schema gold; create schema silver")
    con.execute("""create table gold.gold_futebol__artilharia as
        select * from (values ('fut_bsa_2026', 'fut_pedro_1997', 22, 'football_data',
                               timestamptz '2026-12-09 09:17:00+00')) t(temporada_id, participante_id, gols, fonte, lido_em)""")
    con.execute("""create table silver.fato_contexto as
        select * from (values
          ('confirmado_x', 'X é verdade', 'confirmado', [{'fonte': 'A', 'url': 'u', 'lido_em': date '2026-12-01', 'sentido': 'confirma'}], date '2026-12-01'),
          ('disputa_y', 'Y talvez', 'em_disputa', [{'fonte': 'B', 'url': null, 'lido_em': date '2026-12-01', 'sentido': 'contradiz'}], date '2026-12-01')
        ) t(fato_id, afirmacao, status, fontes, lido_em)""")
    con.close()
    return caminho


def pauta(tmp_path, fatos, publicado_em=None):
    caminho = tmp_path / "p.yml"
    caminho.write_text(yaml.safe_dump({"video_id": "teste-01", "titulo": "T",
                                       "publicado_em": publicado_em, "fatos": fatos}))
    return caminho


GOLS = {"id": "gols", "tabela": "gold_futebol__artilharia",
        "filtro": {"temporada_id": "fut_bsa_2026", "participante_id": "fut_pedro_1997"}, "campo": "gols"}


def test_ficha_com_dado_e_contexto(tmp_path, warehouse):
    destino = exportar(pauta(tmp_path, [GOLS, {"id": "x", "contexto": "confirmado_x", "uso": "certeza"}]),
                       warehouse, tmp_path / "saida", AGORA)
    ficha = json.loads(destino.read_text())
    assert ficha["fatos"][0]["valor"] == 22
    assert ficha["fatos"][0]["lido_em"].startswith("2026-12-09T09:17")
    assert ficha["fatos"][1]["pode_afirmar_como_certeza"] is True


def test_contexto_em_disputa_como_certeza_bloqueia(tmp_path, warehouse):
    with pytest.raises(PautaInvalida, match="não pode ser usado como certeza"):
        exportar(pauta(tmp_path, [{"id": "y", "contexto": "disputa_y", "uso": "certeza"}]),
                 warehouse, tmp_path / "saida", AGORA)
    assert not (tmp_path / "saida").exists()


def test_contexto_em_disputa_com_ressalva_passa(tmp_path, warehouse):
    destino = exportar(pauta(tmp_path, [{"id": "y", "contexto": "disputa_y", "uso": "ressalva"}]),
                       warehouse, tmp_path / "saida", AGORA)
    assert "incerteza" in json.loads(destino.read_text())["fatos"][0]["orientacao"]


def test_participante_errado_sugere_parecidos(tmp_path, warehouse):
    errado = {**GOLS, "filtro": {"temporada_id": "fut_bsa_2026", "participante_id": "fut_pedro_1998"}}
    with pytest.raises(PautaInvalida, match="fut_pedro_1997"):
        exportar(pauta(tmp_path, [errado]), warehouse, tmp_path / "saida", AGORA)


def test_ficha_publicada_fica_congelada(tmp_path, warehouse):
    exportar(pauta(tmp_path, [GOLS], publicado_em="2026-12-09"), warehouse, tmp_path / "saida", AGORA)
    with pytest.raises(PautaInvalida, match="congelada"):
        exportar(pauta(tmp_path, [GOLS]), warehouse, tmp_path / "saida", AGORA)


def test_nome_de_tabela_malicioso_e_recusado(tmp_path, warehouse):
    ruim = {**GOLS, "tabela": "x; drop table gold.gold_futebol__artilharia"}
    with pytest.raises(PautaInvalida, match="inválido"):
        exportar(pauta(tmp_path, [ruim]), warehouse, tmp_path / "saida", AGORA)
