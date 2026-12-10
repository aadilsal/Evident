"""Internal engineering dashboard for the change-impact benchmark.

    uv run python scripts/impact_dashboard.py <folder>

Reads <folder>/runs.yaml (which run files belong to which release, and what was scored blind)
and writes <folder>/dashboard.html: one file, no network, nothing uploaded. Blind scores and
regression checks are never drawn on the same line, because only the first kind is a score.
"""

from __future__ import annotations

import json
import sys
from html import escape
from itertools import pairwise
from pathlib import Path
from typing import Any

import yaml

from evident.prbench import set_of, summarize

JSON = dict[str, Any]
LABELS = Path(__file__).resolve().parents[2] / "benchmark" / "prs"
LOG = Path(__file__).resolve().parents[2] / "benchmark" / "failure-log.yaml"


def pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def load(folder: Path) -> list[JSON]:
    runs = yaml.safe_load((folder / "runs.yaml").read_text(encoding="utf-8"))["runs"]
    for run in runs:
        run["results"] = json.loads((folder / run["file"]).read_text(encoding="utf-8"))["results"]
        run["sets"] = summarize(run["results"], LABELS)
    return list(runs)


def lost(before: JSON, after: JSON) -> list[str]:
    """What an earlier run found, or judged above LOW, that a later one doesn't."""
    old = {r["id"]: r for r in before["results"]}
    out = []
    for r in after["results"]:
        was = old.get(r["id"])
        if was is None:
            continue
        gone = set(r["score"]["missed"]) - set(was["score"]["missed"])
        out += [f"{r['id']} no longer finds {i}" for i in sorted(gone)]
        worse = r["risk"] == "LOW" and was["risk"] not in (None, "LOW")
        if worse and next(iter(summarize([r], LABELS).values()))["silentLow"]:
            out.append(f"{r['id']} dropped from {was['risk']} to a silent LOW")
    return out


def line_chart(points: list[JSON]) -> str:
    w, h, left, right, top, bottom = 640, 260, 44, 118, 16, 44
    step = (w - left - right) / max(len(points) - 1, 1)

    def x(i: int) -> float:
        return left + i * step

    def y(v: float) -> float:
        return top + (1 - v) * (h - top - bottom)

    grid = "".join(
        f'<line class="grid" x1="{left}" x2="{w - right}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
        f'<text class="tick" x="{left - 8}" y="{y(t) + 4:.1f}" text-anchor="end">{t:.0%}</text>'
        for t in (0, 0.25, 0.5, 0.75, 1)
    )
    marks = ""
    for key, name, slot in (("precision", "Precision", 2), ("recall", "Recall", 1)):
        path = " ".join(
            f"{'L' if i else 'M'}{x(i):.1f},{y(p[key]):.1f}" for i, p in enumerate(points)
        )
        marks += f'<path class="line s{slot}" d="{path}"/>'
        marks += "".join(
            f'<circle class="dot s{slot}" cx="{x(i):.1f}" cy="{y(p[key]):.1f}" r="5"/>'
            for i, p in enumerate(points)
        )
        end = points[-1][key]
        marks += (
            f'<text class="end" x="{x(len(points) - 1) + 12:.1f}" y="{y(end) + 4:.1f}">'
            f"{name} {pct(end)}</text>"
        )
    axis = "".join(
        f'<text class="tick" x="{x(i):.1f}" y="{h - 22}" text-anchor="middle">{p["release"]}</text>'
        f'<text class="tick" x="{x(i):.1f}" y="{h - 7}" text-anchor="middle">{p["prs"]} PRs</text>'
        for i, p in enumerate(points)
    )
    hits = "".join(
        f'<rect class="hit" tabindex="0" x="{x(i) - min(step, 90) / 2:.1f}" y="{top}"'
        f' width="{min(step, 90):.1f}" height="{h - top - bottom}" data-tip="'
        + escape(
            f"{p['release']} ({p['engine']}): recall {pct(p['recall'])} "
            f"({p['found']}/{p['truth']}), precision {pct(p['precision'])} "
            f"({p['confirmed']}/{p['claims']})"
        )
        + '"/>'
        for i, p in enumerate(points)
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Blind recall and precision by release">'
        f"{grid}{marks}{axis}{hits}</svg>"
    )


