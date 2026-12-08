select distinct competicao_id, esporte_id, nome
from {{ ref('competicoes') }}
