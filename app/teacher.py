"""教师端：授课班级、成绩录入与班级成绩统计。"""
from __future__ import annotations

from urllib.parse import quote

import psycopg2
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import db
from .context import (TERM_SEMESTER, TERM_YEAR, client_ip, log_action,
                      require_role, templates)

router = APIRouter(prefix="/teacher", tags=["teacher"])

VALID_GRADES = ("A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F", "P", "NP")


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, msg: str = "", err: str = ""):
    user = require_role(request, "teacher")
    sections = db.fetch_all(
        """SELECT v.*, ts.day, ts.start_hr, ts.start_min, ts.end_hr, ts.end_min,
                  CASE WHEN v.semester = %s AND v.year = %s THEN 1 ELSE 0 END AS is_current,
                  (SELECT count(*) FROM takes t
                    WHERE t.course_id = v.course_id AND t.sec_id = v.sec_id
                      AND t.semester = v.semester AND t.year = v.year
                      AND t.grade IS NULL) AS pending
             FROM v_section_stat v
             LEFT JOIN time_slot ts ON ts.time_slot_id = v.time_slot_id
             JOIN teaches te
               ON te.course_id = v.course_id AND te.sec_id = v.sec_id
              AND te.semester = v.semester AND te.year = v.year
            WHERE te.id = %s
            ORDER BY is_current DESC, v.year DESC, v.semester, v.course_id""",
        (TERM_SEMESTER, TERM_YEAR, user["ref_id"]),
    )
    summary = {
        "sections": len(sections),
        "students": sum(int(s["enrolled"] or 0) for s in sections),
        "pending": sum(int(s["pending"] or 0) for s in sections),
    }
    return templates.TemplateResponse(request, "teacher.html", {
        "user": user, "sections": sections, "summary": summary,
        "msg": msg, "err": err,
    })


@router.get("/section", response_class=HTMLResponse)
def section_detail(request: Request, course_id: str, sec_id: str,
                   semester: str, year: int, msg: str = "", err: str = ""):
    user = require_role(request, "teacher")
    owns = db.fetch_one(
        """SELECT 1 AS ok FROM teaches
            WHERE id = %s AND course_id = %s AND sec_id = %s
              AND semester = %s AND year = %s""",
        (user["ref_id"], course_id, sec_id, semester, year),
    )
    if not owns:
        return RedirectResponse("/teacher?err=" + quote("无权访问该课程班"), status_code=303)

    section = db.fetch_one(
        """SELECT v.*, ts.day, ts.start_hr, ts.start_min, ts.end_hr, ts.end_min
             FROM v_section_stat v
             LEFT JOIN time_slot ts ON ts.time_slot_id = v.time_slot_id
            WHERE v.course_id = %s AND v.sec_id = %s AND v.semester = %s AND v.year = %s""",
        (course_id, sec_id, semester, year),
    )
    students = db.fetch_all(
        """SELECT t.id, s.name, s.dept_name, t.grade
             FROM takes t JOIN student s ON s.id = t.id
            WHERE t.course_id = %s AND t.sec_id = %s AND t.semester = %s AND t.year = %s
            ORDER BY t.id""",
        (course_id, sec_id, semester, year),
    )
    distribution = db.fetch_all(
        """SELECT coalesce(grade, '未录入') AS grade, count(*) AS n
             FROM takes
            WHERE course_id = %s AND sec_id = %s AND semester = %s AND year = %s
            GROUP BY coalesce(grade, '未录入')
            ORDER BY 1""",
        (course_id, sec_id, semester, year),
    )
    graded = [r for r in students if r["grade"]]
    avg_gp = db.fetch_one(
        """SELECT round(avg(fn_grade_point(grade)), 2) AS avg_gp
             FROM takes
            WHERE course_id = %s AND sec_id = %s AND semester = %s AND year = %s
              AND grade IS NOT NULL""",
        (course_id, sec_id, semester, year),
    )
    return templates.TemplateResponse(request, "teacher_section.html", {
        "user": user, "section": section, "students": students,
        "distribution": distribution, "graded_count": len(graded),
        "avg_gp": (avg_gp or {}).get("avg_gp"),
        "valid_grades": VALID_GRADES, "msg": msg, "err": err,
    })


@router.post("/grades")
async def save_grades(request: Request,
                      course_id: str = Form(...),
                      sec_id: str = Form(...),
                      semester: str = Form(...),
                      year: int = Form(...)):
    user = require_role(request, "teacher")
    owns = db.fetch_one(
        """SELECT 1 AS ok FROM teaches
            WHERE id = %s AND course_id = %s AND sec_id = %s
              AND semester = %s AND year = %s""",
        (user["ref_id"], course_id, sec_id, semester, year),
    )
    if not owns:
        return RedirectResponse("/teacher?err=" + quote("无权操作该课程班"), status_code=303)

    form = await request.form()
    updates: list[tuple] = []
    search = f"/teacher/section?course_id={quote(course_id)}&sec_id={quote(sec_id)}" \
             f"&semester={quote(semester)}&year={year}"
    for key, value in form.items():
        if not key.startswith("grade__"):
            continue
        student_id = key.replace("grade__", "")
        grade = (value or "").strip().upper()
        if grade and grade not in VALID_GRADES:
            return RedirectResponse(search + "&err=" + quote(f"非法成绩等级：{grade}"), status_code=303)
        updates.append((grade or None, student_id, course_id, sec_id, semester, year))

    if not updates:
        return RedirectResponse(search + "&msg=" + quote("没有需要提交的成绩"), status_code=303)

    try:
        db.execute_batch(
            """UPDATE takes SET grade = %s
                WHERE id = %s AND course_id = %s AND sec_id = %s
                  AND semester = %s AND year = %s""",
            updates,
        )
        log_action(user["username"], "录入成绩",
                   f"{course_id}-{sec_id} {semester}{year} 共 {len(updates)} 条", client_ip(request))
        return RedirectResponse(search + "&msg=" + quote(f"已保存 {len(updates)} 名学生的成绩"),
                                status_code=303)
    except psycopg2.Error as exc:
        return RedirectResponse(search + "&err=" + quote(str(exc).splitlines()[0]),
                                status_code=303)
