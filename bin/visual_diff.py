#!/usr/bin/env python3
"""Compare how the theme renders the docs under two sets of dependencies.

Builds ``docs/`` twice, each time in its own virtualenv (created with ``uv``),
then for every HTML page:

* diffs the normalised HTML (cache-busting hashes, generator tags and
  other build noise removed), and
* takes a full-page screenshot in headless Chrome/Chromium and compares the
  pixels, cropping every changed region side by side (base | target | diff).

Typical use, to check what a new docutils release changes:

    python bin/visual_diff.py \\
        --common "sphinx==9.2.0" \\
        --base "docutils==0.22.4" \\
        --target "docutils==0.23.1"

Results go to ``build/visual-diff/``:

* ``summary.md``  – short, machine-readable summary (for humans and agents)
* ``report.html`` – side-by-side report with every changed region
* ``html/<page>.diff`` – normalised HTML diff per page
* ``crops/`` and ``shots/`` – the images

Requirements: ``uv``, ``playwright`` and ``Pillow`` in the Python running this
script, and Chrome/Chromium (``--browser`` path or Playwright's own Chromium).
"""

from __future__ import annotations

import argparse
import difflib
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops

REPO = Path(__file__).resolve().parent.parent
VIEWPORT_WIDTHS = {"desktop": 1280, "mobile": 400}
PIXEL_THRESHOLD = 24  # per-channel difference below this is antialiasing noise
BAND_GAP = 12  # changed rows closer than this are merged into one region
BAND_PAD = 24  # context pixels kept above/below a changed region

NOISE = [
    (re.compile(r'\?v=[0-9a-f]+'), "?v=HASH"),
    (re.compile(r'<meta name="generator"[^>]*>'), ""),
    (re.compile(r"VERSION: '[^']*'"), "VERSION: 'X'"),
    (re.compile(r'Built with <a href="https://www.sphinx-doc.org/">Sphinx</a>[^<]*'), "Built with Sphinx"),
    (re.compile(r'Last updated on [^.<]*'), "Last updated on DATE"),
]


@dataclass
class PageResult:
    page: str
    html_changed_lines: int = 0
    viewports: dict = field(default_factory=dict)  # name -> {"ratio", "regions", "size"}


