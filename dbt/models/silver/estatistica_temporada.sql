-- Verdade atual: a leitura mais recente de cada métrica.
select *
from {{ ref('estatistica_temporada_historico') }}
qualify row_number() over (
    partition by temporada_id, participante_id, metrica, fonte order by lido_em desc
) = 1
