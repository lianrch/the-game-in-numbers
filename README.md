# The Game In Numbers — Data Lake de estatísticas esportivas

Pipeline de dados que alimenta o canal **The Game In Numbers**: todo número que aparece num vídeo sai de uma tabela do warehouse, com linhagem até a fonte.

```
APIs ──► GitHub Actions (coleta diária) ──► Cloudflare R2: bronze (Parquet)
     ──► dbt + DuckDB: silver (modelo neutro entre esportes) ──► gold
     ──► ficha JSON do vídeo ──► fatos_publicados
```

## Status

- [x] Coleta do football-data.org (Brasileirão) para o bronze, com histórico diário e freio de custo
- [x] Monitor de uso do R2 + alertas no Telegram (70% alerta, 90% freio)
- [ ] Projeto dbt (silver, snapshots, seeds de-para e fatos de contexto)
- [ ] Primeiro modelo gold e ficha JSON
- [ ] Fase 2: NFL (nflverse) + Airflow

## Camada bronze

- Payload guardado **exatamente como a API devolveu**, em JSON dentro de Parquet, com URL, parâmetros, horário da coleta e hash.
- Particionado por dia: `bronze/football_data/<endpoint>/coletado_em=AAAA-MM-DD/bsa_<temporada>.parquet`.
- **Idempotente:** rodar duas vezes no mesmo dia sobrescreve o arquivo daquele dia; dias diferentes nunca se sobrescrevem.
- **Freio de custo:** se o objeto `_controle/FREIO` existir no bucket, a coleta para sem gravar nada (sai com código 2).

## Monitor de custo

`monitor/uso_r2.py` consulta a API GraphQL de analytics do Cloudflare todo dia às 06:47 (Fortaleza) e compara o uso do mês com a cota gratuita do R2:

- **70%** de armazenamento, Classe A ou Classe B → alerta no Telegram;
- **90%** → alerta + cria `_controle/FREIO` no bucket, e a coleta para de gravar até você apagar o objeto.

Secrets extras: `CLOUDFLARE_API_TOKEN` (Account Analytics: Read), `TELEGRAM_BOT_TOKEN` e, opcionalmente, `TELEGRAM_CHAT_ID`.

## Rodando localmente

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # preencha FOOTBALL_DATA_TOKEN
pytest -q
python -m coleta.football_data                       # grava em ./data se o R2 não estiver configurado
```

## Configuração no GitHub

Em *Settings → Secrets and variables → Actions*, crie: `FOOTBALL_DATA_TOKEN`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`. O workflow `coleta-diaria.yml` roda todo dia às 06:17 (Fortaleza) e também pode ser disparado na aba *Actions*.

## Regras do repositório

- Chaves só no `.env` local e nos Secrets do GitHub.
- Dados crus das APIs não entram no repositório (termos de uso das fontes).
