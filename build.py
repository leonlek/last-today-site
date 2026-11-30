#!/usr/bin/env python3
"""Builds the static site from src/ into the repo root (served by GitHub Pages).

Each source page holds both languages as elements with class "th" / "en". The build writes one
page per language (Thai at /, English at /en/) so each has its own URL, title and hreflang pair,
then adds the SEO head, JSON-LD, Open Graph images, icons, sitemap and robots.txt.

Run: python3 build.py          (needs rsvg-convert for the PNGs: brew install librsvg)
"""
import html
import json
import os
import posixpath
import re
import shutil
import subprocess
from html.parser import HTMLParser

BASE = "https://leonlek.github.io/last-today-site/"
APP_STORE_ID = ""  # numeric id once the app is live: adds the Smart App Banner on iPhone
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
LANGS = ("th", "en")
FONTS = ("https://fonts.googleapis.com/css2?family=Bai+Jamjuree:wght@500;600;700"
         "&family=Anuphan:wght@400;500;600&family=IBM+Plex+Mono:wght@500;600&display=swap")

PAGES = [
    {
        "src": "landing.html", "dir": "", "kind": "landing",
        "title": {
            "th": "Last Today – แอปทำวิดีโอลูกโตขึ้นทุกปี จากรูป “วันนี้ในอดีต” บน iPhone",
            "en": "Last Today – Growing-up videos from On This Day photos on iPhone",
        },
        "desc": {
            "th": "ดูรูปวันนี้ในอดีตของทุกปี แตะหน้าลูกเพื่อหาในทุกปี แล้วทำวิดีโอลูกโตขึ้นทุกปีที่จัดหน้าให้ตรงกันอัตโนมัติ "
                  "ซ่อนสลิปโอนเงิน รูปไม่ออกจากเครื่อง สำหรับ iPhone",
            "en": "See this day in every past year, tap your child to find them in each year, and make a growing-up video "
                  "with faces lined up automatically. Hides bank slips and screenshots. Photos never leave your iPhone.",
        },
    },
    {
        "src": "privacy.html", "dir": "privacy", "kind": "doc",
        "title": {"th": "นโยบายความเป็นส่วนตัว – Last Today", "en": "Privacy Policy – Last Today"},
        "desc": {
            "th": "Last Today ไม่เก็บและไม่ส่งข้อมูลออกจาก iPhone ไม่มีบัญชี ไม่มีโฆษณา ไม่มีการติดตาม",
            "en": "Last Today collects no data and sends nothing off your iPhone. No accounts, ads or tracking.",
        },
    },
    {
        "src": "support.html", "dir": "support", "kind": "doc",
        "title": {"th": "ช่วยเหลือ – Last Today", "en": "Support – Last Today"},
        "desc": {
            "th": "วิธีแก้ปัญหาที่พบบ่อยของ Last Today และช่องทางติดต่อ",
            "en": "Fixes for common Last Today problems, and how to reach us.",
        },
    },
]

ICON_SVG_INLINE = (
    '<svg viewBox="0 0 100 100" aria-hidden="true"><defs><clipPath id="thenN"><polygon points="0,0 60,0 40,100 0,100"/>'
    '</clipPath></defs><rect width="100" height="100" fill="#3D8BE8"/><circle cx="56" cy="42" r="15" fill="#FFC83D"/>'
    '<path d="M0 72 Q28 52 52 66 T100 60 V100 H0 Z" fill="#23A665"/><g clip-path="url(#thenN)"><rect width="100" '
    'height="100" fill="#D8C2A3"/><circle cx="56" cy="42" r="15" fill="#F2E4C8"/><path d="M0 72 Q28 52 52 66 T100 60 '
    'V100 H0 Z" fill="#A9875F"/></g><line x1="60" y1="0" x2="40" y2="100" stroke="#fff" stroke-width="3"/></svg>'
)


