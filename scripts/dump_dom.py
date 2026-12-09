"""Debug helper: show the ancestor chain of the first element whose own text starts with <text>.
Usage: dump_dom.py <url> <text>"""
import sys

from playwright.sync_api import sync_playwright

url, text = sys.argv[1], sys.argv[2]
with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    p = b.new_page()
    p.goto(url, wait_until="domcontentloaded")
    p.wait_for_timeout(4000)
    out = p.evaluate(
        """(t) => {
          const el = [...document.querySelectorAll('*')].filter(e => e.children.length === 0 && e.textContent.trim().startsWith(t))[0];
          if (!el) return 'NOT FOUND';
          const lines = []; let n = el;
          for (let i = 0; i < 8 && n; i++, n = n.parentElement) {
            const kids = [...n.children].map(c => c.tagName.toLowerCase() + '.' + (c.className || '').toString().split(' ')[0]
                + '[' + c.innerText.replace(/\\s+/g, ' ').trim().slice(0, 40) + ']').join(' | ');
            lines.push(i + ' <' + n.tagName.toLowerCase() + ' class="' + (n.className || '').toString().slice(0, 60) + '"> children: ' + kids.slice(0, 400));
          }
          return lines.join('\\n');
        }""",
        text,
    )
    print(out)
    b.close()
