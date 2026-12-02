{#
  A small generic test written by hand (no dbt_utils package needed, so no download).
  Usage in YAML:  data_tests: [dbt_utils_free_non_negative]
#}
{% test dbt_utils_free_non_negative(model, column_name) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} < 0
{% endtest %}
