"""Run with Playwright and a local Chromium browser against an isolated demo."""

import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
out = Path("data/screens")
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=shutil.which("chromium"))
    errors = []

    def screen(name):
        page.wait_for_timeout(270)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        print(width, name, "OK", flush=True)
        page.screenshot(path=str(out / f"{width}-{name}.png"))

    def click(label, area=None):
        (area or page).get_by_text(label, exact=True).first.click(timeout=5500)

    for width in (360, 1280):
        for role, title in [
            ("Диспетчер", "dispatch"),
            ("Пассажир", "passenger"),
            ("Водитель", "driver"),
            ("Администратор", "admin"),
        ]:
            page = b.new_page(
                viewport=dict(width=width, height=820), timezone_id="Asia/Chita"
            )
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.locator(".roles").wait_for(timeout=7000)
            if role == "Диспетчер":
                screen("entry")
            click(role)
            click("Войти")
            page.locator("header").wait_for(timeout=6000)
            screen(title)
            if title in ("dispatch", "admin"):
                for idx in range(page.locator("nav button").count()):
                    if width == 360:
                        page.locator(".burger").click()
                    item = page.locator("nav button").nth(idx)
                    item.click()
                    screen(title + str(idx))
                    if item.inner_text() == "Исследования":
                        click("Новая серия")
                        screen("study")
                        page.locator(".modal .icon").first.click()
                        click("Точный эталон")
                        page.locator(".modal").wait_for(timeout=4000)
                        screen("exact")
                        page.locator(".modal .icon").first.click()
                    if item.inner_text() == "Транспорт" and title == "admin":
                        click("Добавить ТС")
                        screen("vehicle")
                        page.locator(".modal .icon").first.click()
            if title == "passenger":
                page.select_option("select[name=origin]", "2124712609")
                page.select_option("select[name=destination]", "11492443733")
                page.select_option("select[name=kind]", "regular")
                screen("regular")
                page.select_option("select[name=kind]", "now")
                click("Создать заявку")
                page.locator(".ride").first.wait_for(timeout=6000)
                screen("created")
                page.on("dialog", lambda dialog: dialog.accept())
                click("Отменить")
                page.locator(".ride .badge.cancelled").first.wait_for(timeout=5000)
                screen("cancelled")
            page.close()
    assert not errors, errors
