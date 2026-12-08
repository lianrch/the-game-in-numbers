with vistas as (
    select fonte, competicao_codigo, temporada from {{ ref('stg_football_data__partidas') }}
    union
    select fonte, competicao_codigo, temporada from {{ ref('stg_football_data__artilharia') }}
    union
    select fonte, competicao_codigo, temporada from {{ ref('stg_football_data__classificacao') }}
)

select distinct
    c.competicao_id || '_' || v.temporada::varchar as temporada_id,
    c.competicao_id,
    v.temporada                                   as ano
from vistas v
join {{ ref('competicoes') }} c
    on c.fonte = v.fonte and c.codigo_fonte = v.competicao_codigo
