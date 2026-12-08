-- Atletas e times, um por participante_id, independente da fonte.
select
    participante_id,
    tipo,
    esporte_id,
    any_value(nome order by visto_por_ultimo_em desc)            as nome,
    any_value(data_nascimento order by visto_por_ultimo_em desc) as data_nascimento,
    any_value(nacionalidade order by visto_por_ultimo_em desc)   as nacionalidade,
    list(distinct fonte order by fonte)                          as fontes
from {{ ref('participante_fonte') }}
group by participante_id, tipo, esporte_id
