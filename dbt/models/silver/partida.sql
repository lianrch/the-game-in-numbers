-- Situação atual de cada partida (leitura mais recente).
-- partida_id legível e independente da fonte: fut_bsa_2026_r38_flamengo_x_chapecoense
with atuais as (
    select * from {{ ref('stg_football_data__partidas') }}
    {{ leitura_mais_recente('fonte, partida_id_fonte') }}
),

times as (
    select fonte, id_fonte, participante_id
    from {{ ref('participante_fonte') }}
    where tipo = 'time'
)

select
    c.competicao_id || '_' || p.temporada::varchar || '_r' || p.rodada::varchar
        || '_' || replace(m.participante_id, 'fut_', '')
        || '_x_' || replace(v.participante_id, 'fut_', '')      as partida_id,
    c.competicao_id || '_' || p.temporada::varchar              as temporada_id,
    p.rodada,
    p.data_hora_utc,
    p.status,
    p.status = 'FINISHED'                                       as encerrada,
    m.participante_id                                           as mandante_id,
    v.participante_id                                           as visitante_id,
    p.gols_mandante,
    p.gols_visitante,
    p.fonte,
    p.partida_id_fonte,
    p.coletado_em                                               as lido_em
from atuais p
join {{ ref('competicoes') }} c on c.fonte = p.fonte and c.codigo_fonte = p.competicao_codigo
left join times m on m.fonte = p.fonte and m.id_fonte = p.mandante_id_fonte
left join times v on v.fonte = p.fonte and v.id_fonte = p.visitante_id_fonte
