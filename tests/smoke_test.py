"""端到端冒烟测试：通过 HTTP 走完选课、退课、成绩录入、开课与权限校验。

用法（docker compose 已启动）：
    python tests/smoke_test.py
环境变量：
    BASE_URL  默认 http://127.0.0.1:8080
注意：脚本会向数据库写入测试数据（一个容量为 1 的教学班与若干成绩），
      建议在干净的演示数据上运行。
"""
from __future__ import annotations

import http.cookiejar
import os
import sys
import urllib.parse
import urllib.request

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8080").rstrip("/")
results: list[tuple[bool, str, str]] = []


class Client:
    def __init__(self) -> None:
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar))

    def _fetch(self, path: str, data: dict | None = None) -> tuple[str, str]:
        url = path if path.startswith("http") else BASE_URL + path
        payload = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=payload)
        with self.opener.open(req, timeout=30) as resp:
            return resp.read().decode("utf-8"), resp.geturl()

    def get(self, path: str) -> tuple[str, str]:
        return self._fetch(path)

    def post(self, path: str, data: dict) -> tuple[str, str]:
        return self._fetch(path, data)

    def login(self, username: str, password: str) -> tuple[str, str]:
        return self.post("/login", {"username": username, "password": password})


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((ok, name, detail))
    print(("  [通过] " if ok else "  [失败] ") + name + (f" —— {detail}" if detail else ""))


def expect(name: str, body: str, *needles: str) -> None:
    missing = [n for n in needles if n not in body]
    check(name, not missing, "缺少内容：" + "、".join(missing) if missing else "")


def main() -> int:
    print(f"目标地址：{BASE_URL}")

    print("\n1. 健康检查与登录页")
    body, _ = Client().get("/healthz")
    check("健康检查返回 ok", '"status":"ok"' in body, body[:120])
    body, _ = Client().get("/login")
    expect("登录页可访问", body, "用户登录", "演示账号")

    print("\n2. 管理员登录与看板")
    admin = Client()
    body, url = admin.login("admin", "Admin@2026")
    check("管理员登录后进入看板", url.endswith("/admin") or "/admin" in url, url)
    expect("看板展示统计与日志", body, "教务数据看板", "在校学生", "最近操作日志")
    expect("院系统计来自视图", body, "计算机科学与技术", "物联网工程")

    print("\n3. 新建账号")
    body, _ = admin.post("/admin/users", {
        "username": "u202341099", "password": "Student@2026",
        "role_code": "student", "ref_id": "U202341009", "display_name": "测试账号",
    })
    expect("账号创建成功", body, "创建成功", "u202341099")

    print("\n4. 管理员开课（容量 1 的教学班）")
    body, _ = admin.post("/admin/sections", {
        "course_id": "CS101", "sec_id": "09", "semester": "Fall", "year": "2026",
        "room_key": "信息楼|203", "time_slot_id": "T8", "capacity": "1",
        "teacher_id": "T1001",
    })
    expect("开课成功", body, "开课记录创建成功", "CS101")

    print("\n5. 学生选课 / 退课")
    stu = Client()
    body, url = stu.login("u202341001", "Student@2026")
    expect("学生登录进入工作台", body, "学生工作台", "可选课程")
    body, _ = stu.post("/student/enroll", {"course_id": "CS201", "sec_id": "01"})
    expect("选课成功", body, "选课成功")
    body, _ = stu.post("/student/drop", {"course_id": "CS201", "sec_id": "01"})
    expect("退课成功", body, "退课成功")

    print("\n6. 数据库触发器：时间冲突与容量上限")
    body, _ = stu.post("/student/enroll", {"course_id": "CS101", "sec_id": "02"})
    expect("时间冲突被触发器拦截", body, "时间冲突")
    body, _ = stu.post("/student/enroll", {"course_id": "CS101", "sec_id": "09"})
    expect("容量 1 的教学班可被第一个学生选中", body, "选课成功")
    stu2 = Client()
    stu2.login("u202341003", "Student@2026")
    body, _ = stu2.post("/student/enroll", {"course_id": "CS101", "sec_id": "09"})
    expect("超出容量被触发器拦截", body, "已满")

    print("\n7. 教师录入成绩")
    teacher = Client()
    body, url = teacher.login("T1001", "Teacher@2026")
    expect("教师登录进入授课列表", body, "教师工作台", "我负责的课程班", "数据库系统原理")
    body, _ = teacher.get(
        "/teacher/section?course_id=CS101&sec_id=01&semester=Fall&year=2026")
    expect("成绩管理页展示学生名单", body, "学生名单与成绩录入", "U202341001", "成绩分布")
    body, _ = teacher.post("/teacher/grades", {
        "course_id": "CS101", "sec_id": "01", "semester": "Fall", "year": "2026",
        "grade__U202341001": "A", "grade__U202341002": "B+", "grade__U202341009": "A-",
    })
    expect("批量成绩保存成功", body, "已保存", "A")

    print("\n8. 学生查询成绩与 GPA")
    body, _ = stu.get("/student")
    expect("学生可看到新录入成绩", body, "CS101", "grade-a")

    print("\n9. 权限隔离")
    body, url = stu.get("/admin")
    expect("学生访问管理页被拒绝", body, "无权访问该页面")
    anon = Client()
    body, url = anon.get("/student")
    expect("未登录访问业务页跳转登录", body, "请先登录")

    print("\n10. 审计日志")
    body, _ = admin.get("/admin/logs")
    expect("审计日志记录关键操作", body, "登录成功", "选课", "录入成绩")

    passed = sum(1 for ok, _, _ in results if ok)
    failed = [r for r in results if not r[0]]
    print(f"\n结果：{passed}/{len(results)} 项通过")
    if failed:
        print("失败项：")
        for _, name, detail in failed:
            print(f"  - {name} {detail}")
        return 1
    print("全部冒烟测试通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
