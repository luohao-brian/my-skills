"""Create separately editable HyperFrames compositions from approved media."""

import re
from html import escape
from pathlib import Path

from inspect_take import require


def sec(x):
    return str(round(x, 6))


def txt(text):
    x = escape(text)
    x = re.sub(r"([0-9A-Z]+(?:[.,-][0-9A-Z]+)*)", r'<span class="en">\1</span>', x)
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", x)


def head(x, y, w, a, b="", key="h", main=False):
    return (
        f'<div class="label {key} {"pair" if b else ""} {"main" if main else ""}" style="top:{y}px;left:{x}px;width:{w}px"><div class="topline">{txt(a)}</div>'
        + (f'<div class="less">{txt(b)}</div>' if b else "")
        + "</div>"
    )


def pos(x, y, w, h):
    return f"left:{x}px;top:{y}px;width:{w}px;height:{h}px"


def box(x, y, w, h, key="m"):
    return f'<div class="selection {key}" style="{pos(x, y, w, h)}"></div>'


def ui(
    n, x, y, w, h, sw, sh, marks="", vid=0, key="desk", l="交互录屏", ix=0, iy=0, z=None
):
    z = z or w / sw
    media = (
        f'<video class="clip" id="take-{n}" data-track-index="1" data-hf-media-start-basis="local" muted playsinline preload="auto" data-label="{l}" src="assets/{n}.mp4" data-start="0" data-duration="{vid}"></video>'
        if vid
        else f'<img src="assets/{n}.png" width="{sw}" height="{sh}" alt="">'
    )
    return f'<div class="window {key}" style="{pos(x, y, w, h)}" data-layout-allow-overflow><div class="src" data-layout-allow-overflow style="width:{sw}px;height:{sh}px;transform:translate({ix}px,{iy}px) scale({z})">{media}{marks}</div></div>'


common = """
const q=s=>stage.querySelector(s);
const tl=gsap.timeline({paused:true});
const ease="power3.inOut";
const up=(s,t=.0,dy=62,d=.53)=>tl.fromTo(q(s),{y:dy,opacity:0},{y:0,opacity:1,ease:"power3.out",duration:d},t);
const lead=(s,d=.38)=>tl.fromTo(q(s),{y:22,opacity:.52},{y:0,opacity:1,duration:d,ease:'power2.out'},0);
const out=(s,t,dy=-42,d=.32)=>tl.to(q(s),{y:dy,opacity:0,duration:d,ease:"power2.inOut"},t);
const move=(s,t,v,d=.78,e=ease)=>tl.to(q(s),{...v,duration:d,ease:e},t);
const pan=(t,scale,x,y,d=.84,s=".desk .src")=>move(s,t,{scale,x,y},d);
const sweep=(s,t,b,d=.53)=>{tl.fromTo(q(s),{scaleX:0,opacity:1},{scaleX:1,duration:d,ease:"power2.inOut"},t);if(b>0)out(s,b,0,.18)};
const tap=(s,t)=>{tl.set(q(s),{scale:.2,opacity:0},0);tl.to(q(s),{scale:.44,opacity:.9,duration:.05},t-.05);tl.to(q(s),{scale:1.45,opacity:0,duration:.52,ease:"power2.out"},t)};
"""


def zone_for(shot):
    sub = shot.get("sub")
    return {
        "side": (1540, 330, 2080, 1440),
        "hero": (290, 775, 3260, 980),
        "top": (245, 595 if sub else 524, 3350, 1245 if sub else 1320),
        "proof": (190, 355, 3460, 1510),
        "workspace": (130, 250, 3580, 1640),
    }[shot.get("layout", "top")]


def viewport(shot):
    left, top, width, height = zone_for(shot)
    px, py = shot.get("padding", (0, 0))
    w, h = shot["crop"][2] + 2 * px, shot["crop"][3] + 2 * py
    scale = min(width / w, height / h)
    a, b = round(scale * w), round(scale * h)
    l, r = round(left + (width - a) / 2), round(top + (height - b) / 2)
    return (l, r, a, b), scale


