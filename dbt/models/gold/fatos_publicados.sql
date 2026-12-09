-- Cada fato que foi ao ar, congelado com valor, fonte e horário da leitura (decisões 5 e 8).
-- Fonte: as fichas publicadas (publicado_em preenchido) versionadas em fichas/saida/*.json.
{% set padrao = 'fichas/saida/*.json' %}
{% set ha_fichas = false %}
{% if execute %}
    {% set ha_fichas = run_query("select count(*) from glob('" ~ padrao ~ "')").columns[0].values()[0] > 0 %}
{% endif %}

{% if ha_fichas %}
with fichas as (
    select video_id, titulo, publicado_em::date as publicado_em, fatos
    from read_json('{{ padrao }}', format = 'auto', union_by_name = true,
                   columns = {video_id: 'varchar', titulo: 'varchar', publicado_em: 'varchar',
                              gerada_em: 'varchar', regra: 'varchar', fatos: 'json[]'})
    where publicado_em is not null
),

fatos as (
    select video_id, titulo, publicado_em, unnest(fatos) as f from fichas
)

select
    video_id,
    titulo,
    publicado_em,
    f ->> '$.id'                                   as fato_id_no_video,
    f ->> '$.tipo'                                 as tipo,
    coalesce(f ->> '$.valor', f ->> '$.afirmacao') as valor,
    f ->> '$.tabela'                               as tabela,
    f ->> '$.campo'                                as campo,
    f -> '$.filtro'                                as filtro,
    f ->> '$.status'                               as status_contexto,
    f ->> '$.uso'                                  as uso,
    coalesce(f ->> '$.fonte', (f -> '$.fontes')::varchar) as fonte,
    (f ->> '$.lido_em')                            as lido_em
from fatos
{% else %}
-- Nenhuma ficha publicada ainda: tabela vazia com as mesmas colunas.
select
    null::varchar as video_id, null::varchar as titulo, null::date as publicado_em,
    null::varchar as fato_id_no_video, null::varchar as tipo, null::varchar as valor,
    null::varchar as tabela, null::varchar as campo, null::json as filtro,
    null::varchar as status_contexto, null::varchar as uso, null::varchar as fonte,
    null::varchar as lido_em
where false
{% endif %}
