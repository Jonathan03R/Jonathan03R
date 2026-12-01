"""Build self-contained GitHub SVG headers: tonal stippling and particle transitions."""
import base64
import math
import random
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PALETTES = {
    "dark": dict(bg="#0D1A2F", field="#102238", fg="#EDF5FA", muted="#9BB2C7",
                 accent="#09D8C7", cyan="#09D8C7", violet="#E17B93", gold="#BD0927", line="#17364F",
                 plum="#411E3A", wine="#500A1F"),
    "light": dict(bg="#F2F6FA", field="#E6EDF4", fg="#0D1A2F", muted="#49617A",
                  accent="#007F79", cyan="#007F79", violet="#9C1636", gold="#BD0927", line="#C9D7E4",
                  plum="#EEE3EC", wine="#F5E1E7"),
}
LOGOS = [("go", "Go"), ("typescript", "TypeScript"), ("flutter", "Flutter"), ("nodedotjs", "Node.js")]
DURATION = 52
POSES = [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 0, 0]
POSE_TIMES = [0, 5, 11, 14, 20, 23, 29, 32, 38, 41, 47, 52]
TIMES = POSE_TIMES
HOLDS = [[(0, 5), (47, 52)], [(11, 14)], [(20, 23)], [(29, 32)], [(38, 41)]]


def text(x, y, value, size, color, extra=""):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" {extra}>{value}</text>'


def animate(attribute, values, times=TIMES, mode="linear", splines=None):
    keys = ";".join(f"{t / DURATION:.6f}" for t in times)
    easing = (' keySplines="' + ';'.join(splines or ['.45 0 .55 1'] * (len(times)-1)) + '"') if mode == "spline" else ""
    return (f'<animate attributeName="{attribute}" values="{";".join(map(str, values))}" '
            f'keyTimes="{keys}" calcMode="{mode}"{easing} dur="{DURATION}s" repeatCount="indefinite"/>')


def portrait_points():
    image = Image.open(ROOT / "assets/portrait.png").convert("RGBA")
    image = image.crop(image.getchannel("A").getbbox())
    image = ImageOps.contain(image, (352, 380), Image.Resampling.LANCZOS)
    offset_x, offset_y = (360 - image.width) / 2, (400 - image.height) / 2
    points = []
    jitter = random.Random(731)
    # Unlike an alpha-only mask, luminance preserves eyes, glasses and facial shading.
    for row in range(int(image.height / 1.6)):
        y = (row + .5) * 1.6
        for col in range(int(image.width / 1.6)):
            x = (col + .5) * 1.6
            r, g, b, a = image.getpixel((int(x), int(y)))
            if a > 128:
                luminance = (.2126 * r + .7152 * g + .0722 * b) / 255
                points.append(dict(x=round(x + offset_x + jitter.uniform(-.38, .38), 1),
                                   y=round(y + offset_y + jitter.uniform(-.38, .38), 1), lum=luminance))
    return points


def logo_points(page, slug):
    svg = ET.fromstring((ROOT / "assets/logos" / f"{slug}.svg").read_text(encoding="utf-8"))
    _, _, w, h = map(float, svg.get("viewBox").split())
    svg.set("width", str(w))
    svg.set("height", str(h))
    encoded = base64.b64encode(ET.tostring(svg)).decode("ascii")
    # Contain the full viewBox. Sampling never crops the outer edge of a mark.
    return page.evaluate("""async encoded => {
      const image = new Image();
      image.src = 'data:image/svg+xml;base64,' + encoded;
      await image.decode();
      const canvas = document.createElement('canvas');
      canvas.width = 360; canvas.height = 400;
      const ctx = canvas.getContext('2d', {willReadFrequently:true});
      const scale = Math.min(292/image.naturalWidth, 292/image.naturalHeight);
      const w = image.naturalWidth*scale, h = image.naturalHeight*scale;
      ctx.drawImage(image, (360-w)/2, (400-h)/2, w, h);
      const data=ctx.getImageData(0,0,360,400).data, points=[];
      for(let y=.25;y<400;y+=.5) for(let x=.25;x<360;x+=.5)
        if(data[(Math.floor(y)*360+Math.floor(x))*4+3]>128) points.push({x,y,lum:1});
      return points;
    }""", encoded)


def spatial_order(points, depth=0):
    """Match equal spatial partitions so nearby dots travel together, not in scanlines."""
    axis = "x" if depth % 2 == 0 else "y"
    ordered = sorted(points, key=lambda p: p[axis])
    if len(ordered) <= 16:
        return ordered
    middle = len(ordered) // 2
    return spatial_order(ordered[:middle], depth+1) + spatial_order(ordered[middle:], depth+1)


