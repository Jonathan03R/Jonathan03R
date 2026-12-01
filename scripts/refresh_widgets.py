"""Cache real GitHub profile widgets. Only public endpoints, never credentials.

Re-run daily in Actions. Failures retain the previous complete set of cards.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
import re
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "widgets"
USER = "Jonathan03R"
THEMES = {
    "dark": dict(bg="0D1A2F", text="D4E2ED", title="09D8C7", icon="E17B93",
                 ring="E17B93", fire="09D8C7", line="17364F"),
    "light": dict(bg="F2F6FA", text="314A63", title="007F79", icon="9C1636",
                  ring="9C1636", fire="007F79", line="C9D7E4"),
}
LANGUAGE_COLORS = {
    "dark": ["#09D8C7", "#E17B93", "#3C8296", "#BD0927", "#5D85AD", "#A06A91", "#32AFA9", "#D65C77"],
    "light": ["#007F79", "#9C1636", "#34667F", "#BD0927", "#365D85", "#86446F", "#237D7A", "#A12A47"],
}
REPOS = ["VbaAutomaticIA", "Roque-stack", "Tienda-lacteos", "BotTelegram"]
BADGES = [("Go", "go"), ("TypeScript", "typescript"), ("Node.js", "nodedotjs"),
          ("Flutter", "flutter"), ("Dart", "dart"), ("React", "react"),
          ("Astro", "astro"), ("PostgreSQL", "postgresql"), ("DuckDB", "duckdb"),
          ("Supabase", "supabase"), ("Git", "git"), ("Excel · VBA", None)]


def jobs():
    for theme, c in THEMES.items():
        base = dict(username=USER, hide_border="true", border_radius=12,
                    bg_color=c["bg"], title_color=c["title"], text_color=c["text"],
                    icon_color=c["icon"], locale="es", disable_animations="false")
        stats = dict(base, show_icons="true", hide_rank="true", card_width=495, custom_title="GitHub · Jonathan03R")
        langs = dict(base, layout="compact", langs_count=8, card_width=495, custom_title="Lenguajes · repos públicos")
        for kind, options, endpoint in [("stats", stats, "api"), ("languages", langs, "api/top-langs")]:
            yield f"{kind}-{theme}.svg", "https://github-readme-stats.vercel.app/" + endpoint + "?" + urlencode(options)
        streak = dict(user=USER, hide_border="true", border_radius=12, background=c["bg"],
                      stroke=c["line"], ring=c["ring"], fire=c["fire"],
                      currStreakNum=c["text"], sideNums=c["text"], currStreakLabel=c["title"],
                      sideLabels=c["text"], dates=c["text"], locale="es", card_width=1000)
        yield f"streak-{theme}.svg", "https://streak-stats.demolab.com?" + urlencode(streak)
        yield f"streak-mobile-{theme}.svg", "https://streak-stats.demolab.com?" + urlencode(dict(streak, card_width=460))
        for repo in REPOS:
            options = dict(base, repo=repo, show_owner="true", description_lines_count=2)
            yield f"{repo}-{theme}.svg", "https://github-readme-stats.vercel.app/api/pin?" + urlencode(options)
    for label, logo in BADGES:
        options = dict(style="for-the-badge", logoColor="09D8C7")
        if logo:
            options["logo"] = logo
        yield "badge-" + (logo or "vba") + ".svg", "https://img.shields.io/badge/" + quote(label, safe="") + "-17364F.svg?" + urlencode(options)
    for label, logo in [("Portafolio", "googlechrome"), ("LinkedIn", None), ("Correo", "gmail"), ("Instagram", "instagram")]:
        options = dict(style="for-the-badge", logoColor="09D8C7")
        if logo:
            options["logo"] = logo
        yield "social-" + label.lower() + ".svg", "https://img.shields.io/badge/" + label + "-17364F.svg?" + urlencode(options)


def fetch(job):
    name, url = job
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=35) as response:
                body = response.read().decode("utf-8")
            root = ET.fromstring(body)
            if not root.tag.endswith("svg"):
                raise ValueError("Response is not SVG")
            text = " ".join(root.itertext()).lower()
            if any(error in text for error in ["something went wrong", "rate limit", "could not fetch", "please deploy", "not found"]):
                raise ValueError(f"Provider returned an error card for {name}")
            if name.startswith("Tienda-lacteos-"):
                body = body.replace("No description provided", "E-commerce con Angular y chat en tiempo real.")
            if name.startswith("BotTelegram-"):
                body = body.replace("No description provided", "Bot de Telegram desarrollado con Python.")
            # Keep the provider's real values; unify only language indicator colors.
            if name.startswith("languages-"):
                excluded = {"#" + v.lower() for c in THEMES.values() for v in c.values()}
                colors = list(dict.fromkeys(re.findall(r'fill="(#[0-9a-fA-F]{6})"', body)))
                theme = "dark" if name.endswith("-dark.svg") else "light"
                chart_colors = LANGUAGE_COLORS[theme]
                i = 0
                for color in colors:
                    if color.lower() not in excluded:
                        body = body.replace(f'fill="{color}"', f'fill="{chart_colors[i % len(chart_colors)]}"')
                        i += 1
            return name, body
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1 + attempt)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(fetch, jobs()))
    OUT.mkdir(parents=True, exist_ok=True)
    for name, body in results:
        (OUT / name).write_text(body, encoding="utf-8")
    print(f"Validated and refreshed {len(results)} SVG widgets from public providers.")
