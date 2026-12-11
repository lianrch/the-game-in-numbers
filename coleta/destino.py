"""Onde o bronze é gravado: Cloudflare R2 (produção) ou uma pasta local (desenvolvimento).

As duas implementações têm a mesma interface, então o resto do código não sabe
(nem precisa saber) para onde os dados vão.
"""

from __future__ import annotations

import io
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import pyarrow as pa
import pyarrow.parquet as pq

# Objeto que liga o freio de emergência (decisão 7). O monitor de uso do R2 cria
# esse arquivo quando o bucket passa de 90% da cota gratuita; enquanto ele existir,
# a coleta não grava nada. Para liberar, apague o objeto manualmente.
CHAVE_FREIO = "_controle/FREIO"


class Destino(Protocol):
    descricao: str

    def gravar_parquet(self, chave: str, tabela: pa.Table) -> None: ...

    def existe(self, chave: str) -> bool: ...

    def gravar_texto(self, chave: str, texto: str) -> None: ...

    def gravar_arquivo(self, chave: str, caminho: str | Path) -> None: ...

    def baixar_arquivo(self, chave: str, caminho: str | Path) -> None: ...

    def ultima_modificacao(self, prefixo: str) -> datetime | None: ...


class DestinoLocal:
    """Grava em uma pasta do computador. Usado em testes e quando não há credenciais do R2."""

    def __init__(self, raiz: str | Path):
        self.raiz = Path(raiz)
        self.descricao = f"pasta local {self.raiz.resolve()}"

    def gravar_parquet(self, chave: str, tabela: pa.Table) -> None:
        caminho = self.raiz / chave
        caminho.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(tabela, caminho, compression="zstd")

    def existe(self, chave: str) -> bool:
        return (self.raiz / chave).exists()

    def gravar_texto(self, chave: str, texto: str) -> None:
        caminho = self.raiz / chave
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8")

    def gravar_arquivo(self, chave: str, caminho: str | Path) -> None:
        alvo = self.raiz / chave
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(Path(caminho).read_bytes())

    def baixar_arquivo(self, chave: str, caminho: str | Path) -> None:
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        Path(caminho).write_bytes((self.raiz / chave).read_bytes())

    def ultima_modificacao(self, prefixo: str) -> datetime | None:
        arquivos = [p for p in (self.raiz / prefixo).rglob("*") if p.is_file()] \
            if (self.raiz / prefixo).exists() else []
        if not arquivos:
            return None
        return datetime.fromtimestamp(max(p.stat().st_mtime for p in arquivos), tz=timezone.utc)


class DestinoR2:
    """Grava no Cloudflare R2 pela API compatível com S3."""

    def __init__(self, account_id: str, access_key_id: str, secret_access_key: str, bucket: str):
        import boto3  # importado aqui para os testes locais não dependerem do boto3

        self.bucket = bucket
        self.descricao = f"R2 bucket {bucket}"
        self._s3 = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
        )

    def gravar_parquet(self, chave: str, tabela: pa.Table) -> None:
        buffer = io.BytesIO()
        pq.write_table(tabela, buffer, compression="zstd")
        # Classe Standard (padrão): a única coberta pela cota gratuita do R2.
        self._s3.put_object(Bucket=self.bucket, Key=chave, Body=buffer.getvalue())

    def gravar_texto(self, chave: str, texto: str) -> None:
        self._s3.put_object(Bucket=self.bucket, Key=chave, Body=texto.encode("utf-8"))

    def gravar_arquivo(self, chave: str, caminho: str | Path) -> None:
        self._s3.upload_file(str(caminho), self.bucket, chave)

    def baixar_arquivo(self, chave: str, caminho: str | Path) -> None:
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        self._s3.download_file(self.bucket, chave, str(caminho))

    def ultima_modificacao(self, prefixo: str) -> datetime | None:
        mais_recente = None
        paginas = self._s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefixo)
        for pagina in paginas:
            for objeto in pagina.get("Contents", []):
                if mais_recente is None or objeto["LastModified"] > mais_recente:
                    mais_recente = objeto["LastModified"]
        return mais_recente

    def existe(self, chave: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._s3.head_object(Bucket=self.bucket, Key=chave)
            return True
        except ClientError as erro:
            if erro.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise


VARIAVEIS_R2 = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


def destino_do_ambiente() -> Destino:
    """R2 se as quatro variáveis estiverem definidas; senão, a pasta ./data."""
    valores = {nome: os.getenv(nome) for nome in VARIAVEIS_R2}
    if all(valores.values()):
        return DestinoR2(
            account_id=valores["R2_ACCOUNT_ID"],
            access_key_id=valores["R2_ACCESS_KEY_ID"],
            secret_access_key=valores["R2_SECRET_ACCESS_KEY"],
            bucket=valores["R2_BUCKET"],
        )
    faltando = [nome for nome, valor in valores.items() if not valor]
    if len(faltando) < len(VARIAVEIS_R2):
        # Configuração pela metade costuma ser erro de digitação nos Secrets: melhor falhar.
        raise RuntimeError(f"Configuração do R2 incompleta, faltando: {', '.join(faltando)}")
    return DestinoLocal(os.getenv("BRONZE_LOCAL_DIR", "data"))


def freio_acionado(destino: Destino) -> bool:
    return destino.existe(CHAVE_FREIO)