def irregular_logo_points(points, count, seed):
    """Vary local dot density and break the raster grid inside each logo."""
    rng = random.Random(seed)
    ranked = []
    for i, point in enumerate(points):
        x, y = point["x"], point["y"]
        density = (.65 + .24 * math.sin((x + .31*y)/23 + seed)
                   + .16 * math.sin((y - .43*x)/17 + seed*.37))
        density = max(.22, min(1.0, density))
        ranked.append((rng.random() ** (1/density), i))
    ranked.sort(reverse=True)
    selected = []
    for _, i in ranked[:count]:
        # A few dots drift beyond the crisp mark, leaving an uneven, living edge.
        spread = 5.5 if rng.random() < .20 else .48
        dx = rng.gauss(0, spread) if spread > 1 else rng.uniform(-spread, spread)
        dy = rng.gauss(0, spread) if spread > 1 else rng.uniform(-spread, spread)
        selected.append(dict(x=round(points[i]["x"] + max(-14, min(14, dx)), 1),
                             y=round(points[i]["y"] + max(-14, min(14, dy)), 1), lum=1))
    return selected


def composition(states, palette, light):
    count = len(states[0])
    frames = [spatial_order(states[0])] + [
        spatial_order(irregular_logo_points(points, count, 143+i))
        for i, points in enumerate(states[1:], start=1)
    ]
    # Permute destinations locally: particles cross irregularly while heading
    # directly to the next silhouette, with no intermediate scatter/cloud pose.
    for state, frame in enumerate(frames[1:], start=1):
        rng = random.Random(9041 + state)
        for offset in range(0, count, 1400):
            block = frame[offset:offset+1400]
            rng.shuffle(block)
            frame[offset:offset+1400] = block
    layers, static = [], []
    # Preserve every portrait dot. A spatially distributed 50% stays visible in
    # logos; the remainder fades continuously while moving, then returns for the photo.
    # Batching by tone and visibility avoids thousands of individual SVG animations.
    groups = [[] for _ in range(24)]
    for i, point in enumerate(frames[0]):
        groups[min(23, int(point["lum"]*24))].append(i)
    logo_widths = [round(math.sqrt(len(points)*.25*.50/count*4/math.pi), 2) for points in states[1:]]
    state_colors = [palette["accent"], palette["cyan"], palette["violet"],
                    palette["cyan"], palette["accent"]]
    retained = set(random.Random(7163).sample(range(count), round(count*.50)))
    visibility_groups = [(shade, keep, [i for i in indices if (i in retained) == keep])
                         for shade, indices in enumerate(groups) for keep in (True, False)]
    for shade, keep, indices in visibility_groups:
        if not indices:
            continue
        paths = ["".join(f'M{round(frame[i]["x"],1):g},{round(frame[i]["y"],1):g}h0' for i in indices) for frame in frames]
        tone = (shade+.5)/24
        if light:
            tone = 1-tone
        photo_width = round((.12+1.50*tone**.5 if not light else .18+1.24*tone**.78)*1.128, 2)
        widths = [photo_width] + logo_widths
        timing = random.Random(430 + shade)
        group_times = list(POSE_TIMES)
        for start in (1, 3, 5, 7, 9):
            group_times[start] += timing.uniform(0, .65)
            group_times[start+1] -= timing.uniform(0, .65)
        easing = [f"{timing.uniform(.22,.48):.2f} 0 {timing.uniform(.52,.78):.2f} 1"
                  for _ in range(len(group_times)-1)]
        visibility_class = "core-dots" if keep else "fading-dots"
        opening = f'<path class="morph-dots {visibility_class}" d="{paths[0]}" stroke-width="{photo_width}">'
        static.append(opening + '</path>')
        layers.append(opening
                      + animate("d", [paths[pose] for pose in POSES], group_times, "spline", easing)
                      + animate("stroke-width", [widths[pose] for pose in POSES], group_times, "spline", easing)
                      + animate("stroke", [state_colors[pose] for pose in POSES], group_times, "spline", easing)
                      + ("" if keep else animate("opacity", [int(pose == 0) for pose in POSES], group_times, "spline", easing))
                      + '</path>')
    names = ["PORTRAIT / JONATHAN ROQUE"] + [f"TOOLCHAIN / {name.upper()}" for _, name in LOGOS]
    for i, holds in enumerate(HOLDS):
        # No two captions are visible at the same time, including during morphs.
        opacities = [int(any(start <= t < end or t == DURATION == end for start, end in holds)) for t in TIMES]
        layers.append(
            f'<g opacity="{opacities[0]}" stroke="none">'
            + text(180, 423, names[i], 10, palette["muted"] if i == 0 else state_colors[i],
                   'text-anchor="middle" letter-spacing="1"')
            + animate("opacity", opacities, mode="discrete") + '</g>'
        )
    return (f'<g fill="none" stroke="{palette["accent"]}" stroke-linecap="round">'
            f'<g class="static">{"".join(static)}</g>'
            '<g class="animated" opacity="0">'
            '<animate attributeName="opacity" values="0;0;1" keyTimes="0;.857143;1" '
            'dur="3.5s" fill="freeze"/>'
            + ''.join(layers) + '</g></g>')


