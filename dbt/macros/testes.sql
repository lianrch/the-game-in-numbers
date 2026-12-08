{#- Testes genéricos próprios, sem depender de pacotes externos. -#}

{% test dbt_utils_unique_combination(model, colunas) %}
select {{ colunas | join(', ') }}, count(*) as repeticoes
from {{ model }}
group by {{ colunas | join(', ') }}
having count(*) > 1
{% endtest %}


{% test valor_minimo(model, column_name, minimo) %}
select * from {{ model }} where {{ column_name }} < {{ minimo }}
{% endtest %}
