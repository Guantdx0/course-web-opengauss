"""共享上下文：模板、学期配置、登录校验与审计日志。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates

from .db import execute

BASE_DIR = Path(__file__).resolve().parent

TERM_SEMESTER = os.getenv("TERM_SEMESTER", "Fall")
TERM_YEAR = int(os.getenv("TERM_YEAR", "2026"))
TERM_LABEL = f"{TERM_YEAR} 学年秋季学期" if TERM_SEMESTER == "Fall" else f"{TERM_YEAR} 学期"

SEMESTER_CN = {"Spring": "春季", "Summer": "夏季", "Fall": "秋季", "Winter": "冬季"}
DAY_CN = {"Mon": "周一", "Tue": "周二", "Wed": "周三", "Thu": "周四", "Fri": "周五"}

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def format_slot(day: str | None, start_hr: int | None, start_min: int | None,
                end_hr: int | None, end_min: int | None) -> str:
    if not day:
        return "未安排"
    return (f"{DAY_CN.get(day, day)} "
            f"{int(start_hr):02d}:{int(start_min):02d}-{int(end_hr):02d}:{int(end_min):02d}")


def grade_class(grade: str | None) -> str:
    if not grade:
        return "grade-none"
    if grade.startswith("A"):
        return "grade-a"
    if grade.startswith("B"):
        return "grade-b"
    if grade.startswith("C"):
        return "grade-c"
    if grade in ("D", "D+", "F"):
        return "grade-d"
    return "grade-none"


templates.env.filters["slot"] = format_slot
templates.env.filters["grade_class"] = grade_class
templates.env.globals["TERM_LABEL"] = TERM_LABEL
templates.env.globals["SEMESTER_CN"] = SEMESTER_CN
templates.env.globals["DAY_CN"] = DAY_CN
templates.env.globals["ROLE_CN"] = {"student": "学生", "teacher": "教师", "admin": "管理员"}


class LoginRequired(Exception):
    """未登录时抛出，由应用层重定向到登录页。"""


class AccessDenied(Exception):
    """已登录但角色不匹配时抛出。"""

    def __init__(self, role: str):
        self.role = role
        super().__init__("权限不足")


def current_user(request: Request) -> dict[str, Any] | None:
    return request.session.get("user")


def require_user(request: Request) -> dict[str, Any]:
    user = current_user(request)
    if not user:
        raise LoginRequired()
    return user


def require_role(request: Request, role: str) -> dict[str, Any]:
    user = require_user(request)
    if user["role"] != role:
        raise AccessDenied(user["role"])
    return user


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "-"


def log_action(username: str | None, action: str, detail: str, ip: str = "-") -> None:
    """写入审计日志；日志失败不应影响主流程。"""
    try:
        execute(
            "INSERT INTO audit_log (username, action_desc, detail, client_ip) VALUES (%s, %s, %s, %s)",
            (username, action, detail[:500], ip),
        )
    except Exception:  # noqa: BLE001 - 审计失败不阻断业务
        pass
