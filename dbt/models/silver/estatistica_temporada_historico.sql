-- Números acumulados na temporada, em formato longo, de TODAS as leituras (decisão 5).
-- Responde "o que a fonte dizia no momento X": filtre lido_em <= X e fique com o mais recente.
with participantes as (
    select fonte, tipo, id_fonte, participante_id from {{ ref('participante_fonte') }}
),

atletas as (
    select
        c.competicao_id || '_' || s.temporada::varchar as temporada_id,
        pf.participante_id, s.fonte, s.coletado_em,
        s.jogos, s.gols, s.assistencias, s.gols_penalti
    from {{ ref('stg_football_data__artilharia') }} s
    join {{ ref('competicoes') }} c on c.fonte = s.fonte and c.codigo_fonte = s.competicao_codigo
    join participantes pf on pf.fonte = s.fonte and pf.tipo = 'atleta' and pf.id_fonte = s.atleta_id_fonte
),

times as (
    select
        c.competicao_id || '_' || t.temporada::varchar as temporada_id,
        pf.participante_id, t.fonte, t.coletado_em,
        t.posicao, t.jogos, t.vitorias, t.empates, t.derrotas,
        t.pontos, t.gols_pro, t.gols_contra, t.saldo_gols
    from {{ ref('stg_football_data__classificacao') }} t
    join {{ ref('competicoes') }} c on c.fonte = t.fonte and c.codigo_fonte = t.competicao_codigo
    join participantes pf on pf.fonte = t.fonte and pf.tipo = 'time' and pf.id_fonte = t.time_id_fonte
)

select temporada_id, participante_id, metrica, valor, fonte, coletado_em as lido_em
from (unpivot atletas on jogos, gols, assistencias, gols_penalti into name metrica value valor)
union all by name
select temporada_id, participante_id, metrica, valor, fonte, coletado_em as lido_em
from (unpivot times on posicao, jogos, vitorias, empates, derrotas, pontos, gols_pro,
                       gols_contra, saldo_gols into name metrica value valor)
