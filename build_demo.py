"""Inline Leaflet + simulated data into one self-contained HTML file (opens offline, except map tiles).

    python3 simulate.py && python3 build_demo.py   ->  cafb_eta_demo.html
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "demo")


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


html = read(D, "template.html")
html = html.replace("/*LEAFLET_CSS*/", read(D, "vendor", "leaflet.css"))
html = html.replace("/*LEAFLET_JS*/", read(D, "vendor", "leaflet.js"))
html = html.replace("/*DATA_JS*/", read(D, "data.js"))
out = os.path.join(HERE, "cafb_eta_demo.html")
with open(out, "w", encoding="utf-8") as f:
    f.write(html)
print("wrote", out, f"({len(html) // 1024} KB)")
