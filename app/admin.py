"""管理员端：数据看板、账号管理、开课管理与审计日志。"""
from __future__ import annotations

from urllib.parse import quote

import psycopg2
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import db
from .auth import hash_password
from .context import (TERM_SEMESTER, TERM_YEAR, client_ip, log_action,
                      require_role, templates)

router = APIRouter(prefix="/admin", tags=["admin"])

ROLES = ("student", "teacher", "admin")


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, msg: str = "", err: str = ""):
    user = require_role(request, "admin")
    totals = db.fetch_one(
        """SELECT (SELECT count(*) FROM student)                   AS students,
                  (SELECT count(*) FROM instructor)                AS teachers,
                  (SELECT count(*) FROM course)                    AS courses,
                  (SELECT count(*) FROM section
                    WHERE semester = %s AND year = %s)             AS sections,
                  (SELECT count(*) FROM takes
                    WHERE semester = %s AND year = %s)             AS enrollments,
                  (SELECT count(*) FROM app_user)                  AS accounts,
                  (SELECT count(*) FROM takes WHERE grade IS NULL) AS pending_grades""",
        (TERM_SEMESTER, TERM_YEAR, TERM_SEMESTER, TERM_YEAR),
    )
    depts = db.fetch_all("SELECT * FROM v_dept_stat ORDER BY dept_name")
    top_sections = db.fetch_all(
        """SELECT * FROM v_section_stat
            WHERE semester = %s AND year = %s
            ORDER BY enrolled DESC, course_id
            LIMIT 8""",
        (TERM_SEMESTER, TERM_YEAR),
    )
    logs = db.fetch_all("SELECT * FROM audit_log ORDER BY log_id DESC LIMIT 8")
    return templates.TemplateResponse(request, "admin.html", {
        "user": user, "totals": totals, "depts": depts,
        "top_sections": top_sections, "logs": logs, "msg": msg, "err": err,
    })


@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request, msg: str = "", err: str = ""):
    user = require_role(request, "admin")
    accounts = db.fetch_all(
        """SELECT user_id, username, role_code, ref_id, display_name, created_at, last_login
             FROM app_user ORDER BY role_code, username""")
    return templates.TemplateResponse(request, "admin_users.html", {
        "user": user, "accounts": accounts, "msg": msg, "err": err,
    })


@router.post("/users")
def create_user(request: Request,
                username: str = Form(...),
                password: str = Form(...),
                role_code: str = Form(...),
                ref_id: str = Form(""),
                display_name: str = Form("")):
    require_role(request, "admin")
    username = username.strip()
    ref_id = ref_id.strip() or None
    if role_code not in ROLES:
        return RedirectResponse("/admin/users?err=" + quote("非法角色"), status_code=303)
    if len(password) < 8:
        return RedirectResponse("/admin/users?err=" + quote("密码长度不得少于 8 位"), status_code=303)
    if role_code == "student" and ref_id:
        exists = db.fetch_one("SELECT 1 AS ok FROM student WHERE id = %s", (ref_id,))
        if not exists:
            return RedirectResponse("/admin/users?err=" + quote("学号不存在"),
                                    status_code=303)
    if role_code == "teacher" and ref_id:
        exists = db.fetch_one("SELECT 1 AS ok FROM instructor WHERE id = %s", (ref_id,))
        if not exists:
            return RedirectResponse("/admin/users?err=" + quote("教师工号不存在"),
                                    status_code=303)
    try:
        db.execute(
            """INSERT INTO app_user (username, password_hash, role_code, ref_id, display_name)
               VALUES (%s, %s, %s, %s, %s)""",
            (username, hash_password(password), role_code, ref_id, display_name.strip() or username),
        )
        log_action(request.session["user"]["username"], "新建账号",
                   f"{username} / {role_code}", client_ip(request))
        return RedirectResponse("/admin/users?msg=" + quote(f"账号 {username} 创建成功"),
                                status_code=303)
    except psycopg2.Error as exc:
        return RedirectResponse("/admin/users?err=" + quote(str(exc).splitlines()[0]),
                                status_code=303)


@router.get("/sections", response_class=HTMLResponse)
def sections_page(request: Request, msg: str = "", err: str = ""):
    user = require_role(request, "admin")
    sections = db.fetch_all(
        """SELECT * FROM v_section_stat
            WHERE semester = %s AND year = %s
            ORDER BY course_id, sec_id""",
        (TERM_SEMESTER, TERM_YEAR),
    )
    courses = db.fetch_all("SELECT course_id, title, credits FROM course ORDER BY course_id")
    classrooms = db.fetch_all("SELECT * FROM classroom ORDER BY building, room_number")
    slots = db.fetch_all("SELECT * FROM time_slot ORDER BY day, start_hr")
    teachers = db.fetch_all("SELECT id, name FROM instructor ORDER BY id")
    return templates.TemplateResponse(request, "admin_sections.html", {
        "user": user, "sections": sections, "courses": courses,
        "classrooms": classrooms, "slots": slots, "teachers": teachers,
        "msg": msg, "err": err,
    })


@router.post("/sections")
def create_section(request: Request,
                   course_id: str = Form(...),
                   sec_id: str = Form(...),
                   semester: str = Form(...),
                   year: int = Form(...),
                   room_key: str = Form(""),
                   time_slot_id: str = Form(""),
                   capacity: int = Form(60),
                   teacher_id: str = Form("")):
    require_role(request, "admin")
    building = room_number = None
    if room_key and "|" in room_key:
        building, room_number = room_key.split("|", 1)
    time_slot_id = time_slot_id or None
    try:
        db.execute(
            """INSERT INTO section
                   (course_id, sec_id, semester, year, building, room_number,
                    time_slot_id, capacity)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (course_id, sec_id, semester, year, building, room_number,
             time_slot_id, capacity),
        )
        if teacher_id:
            db.execute(
                """INSERT INTO teaches (id, course_id, sec_id, semester, year)
                   VALUES (%s, %s, %s, %s, %s)""",
                (teacher_id, course_id, sec_id, semester, year),
            )
        log_action(request.session["user"]["username"], "新增开课",
                   f"{course_id}-{sec_id} {semester}{year}", client_ip(request))
        return RedirectResponse("/admin/sections?msg=" + quote("开课记录创建成功"),
                                status_code=303)
    except psycopg2.Error as exc:
        return RedirectResponse("/admin/sections?err=" + quote(str(exc).splitlines()[0]),
                                status_code=303)


@router.get("/logs", response_class=HTMLResponse)
def logs_page(request: Request, q: str = ""):
    require_role(request, "admin")
    if q:
        rows = db.fetch_all(
            """SELECT * FROM audit_log
                WHERE username ILIKE %s OR action_desc ILIKE %s
                ORDER BY log_id DESC LIMIT 200""",
            (f"%{q}%", f"%{q}%"),
        )
    else:
        rows = db.fetch_all("SELECT * FROM audit_log ORDER BY log_id DESC LIMIT 200")
    return templates.TemplateResponse(request, "admin_logs.html", {
        "user": request.session["user"], "logs": rows, "q": q,
    })
