#!/usr/bin/env python3
"""Compose store art from a real popup capture made with illustrative demo state.
Usage: python3 render-assets.py POPUP.png PAUSED.png ICON.png OUTPUT_DIR
Requires Pillow and macOS Arial fonts, or set FONT_DIR to a directory with Arial.ttf and Arial Bold.ttf.
"""
import os, sys, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

popup, paused, icon, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
font_dir = Path(os.environ.get("FONT_DIR", "/System/Library/Fonts/Supplemental"))
def font(size, bold=False):
    return ImageFont.truetype(str(font_dir / ("Arial Bold.ttf" if bold else "Arial.ttf")), size)

def backdrop(w, h):
    im = Image.new("RGB", (w,h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            g = max(0, 1-math.hypot((x/w-.78)*1.25,(y/h-.3)*.8))
            px[x,y] = (int(19+32*g),int(21+23*g),int(35+61*g))
    d=ImageDraw.Draw(im, "RGBA")
    for r in range(140,850,38):
        d.arc((w*.76-r,h*.42-r,w*.76+r,h*.42+r), 190, 340, fill=(174,151,255,27), width=1)
    return im

def mark(im, pos, size):
    ico=Image.open(icon).convert("RGBA").resize((size,size),Image.Resampling.LANCZOS)
    im.paste(ico,pos,ico)

def screenshot(source, filename, heading, sub, details):
    im=backdrop(1280,800).convert("RGBA")
    d=ImageDraw.Draw(im)
    mark(im,(70,83),58)
    d.text((143,96),"TempoLens",font=font(31,True),fill="#f4f1ff")
    d.text((70,208),heading,font=font(55,True),fill="#f5f2ff",spacing=7)
    y=360
    for line in sub:
        d.text((72,y),line,font=font(25),fill="#c6c2df"); y+=36
    y+=34
    for line in details:
        d.ellipse((74,y+8,84,y+18),fill="#a995ff")
        d.text((98,y),line,font=font(22),fill="#e1dcf7");y+=37
    raw=Image.open(source).convert("RGBA").crop((0,0,620,1074)).resize((341,591),Image.Resampling.LANCZOS)
    # Frame the actual popup UI in a simple browser panel.
    shadow=Image.new("RGBA",im.size)
    sd=ImageDraw.Draw(shadow);sd.rounded_rectangle((809,84,1170,731),radius=20,fill=(0,0,0,160))
    im=Image.alpha_composite(im,shadow.filter(ImageFilter.GaussianBlur(20)))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((807,73,1169,720),radius=17,fill="#151720",outline="#57516f",width=2)
    d.rounded_rectangle((809,75,1167,119),radius=15,fill="#28263a")
    d.rectangle((809,101,1167,119),fill="#28263a")
    for i,c in enumerate(("#ff827e","#efc474","#76d2ac")):
        d.ellipse((825+i*16,91,834+i*16,100),fill=c)
    d.text((894,87),"Browser companion",font=font(14),fill="#d3cbe8")
    im.paste(raw,(817,119),raw)
    im.convert("RGB").save(out/filename,optimize=True)

screenshot(popup,"01-browser-companion.png","Website activity\nat a glance",
           ["Connect browser tabs to your","local TempoLens tracker."],
           ["See the current domain","Check open tabs and websites","Pause tracking anytime"])
screenshot(paused,"02-pause-tracking.png","Control your\nbrowser tracking",
           ["Pause the browser companion","whenever you need a break."],
           ["Review connection status","Choose Chrome or Brave","Refresh the local connection"])
im=backdrop(440,280).convert("RGBA")
mark(im,(42,70),112)
d=ImageDraw.Draw(im)
d.text((166,104),"TempoLens",font=font(33,True),fill="#f4f1ff")
im.convert("RGB").save(out/"small-promo-440x280.png",optimize=True)
