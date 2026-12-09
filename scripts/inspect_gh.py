"""Debug helper: list file inputs / buttons / combobox inputs on a Greenhouse embed form."""
import sys

from playwright.sync_api import sync_playwright

slug, token = sys.argv[1], sys.argv[2]
with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    p = b.new_page()
    p.goto(f"https://job-boards.greenhouse.io/embed/job_app?for={slug}&token={token}")
    p.wait_for_timeout(4000)
    print("FILE INPUTS:", p.evaluate("""() => [...document.querySelectorAll('input[type=file]')].map(e => ({
        id: e.id, name: e.name, display: getComputedStyle(e).display,
        label: (document.querySelector('label[for="' + CSS.escape(e.id) + '"]') || {}).innerText}))"""))
    print("BUTTONS:", p.evaluate("() => [...document.querySelectorAll('button')].map(e => e.innerText.trim()).filter(Boolean).slice(0, 15)"))
    print("COMBOBOX-ish inputs:", p.evaluate("""() => [...document.querySelectorAll('input')].filter(e => e.getAttribute('role') === 'combobox' || e.tabIndex === -1)
        .map(e => ({id: e.id, role: e.getAttribute('role'), tab: e.tabIndex, opacity: getComputedStyle(e).opacity, type: e.type})).slice(0, 12)"""))
    b.close()
