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
- [x] Projeto dbt: staging, silver neutro entre esportes, histórico de leituras, de-para e testes
- [x] Primeiro modelo gold: `gold_futebol__artilharia` (gols sem pênalti)
- [x] Fatos de contexto com status pela regra das duas fontes (`silver.fato_contexto`)
- [x] Ficha JSON do vídeo + `gold.fatos_publicados`
- [ ] Fase 2: NFL (nflverse) + Airflow

## Camada bronze

- Payload guardado **exatamente como a API devolveu**, em JSON dentro de Parquet, com URL, parâmetros, horário da coleta e hash.
- Particionado por dia: `bronze/football_data/<endpoint>/coletado_em=AAAA-MM-DD/bsa_<temporada>.parquet`.
- **Idempotente:** rodar duas vezes no mesmo dia sobrescreve o arquivo daquele dia; dias diferentes nunca se sobrescrevem.
- **Freio de custo:** se o objeto `_controle/FREIO` existir no bucket, a coleta para sem gravar nada (sai com código 2).

## Transformação (dbt + DuckDB)

Depois de cada coleta, o workflow `dbt.yml` roda o dbt duas vezes: primeiro numa **amostra** gerada por `scripts/gerar_amostra.py` (valida o SQL sem tocar no R2) e depois no **bronze real**, lendo o Parquet direto do R2. O warehouse resultante vai para `warehouse/tgin.duckdb` no bucket.

| Camada | Modelos |
|---|---|
| staging | `stg_football_data__partidas`, `__times`, `__elencos`, `__artilharia`, `__classificacao`: JSON desaninhado, uma linha por registro por leitura |
| silver | `competicao`, `temporada`, `participante`, `participante_fonte`, `partida`, `estatistica_partida`, `estatistica_temporada`, `estatistica_temporada_historico` |
| gold | `gold_futebol__artilharia` |

- **IDs próprios:** `fut_pedro_1997`, `fut_flamengo`, `fut_bsa_2026_r38_flamengo_x_chapecoense`. Os seeds `de_para_participantes.csv` e `de_para_times.csv` sobrescrevem o ID automático quando é preciso.
- **Histórico:** como o bronze guarda todas as leituras, o histórico é reconstruído direto dele (`estatistica_temporada_historico`), sem estado guardado entre execuções.

Localmente:

```bash
python scripts/gerar_amostra.py
dbt build --project-dir dbt --profiles-dir dbt --target amostra
```

## Do warehouse para o vídeo

1. **Fatos de contexto** (notícias, recordes) vão em `dbt/seeds/fatos_contexto.csv`, uma linha por fonte. O dbt calcula o status em `silver.fato_contexto`: **confirmado** (2+ fontes independentes, nenhuma contra), **a_confirmar** (1 fonte) ou **em_disputa** (alguma fonte contradiz).
2. **Pauta:** `fichas/pautas/<video_id>.yml` lista os fatos do vídeo: dados do warehouse (tabela + filtro + campo) e fatos de contexto (com `uso: certeza` ou `uso: ressalva`).
3. **Ficha:** o workflow *Gerar ficha de vídeo* baixa o warehouse do R2, roda `python -m fichas.exportar` e versiona `fichas/saida/<video_id>.json` com valor, fonte e horário de leitura de cada fato.
   - Fato de contexto que não está *confirmado* usado como certeza **bloqueia** a ficha.
   - Regra do canal: **número que não está na ficha não entra no vídeo.**
4. **Publicação:** preencha `publicado_em` na pauta e gere a ficha de novo. Ela fica congelada, e os fatos entram em `gold.fatos_publicados`.

## Monitor de custo

`monitor/uso_r2.py` consulta a API GraphQL de analytics do Cloudflare todo dia às 06:41 (Fortaleza) e compara o uso do mês com a cota gratuita do R2:

- **70%** de armazenamento, Classe A ou Classe B → alerta no Telegram;
- **90%** → alerta + cria `_controle/FREIO` no bucket, e a coleta para de gravar até você apagar o objeto.
- **Bronze há mais de 26 h sem arquivo novo** → alerta de coleta atrasada.

Secrets extras: `CLOUDFLARE_API_TOKEN` (Account Analytics: Read), `TELEGRAM_BOT_TOKEN` e, opcionalmente, `TELEGRAM_CHAT_ID`.

## Agendamento

O agendamento nativo do GitHub Actions é "melhor esforço" (em 09–10/12/2026 não disparou ou atrasou 17 h). Os horários são garantidos por um **Cloudflare Worker com Cron Triggers** (`infra/cloudflare-cron/worker.js`), que chama a API do GitHub às 06:11 (coleta) e 06:41 (monitor). O dbt dispara sozinho ao fim da coleta. O agendamento do GitHub continua como reserva: a coleta é idempotente.

## Rodando localmente

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # preencha FOOTBALL_DATA_TOKEN
pytest -q
python -m coleta.football_data                       # grava em ./data se o R2 não estiver configurado
```

## Configuração no GitHub

Em *Settings → Secrets and variables → Actions*, crie: `FOOTBALL_DATA_TOKEN`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`. O workflow `coleta-diaria.yml` roda todo dia às 06:11 (Fortaleza) e também pode ser disparado na aba *Actions*.

## Regras do repositório

- Chaves só no `.env` local e nos Secrets do GitHub.
- Dados crus das APIs não entram no repositório (termos de uso das fontes).
