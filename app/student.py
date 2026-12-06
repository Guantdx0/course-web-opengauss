"""学生端：选课、退课、课表与成绩查询。"""
from __future__ import annotations

from urllib.parse import quote

import psycopg2
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import db
from .context import (TERM_SEMESTER, TERM_YEAR, client_ip, log_action,
                      require_role, templates)

router = APIRouter(prefix="/student", tags=["student"])


def _error_text(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    return text[0].replace("psycopg2.errors.RaiseException:", "").strip() if text else "操作失败"


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, msg: str = "", err: str = ""):
    user = require_role(request, "student")
    sid = user["ref_id"]

    profile = db.fetch_one(
        """SELECT s.id, s.name, s.dept_name, s.tot_cred, s.grade_year, d.building,
                  g.gpa, g.graded_courses, g.graded_credits
             FROM student s
             LEFT JOIN department d ON d.dept_name = s.dept_name
             LEFT JOIN v_student_gpa g ON g.student_id = s.id
            WHERE s.id = %s""",
        (sid,),
    )

    sections = db.fetch_all(
        """SELECT v.*, ts.day, ts.start_hr, ts.start_min, ts.end_hr, ts.end_min,
                  EXISTS (SELECT 1 FROM takes t
                           WHERE t.id = %s AND t.course_id = v.course_id
                             AND t.sec_id = v.sec_id AND t.semester = v.semester
                             AND t.year = v.year) AS is_enrolled
             FROM v_section_stat v
             LEFT JOIN section sec
                    ON sec.course_id = v.course_id AND sec.sec_id = v.sec_id
                   AND sec.semester = v.semester AND sec.year = v.year
             LEFT JOIN time_slot ts ON ts.time_slot_id = sec.time_slot_id
            WHERE v.semester = %s AND v.year = %s
            ORDER BY v.course_id, v.sec_id""",
        (sid, TERM_SEMESTER, TERM_YEAR),
    )

    schedule = db.fetch_all(
        """SELECT v.course_id, v.sec_id, v.title, v.credits, v.building, v.room_number,
                  v.teachers, ts.day, ts.start_hr, ts.start_min, ts.end_hr, ts.end_min
             FROM takes t
             JOIN v_section_stat v
               ON v.course_id = t.course_id AND v.sec_id = t.sec_id
              AND v.semester = t.semester AND v.year = t.year
             LEFT JOIN section sec
                    ON sec.course_id = v.course_id AND sec.sec_id = v.sec_id
                   AND sec.semester = v.semester AND sec.year = v.year
             LEFT JOIN time_slot ts ON ts.time_slot_id = sec.time_slot_id
            WHERE t.id = %s AND t.semester = %s AND t.year = %s AND t.grade IS NULL
            ORDER BY ts.day, ts.start_hr""",
        (sid, TERM_SEMESTER, TERM_YEAR),
    )

    grades = db.fetch_all(
        """SELECT t.semester, t.year, t.course_id, c.title, c.credits, t.grade,
                  fn_grade_point(t.grade) AS grade_point
             FROM takes t
             JOIN course c ON c.course_id = t.course_id
            WHERE t.id = %s AND t.grade IS NOT NULL
            ORDER BY t.year DESC, t.semester, t.course_id""",
        (sid,),
    )

    enrolled_credits = sum(float(r["credits"] or 0) for r in schedule)
    return templates.TemplateResponse(request, "student.html", {
        "user": user,
        "profile": profile,
        "sections": sections,
        "schedule": schedule,
        "grades": grades,
        "enrolled_credits": enrolled_credits,
        "msg": msg,
        "err": err,
    })


@router.post("/enroll")
def enroll(request: Request, course_id: str = Form(...), sec_id: str = Form(...)):
    user = require_role(request, "student")
    try:
        db.execute(
            """INSERT INTO takes (id, course_id, sec_id, semester, year, grade)
               VALUES (%s, %s, %s, %s, %s, NULL)""",
            (user["ref_id"], course_id, sec_id, TERM_SEMESTER, TERM_YEAR),
        )
        log_action(user["username"], "选课",
                   f"{course_id}-{sec_id} {TERM_SEMESTER}{TERM_YEAR}", client_ip(request))
        return RedirectResponse("/student?msg=" + quote(f"选课成功：{course_id} 班号 {sec_id}"),
                                status_code=303)
    except psycopg2.Error as exc:
        return RedirectResponse("/student?err=" + quote(_error_text(exc)), status_code=303)


@router.post("/drop")
def drop(request: Request, course_id: str = Form(...), sec_id: str = Form(...)):
    user = require_role(request, "student")
    try:
        affected = db.execute(
            """DELETE FROM takes
                WHERE id = %s AND course_id = %s AND sec_id = %s
                  AND semester = %s AND year = %s AND grade IS NULL""",
            (user["ref_id"], course_id, sec_id, TERM_SEMESTER, TERM_YEAR),
        )
        if affected:
            log_action(user["username"], "退课",
                       f"{course_id}-{sec_id} {TERM_SEMESTER}{TERM_YEAR}", client_ip(request))
            message, key = f"退课成功：{course_id} 班号 {sec_id}", "msg"
        else:
            message, key = "退课失败：课程不存在或成绩已录入", "err"
        return RedirectResponse(f"/student?{key}=" + quote(message), status_code=303)
    except psycopg2.Error as exc:
        return RedirectResponse("/student?err=" + quote(_error_text(exc)), status_code=303)
