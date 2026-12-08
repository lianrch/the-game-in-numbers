-- Classificação geral (type = TOTAL) de cada leitura do endpoint /standings.
with leituras as (
    select coletado_em, competicao, temporada, payload::json as j
    from {{ bronze('football_data', 'standings') }}
),

tabelas as (
    select coletado_em, competicao, temporada, unnest(json_extract(j, '$.standings[*]')) as st
    from leituras
),

linhas as (
    select coletado_em, competicao, temporada, unnest(json_extract(st, '$.table[*]')) as l
    from tabelas
    where st ->> '$.type' = 'TOTAL'
)

select
    'football_data'                     as fonte,
    (l ->> '$.team.id')::bigint         as time_id_fonte,
    (l ->> '$.position')::int           as posicao,
    (l ->> '$.playedGames')::int        as jogos,
    (l ->> '$.won')::int                as vitorias,
    (l ->> '$.draw')::int               as empates,
    (l ->> '$.lost')::int               as derrotas,
    (l ->> '$.points')::int             as pontos,
    (l ->> '$.goalsFor')::int           as gols_pro,
    (l ->> '$.goalsAgainst')::int       as gols_contra,
    (l ->> '$.goalDifference')::int     as saldo_gols,
    competicao                          as competicao_codigo,
    temporada,
    coletado_em
from linhas
