"""高校教务选课管理系统 —— 应用入口。"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import db
from .auth import ROLE_HOME, verify_password
from .context import (BASE_DIR, AccessDenied, LoginRequired, client_ip,
                      log_action, templates)
from . import admin, student, teacher

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("webapp")

SESSION_SECRET = os.getenv("SESSION_SECRET", "dev-only-secret-please-change")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("正在初始化数据库与演示数据 …")
    db.init_database()
    log.info("应用启动完成")
    yield


app = FastAPI(title="高校教务选课管理系统", version="1.0.0", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET,
                   session_cookie="course_session", same_site="lax")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

app.include_router(student.router)
app.include_router(teacher.router)
app.include_router(admin.router)


@app.exception_handler(LoginRequired)
async def login_required_handler(request: Request, exc: LoginRequired):
    return RedirectResponse("/login?err=" + quote("请先登录或重新登录"), status_code=303)


@app.exception_handler(AccessDenied)
async def access_denied_handler(request: Request, exc: AccessDenied):
    home = ROLE_HOME.get(exc.role, "/login")
    return RedirectResponse(home + "?err=" + quote("当前账号无权访问该页面"), status_code=303)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse(ROLE_HOME.get(user["role"], "/login"), status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, err: str = "", msg: str = ""):
    user = request.session.get("user")
    if user:
        return RedirectResponse(ROLE_HOME.get(user["role"], "/login"), status_code=303)
    return templates.TemplateResponse(request, "login.html", {"err": err, "msg": msg})


@app.post("/login")
def login(request: Request,
          username: str = Form(...),
          password: str = Form(...)):
    row = db.fetch_one(
        """SELECT username, password_hash, role_code, ref_id, display_name
             FROM app_user WHERE username = %s""",
        (username.strip(),),
    )
    if not row or not verify_password(password, row["password_hash"]):
        log_action(username, "登录失败", "用户名或口令错误", client_ip(request))
        return RedirectResponse("/login?err=" + quote("用户名或密码错误"), status_code=303)

    request.session["user"] = {
        "username": row["username"],
        "role": row["role_code"],
        "ref_id": row["ref_id"],
        "display_name": row["display_name"] or row["username"],
    }
    db.execute("UPDATE app_user SET last_login = CURRENT_TIMESTAMP WHERE username = %s",
               (row["username"],))
    log_action(row["username"], "登录成功", f"角色 {row['role_code']}", client_ip(request))
    return RedirectResponse(ROLE_HOME.get(row["role_code"], "/login"), status_code=303)


@app.get("/logout")
def logout(request: Request):
    user = request.session.get("user")
    if user:
        log_action(user["username"], "退出登录", "", client_ip(request))
    request.session.clear()
    return RedirectResponse("/login?msg=" + quote("已安全退出"), status_code=303)


@app.get("/healthz")
def healthz():
    try:
        info = db.health()
        return JSONResponse({"status": "ok", **info})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"status": "degraded", "error": str(exc)}, status_code=503)
