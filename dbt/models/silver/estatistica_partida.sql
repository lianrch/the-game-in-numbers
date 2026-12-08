-- Fatos por partida em formato longo (participante, partida, métrica, valor).
-- Por enquanto, gols de cada time nas partidas encerradas; o plano gratuito do
-- football-data.org não traz estatísticas de atleta por partida.
with encerradas as (
    select * from {{ ref('partida') }} where encerrada
)

select partida_id, mandante_id as participante_id, 'mandante' as mando,
       'gols_marcados' as metrica, gols_mandante as valor, fonte, lido_em
from encerradas
union all
select partida_id, mandante_id, 'mandante', 'gols_sofridos', gols_visitante, fonte, lido_em
from encerradas
union all
select partida_id, visitante_id, 'visitante', 'gols_marcados', gols_visitante, fonte, lido_em
from encerradas
union all
select partida_id, visitante_id, 'visitante', 'gols_sofridos', gols_mandante, fonte, lido_em
from encerradas