def opening_portrait(palette, light):
    """Reveal a toned portrait through scanline fragments before the dot morph."""
    source = Image.open(ROOT / "assets/portrait.png").convert("RGBA")
    source = source.crop(source.getchannel("A").getbbox())
    source = ImageOps.contain(source, (352, 380), Image.Resampling.LANCZOS)
    raster = Image.new("RGBA", (360, 400))
    raster.alpha_composite(source, ((360-source.width)//2, (400-source.height)//2))
    accent = tuple(int(palette["accent"][i:i+2], 16) for i in (1, 3, 5))
    pixels = []
    for r, g, b, a in raster.get_flattened_data():
        luminance = (.2126*r + .7152*g + .0722*b)/255
        if light:
            tone = max(0, min(1, (1-luminance-.35)/.55))
            alpha = a*(.02 + .98*tone)
        else:
            alpha = a*(.12 + .88*luminance)
        pixels.append((*accent, round(alpha)))
    raster.putdata(pixels)
    data = BytesIO()
    raster.save(data, format="PNG")
    encoded = base64.b64encode(data.getvalue()).decode("ascii")

    rng = random.Random(1729)
    groups = [[] for _ in range(72)]
    for row in range(0, 400, 2):
        x = 0
        while x < 360:
            length = min(360-x, rng.randrange(3, 18) if rng.random() < .9 else rng.randrange(18, 60))
            groups[rng.randrange(len(groups))].append(f'M{x},{row}h{length}v1.3h-{length}z')
            x += length + rng.randrange(0, 3)
    fragments = []
    for i, paths in enumerate(groups):
        begin = .16 + i*.034
        fragments.append(
            f'<path d="{"".join(paths)}" opacity="0">'
            f'<animate attributeName="opacity" from="0" to="1" begin="{begin:.2f}s" '
            'dur=".65s" fill="freeze"/></path>'
        )
    return ('<g class="intro">'
            '<animate attributeName="opacity" values="1;1;0" keyTimes="0;.857143;1" '
            'dur="3.5s" fill="freeze"/>'
            '<defs><mask id="intro-mask" maskUnits="userSpaceOnUse" x="0" y="0" width="360" height="400">'
            '<g fill="white" shape-rendering="crispEdges">'
            + ''.join(fragments) + '</g></mask></defs>'
            f'<image width="360" height="400" href="data:image/png;base64,{encoded}" '
            'mask="url(#intro-mask)"/></g>')


def reveal(content, delay):
    return f'<g class="enter" style="animation-delay:{delay}s">{content}</g>'


def panel(p, visual, intro, mobile):
    width, height = (640, 820) if mobile else (1180, 650)
    body = f'''<rect x="1" y="1" width="{width-2}" height="{height-2}" rx="6" fill="{p['bg']}" stroke="{p['line']}"/>
<path d="M7 2H{width-7}V48H2V7Q2 2 7 2" fill="{p['field']}"/>
<path class="trace" d="M7 2H{width-7}" fill="none" stroke="{p['cyan']}" stroke-width="1" pathLength="1"/>'''
    body += f'<path d="M1 49H{width-1}" stroke="{p["line"]}"/>'
    for i, color in enumerate((p["gold"], p["cyan"], p["violet"])):
        body += f'<circle cx="{26+i*18}" cy="25" r="4.5" fill="{color}"/>'
    body += text(94, 30, "jonathan@github:~", 13, p["muted"])
    body += text(width-26, 30, "~/README.md", 12, p["muted"], 'text-anchor="end"')
    if not mobile:
        body += text(36, 76, "./portrait --animate", 11, p["muted"])
        body += f'<rect x="36" y="90" width="400" height="454" fill="{p["field"]}" stroke="{p["line"]}"/>'
        body += f'<path d="M36 108V90H54M418 90H436V108M36 526V544H54M418 544H436V526" fill="none" stroke="{p["cyan"]}" stroke-width="1.5"/>'
        body += f'<g transform="translate(56 103)">{intro}{visual}</g>'
        body += text(236, 578, "@Jonathan03R", 23, p["fg"], 'font-weight="700" text-anchor="middle"')
        body += text(236, 603, "TRUJILLO · PERÚ", 11, p["muted"], 'text-anchor="middle" letter-spacing="1.5"')
        body += reveal(text(488, 99, "$ whoami", 16, p["cyan"]), .2)
        body += reveal(text(488, 148, "Jonathan Roque", 32, p["fg"], 'font-weight="700"'), .4)
        body += reveal(text(490, 180, "Full-stack developer", 16, p["muted"]), .6)
        body += reveal(text(490, 229, "$ cat stack.yml", 16, p["cyan"]), .8)
        rows = [
            ("languages", "Go · TypeScript · Dart"),
            ("backend", "Node.js · Express · Go"), ("frontend", "Flutter · Angular · React · Astro"),
            ("data", "PostgreSQL · DuckDB · Supabase"), ("automation", "Excel · VBA · PowerShell · DLL"),
        ]
        for i, (key, value) in enumerate(rows):
            body += reveal(text(488, 283+i*38, key+":", 14, p["cyan"])
                           + text(635, 283+i*38, value, 14, p["fg"]), 1+i*.17)
        body += f'<path d="M488 512H1140" stroke="{p["line"]}"/>'
        body += reveal(text(488, 548, "# code · data · automation", 14, p["muted"]), 2)
        body += reveal(text(488, 578, "website: jonathanroque.xyz", 14, p["fg"]), 2.1)
        body += reveal(text(488, 612, "jonathan@github:~ $", 14, p["cyan"]), 2.2)
        body += f'<rect class="cursor" x="650" y="601" width="8" height="15" fill="{p["cyan"]}"/>'
    else:
        body += reveal(text(30, 103, "Jonathan Roque", 33, p["fg"], 'font-weight="700"'), .3)
        body += reveal(text(30, 134, "@Jonathan03R · Trujillo, Perú", 17, p["muted"]), .55)
        body += f'<rect x="120" y="155" width="400" height="450" fill="{p["field"]}" stroke="{p["line"]}"/>'
        body += f'<g transform="translate(140 165)">{intro}{visual}</g>'
        rows = [("role", "Full-stack developer"), ("code", "Go · TypeScript · Dart"),
                ("build", "Flutter · Node.js · React"), ("data", "PostgreSQL · DuckDB"),
                ("tools", "Excel · VBA · PowerShell")]
        for i, (key, value) in enumerate(rows):
            body += reveal(text(30, 650+i*30, key+":", 18, (p["cyan"], p["violet"], p["accent"])[i % 3]) + text(126, 650+i*30, value, 18, p["fg"]), .8+i*.2)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">
<title id="title">Jonathan Roque · retrato de puntos finos que alterna con Go, TypeScript, Flutter y Node.js</title>
<style>
.static{{display:none}}
.enter{{animation:arrive .75s ease-out both}}
.trace{{stroke-dasharray:1;animation:draw 1.8s ease-out both}}
.cursor{{animation:pulse 2.2s ease-in-out infinite}}
@keyframes arrive{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes draw{{from{{stroke-dashoffset:1}}to{{stroke-dashoffset:0}}}}
@keyframes pulse{{0%,100%{{opacity:.2}}50%{{opacity:.9}}}}
@media(prefers-reduced-motion:reduce){{.intro,.animated{{display:none}}.static{{display:inline}}.enter,.trace,.cursor{{animation:none}}}}
</style>
<g font-family="Consolas, 'Liberation Mono', monospace">{body}</g></svg>'''


def main():
    states = [portrait_points()]
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        for slug, _ in LOGOS:
            states.append(logo_points(page, slug))
        browser.close()
    print(f"Continuous morph: {len(states[0])} portrait dots; {round(len(states[0])*.50)} logo dots; gradual visibility changes.")
    for theme, palette in PALETTES.items():
        visual = composition(states, palette, theme == "light")
        intro = opening_portrait(palette, theme == "light")
        for mobile in (False, True):
            name = "header-mobile" if mobile else "header"
            target = ROOT / "assets" / f"{name}-{theme}.svg"
            target.write_text(panel(palette, visual, intro, mobile), encoding="utf-8")
            ET.parse(target)
            print(f"{target.name}: {target.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