def bars(classes: list[tuple[str, int, str, str]]) -> str:
    most = max(n for _, n, _, _ in classes)
    return "".join(
        f'<div class="bar" tabindex="0" data-tip="{escape(f"{i}: {name}. {n} misses")}">'
        f'<span class="name"><b>{i}</b> {escape(name)}{escape(fixed)}</span>'
        f'<span class="track"><span class="fill" style="width:{n / most * 100:.1f}%"></span>'
        f"<span class='value'>{n}</span></span></div>"
        for i, n, name, fixed in classes
    )


def table(head: list[str], rows: list[list[str]]) -> str:
    return (
        "<div class='scroll'><table><thead><tr>"
        + "".join(f"<th>{h}</th>" for h in head)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
        + "</tbody></table></div>"
    )


def state(f: JSON) -> str:
    if not f.get("fixed"):
        return ""
    return " (partly fixed)" if f.get("remaining") else " (fixed since)"


def span(v: list[float] | None) -> str:
    return "" if v is None else f"{v[0] * 100:.0f} to {v[1] * 100:.0f}%"


def silent_history(runs: list[JSON]) -> list[list[str]]:
    """Every silent LOW a blind run ever had. Kept for good, fixed or not."""
    last = {r["id"]: r["risk"] for run in runs if not run.get("comparison") for r in run["results"]}
    rows = []
    for run in runs:
        for r in run["results"] if run.get("blind") else []:
            if set_of(r["id"]) != run["blind"] or r["risk"] not in (None, "LOW"):
                continue
            one = summarize([r], LABELS)[run["blind"]]
            if one["silentLow"]:
                now = last[r["id"]] or "LOW"
                rows.append([escape(run["release"]), r["id"], escape(r["repo"]), now])
    return rows


