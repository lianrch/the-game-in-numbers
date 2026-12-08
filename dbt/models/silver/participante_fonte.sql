-- Tradução de cada (fonte, id na fonte) para o participante_id do projeto (decisão 11).
--
-- ID automático: esporte + nome + ano de nascimento (atletas) ou esporte + nome curto (times),
-- ex.: fut_pedro_1997, fut_flamengo. Os seeds de_para_* sobrescrevem o automático quando é
-- preciso juntar fontes diferentes ou desfazer homônimos.
with atletas as (
    select fonte, atleta_id_fonte as id_fonte, nome, data_nascimento, nacionalidade,
           competicao_codigo, coletado_em
    from {{ ref('stg_football_data__elencos') }}
    union all by name
    select fonte, atleta_id_fonte as id_fonte, nome, data_nascimento, nacionalidade,
           competicao_codigo, coletado_em
    from {{ ref('stg_football_data__artilharia') }}
),

atletas_atuais as (
    select * from atletas
    {{ leitura_mais_recente('fonte, id_fonte') }}
),

times_atuais as (
    select fonte, time_id_fonte as id_fonte, coalesce(nome_curto, nome) as nome,
           competicao_codigo, coletado_em
    from {{ ref('stg_football_data__times') }}
    {{ leitura_mais_recente('fonte, time_id_fonte') }}
),

competicoes as (
    select fonte, codigo_fonte, esporte_id from {{ ref('competicoes') }}
),

esporte_prefixo as (
    select *, case esporte_id when 'futebol' then 'fut' when 'futebol_americano' then 'nfl'
                              else esporte_id end as prefixo
    from competicoes
),

unidos as (
    select
        a.fonte, 'atleta' as tipo, a.id_fonte, a.nome, a.data_nascimento, a.nacionalidade,
        e.esporte_id,
        e.prefixo || '_' || {{ slug('a.nome') }}
            || coalesce('_' || year(a.data_nascimento)::varchar, '') as id_automatico,
        a.coletado_em
    from atletas_atuais a
    join esporte_prefixo e on e.fonte = a.fonte and e.codigo_fonte = a.competicao_codigo

    union all

    select
        t.fonte, 'time' as tipo, t.id_fonte, t.nome, null::date, null::varchar,
        e.esporte_id,
        e.prefixo || '_' || {{ slug('t.nome') }} as id_automatico,
        t.coletado_em
    from times_atuais t
    join esporte_prefixo e on e.fonte = t.fonte and e.codigo_fonte = t.competicao_codigo
),

de_para as (
    select fonte, id_na_fonte::varchar as id_na_fonte, participante_id, 'atleta' as tipo
    from {{ ref('de_para_participantes') }}
    union all
    select fonte, id_na_fonte::varchar, participante_id, 'time'
    from {{ ref('de_para_times') }}
)

select
    u.fonte,
    u.tipo,
    u.id_fonte,
    coalesce(d.participante_id, u.id_automatico) as participante_id,
    d.participante_id is not null                as via_de_para,
    u.nome,
    u.data_nascimento,
    u.nacionalidade,
    u.esporte_id,
    u.coletado_em                                as visto_por_ultimo_em
from unidos u
left join de_para d
    on d.fonte = u.fonte and d.id_na_fonte = u.id_fonte::varchar and d.tipo = u.tipo
