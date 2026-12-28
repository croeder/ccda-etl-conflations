"""Write to_omop_spark.sql, the Spark version of to_omop.sql, so that there is one set of rules to keep.

Only the words differ: how a function is defined, how an intermediate table is kept, how columns are left out
of a *, and a few types. The one that changes results is the text of a number: Spark writes 0.00057 as 5.7E-4,
and ids are made from that text, so py_num writes numbers the way Python and DuckDB do.

usage: python3 staging/to_spark.py          write staging/to_omop_spark.sql
"""
import os, re

HERE = os.path.dirname(os.path.abspath(__file__))
HEADER = """-- Made from to_omop.sql by to_spark.py. Change that file, not this one, and run `python3 staging/to_spark.py`.
-- Needs Spark 4, the staging tables and codemap as tables or views, and TIMESTAMP_NTZ for the staged times.
"""
FUNCTIONS = r"""
CREATE OR REPLACE TEMPORARY FUNCTION py(x STRING) RETURNS STRING RETURN coalesce(x, 'None');
-- a number as Python writes it: digits from 0.0001 up to 1e16, and otherwise an exponent of at least two digits
CREATE OR REPLACE TEMPORARY FUNCTION py_num(x DOUBLE) RETURNS STRING RETURN
    CASE WHEN x IS NULL THEN 'None'
         WHEN instr(x::STRING, 'E') = 0 THEN x::STRING
         WHEN abs(x) >= 1e16 OR abs(x) < 1e-4 THEN
             replace(split_part(x::STRING, 'E', 1), '.0', '') || 'e' || CASE WHEN x::STRING LIKE '%E-%' THEN '-' ELSE '+' END
             || lpad(replace(split_part(x::STRING, 'E', 2), '-', ''), greatest(2, length(replace(split_part(x::STRING, 'E', 2), '-', ''))), '0')
         WHEN abs(x) >= 1 THEN regexp_replace((x::STRING)::DECIMAL(38, 18)::STRING, '0+$', '') || CASE WHEN x = floor(x) THEN '0' ELSE '' END
         ELSE regexp_replace((x::STRING)::DECIMAL(38, 30)::STRING, '0+$', '') END;
CREATE OR REPLACE TEMPORARY FUNCTION clip(x STRING) RETURNS STRING RETURN left(regexp_replace(x, '\n+', ' '), 50);
CREATE OR REPLACE TEMPORARY FUNCTION row_id(x STRING) RETURNS BIGINT RETURN conv(left(md5(x), 13), 16, 10)::BIGINT;
CREATE OR REPLACE TEMPORARY FUNCTION end_of_day(t TIMESTAMP_NTZ, day_only BOOLEAN) RETURNS TIMESTAMP_NTZ RETURN
    CASE WHEN day_only THEN t + INTERVAL '23:59:59' HOUR TO SECOND ELSE t END;
CREATE OR REPLACE TEMPORARY FUNCTION strip(x STRING) RETURNS STRING RETURN regexp_replace(x, '^\\s+|\\s+$', '');
CREATE OR REPLACE TEMPORARY FUNCTION join_code(a STRING, b STRING) RETURNS STRING RETURN
    left(CASE WHEN a IS NULL AND b IS NULL THEN '' ELSE strip(concat_ws('|', a, b)) END, 50);
"""


def convert(sql):
    start, end = sql.index('CREATE OR REPLACE MACRO'), sql.rindex('CREATE OR REPLACE MACRO')
    end = sql.index(';\n', end) + 2
    sql = sql[:start] + FUNCTIONS.strip('\n') + '\n' + sql[end:].replace('::TIMESTAMP', '::TIMESTAMP_NTZ')
    sql = '\n'.join(line for line in sql.split('\n') if 'to_spark.py' not in line)
    # intermediate tables are written out too: Spark doesn't reliably reuse a cached one, and makes it again each time
    sql = re.sub(r'CREATE OR REPLACE (?:TEMP )?TABLE (\w+) AS', r'DROP TABLE IF EXISTS \1;\nCREATE TABLE \1 USING parquet AS', sql)
    sql = re.sub(r'(?<!IS )(?<!NOT )\bNULL AS (\w+)', r'CAST(NULL AS STRING) AS \1', sql)        # a table's column needs a type
    sql = sql.replace('* EXCLUDE (', '* EXCEPT (').replace('::VARCHAR', '::STRING')
    return HEADER + sql


def statements(sql):
    """The statements of a file whose every statement ends at the end of a line, without their comments."""
    code = re.sub(r'^\s*--.*$|\s--\s.*$', '', sql, flags=re.M)
    return [s.strip() for s in re.split(r';\s*(?:\n|$)', code) if s.strip()]


if __name__ == '__main__':
    with open(os.path.join(HERE, 'to_omop.sql'), encoding='utf-8') as f:
        spark = convert(f.read())
    with open(os.path.join(HERE, 'to_omop_spark.sql'), 'w', encoding='utf-8') as f:
        f.write(spark)