def render(runs: list[JSON]) -> str:
    log = {f["id"]: f for f in yaml.safe_load(LOG.read_text(encoding="utf-8"))["failures"]}
    blind = []
    for run in runs:
        if run.get("blind"):
            s = run["sets"][run["blind"]]
            blind.append({**s, **s["counts"], "release": run["release"], "engine": run["engine"]})
    now, last = blind[-1], next(r for r in reversed(runs) if r.get("blind"))
    dist = now["riskDistribution"]
    tiles = [
        ("Silent LOW", str(now["silentLow"]), f"of {now['prs']} blind PRs; the target is 0"),
        ("Recall", pct(now["recall"]), f"{now['found']} of {now['truth']} affected items found"),
        ("Precision", pct(now["precision"]), f"{now['confirmed']} of {now['claims']} claims right"),
        ("Unknown rate", pct(now["unknownRate"]), last.get("unknown_note", "")),
        (
            "LOW / MEDIUM / HIGH",
            f"{dist['LOW']} / {dist['MEDIUM']} / {dist['HIGH']}",
            f"LOW precision {pct(now['lowPrecision'])}",
        ),
        (
            "Benchmark size",
            f"{len(list(LABELS.glob('pr-*/impacted.yaml')))} PRs",
            f"{sum(1 for f in log.values() if state(f) != ' (fixed since)')} failure classes open",
        ),
    ]
    classes = sorted(
        ((i, n, log[i]["category"], state(log[i])) for i, n in last["misses"].items()),
        key=lambda c: -c[1],
    )
    rows = []
    for run in runs:
        for name, s in run["sets"].items():
            c = s["counts"]
            kind = "<b>Blind score</b>" if name == run.get("blind") else run.get("kind", "Check")
            d = s["riskDistribution"]
            rows.append(
                [escape(run["release"]), escape(run["engine"]), name, kind, str(s["prs"]),
                 f"{pct(s['recall'])} ({c['found']}/{c['truth']})",
                 f"{pct(s['precision'])} ({c['confirmed']}/{c['claims']})",
                 str(s["silentLow"]), pct(s["unknownRate"]),
                 f"{d['LOW']} / {d['MEDIUM']} / {d['HIGH']}"]
            )  # fmt: skip
    chain = [r for r in runs if not r.get("comparison")]
    losses = [
        [escape(b["release"]), escape(item)] for a, b in pairwise(chain) for item in lost(a, b)
    ]
    regress = (
        table(["Release", "What got worse"], losses)
        if losses
        else "<p>No run has lost anything an earlier run found.</p>"
    )
    regress += "".join(f"<p>{escape(n)}</p>" for r in runs for n in r.get("regression_notes", []))
    sizes = ", ".join(
        f"{name}: {sum(1 for p in LABELS.glob('pr-*') if set_of(p.name) == name)}"
        for name in ("regression-v1", "regression-v2", "regression-v3", "blind-1")
    )
    per_repo = [
        [escape(name), str(s["prs"]), pct(s["recall"]), pct(s["firmRecall"]), pct(s["precision"]),
         pct(s["unknownRate"]), str(s["silentLow"])]
        for name, s in sorted(now["repos"].items(), key=lambda x: -(x[1]["recall"] or 0))
    ]  # fmt: skip
    macro, ci = now["macro"], now["interval95"]
    per_repo.append(
        ["<b>Average over repositories</b>", "", pct(macro["recall"]), pct(macro["firmRecall"]),
         pct(macro["precision"]), pct(macro["unknownRate"]), ""]
    )  # fmt: skip
    per_repo.append(
        ["<b>95% interval, all PRs</b>", str(now["prs"]), span(ci["recall"]),
         span(ci["firmRecall"]), span(ci["precision"]), "", f"rate {span(ci['silentLowRate'])}"]
    )  # fmt: skip
    body = [
        "<h1>Evident impact benchmark</h1>",
        f"<p class='sub'>Internal. Latest: {escape(last['release'])}, engine "
        f"{escape(last['engine'])}. Labelled PRs: {sizes}.</p>",
        "<div class='tiles'>"
        + "".join(
            f"<div class='tile'><span>{a}</span><strong>{b}</strong>"
            f"<small>{escape(note)}</small></div>"
            for a, b, note in tiles
        )
        + "</div>",
        "<h2>Blind scores by release</h2>",
        "<p class='sub'>Each release is scored on PRs it had never seen, so every point is a "
        "different set of PRs, and the line mixes the engine with the PRs. "
        + escape(last.get("same_prs", ""))
        + "</p>",
        "<div class='legend'><span><i class='s1'></i>Recall</span>"
        "<span><i class='s2'></i>Precision</span></div>",
        line_chart(blind),
        f"<h2>{escape(last['release'])} by repository</h2>",
        f"<p class='sub'>{now['reposWithoutSilentLow']} of {len(now['repos'])} repositories had no "
        "silent LOW. Firm recall leaves out low-confidence claims.</p>",
        table(
            ["Repository", "PRs", "Recall", "Firm recall", "Precision", "Unknown", "Silent LOW"],
            per_repo,
        ),
        "<h2>Every silent LOW in a blind run</h2>",
        "<p class='sub'>Never removed. The last column is what the latest run says.</p>",
        table(["Release", "PR", "Repository", "Now"], silent_history(runs)),
        f"<h2>Why {escape(last['release'])} missed what it missed</h2>",
        f"<p class='sub'>{sum(last['misses'].values())} misses by failure class.</p>",
        bars(classes),
        "<h2>Regressions</h2>",
        regress,
        "<h2>Every run</h2>",
        table(
            ["Release", "Engine", "Set", "Kind", "PRs", "Recall", "Precision", "Silent LOW",
             "Unknown", "L / M / H"],
            rows,
        ),
    ]  # fmt: skip
    return PAGE.replace("BODY", "\n".join(body))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Evident impact benchmark</title>
