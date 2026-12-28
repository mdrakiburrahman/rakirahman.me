import json
from datetime import date, datetime
from html import escape
from io import BytesIO
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / "static" / "biodata.pdf"


def birthday(born, today):
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    return f"{born:%B %d, %Y} (age {age})"


def timeline(entries):
    rows = []
    for year, title, place, url, logo in entries:
        mark = f'<img class="mark" src="{escape(logo)}">' if logo else ""
        link = f'<a href="{escape(url)}">{mark}{escape(place)} $arrow</a>'
        when = f"<time>{escape(year)}</time>"
        if isinstance(title, list):
            rows.append(f'<li class="tenure">{when}<div>{link}</div></li>')
            for role in title:
                rows.append(f'<li class="promotion"><time></time><div>{escape(role)}</div></li>')
        elif not logo:
            rows.append(f'<li class="school">{when}<div><b>{escape(title)}</b> · {link}</div></li>')
        else:
            rows.append(f"<li>{when}<div><b>{escape(title)}</b><br>{link}</div></li>")
    return "".join(rows)


def render_html(profile, today):
    fields = {k: escape(v) for k, v in profile.items() if isinstance(v, str)}
    fields["birthday"] = birthday(date.fromisoformat(profile["born"]), today)
    fields["tel"] = fields["phone"].replace(" ", "")
    fields["about"] = fields["about"].replace("strongly", "<strong>strongly</strong>")
    fields["timeline"] = timeline(profile["timeline"])
    fields["languages"] = "".join(
        f"<dt>{escape(language)}</dt><dd>{escape(level)}</dd>"
        for language, level in profile["languages"]
    )
    fields["seminars"] = "".join(
        f'<a href="https://www.youtube.com/watch?v={escape(video)}">'
        f'<img src="{escape(video)}.jpg">Microsoft - {escape(title)} $arrow</a>'
        for title, video in profile["seminars"]
    )
    fields["photos"] = "".join(
        f'<figure><img src="{key}.jpg"><figcaption>{escape(caption)}</figcaption></figure>'
        for key, caption in zip(("bench", "group", "mountain"), profile["captions"], strict=True)
    )
    fields["assets"] = (ROOT / "assets").as_uri() + "/"
    arrow = ('<svg width="11" height="11" viewBox="0 0 12 12" aria-label="↗">'
             '<path d="M2 10L10 2M3 2H10V9" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>')
    fields["arrow"] = arrow
    template = Template((ROOT / "template.html").read_text(encoding="utf-8"))
    return template.substitute(fields).replace("$arrow", arrow)


def main():
    profile = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    today = datetime.now(ZoneInfo("America/Toronto")).date()
    with TemporaryDirectory() as directory, sync_playwright() as playwright:
        html = Path(directory) / "profile.html"
        html.write_text(render_html(profile, today), encoding="utf-8")
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.goto(html.as_uri())
        page.evaluate("document.fonts.ready")
        if not page.evaluate("Array.from(document.images).every(img => img.naturalWidth > 0)"):
            raise ValueError("A biodata photo or icon did not load")
        links = set(page.eval_on_selector_all("a", "links => links.map(a => a.href)"))
        pdf = page.pdf(prefer_css_page_size=True, print_background=True, scale=0.88)
        browser.close()

    document = PdfReader(BytesIO(pdf))
    if len(document.pages) != 1:
        raise ValueError("Biodata must fit on one A4 page")
    targets = {a.get_object()["/A"]["/URI"] for a in document.pages[0]["/Annots"]}
    if links != targets:
        raise ValueError(f"Unexpected or missing PDF links: {links ^ targets}")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(pdf)


if __name__ == "__main__":
    main()
