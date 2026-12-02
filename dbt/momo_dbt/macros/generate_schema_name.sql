{#
  By default dbt would name schemas "analytics_staging", "analytics_marts", etc.
  This override uses the folder's schema name as-is: staging, intermediate, marts.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
