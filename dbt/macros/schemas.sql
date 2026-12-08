{#- Usa os nomes de schema como estão (staging, silver, gold), sem o prefixo padrão do dbt. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name if custom_schema_name else target.schema }}
{%- endmacro %}


{#- Onde está o bronze: R2 no target r2, amostra local nos outros. -#}
{% macro bronze_path() -%}
    {%- if target.name == 'r2' -%}
        r2://{{ env_var('R2_BUCKET') }}/bronze
    {%- else -%}
        {{ env_var('BRONZE_LOCAL_DIR', 'data/amostra') }}/bronze
    {%- endif -%}
{%- endmacro %}


{#- Lê todas as leituras de um endpoint do bronze (uma linha por coleta). -#}
{% macro bronze(fonte, endpoint) -%}
    read_parquet('{{ bronze_path() }}/{{ fonte }}/{{ endpoint }}/*/*.parquet', hive_partitioning = false)
{%- endmacro %}


{#- Fica com a leitura mais recente de cada chave. -#}
{% macro leitura_mais_recente(chaves) -%}
    qualify row_number() over (partition by {{ chaves }} order by coletado_em desc) = 1
{%- endmacro %}


{#- Texto -> identificador: "Kevin Viveros" -> "kevin_viveros". -#}
{% macro slug(texto) -%}
    trim(regexp_replace(lower(strip_accents({{ texto }})), '[^a-z0-9]+', '_', 'g'), '_')
{%- endmacro %}
