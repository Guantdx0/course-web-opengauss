"""数据库访问层：连接池、查询封装、模式与种子数据初始化。"""
from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

import psycopg2
import psycopg2.extras
from psycopg2 import pool

log = logging.getLogger("webapp.db")

BASE_DIR = Path(__file__).resolve().parent
SQL_DIR = BASE_DIR / "sql"

DB_CONFIG: dict[str, Any] = {
    "host": os.getenv("DB_HOST", "db"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "dbname": os.getenv("DB_NAME", "course_db"),
    "user": os.getenv("DB_USER", "app_user"),
    "password": os.getenv("DB_PASSWORD", "AppUser@2026"),
    "connect_timeout": 10,
    "application_name": "course-web",
    "client_encoding": "UTF8",
    "options": "-c search_path=jxgl,public",
}

_pool: pool.SimpleConnectionPool | None = None


def init_pool(retries: int = 60, delay: float = 2.0) -> None:
    """等待数据库就绪并创建连接池（容器启动顺序不确定）。"""
    global _pool
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            _pool = pool.SimpleConnectionPool(1, 16, **DB_CONFIG)
            log.info("数据库连接池已建立（%s:%s/%s，第 %d 次尝试）",
                     DB_CONFIG["host"], DB_CONFIG["port"], DB_CONFIG["dbname"], attempt)
            return
        except psycopg2.OperationalError as exc:  # 数据库尚未就绪
            last_error = exc
            log.warning("数据库暂不可用（%d/%d）：%s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError(f"无法连接数据库 {DB_CONFIG['host']}:{DB_CONFIG['port']}") from last_error


@contextmanager
def get_conn():
    if _pool is None:
        raise RuntimeError("连接池尚未初始化")
    conn = _pool.getconn()
    try:
        yield conn
    finally:
        _pool.putconn(conn)


def fetch_all(sql: str, params: Iterable | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return [dict(row) for row in cur.fetchall()]


def fetch_one(sql: str, params: Iterable | None = None) -> dict[str, Any] | None:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params or ())
            row = cur.fetchone()
            return dict(row) if row else None


def execute(sql: str, params: Iterable | None = None) -> int:
    """执行写入语句，返回受影响行数；异常时回滚并抛出。"""
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params or ())
                rowcount = cur.rowcount
            conn.commit()
            return rowcount
        except Exception:
            conn.rollback()
            raise


def execute_batch(sql: str, seq: Iterable[Iterable]) -> int:
    """在单个事务中执行批量写入（如整班成绩录入），失败整体回滚。"""
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.executemany(sql, seq)
                rowcount = cur.rowcount
            conn.commit()
            return rowcount
        except Exception:
            conn.rollback()
            raise


def execute_returning(sql: str, params: Iterable | None = None) -> dict[str, Any] | None:
    with get_conn() as conn:
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, params or ())
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None
        except Exception:
            conn.rollback()
            raise


DEMO_USERS: list[tuple[str, str, str, str | None, str]] = [
    ("admin", "admin", "Admin@2026", None, "教务管理员"),
    ("T1001", "teacher", "Teacher@2026", "T1001", "张伟"),
    ("T1002", "teacher", "Teacher@2026", "T1002", "王芳"),
    ("T1003", "teacher", "Teacher@2026", "T1003", "李强"),
    ("T1004", "teacher", "Teacher@2026", "T1004", "刘洋"),
    ("T1005", "teacher", "Teacher@2026", "T1005", "陈静"),
    ("T1006", "teacher", "Teacher@2026", "T1006", "杨帆"),
]


def _demo_students() -> list[tuple[str, str, str, str | None, str]]:
    rows = fetch_all("SELECT id, name FROM student ORDER BY id")
    return [(r["id"].lower(), "student", "Student@2026", r["id"], r["name"]) for r in rows]


def _run_script(conn, path: Path) -> None:
    log.info("执行 SQL 脚本：%s", path.name)
    with conn.cursor() as cur:
        cur.execute(path.read_text(encoding="utf-8"))


def init_database() -> None:
    """幂等建表 + 首次启动写入演示数据与账号。"""
    from .auth import hash_password  # 延迟导入，避免循环依赖

    init_pool()
    with get_conn() as conn:
        try:
            _run_script(conn, SQL_DIR / "schema.sql")
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    seeded = fetch_one("SELECT count(*) AS n FROM department")
    if not seeded or seeded["n"] == 0:
        with get_conn() as conn:
            try:
                _run_script(conn, SQL_DIR / "seed.sql")
                conn.commit()
                log.info("已写入基础业务数据（院系/学生/教师/课程/选课）")
            except Exception:
                conn.rollback()
                raise
    else:
        log.info("检测到已有业务数据，跳过基础数据初始化")

    account_count = fetch_one("SELECT count(*) AS n FROM app_user")
    if account_count and account_count["n"] > 0:
        log.info("检测到 %d 个已有账号，跳过账号初始化", account_count["n"])
        return

    accounts = DEMO_USERS + _demo_students()
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                for username, role, password, ref_id, display_name in accounts:
                    cur.execute(
                        """INSERT INTO app_user (username, password_hash, role_code, ref_id, display_name)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (username, hash_password(password), role, ref_id, display_name),
                    )
            conn.commit()
            log.info("初始化完成：写入 %d 个演示账号", len(accounts))
        except Exception:
            conn.rollback()
            raise


def health() -> dict[str, Any]:
    row = fetch_one("SELECT 1 AS ok, version() AS version")
    return {"db": "up" if row else "down", "version": (row or {}).get("version", "")[:60]}
