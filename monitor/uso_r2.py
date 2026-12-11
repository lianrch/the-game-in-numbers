"""Monitor de uso do Cloudflare R2 contra a cota gratuita (decisão 7).

- Lê armazenamento e operações do mês pela API GraphQL de analytics do Cloudflare.
- 70% de qualquer cota: alerta no Telegram.
- 90%: alerta urgente + cria `_controle/FREIO` no bucket, e a coleta para de gravar.
- Bronze há mais de 26 h sem arquivo novo: alerta de coleta atrasada.
  O freio só sai quando você apaga o objeto manualmente.

Uso:
    python -m monitor.uso_r2              # avalia e só manda mensagem se passar de 70%
    python -m monitor.uso_r2 --relatorio  # manda o relatório no Telegram de qualquer jeito
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests

from coleta.destino import CHAVE_FREIO, Destino, destino_do_ambiente, freio_acionado

GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"

# Cota gratuita do R2 (classe Standard), por mês. GB em base 10, o lado conservador.
COTAS = {
    "armazenamento_bytes": 10 * 1000**3,
    "classe_a": 1_000_000,
    "classe_b": 10_000_000,
}
NOMES = {
    "armazenamento_bytes": "Armazenamento",
    "classe_a": "Operações Classe A (gravações/listagens)",
    "classe_b": "Operações Classe B (leituras)",
}
LIMITE_ALERTA = 0.70
# Coleta diária: mais de 26 h sem arquivo novo no bronze = coleta atrasada ou parada.
PREFIXO_BRONZE = "bronze/"
ATRASO_MAXIMO_H = 26
LIMITE_FREIO = 0.90

# https://developers.cloudflare.com/r2/pricing/
CLASSE_A = {
    "ListBuckets", "PutBucket", "ListObjects", "PutObject", "CopyObject",
    "CompleteMultipartUpload", "CreateMultipartUpload", "LifecycleStorageTierTransition",
    "ListMultipartUploads", "UploadPart", "UploadPartCopy", "ListParts",
    "PutBucketEncryption", "PutBucketCors", "PutBucketLifecycleConfiguration",
}
CLASSE_B = {
    "HeadBucket", "HeadObject", "GetObject", "UsageSummary", "GetBucketEncryption",
    "GetBucketLocation", "GetBucketCors", "GetBucketLifecycleConfiguration",
}
GRATUITAS = {"DeleteObject", "DeleteBucket", "AbortMultipartUpload"}

CONSULTA = """
query UsoR2($conta: String!, $bucket: String!, $inicio: Time!, $fim: Time!) {
  viewer {
    accounts(filter: { accountTag: $conta }) {
      armazenamento: r2StorageAdaptiveGroups(
        limit: 1
        filter: { bucketName: $bucket, datetime_geq: $inicio, datetime_leq: $fim }
        orderBy: [datetime_DESC]
      ) {
        max { payloadSize metadataSize objectCount }
        dimensions { datetime }
      }
      operacoes: r2OperationsAdaptiveGroups(
        limit: 1000
        filter: { bucketName: $bucket, datetime_geq: $inicio, datetime_leq: $fim }
      ) {
        sum { requests }
        dimensions { actionType }
      }
    }
  }
}
"""

log = logging.getLogger("monitor.uso_r2")


@dataclass
class Uso:
    armazenamento_bytes: int
    objetos: int
    classe_a: int
    classe_b: int

    def fracoes(self) -> dict[str, float]:
        return {chave: getattr(self, chave) / cota for chave, cota in COTAS.items()}


def inicio_do_mes(agora: datetime) -> datetime:
    return agora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def consultar_uso(token: str, conta: str, bucket: str, agora: datetime,
                  post=requests.post) -> Uso:
    # Operações contam do dia 1 do mês; o armazenamento é a medição mais recente
    # (janela de 2 dias para não pegar um intervalo vazio na virada do mês).
    inicio_ops = inicio_do_mes(agora)
    inicio_arm = min(inicio_ops, agora - timedelta(days=2))
    variaveis = {"conta": conta, "bucket": bucket,
                 "inicio": inicio_arm.isoformat(), "fim": agora.isoformat()}

    resposta = post(GRAPHQL_URL, json={"query": CONSULTA, "variables": variaveis},
                    headers={"Authorization": f"Bearer {token}"}, timeout=30)
    resposta.raise_for_status()
    corpo = resposta.json()
    if corpo.get("errors"):
        raise RuntimeError(f"Erro na API de analytics do Cloudflare: {corpo['errors']}")

    contas = corpo["data"]["viewer"]["accounts"]
    if not contas:
        raise RuntimeError("Conta não encontrada: confira R2_ACCOUNT_ID e a permissão do token.")
    dados = contas[0]

    armazenamento = dados["armazenamento"]
    if armazenamento:
        maximo = armazenamento[0]["max"]
        bytes_ = int(maximo["payloadSize"] or 0) + int(maximo["metadataSize"] or 0)
        objetos = int(maximo["objectCount"] or 0)
    else:
        bytes_, objetos = 0, 0

    # A janela da consulta pode começar antes do dia 1; as operações precisam
    # ser só do mês, então refazemos a conta quando a janela foi alargada.
    if inicio_arm < inicio_ops:
        variaveis["inicio"] = inicio_ops.isoformat()
        corpo_ops = post(GRAPHQL_URL, json={"query": CONSULTA, "variables": variaveis},
                         headers={"Authorization": f"Bearer {token}"}, timeout=30)
        corpo_ops.raise_for_status()
        dados = corpo_ops.json()["data"]["viewer"]["accounts"][0]

    classe_a, classe_b = classificar_operacoes(
        {g["dimensions"]["actionType"]: int(g["sum"]["requests"]) for g in dados["operacoes"]}
    )
    return Uso(armazenamento_bytes=bytes_, objetos=objetos, classe_a=classe_a, classe_b=classe_b)


def classificar_operacoes(por_tipo: dict[str, int]) -> tuple[int, int]:
    a = b = 0
    for tipo, total in por_tipo.items():
        if tipo in CLASSE_B:
            b += total
        elif tipo in GRATUITAS:
            continue
        else:
            # Classe A ou tipo desconhecido: conta como A, o lado mais caro.
            if tipo not in CLASSE_A:
                log.warning("tipo de operação desconhecido %s contado como Classe A", tipo)
            a += total
    return a, b


def nivel(fracao: float) -> str:
    if fracao >= LIMITE_FREIO:
        return "freio"
    if fracao >= LIMITE_ALERTA:
        return "alerta"
    return "ok"


def formatar_bytes(n: int) -> str:
    for unidade, tamanho in (("GB", 1000**3), ("MB", 1000**2), ("KB", 1000)):
        if n >= tamanho:
            return f"{n / tamanho:.2f} {unidade}".replace(".", ",")
    return f"{n} B"


def formatar_relatorio(uso: Uso, freio_ligado: bool) -> str:
    fracoes = uso.fracoes()
    pior = max(fracoes.values())
    cabecalho = {
        "freio": "🛑 R2 acima de 90% da cota gratuita: FREIO LIGADO, a coleta parou de gravar.",
        "alerta": "⚠️ R2 acima de 70% da cota gratuita.",
        "ok": "✅ R2 dentro da cota gratuita.",
    }[nivel(pior)]
    linhas = [cabecalho, ""]
    for chave in COTAS:
        valor = getattr(uso, chave)
        texto = formatar_bytes(valor) if chave == "armazenamento_bytes" else f"{valor:,}".replace(",", ".")
        cota = formatar_bytes(COTAS[chave]) if chave == "armazenamento_bytes" else f"{COTAS[chave]:,}".replace(",", ".")
        porcentagem = f"{fracoes[chave]:.1%}".replace(".", ",")
        linhas.append(f"• {NOMES[chave]}: {texto} de {cota} ({porcentagem})")
    linhas.append(f"• Objetos no bucket: {uso.objetos:,}".replace(",", "."))
    if freio_ligado:
        linhas += ["", f"Para liberar a coleta, apague o objeto {CHAVE_FREIO} no bucket."]
    return "\n".join(linhas)


def descobrir_chat_id(token: str, get=requests.get) -> str:
    """Pega o chat da última conversa privada com o bot (o "oi" que você mandou)."""
    resposta = get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30)
    resposta.raise_for_status()
    for atualizacao in reversed(resposta.json().get("result", [])):
        chat = (atualizacao.get("message") or {}).get("chat") or {}
        if chat.get("type") == "private":
            return str(chat["id"])
    raise RuntimeError("Não achei o chat: mande uma mensagem para o bot e rode de novo, "
                       "ou cadastre o secret TELEGRAM_CHAT_ID.")


def enviar_telegram(token: str, chat_id: str, texto: str, post=requests.post) -> None:
    resposta = post(f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": chat_id, "text": texto}, timeout=30)
    if resposta.status_code != 200:
        # Não registra a resposta inteira: ela pode conter dados do chat.
        raise RuntimeError(f"Telegram respondeu HTTP {resposta.status_code}")


def verificar_atraso(destino: Destino, agora: datetime) -> str | None:
    """Mensagem de alerta se o bronze está há mais de ATRASO_MAXIMO_H sem coleta nova."""
    ultima = destino.ultima_modificacao(PREFIXO_BRONZE)
    if ultima is None:
        return "⏰ Bronze vazio: nenhuma coleta encontrada no bucket."
    horas = (agora - ultima).total_seconds() / 3600
    if horas <= ATRASO_MAXIMO_H:
        return None
    local = ultima.astimezone(timezone(timedelta(hours=-3))).strftime("%d/%m %H:%M")
    return (f"⏰ Coleta atrasada: o último arquivo do bronze é de {local} (Fortaleza), "
            f"há {horas:.0f} h. Confira a aba Actions e rode a Coleta diária na mão.")


def avaliar(uso: Uso, destino: Destino) -> tuple[str, bool]:
    """Liga o freio se preciso. Devolve (pior nível, freio ligado?)."""
    pior = nivel(max(uso.fracoes().values()))
    ligado = freio_acionado(destino)
    if pior == "freio" and not ligado:
        destino.gravar_texto(CHAVE_FREIO, formatar_relatorio(uso, freio_ligado=True))
        ligado = True
        log.warning("freio ligado: %s criado", CHAVE_FREIO)
    return pior, ligado


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Monitor de uso do R2")
    parser.add_argument("--relatorio", action="store_true",
                        help="manda o relatório no Telegram mesmo abaixo de 70%%")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    faltando = [v for v in ("CLOUDFLARE_API_TOKEN", "R2_ACCOUNT_ID", "R2_BUCKET", "TELEGRAM_BOT_TOKEN")
                if not os.getenv(v)]
    if faltando:
        log.error("Faltando: %s", ", ".join(faltando))
        return 1

    agora = datetime.now(timezone.utc)
    uso = consultar_uso(os.environ["CLOUDFLARE_API_TOKEN"], os.environ["R2_ACCOUNT_ID"],
                        os.environ["R2_BUCKET"], agora)
    destino = destino_do_ambiente()
    pior, ligado = avaliar(uso, destino)
    atraso = verificar_atraso(destino, agora)
    relatorio = formatar_relatorio(uso, ligado)
    if atraso:
        relatorio = f"{atraso}\n\n{relatorio}"
        log.warning(atraso)
    log.info("uso: %s", {k: f"{v:.2%}" for k, v in uso.fracoes().items()})

    if pior != "ok" or ligado or atraso or args.relatorio:
        token_bot = os.environ["TELEGRAM_BOT_TOKEN"]
        chat_id = os.getenv("TELEGRAM_CHAT_ID") or descobrir_chat_id(token_bot)
        enviar_telegram(token_bot, chat_id, relatorio)
        log.info("mensagem enviada no Telegram")

    # Freio ou atraso fazem o job falhar: o GitHub manda e-mail como segundo aviso.
    if ligado:
        return 3
    return 4 if atraso else 0


if __name__ == "__main__":
    sys.exit(main())
