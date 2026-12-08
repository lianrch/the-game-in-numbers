-- Uma linha por partida por leitura (todas as coletas, para o histórico).
with leituras as (
    select coletado_em, competicao, temporada, payload::json as j
    from {{ bronze('football_data', 'matches') }}
),

partidas as (
    select coletado_em, competicao, temporada, unnest(json_extract(j, '$.matches[*]')) as m
    from leituras
)

select
    'football_data'                                   as fonte,
    (m ->> '$.id')::bigint                            as partida_id_fonte,
    competicao                                        as competicao_codigo,
    temporada,
    (m ->> '$.matchday')::int                         as rodada,
    (m ->> '$.utcDate')::timestamptz                  as data_hora_utc,
    m ->> '$.status'                                  as status,
    (m ->> '$.homeTeam.id')::bigint                   as mandante_id_fonte,
    (m ->> '$.awayTeam.id')::bigint                   as visitante_id_fonte,
    (m ->> '$.score.fullTime.home')::int              as gols_mandante,
    (m ->> '$.score.fullTime.away')::int              as gols_visitante,
    coletado_em
from partidas
