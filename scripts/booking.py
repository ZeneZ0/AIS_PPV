"""Run only on a fresh isolated demo database."""

import shutil
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path("data/screens")
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=shutil.which("chromium"))
    for width in (1280, 360):
        page = b.new_page(viewport=dict(width=width, height=820))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "response", lambda r: print(r.url, r.status) if "/api/" in r.url else None
        )
        page.goto(sys.argv[1])
        page.get_by_text("Войти", exact=True).click()
        page.get_by_text("Новая заявка", exact=True).first.click()
        page.locator("[name=origin]").select_option(index=1)
        page.locator("[name=destination]").select_option(index=2)
        page.wait_for_timeout(5200)
        print(errors, page.locator("h1").inner_text())
        assert page.locator("[name=origin]").count()
        page.screenshot(path=str(out / f"{width}-booking.png"))
        with page.expect_response("**/api/requests", timeout=6000) as response:
            page.get_by_text("Создать заявку", exact=True).click(timeout=5000)
        assert response.value.ok and not errors
        page.close()