def run(cmd, **kw):
    print("+", " ".join(shlex.quote(str(c)) for c in cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def build(name: str, specs: list[str], python: str, out: Path) -> tuple[Path, str]:
    venv = out / "venvs" / name
    html_dir = out / "sites" / name
    if venv.exists():
        shutil.rmtree(venv)
    if html_dir.exists():
        shutil.rmtree(html_dir)
    run(["uv", "venv", "-q", "--python", python, str(venv)])
    py = venv / "bin" / "python"
    # The specs are passed as overrides too, so a version outside the theme's
    # own pins (e.g. a docutils release we don't support yet) can be tried.
    overrides = out / f"overrides-{name}.txt"
    overrides.write_text("\n".join(specs) + "\n")
    run(["uv", "pip", "install", "-q", "--python", str(py), "--override", str(overrides), str(REPO), *specs])
    versions = subprocess.run(
        [str(py), "-c", "import sys,sphinx,docutils;print(sys.version.split()[0], sphinx.__version__, docutils.__version__)"],
        check=True, capture_output=True, text=True,
    ).stdout.split()
    label = f"Python {versions[0]}, Sphinx {versions[1]}, docutils {versions[2]}"
    log = out / f"build-{name}.log"
    with log.open("w") as fh:
        # -E: fresh environment; -j1 keeps output order stable.
        subprocess.run(
            [str(py), "-m", "sphinx", "-E", "-b", "html", "-Dhtml4_writer=0",
             "-d", str(out / "doctrees" / name), str(REPO / "docs"), str(html_dir)],
            check=True, stdout=fh, stderr=subprocess.STDOUT,
        )
    return html_dir, label


def normalise(text: str) -> list[str]:
    for rx, repl in NOISE:
        text = rx.sub(repl, text)
    return text.splitlines(keepends=True)


def html_diff(page: str, base: Path, target: Path, out: Path) -> int:
    a = normalise((base / page).read_text(encoding="utf-8"))
    b = normalise((target / page).read_text(encoding="utf-8"))
    diff = list(difflib.unified_diff(a, b, f"base/{page}", f"target/{page}", n=2))
    if not diff:
        return 0
    dest = out / "html" / (page.replace("/", "__") + ".diff")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("".join(diff), encoding="utf-8")
    return sum(1 for line in diff if line[:1] in "+-" and line[:3] not in ("+++", "---"))


def screenshot_all(pages, sites: dict[str, Path], out: Path, browser_path: str | None):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        kwargs = {"executable_path": browser_path} if browser_path else {}
        browser = p.chromium.launch(**kwargs)
        for vp, width in VIEWPORT_WIDTHS.items():
            ctx = browser.new_context(viewport={"width": width, "height": 900}, device_scale_factor=1)
            page = ctx.new_page()
            for name, root in sites.items():
                for rel in pages:
                    dest = out / "shots" / vp / name / (rel.replace("/", "__") + ".png")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    page.goto((root / rel).as_uri(), wait_until="load")
                    page.evaluate("document.fonts.ready")
                    # Freeze anything that could move between runs.
                    page.add_style_tag(content="*{animation:none!important;transition:none!important;caret-color:transparent!important}")
                    page.screenshot(path=str(dest), full_page=True)
            ctx.close()
        browser.close()


def regions(mask: Image.Image) -> list[tuple[int, int]]:
    """Vertical bands (y0, y1) containing changed pixels."""
    w, h = mask.size
    data = mask.tobytes()
    rows = [y for y in range(h) if any(data[y * w:(y + 1) * w])]
    bands: list[list[int]] = []
    for y in rows:
        if bands and y - bands[-1][1] <= BAND_GAP:
            bands[-1][1] = y
        else:
            bands.append([y, y])
    return [(max(0, a - BAND_PAD), min(h, b + BAND_PAD + 1)) for a, b in bands]


def compare_images(a_path: Path, b_path: Path, crop_dir: Path, stem: str):
    a = Image.open(a_path).convert("RGB")
    b = Image.open(b_path).convert("RGB")
    w, h = max(a.width, b.width), max(a.height, b.height)
    pa, pb = Image.new("RGB", (w, h), "magenta"), Image.new("RGB", (w, h), "magenta")
    pa.paste(a)
    pb.paste(b)
    diff = ImageChops.difference(pa, pb).convert("L")
    mask = diff.point(lambda v: 255 if v > PIXEL_THRESHOLD else 0)
    changed = mask.histogram()[255]
    bands = regions(mask) if changed else []
    crops = []
    for i, (y0, y1) in enumerate(bands[:20]):
        y1 = min(y1, y0 + 1200)
        # Crop horizontally too, around the changed pixels, so the
        # side-by-side image stays readable.
        bx0, _, bx1, _ = mask.crop((0, y0, w, y1)).getbbox()
        x0, x1 = max(0, bx0 - 80), min(w, bx1 + 80)
        if x1 - x0 < 400:
            x0, x1 = max(0, (x0 + x1) // 2 - 200), min(w, (x0 + x1) // 2 + 200)
        box = (x0, y0, x1, y1)
        cw = x1 - x0
        ca, cb, cm = pa.crop(box), pb.crop(box), mask.crop(box)
        highlight = Image.composite(Image.new("RGB", cb.size, (255, 0, 0)), cb.point(lambda v: 160 + v // 3), cm)
        sheet = Image.new("RGB", (cw * 3 + 20, y1 - y0), (128, 128, 128))
        sheet.paste(ca, (0, 0))
        sheet.paste(cb, (cw + 10, 0))
        sheet.paste(highlight, (2 * cw + 20, 0))
        dest = crop_dir / f"{stem}__{i}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        crops.append({"x": [x0, x1], "y": [y0, y1], "image": str(dest)})
    return {
        "ratio": changed / (w * h),
        "size": {"base": [a.width, a.height], "target": [b.width, b.height]},
        "regions": crops,
        "truncated_regions": max(0, len(bands) - 20),
    }


def write_reports(results: list[PageResult], labels: dict, out: Path):
    changed = [r for r in results if r.html_changed_lines or any(v["ratio"] for v in r.viewports.values())]
    md = [
        "# Visual diff",
        "",
        f"- **base**: {labels['base']}",
        f"- **target**: {labels['target']}",
        f"- pages compared: {len(results)}, pages with differences: {len(changed)}",
        "",
        "| page | HTML lines changed | desktop px changed | mobile px changed | height base→target (desktop) | crops |",
        "|---|---|---|---|---|---|",
    ]
    for r in changed:
        d, m = r.viewports.get("desktop", {}), r.viewports.get("mobile", {})
        md.append(
            f"| {r.page} | {r.html_changed_lines} | {d.get('ratio', 0):.3%} | {m.get('ratio', 0):.3%} | "
            f"{d['size']['base'][1]}→{d['size']['target'][1]} | {len(d.get('regions', [])) + len(m.get('regions', []))} |"
        )
    md += ["", "HTML diffs: `html/*.diff`. Crops (base | target | changed pixels in red): `crops/`.", ""]
    (out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({"labels": labels, "pages": [r.__dict__ for r in results]}, indent=2))

    parts = [f"<h1>Visual diff</h1><p><b>base</b>: {html.escape(labels['base'])}<br><b>target</b>: {html.escape(labels['target'])}</p>"]
    if not changed:
        parts.append("<p>No differences.</p>")
    for r in changed:
        parts.append(f"<h2>{html.escape(r.page)}</h2>")
        diff_file = out / "html" / (r.page.replace("/", "__") + ".diff")
        if diff_file.exists():
            parts.append(f"<details><summary>HTML diff ({r.html_changed_lines} lines)</summary><pre>{html.escape(diff_file.read_text())}</pre></details>")
        for vp, v in r.viewports.items():
            for c in v["regions"]:
                rel = os.path.relpath(c["image"], out)
                parts.append(f"<p>{vp}, y={c['y'][0]}–{c['y'][1]}</p><img src='{rel}' style='max-width:100%;border:1px solid #ccc'>")
    (out / "report.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Visual diff</title>"
        "<style>body{font-family:sans-serif;margin:2em}pre{background:#f6f6f6;padding:1em;overflow:auto;font-size:12px}</style>"
        + "".join(parts), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help='pip specs for the reference build, e.g. "docutils==0.22.4"')
    ap.add_argument("--target", required=True, help='pip specs for the build under test, e.g. "docutils==0.23.1"')
    ap.add_argument("--common", default="", help="pip specs installed in both builds, e.g. \"sphinx==9.2.0\"")
    ap.add_argument("--python", default=None, help="Python for both builds (default: the one running this script)")
    ap.add_argument("--base-python", default=None)
    ap.add_argument("--target-python", default=None)
    ap.add_argument("--pages", nargs="*", default=None, help="pages relative to the site root (default: every page)")
    ap.add_argument("--browser", default=os.environ.get("VISUAL_DIFF_BROWSER") or shutil.which("google-chrome") or shutil.which("chromium"))
    ap.add_argument("--out", default=str(REPO / "build" / "visual-diff"))
    args = ap.parse_args()

    out = Path(args.out).resolve()
    for sub in ("shots", "crops", "html"):
        shutil.rmtree(out / sub, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    common = shlex.split(args.common)
    default_py = args.python or sys.executable

    sites, labels = {}, {}
    for name, specs, py in (("base", args.base, args.base_python), ("target", args.target, args.target_python)):
        sites[name], labels[name] = build(name, common + shlex.split(specs), py or default_py, out)

    pages = args.pages or sorted(
        str(p.relative_to(sites["base"])) for p in sites["base"].rglob("*.html")
        if not p.relative_to(sites["base"]).parts[0].startswith("_")
    )
    pages = [p for p in pages if (sites["target"] / p).exists()]

    screenshot_all(pages, sites, out, args.browser)

    results = []
    for page in pages:
        r = PageResult(page, html_changed_lines=html_diff(page, sites["base"], sites["target"], out))
        stem = page.replace("/", "__")
        for vp in VIEWPORT_WIDTHS:
            r.viewports[vp] = compare_images(
                out / "shots" / vp / "base" / f"{stem}.png",
                out / "shots" / vp / "target" / f"{stem}.png",
                out / "crops", f"{vp}__{stem}",
            )
        results.append(r)

    write_reports(results, labels, out)
    print((out / "summary.md").read_text())
    print(f"Report: {out / 'report.html'}")


if __name__ == "__main__":
    main()
