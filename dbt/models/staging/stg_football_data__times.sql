-- Times de cada leitura do endpoint /teams.
with leituras as (
    select coletado_em, competicao, temporada, payload::json as j
    from {{ bronze('football_data', 'teams') }}
),

times as (
    select coletado_em, competicao, temporada, unnest(json_extract(j, '$.teams[*]')) as t
    from leituras
)

select
    'football_data'                   as fonte,
    (t ->> '$.id')::bigint            as time_id_fonte,
    t ->> '$.name'                    as nome,
    t ->> '$.shortName'               as nome_curto,
    t ->> '$.tla'                     as sigla,
    (t ->> '$.founded')::int          as ano_fundacao,
    competicao                        as competicao_codigo,
    temporada,
    t                                 as time_json,
    coletado_em
from times