<style>
:root{color-scheme:light;--bg:#f4f3ef;--card:#fcfcfb;--ink:#0b0b0b;--muted:#52514e;--grid:#e1e0d9;
--s1:#2a78d6;--s2:#eb6834}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#111110;--card:#1a1a19;
--ink:#f0efec;
--muted:#c3c2b7;--grid:#343431;--s1:#3987e5;--s2:#d95926}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:1040px;padding:32px 16px 64px;background:var(--bg);color:var(--ink);
font:15px/1.5 "IBM Plex Sans",system-ui,sans-serif}
h1{font-size:28px;line-height:1.2;margin:0}h2{font-size:19px;margin:40px 0 4px}
.sub{color:var(--muted);margin:4px 0 14px;max-width:72ch}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin-top:20px}
.tile{background:var(--card);border-radius:8px;padding:14px 16px;display:flex;flex-direction:column}
.tile span,.tile small{color:var(--muted);font-size:13px}
.tile strong{font-size:27px;line-height:1.3}
svg{display:block;width:100%;max-width:760px;height:auto;background:var(--card);border-radius:8px}
.grid{stroke:var(--grid);stroke-width:1}.tick{fill:var(--muted);font-size:11px}
.end{fill:var(--ink);font-size:12px}
.line{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.line.s1{stroke:var(--s1)}.line.s2{stroke:var(--s2)}
.dot{stroke:var(--card);stroke-width:2}.dot.s1{fill:var(--s1)}.dot.s2{fill:var(--s2)}
.hit{fill:transparent}.hit:hover,.hit:focus{fill:var(--grid);fill-opacity:.35;outline:none}
.legend{display:flex;gap:18px;color:var(--muted);font-size:13px;margin-bottom:8px}
.legend i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;
vertical-align:middle}.legend .s1{background:var(--s1)}.legend .s2{background:var(--s2)}
.bar{display:grid;grid-template-columns:minmax(150px,44%) 1fr;gap:12px;
align-items:center;padding:5px 0}
.bar:focus{outline:2px solid var(--s1);outline-offset:2px}
.track{display:flex;align-items:center;gap:8px;padding-right:36px}
.fill{height:16px;border-radius:0 4px 4px 0;background:var(--s1);flex:none}
.name{font-size:14px;color:var(--muted)}.name b{color:var(--ink)}
.scroll{overflow-x:auto;background:var(--card);border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--grid);white-space:nowrap}
th{color:var(--muted);font-weight:500}tr:last-child td{border-bottom:0}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--card);padding:6px 10px;
border-radius:6px;font-size:13px;max-width:320px;display:none;z-index:1}
</style></head><body>
BODY
<div id="tip" role="status"></div>
<script>
const tip = document.getElementById("tip");
function show(el, x, y) {
  tip.textContent = el.dataset.tip;
  tip.style.display = "block";
  tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8)) + "px";
  tip.style.top = Math.max(8, Math.min(y + 14, innerHeight - tip.offsetHeight - 8)) + "px";
}
for (const el of document.querySelectorAll("[data-tip]")) {
  el.addEventListener("pointermove", (e) => show(el, e.clientX, e.clientY));
  el.addEventListener("pointerleave", () => (tip.style.display = "none"));
  el.addEventListener("focus", () => {
    const b = el.getBoundingClientRect();
    show(el, b.left, b.top);
  });
  el.addEventListener("blur", () => (tip.style.display = "none"));
}
</script></body></html>
"""


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    folder = Path(sys.argv[1])
    out = folder / "dashboard.html"
    out.write_text(render(load(folder)), encoding="utf-8", newline="\n")
    print(out.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
