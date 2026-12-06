"""用 Playwright 截取系统主要页面，供实验报告插图使用。"""
from __future__ import annotations

import pathlib
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

SHOTS = [
    ("login", None, "/login", 1280, 860),
    ("student", ("u202341001", "Student@2026"), "/student", 1440, 1400),
    ("teacher", ("T1001", "Teacher@2026"), "/teacher", 1440, 900),
    ("teacher_section", ("T1001", "Teacher@2026"),
     "/teacher/section?course_id=CS101&sec_id=01&semester=Fall&year=2026", 1440, 1000),
    ("admin", ("admin", "Admin@2026"), "/admin", 1440, 1500),
    ("admin_sections", ("admin", "Admin@2026"), "/admin/sections", 1440, 1200),
    ("admin_logs", ("admin", "Admin@2026"), "/admin/logs", 1440, 900),
]


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, cred, path, width, height in SHOTS:
            ctx = browser.new_context(viewport={"width": width, "height": height},
                                      device_scale_factor=1)
            page = ctx.new_page()
            if cred:
                page.goto(f"{BASE}/login", wait_until="networkidle")
                page.fill("input[name=username]", cred[0])
                page.fill("input[name=password]", cred[1])
                page.click("button[type=submit]")
                page.wait_for_load_state("networkidle")
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(300)
            target = OUT / f"{name}.png"
            page.screenshot(path=str(target), full_page=True)
            print(f"saved {target} ({target.stat().st_size // 1024} KB)")
            ctx.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
