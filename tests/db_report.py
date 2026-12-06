"""导出数据库对象清单与样例数据，供实验报告引用。"""
from __future__ import annotations

import json
import os

import psycopg2
import psycopg2.extras

conn = psycopg2.connect(
    host=os.getenv("DB_HOST", "127.0.0.1"),
    port=int(os.getenv("DB_PORT", "5432")),
    dbname=os.getenv("DB_NAME", "course_db"),
    user=os.getenv("DB_USER", "app_user"),
    password=os.getenv("DB_PASSWORD", "AppUser@2026"),
)
cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


def q(sql, params=None):
    cur.execute(sql, params or ())
    return [dict(r) for r in cur.fetchall()]


report: dict = {}

report["server"] = q("select version() as v, current_database() as db, current_user as usr, "
                     "pg_encoding_to_char(encoding) as enc from pg_database where datname = current_database()")[0]

report["tables"] = q("""
    select c.relname as name,
           obj_description(c.oid) as comment,
           pg_relation_size(c.oid) as bytes
      from pg_class c
      join pg_namespace n on n.oid = c.relnamespace
     where c.relkind = 'r' and n.nspname = 'jxgl'
     order by c.relname
""")

report["views"] = q("""
    select c.relname as name, obj_description(c.oid) as comment
      from pg_class c join pg_namespace n on n.oid = c.relnamespace
     where c.relkind = 'v' and n.nspname = 'jxgl' order by c.relname
""")

report["indexes"] = q("""
    select tablename, indexname from pg_indexes
     where schemaname = 'jxgl' order by tablename, indexname
""")

report["triggers"] = q("""
    select tgname, relname from pg_trigger t
      join pg_class c on c.oid = t.tgrelid
     where not tgisinternal order by 1
""")

report["functions"] = q("""
    select p.proname, pg_get_function_result(p.oid) as ret
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'jxgl' order by 1
""")

columns = {}
for t in [r["name"] for r in report["tables"]]:
    columns[t] = q("""
        select column_name, data_type, character_maximum_length as len,
               is_nullable, column_default
          from information_schema.columns
         where table_schema = 'jxgl' and table_name = %s
         order by ordinal_position
    """, (t,))
report["columns"] = columns

report["counts"] = {r["name"]: q(f'select count(*) as n from "{r["name"]}"')[0]["n"]
                    for r in report["tables"]}

report["sample_gpa"] = q("select * from v_student_gpa order by gpa desc nulls last limit 5")
report["sample_sections"] = q("""
    select course_id, sec_id, semester, year, title, enrolled, capacity, avg_gp, teachers
      from v_section_stat where semester = 'Fall' and year = 2026
     order by course_id, sec_id limit 6
""")

print(json.dumps(report, ensure_ascii=False, indent=2, default=str))

