-- Status de cada fato de contexto, calculado pelas fontes (decisão 9):
--   confirmado  = 2 ou mais fontes independentes confirmam e nenhuma contradiz
--   em_disputa  = pelo menos uma fonte contradiz
--   a_confirmar = só uma fonte confirma
-- Fontes independentes = nomes diferentes (o mesmo veículo citado duas vezes conta uma vez).
with fontes as (
    select
        fato_id,
        any_value(afirmacao)                                              as afirmacao,
        count(distinct lower(trim(fonte_nome))) filter (where sentido = 'confirma')  as fontes_confirmam,
        count(distinct lower(trim(fonte_nome))) filter (where sentido = 'contradiz') as fontes_contradizem,
        list({'fonte': fonte_nome, 'url': fonte_url, 'lido_em': lido_em, 'sentido': sentido}
             order by sentido, fonte_nome)                                as fontes,
        max(lido_em)                                                      as lido_em
    from {{ ref('fatos_contexto') }}
    group by fato_id
)

select
    fato_id,
    afirmacao,
    case
        when fontes_contradizem > 0 then 'em_disputa'
        when fontes_confirmam >= 2 then 'confirmado'
        else 'a_confirmar'
    end as status,
    fontes_confirmam,
    fontes_contradizem,
    fontes,
    lido_em
from fontes
