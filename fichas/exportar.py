"""Gera a ficha JSON de um vídeo a partir de uma pauta (decisão 8).

A pauta (fichas/pautas/<video_id>.yml) lista os fatos que o vídeo usa:
- dados: uma célula de uma tabela do warehouse (tabela + filtro + campo);
- contexto: um fato de silver.fato_contexto, com o uso pretendido (certeza ou ressalva).

A ficha (fichas/saida/<video_id>.json) traz o valor, a fonte e o horário da leitura de
cada fato. Regras:
- número que não está na ficha não entra no vídeo;
- fato de contexto só pode ser usado como certeza se o status for "confirmado";
  do contrário a exportação FALHA e nenhuma ficha é gravada;
- ficha com publicado_em preenchido está congelada: não é sobrescrita nunca mais.

Uso:
    python -m fichas.exportar fichas/pautas/short01-artilharia-21x21.yml --warehouse data/tgin.duckdb
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import yaml

SAIDA = Path("fichas/saida")
IDENTIFICADOR = re.compile(r"^[a-z_][a-z0-9_]*$")
SCHEMAS_PERMITIDOS = ("gold", "silver")
USOS = ("certeza", "ressalva")


class PautaInvalida(ValueError):
    pass


def _ident(nome: str, o_que: str) -> str:
    if not IDENTIFICADOR.match(nome):
        raise PautaInvalida(f"{o_que} inválido: {nome!r}")
    return nome


def _tabela(con: duckdb.DuckDBPyConnection, tabela: str) -> str:
    _ident(tabela, "nome de tabela")
    for schema in SCHEMAS_PERMITIDOS:
        existe = con.execute(
            "select count(*) from information_schema.tables where table_schema = ? and table_name = ?",
            [schema, tabela]).fetchone()[0]
        if existe:
            return f"{schema}.{tabela}"
    raise PautaInvalida(f"tabela {tabela!r} não existe nas camadas {SCHEMAS_PERMITIDOS}")


def _json(valor):
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    return valor


def resolver_dado(con, fato: dict) -> dict:
    tabela = _tabela(con, fato["tabela"])
    campo = _ident(fato["campo"], "campo")
    filtro = fato.get("filtro") or {}
    if not filtro:
        raise PautaInvalida(f"fato {fato['id']}: filtro vazio")
    where = " and ".join(f"{_ident(c, 'coluna do filtro')} = ?" for c in filtro)
    linhas = con.execute(
        f"select {campo}, fonte, lido_em from {tabela} where {where}", list(filtro.values())
    ).fetchall()

    if len(linhas) != 1:
        dica = ""
        if "participante_id" in filtro:
            parte = str(filtro["participante_id"]).split("_")[1] if "_" in str(filtro["participante_id"]) else ""
            parecidos = con.execute(
                f"select distinct participante_id from {tabela} where participante_id ilike ? limit 10",
                [f"%{parte}%"]).fetchall()
            dica = f" Parecidos: {[p[0] for p in parecidos]}"
        raise PautaInvalida(
            f"fato {fato['id']}: esperava 1 linha em {tabela} com {filtro}, achei {len(linhas)}.{dica}")

    valor, fonte, lido_em = linhas[0]
    return {"id": fato["id"], "tipo": "dado", "valor": _json(valor), "tabela": tabela,
            "campo": campo, "filtro": filtro, "fonte": fonte, "lido_em": _json(lido_em)}


def resolver_contexto(con, fato: dict) -> dict:
    uso = fato.get("uso")
    if uso not in USOS:
        raise PautaInvalida(f"fato {fato['id']}: uso deve ser um de {USOS}")
    linha = con.execute(
        "select afirmacao, status, fontes, lido_em from silver.fato_contexto where fato_id = ?",
        [fato["contexto"]]).fetchone()
    if linha is None:
        raise PautaInvalida(f"fato {fato['id']}: {fato['contexto']!r} não está em fatos_contexto.csv")
    afirmacao, status, fontes, lido_em = linha
    return {
        "id": fato["id"], "tipo": "contexto", "fato_id": fato["contexto"],
        "afirmacao": afirmacao, "status": status, "uso": uso,
        "pode_afirmar_como_certeza": status == "confirmado",
        "orientacao": None if status == "confirmado" else
            "Use linguagem de incerteza no vídeo (ex.: 'segundo a imprensa', 'pode').",
        "fontes": [{k: _json(v) for k, v in f.items()} for f in fontes],
        "lido_em": _json(lido_em),
    }


def montar_ficha(pauta: dict, con, agora: datetime) -> dict:
    fatos, erros = [], []
    for fato in pauta.get("fatos", []):
        try:
            if "contexto" in fato:
                item = resolver_contexto(con, fato)
                if item["uso"] == "certeza" and not item["pode_afirmar_como_certeza"]:
                    erros.append(f"fato {fato['id']}: status '{item['status']}' não pode ser "
                                 f"usado como certeza (mude para uso: ressalva ou confirme em outra fonte)")
            else:
                item = resolver_dado(con, fato)
            fatos.append(item)
        except PautaInvalida as erro:
            erros.append(str(erro))
    if erros:
        raise PautaInvalida("\n".join(erros))

    ids = [f["id"] for f in fatos]
    if len(ids) != len(set(ids)):
        raise PautaInvalida("ids de fato repetidos na pauta")

    publicado = pauta.get("publicado_em")
    return {
        "video_id": pauta["video_id"],
        "titulo": pauta.get("titulo"),
        "publicado_em": _json(publicado) if publicado else None,
        "gerada_em": agora.isoformat(timespec="seconds"),
        "regra": "Número que não está nesta ficha não entra no vídeo.",
        "fatos": fatos,
    }


def exportar(caminho_pauta: Path, warehouse: Path, saida: Path = SAIDA,
             agora: datetime | None = None) -> Path:
    pauta = yaml.safe_load(caminho_pauta.read_text(encoding="utf-8"))
    video_id = _ident(pauta["video_id"].replace("-", "_"), "video_id") and pauta["video_id"]
    destino = saida / f"{video_id}.json"

    if destino.exists():
        anterior = json.loads(destino.read_text(encoding="utf-8"))
        if anterior.get("publicado_em"):
            raise PautaInvalida(f"{destino} já foi publicada em {anterior['publicado_em']}: "
                                "ficha congelada, não pode ser regerada.")

    with duckdb.connect(str(warehouse), read_only=True) as con:
        con.execute("set TimeZone = 'UTC'")
        ficha = montar_ficha(pauta, con, agora or datetime.now(timezone.utc))

    saida.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(ficha, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destino


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera a ficha JSON de um vídeo")
    parser.add_argument("pauta", type=Path)
    parser.add_argument("--warehouse", type=Path, default=Path("data/tgin.duckdb"))
    args = parser.parse_args(argv)
    try:
        destino = exportar(args.pauta, args.warehouse)
    except PautaInvalida as erro:
        print(f"FICHA BLOQUEADA:\n{erro}", file=sys.stderr)
        return 1
    print(f"ficha gravada em {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
