-- Artilharia de cada leitura do endpoint /scorers (números acumulados na temporada).
with leituras as (
    select coletado_em, competicao, temporada, payload::json as j
    from {{ bronze('football_data', 'scorers') }}
),

artilheiros as (
    select coletado_em, competicao, temporada, unnest(json_extract(j, '$.scorers[*]')) as s
    from leituras
)

select
    'football_data'                             as fonte,
    (s ->> '$.player.id')::bigint               as atleta_id_fonte,
    s ->> '$.player.name'                       as nome,
    (s ->> '$.player.dateOfBirth')::date        as data_nascimento,
    s ->> '$.player.nationality'                as nacionalidade,
    (s ->> '$.team.id')::bigint                 as time_id_fonte,
    s ->> '$.team.shortName'                    as time_nome_curto,
    (s ->> '$.playedMatches')::int              as jogos,
    coalesce((s ->> '$.goals')::int, 0)         as gols,
    coalesce((s ->> '$.assists')::int, 0)       as assistencias,
    coalesce((s ->> '$.penalties')::int, 0)     as gols_penalti,
    competicao                                  as competicao_codigo,
    temporada,
    coletado_em
from artilheiros
