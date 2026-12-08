-- Atletas do elenco de cada time (campo squad do endpoint /teams).
with elencos as (
    select
        time_id_fonte,
        competicao_codigo,
        temporada,
        coletado_em,
        unnest(json_extract(time_json, '$.squad[*]')) as a
    from {{ ref('stg_football_data__times') }}
)

select
    'football_data'                   as fonte,
    (a ->> '$.id')::bigint            as atleta_id_fonte,
    a ->> '$.name'                    as nome,
    a ->> '$.position'                as posicao,
    (a ->> '$.dateOfBirth')::date     as data_nascimento,
    a ->> '$.nationality'             as nacionalidade,
    time_id_fonte,
    competicao_codigo,
    temporada,
    coletado_em
from elencos