# ---------------------------------------------------------------- language split
class LangFilter(HTMLParser):
    """Re-emits HTML, dropping every element whose class list contains `drop`."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, drop):
        super().__init__(convert_charrefs=False)
        self.drop, self.out, self.skip = drop, [], 0

    def handle_starttag(self, tag, attrs):
        if self.skip:
            if tag not in self.VOID:
                self.skip += 1
            return
        if self.drop in (dict(attrs).get("class") or "").split() and tag not in self.VOID:
            self.skip = 1
            return
        self.out.append(self.get_starttag_text())

    def handle_startendtag(self, tag, attrs):
        if not self.skip:
            self.out.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        if self.skip:
            if tag not in self.VOID:
                self.skip -= 1
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)

    def handle_entityref(self, name):
        if not self.skip:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self.skip:
            self.out.append(f"&#{name};")

    def handle_comment(self, d):
        if not self.skip:
            self.out.append(f"<!--{d}-->")


def only(lang, markup):
    f = LangFilter("en" if lang == "th" else "th")
    f.feed(markup)
    f.close()
    assert f.skip == 0, "unbalanced tags while splitting languages"
    return "".join(f.out)


# ---------------------------------------------------------------- paths
def page_dir(lang, d):
    parts = (["en"] if lang == "en" else []) + ([d] if d else [])
    return "/".join(parts)


def url(lang, d):
    p = page_dir(lang, d)
    return BASE + (p + "/" if p else "")


def rel(from_dir, to_dir):
    r = posixpath.relpath(to_dir or ".", from_dir or ".")
    return "./" if r == "." else r + "/"


def strip_tags(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s))).strip()


# ---------------------------------------------------------------- head
def head(page, lang, css, extra_ld):
    d = page["dir"]
    here = page_dir(lang, d)
    root = rel(here, "")
    title, desc = page["title"][lang], page["desc"][lang]
    og = f"{BASE}og-{lang}.png"
    alt = {"th": "Last Today: วันนี้ของทุกปี ในที่เดียว", "en": "Last Today: today, in every year you've kept"}[lang]
    ld = [{"@context": "https://schema.org", "@type": "WebSite", "name": "Last Today", "url": BASE, "inLanguage": lang}]
    ld += extra_ld
    e = html.escape
    lines = [
        "<!doctype html>",
        f'<html lang="{lang}" data-static{" class=en" if lang == "en" else ""}>',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        f"<title>{e(title)}</title>",
        f'<meta name="description" content="{e(desc)}">',
        f'<link rel="canonical" href="{url(lang, d)}">',
        f'<link rel="alternate" hreflang="th" href="{url("th", d)}">',
        f'<link rel="alternate" hreflang="en" href="{url("en", d)}">',
        f'<link rel="alternate" hreflang="x-default" href="{url("th", d)}">',
        '<meta name="theme-color" content="#F5F8FC" media="(prefers-color-scheme: light)">',
        '<meta name="theme-color" content="#0B1422" media="(prefers-color-scheme: dark)">',
        f'<link rel="icon" type="image/png" sizes="32x32" href="{root}favicon-32.png">',
        f'<link rel="apple-touch-icon" href="{root}apple-touch-icon.png">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Last Today">',
        f'<meta property="og:title" content="{e(title)}">',
        f'<meta property="og:description" content="{e(desc)}">',
        f'<meta property="og:url" content="{url(lang, d)}">',
        f'<meta property="og:image" content="{og}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{e(alt)}">',
        f'<meta property="og:locale" content="{"th_TH" if lang == "th" else "en_US"}">',
        f'<meta property="og:locale:alternate" content="{"en_US" if lang == "th" else "th_TH"}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(desc)}">',
        f'<meta name="twitter:image" content="{og}">',
    ]
    if APP_STORE_ID:
        lines.append(f'<meta name="apple-itunes-app" content="app-id={APP_STORE_ID}">')
    lines += [
        '<link rel="preconnect" href="https://fonts.googleapis.com">',
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        f'<link rel="stylesheet" href="{FONTS}">',
        f"<style>{css}</style>",
        f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>',
        "</head>",
        "<body>",
    ]
    return "\n".join(lines)


def lang_switch(page, lang):
    here = page_dir(lang, page["dir"])
    links = []
    for l, label in (("th", "ไทย"), ("en", "EN")):
        cur = ' aria-current="true"' if l == lang else ""
        links.append(f'<a href="{rel(here, page_dir(l, page["dir"]))}" hreflang="{l}" lang="{l}"{cur}>{label}</a>')
    return f'<div class="lang" role="group" aria-label="Language">{"".join(links)}</div>'


def faq_ld(body):
    qa = re.findall(r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>", body, re.S)
    if not qa:
        return []
    return [{
        "@context": "https://schema.org", "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": strip_tags(q),
                        "acceptedAnswer": {"@type": "Answer", "text": strip_tags(a)}} for q, a in qa],
    }]


def app_ld(lang):
    features = {
        "th": ["ดูรูปวันนี้ในอดีตของทุกปี", "แตะที่คนหรือสัตว์เลี้ยงเพื่อหาในปีอื่น", "วิดีโอโตขึ้นทุกปีที่จัดหน้าให้ตรงกัน",
               "ถ่ายมุมเดิมด้วยภาพซ้อนบนกล้อง", "ซ่อนสลิปโอนเงินและ screenshot", "วิดเจ็ตและแจ้งเตือนรายวัน"],
        "en": ["This day in every past year", "Tap a person or pet to find them in other years",
               "Growing-up videos with faces lined up", "Recreate old photos with a camera overlay",
               "Hides bank slips and screenshots", "Widget and daily reminder"],
    }[lang]
    return [{
        "@context": "https://schema.org", "@type": "MobileApplication", "name": "Last Today",
        "operatingSystem": "iOS 17.0 or later", "applicationCategory": "PhotographyApplication",
        "description": PAGES[0]["desc"][lang], "url": url(lang, ""), "image": f"{BASE}og-{lang}.png",
        "inLanguage": ["th", "en"], "featureList": features,
    }]


# ---------------------------------------------------------------- pages
def split_landing(src):
    src = re.sub(r"<!--PREVIEW-HEAD-->.*?<!--/PREVIEW-HEAD-->\s*", "", src, flags=re.S)
    m = re.match(r"\s*<style>(.*?)</style>(.*)", src, re.S)
    return m.group(1), m.group(2)


def doc_body(page, lang, content):
    here = page_dir(lang, page["dir"])
    home = rel(here, page_dir(lang, ""))
    nav = (f'<header class="nav"><div class="wrap"><a class="brand" href="{home}">{ICON_SVG_INLINE}Last Today</a>'
           f'{lang_switch(page, lang)}</div></header>')
    foot = {"th": ("หน้าแรก", "นโยบายความเป็นส่วนตัว", "ช่วยเหลือ"), "en": ("Home", "Privacy Policy", "Support")}[lang]
    footer = (f'<footer><div class="wrap"><span>© 2026 Last Today</span><nav aria-label="Legal">'
              f'<a href="{home}">{foot[0]}</a><a href="{home}privacy/">{foot[1]}</a><a href="{home}support/">{foot[2]}</a>'
              f"</nav></div></footer>")
    return nav + content + footer


def build_page(page):
    src = open(os.path.join(SRC, page["src"]), encoding="utf-8").read()
    for lang in LANGS:
        here = page_dir(lang, page["dir"])
        home = rel(here, page_dir(lang, ""))
        if page["kind"] == "landing":
            css, body = split_landing(src)
            body = re.sub(r"<!--LANG-->.*?<!--/LANG-->", lang_switch(page, lang), body, flags=re.S)
        else:
            css = open(os.path.join(SRC, "doc.css"), encoding="utf-8").read()
            body = doc_body(page, lang, src)
        body = only(lang, body.replace("{{home}}", home))
        ld = (app_ld(lang) if page["kind"] == "landing" else []) + faq_ld(body)
        out = head(page, lang, css, ld) + "\n" + body.strip() + "\n</body>\n</html>\n"
        path = os.path.join(ROOT, here, "index.html")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(out)
        print("wrote", os.path.relpath(path, ROOT))


def build_preview():
    """Both languages with the toggle, for the claude.ai preview."""
    src = open(os.path.join(SRC, "landing.html"), encoding="utf-8").read().replace("{{home}}", BASE)
    os.makedirs(os.path.join(ROOT, "preview"), exist_ok=True)
    open(os.path.join(ROOT, "preview", "landing.html"), "w", encoding="utf-8").write(src)


# ---------------------------------------------------------------- images + meta files
def og_svg(lang):
    t = {
        "th": ("วันนี้ของทุกปี", "ในที่เดียว", "ทำวิดีโอลูกโตขึ้นทุกปี จากรูปในมือถือ", "สำหรับ iPhone · รูปไม่ออกจากเครื่อง"),
        "en": ("Today, in every", "year you've kept.", "Growing-up videos from your photos", "For iPhone · Photos stay on your phone"),
    }[lang]
    tiles = []
    for i in range(6):
        x, age = 640 + (i % 3) * 180, (5 - i) / 5
        y = 150 + (i // 3) * 180
        sky = mix("#3D8BE8", "#C9AE88", age)
        hill = mix("#23A665", "#A9875F", age)
        sun = mix("#FFC83D", "#F2E4C8", age)
        tiles.append(
            f'<g transform="translate({x} {y})"><clipPath id="c{i}"><rect width="164" height="164" rx="16"/></clipPath>'
            f'<g clip-path="url(#c{i})"><rect width="164" height="164" fill="{sky}"/><circle cx="{60 + i * 12}" cy="56" r="20" fill="{sun}"/>'
            f'<path d="M0 120 Q50 90 90 112 T164 104 V164 H0Z" fill="{hill}"/></g>'
            f'<text x="12" y="150" font-family="IBM Plex Mono, Menlo, monospace" font-size="18" font-weight="600" fill="#fff">'
            f"{(2021 + i) + (543 if lang == 'th' else 0)}</text></g>")
    font = "Sukhumvit Set, Thonburi, Helvetica Neue, sans-serif"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
<rect width="1200" height="630" fill="#F5F8FC"/>
<polygon points="0,0 560,0 470,630 0,630" fill="#EFE6D8"/>
<line x1="560" y1="0" x2="470" y2="630" stroke="#fff" stroke-width="6"/>
<g transform="translate(64 64)">{ICON_SVG_INLINE.replace('<svg viewBox="0 0 100 100" aria-hidden="true">', '<svg width="72" height="72" viewBox="0 0 100 100">')}</g>
<text x="152" y="112" font-family="{font}" font-size="34" font-weight="700" fill="#0F1E33">Last Today</text>
<text x="64" y="270" font-family="{font}" font-size="66" font-weight="700" fill="#A9875F">{t[0]}</text>
<text x="64" y="350" font-family="{font}" font-size="66" font-weight="700" fill="#1F63B8">{t[1]}</text>
<text x="64" y="440" font-family="{font}" font-size="30" font-weight="600" fill="#0F1E33">{t[2]}</text>
<text x="64" y="490" font-family="{font}" font-size="24" fill="#55657C">{t[3]}</text>
{"".join(tiles)}
</svg>'''


def mix(a, b, t):
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ca, cb))


def build_images():
    if not shutil.which("rsvg-convert"):
        print("skip images: rsvg-convert not found")
        return
    icon = os.path.join(SRC, "app-icon.svg")
    for size, name in ((32, "favicon-32.png"), (180, "apple-touch-icon.png"), (512, "icon-512.png")):
        subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), icon, "-o", os.path.join(ROOT, name)], check=True)
    for lang in LANGS:
        svg = os.path.join(ROOT, "preview", f"og-{lang}.svg")
        open(svg, "w", encoding="utf-8").write(og_svg(lang))
        subprocess.run(["rsvg-convert", "-w", "1200", "-h", "630", svg, "-o", os.path.join(ROOT, f"og-{lang}.png")], check=True)
    print("wrote icons and og images")


def build_meta():
    entries = []
    for p in PAGES:
        alts = "".join(f'\n    <xhtml:link rel="alternate" hreflang="{l}" href="{url(l, p["dir"])}"/>' for l in LANGS)
        alts += f'\n    <xhtml:link rel="alternate" hreflang="x-default" href="{url("th", p["dir"])}"/>'
        for lang in LANGS:
            entries.append(f"  <url>\n    <loc>{url(lang, p['dir'])}</loc>{alts}\n  </url>")
    open(os.path.join(ROOT, "sitemap.xml"), "w").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(entries) + "\n</urlset>\n")
    open(os.path.join(ROOT, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n")
    open(os.path.join(ROOT, ".nojekyll"), "w").write("")
    print("wrote sitemap.xml, robots.txt")


if __name__ == "__main__":
    build_preview()
    for p in PAGES:
        build_page(p)
    build_images()
    build_meta()