def build(D, cfg, rows, timing):
    plan = {x["id"]: x for x in rows}
    (D / "compositions").mkdir(exist_ok=True)
    hosts = []
    table = []
    duration = cfg["duration"]

    def shot(name, tag, t, e, body, js, beats="", caps=False):
        if not caps and name != "brand":
            t = plan[name]["start"]
            e = plan[name]["end"]
            tag = escape(plan[name]["title"].replace("*", ""))
        d = sec(e - t)
        if not caps and name != "brand":
            body = (
                '<div class="paper"><div class="sky"></div><div class="bank"></div></div>'
                + body
            )
            js += f'\ntl.fromTo(q(".sky"),{{opacity:{0 if len(hosts) % 2 == 0 else 1}}},{{opacity:{1 if len(hosts) % 2 == 0 else 0},duration:{d},ease:"sine.inOut"}},0);'
        html = f'''<template>
 <style>#root{{position:absolute;inset:0;overflow:hidden}}</style>
 <div id="root" data-composition-id="{name}" data-width="3840" data-height="2160" data-duration="{d}">
 <div class="scene screen-{name}" data-layout-allow-overlap data-layout-allow-overflow>{body}</div>
 </div>
 <script>
 (function(){{
 const stage=document.querySelector(".screen-{name}");
 {common}
 {js}
 tl.to({{}},{{duration:{d},ease:"none"}},0);
 window.__timelines=window.__timelines||{{}};
 window.__timelines["{name}"]=tl;
 }})();
 </script></template>'''
        (D / "compositions" / (name + ".html")).write_text(html)
        hosts.append(
            f'''<div class="clip shot" id="{name}" data-composition-id="{name}" data-label="{tag}" data-start="{sec(t)}" data-duration="{d}" data-track-index="{2 if caps else 1}" data-track-kind="{"captions" if caps else "graphics"}" data-composition-src="compositions/{name}.html" data-width="3840" data-height="2160" style="z-index:{10 if caps else 1}"></div>'''
        )
        if not caps:
            table.append([name, tag, t, e])

    for i, row in enumerate(rows):
        name = row["id"]
        title = row["title"]
        sub = row.get("sub", "")
        _x, _y, w, h = row["crop"]
        px, py = row.get("padding", (0, 0))
        w += 2 * px
        h += 2 * py
        d = row["end"] - row["start"]
        layout = row.get("layout", "top")
        if layout == "side":
            label = head(155, 850, 1310, title, sub)
        elif layout == "hero":
            label = head(165, 218, 3510, title, sub, main=True)
        elif layout == "top":
            label = head(185, 175 if sub else 205, 3470, title, sub)
        elif layout == "workspace":
            label = head(180, 32, 3480, title, key="context")
        elif layout == "proof":
            label = head(200, 90, 3440, title)
        else:
            raise ValueError("Unknown layout")
        (l, r, a, b), scale = viewport(row)
        panel = ui(name, l, r, a, b, w, h, vid=sec(d) if row.get("motion") else 0)
        js = 'lead(".label",.36);' if i else ""
        if i and not row.get("camera"):
            js += 'tl.fromTo(q(".desk"),{y:29},{y:0,duration:.48,ease:"power3.out"},0);'
        if row.get("camera"):
            from camera import animate

            guide, motion = animate(row, scale)
            panel = ui(
                name, l, r, a, b, w, h, guide, sec(d) if row.get("motion") else 0
            )
            js += motion
        elif row.get("reveal"):
            fcx, fcy, z = row["reveal"]
            require(
                row.get("motion") and 0 <= fcx <= 1 and 0 <= fcy <= 1 and 1 <= z <= 2.6,
                "Invalid reveal setting",
            )
            start = max(0, (row["cues"][0]["frame"] - row["first"]) / 30 - 0.07)
            js += f'tl.set(q(".desk .src"),{{scale:{scale * z},x:{-a * fcx * (z - 1)},y:{-b * fcy * (z - 1)}}},0);pan({start},{scale},0,0,.61);'
        elif row.get("mark"):
            mx, my, mw, mh = row["mark"]
            mx += px
            my += py
            require(0 <= mx < mx + mw <= w and 0 <= my < my + mh <= h, "Check mark")
            panel = ui(
                name,
                l,
                r,
                a,
                b,
                w,
                h,
                box(mx, my, mw, mh),
                sec(d) if row.get("motion") else 0,
            )
            js += f'sweep(".m",{float(row.get("markAt", 0.57))},0,.52);'
        elif row.get("focus"):
            cx, cy, z = row["focus"]
            require(1 <= z <= 2.5 and 0 <= cx <= 1 and 0 <= cy <= 1, "Check focus")
            t = min(float(row.get("focusAt", 0.65)), d - 0.9)
            js += f"pan({t},{scale * z},{-a * cx * (z - 1)},{-b * cy * (z - 1)},.86);"
        else:
            js += f"pan(.12,{scale * 1.024},{-a * 0.012},{-b * 0.012},{d - 0.13});"
        shot(name, "", 0, 0, label + panel, js)
    if cfg.get("outro"):
        ident = cfg["outro"]
        shot(
            "brand",
            "火山引擎白底动态落版",
            duration - ident,
            duration,
            f'<video muted playsinline class="clip" data-track-index="1" data-hf-media-start-basis="local" data-start="0" data-label="火山引擎" data-duration="{ident}" style="display:block;width:3840px;height:2160px" id="ident" src="assets/brand.mp4"></video>',
            "",
        )
    caps = ""
    jsc = ""
    for i, (a, b, s) in enumerate(timing["captions"]):
        a /= 30
        b /= 30
        caps += f'<div id="cap{i}" class="clip caption" data-start="{sec(a)}" data-duration="{sec(b - a)}" data-track-index="1" data-label="{escape(s)}"><span>{txt(s)}</span></div>\n'
        jsc += f'tl.fromTo(q(".caption:nth-child({i + 1})>span"),{{opacity:.9}},{{opacity:1,duration:.055,ease:"none"}},{a});\n'
    shot("captions", "旁白字幕", 0, duration, caps, jsc, caps=True)
    font = (Path(__file__).resolve().parents[1] / "templates/style.css").read_text()
    audio = "\n".join(
        f'<audio class="clip" data-label="{n}" data-track-index="{i + 3}" id="{k}" data-start="0" data-duration="__DURATION__" data-volume="1" src="assets/{k}.wav" preload="auto"></audio>'
        for i, (k, n) in enumerate(
            [("voice", "旁白"), ("score", "配乐"), ("effects", "交互音效")]
        )
    )
    root = (
        """<!DOCTYPE html>
 <html lang="zh-CN"><head><meta charset="utf-8">
 <meta name="viewport" content="width=3840,height=2160">
 <title>__TITLE__</title>
 <script src="assets/gsap.min.js"></script>
 <style>"""
        + font
        + """</style></head><body>
 <div id="root" data-composition-id="main" data-width="3840" data-height="2160" data-start="0" data-duration="__DURATION__" data-fps="30">
 """
        + "\n".join(hosts)
        + "\n"
        + audio
        + """
 </div>
 <script>
 window.__timelines=window.__timelines||{};
 const timeline=gsap.timeline({paused:true});
 timeline.to({},{duration:__DURATION__,ease:"none"},0);
 window.__timelines["main"]=timeline;
 </script></body></html>"""
    )
    (D / "index.html").write_text(
        root.replace("__DURATION__", str(duration)).replace(
            "__TITLE__", escape(cfg["title"])
        )
    )
