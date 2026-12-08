-- Artilharia pronta para vídeo, com a conta do Short 01 (gols sem pênalti) feita em SQL.
with metricas as (
    select
        temporada_id, participante_id, fonte,
        max(valor) filter (where metrica = 'gols')         as gols,
        max(valor) filter (where metrica = 'gols_penalti') as gols_penalti,
        max(valor) filter (where metrica = 'assistencias') as assistencias,
        max(valor) filter (where metrica = 'jogos')        as jogos,
        max(lido_em)                                       as lido_em
    from {{ ref('estatistica_temporada') }}
    group by all
),

time_atual as (
    select a.atleta_id_fonte, a.fonte, a.time_nome_curto
    from {{ ref('stg_football_data__artilharia') }} a
    {{ leitura_mais_recente('a.fonte, a.atleta_id_fonte') }}
)

select
    m.temporada_id,
    rank() over (partition by m.temporada_id order by m.gols desc)  as posicao,
    m.participante_id,
    p.nome,
    t.time_nome_curto                                               as time,
    m.gols,
    m.gols_penalti,
    m.gols - m.gols_penalti                                         as gols_sem_penalti,
    m.assistencias,
    m.jogos,
    round(m.gols / nullif(m.jogos, 0), 2)                           as gols_por_jogo,
    m.fonte,
    m.lido_em
from metricas m
join {{ ref('participante') }} p using (participante_id)
join {{ ref('participante_fonte') }} pf
    on pf.participante_id = m.participante_id and pf.fonte = m.fonte and pf.tipo = 'atleta'
left join time_atual t on t.fonte = pf.fonte and t.atleta_id_fonte = pf.id_fonte
where m.gols is not null
