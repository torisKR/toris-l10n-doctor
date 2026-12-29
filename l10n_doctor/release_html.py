"""Offline presentation of the existing count-only release comparison model."""

from html import escape


_FINDINGS = (
    ("missing_key", "Missing keys"),
    ("extra_key", "Extra keys"),
    ("empty_translation", "Blank translations"),
    ("placeholder_mismatch", "Placeholder mismatches"),
)
_COVERAGE = (
    ("shared_keys", "Shared keys"),
    ("checked", "Checked"),
    ("skipped_unsupported", "Unsupported syntax"),
    ("skipped_empty_translation", "Blank translation"),
    ("not_checked_disabled", "Disabled"),
)
_TRANSITIONS = (
    ("total", "Previously checked"),
    ("still_checked", "Still checked"),
    ("now_skipped_unsupported", "Now unsupported"),
    ("now_skipped_empty_translation", "Now blank"),
    ("no_longer_shared", "No longer shared"),
)

# A related palette to the batch report, but a comparison-specific layout.
# All styles, labels, section IDs and navigation are local and fixed.
_STYLE = """
:root {
  color-scheme: light dark;
  --bg: #edf3f7; --paper: #ffffff; --subtle: #f4f8fa;
  --ink: #162a3b; --muted: #405669; --line: #b7c7d1;
  --accent: #07516c; --focus: #1668a0;
  --clean-bg: #e5f4eb; --clean-ink: #165334;
  --review-bg: #fff0d8; --review-ink: #743a08;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #101b29; --paper: #192839; --subtle: #213447;
    --ink: #f2f7fb; --muted: #c0d0db; --line: #536d80;
    --accent: #9bdeef; --focus: #9bdeef;
    --clean-bg: #193b2e; --clean-ink: #a8f1bd;
    --review-bg: #472f18; --review-ink: #ffdfaa;
  }
}
* { box-sizing: border-box; }
html { scroll-padding-top: 1rem; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font-family: system-ui, -apple-system, sans-serif; line-height: 1.5; }
main, nav, footer { width: min(100% - 2rem, 72rem); margin-inline: auto; }
nav { display: flex; flex-wrap: wrap; gap: .2rem .85rem; padding: .7rem 0 .45rem; }
nav a { padding-block: .5rem; }
a { color: var(--accent); text-underline-offset: .17em; text-decoration-thickness: .09em; }
a:focus, [tabindex="-1"]:focus { outline: 3px solid var(--focus); outline-offset: 3px; }
header, .panel { background: var(--paper); border: 1px solid var(--line);
  border-radius: .8rem; padding: clamp(.8rem, 3vw, 1.5rem); min-width: 0; }
header { border-top: .35rem solid var(--accent); }
.panel { margin-block: .95rem; }
.eyebrow { color: var(--accent); font-size: .84rem; font-weight: 750;
  letter-spacing: .09em; text-transform: uppercase; margin: 0 0 .4rem; }
h1, h2, h3, p, dt, dd, th, td { overflow-wrap: anywhere; }
h1 { font-size: clamp(1.7rem, 5vw, 2.55rem); line-height: 1.13; margin: 0 0 .5rem; }
h2 { font-size: 1.35rem; line-height: 1.25; margin: 0 0 .5rem; }
h3 { font-size: 1.08rem; margin: 0 0 .35rem; }
p { margin: .4rem 0; }
.note, caption, footer { color: var(--muted); }
.decision-grid, .snapshot-grid, .metric-grid { display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .7rem; margin: .8rem 0; }
.decision, .snapshot { background: var(--subtle); border: 1px solid var(--line);
  border-radius: .5rem; padding: .8rem; min-width: 0; }
.decision { border-top: .28rem solid var(--accent); }
.status { display: inline-block; border: 1px solid currentColor; border-radius: 100rem;
  padding: .2rem .65rem; font-size: .86rem; font-weight: 700; line-height: 1.35; }
.status.clean { background: var(--clean-bg); color: var(--clean-ink); }
.status.findings { background: var(--review-bg); color: var(--review-ink); }
dl { margin: .6rem 0 0; }
.metric-grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 8.5rem), 1fr)); gap: .46rem; }
.metric { background: var(--subtle); border: 1px solid var(--line);
  border-radius: .4rem; padding: .55rem .65rem; min-width: 0; }
dt { color: var(--muted); font-size: .85rem; font-weight: 650; }
dd { margin: .1rem 0 0; font-size: 1.25rem; font-weight: 760; font-variant-numeric: tabular-nums; }
.decision dd { font-size: clamp(1.6rem, 5vw, 2.3rem); }
.snapshot .metric-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.snapshot .metric { padding: .4rem .5rem; }
.callout { border-inline-start: .25rem solid var(--accent);
  padding: .6rem .8rem; background: var(--subtle); margin-block: .75rem; }
.callout.review { background: var(--review-bg); color: var(--review-ink); border-color: currentColor; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; margin: .6rem 0 .85rem; }
caption { text-align: left; font-size: .9rem; margin-bottom: .25rem; }
th, td { border: 1px solid var(--line); padding: .55rem .6rem; vertical-align: middle; }
th { text-align: left; font-weight: 650; }
thead th { background: var(--subtle); }
thead th:not(:first-child), td { text-align: right; font-variant-numeric: tabular-nums; }
td { font-weight: 700; }
thead th:first-child { width: 46%; }
.changes-table thead th:first-child { width: 38%; }
.total-row { background: var(--subtle); }
footer { font-size: .9rem; margin-block: 1rem 2rem; }
@media (max-width: 42rem) {
  main, nav, footer { width: min(100% - 1rem, 72rem); }
  .snapshot-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 25rem) {
  body { font-size: .94rem; }
  nav { gap: .1rem .65rem; }
  .decision-grid { gap: .45rem; }
  .decision { padding: .55rem; }
  .decision h2 { font-size: 1.08rem; }
  .decision .status { font-size: .78rem; padding: .18rem .38rem; }
  .decision p { font-size: .81rem; }
  th, td { padding: .38rem .32rem; font-size: .82rem; }
  .changes-table thead th:first-child { width: 32%; }
  .changes-table thead th:nth-child(2) { width: 18%; }
  .changes-table thead th:nth-child(3), .changes-table thead th:nth-child(4) { width: 25%; }
  .changes-table thead th, .changes-table td { font-size: .78rem; padding-inline: .16rem; }
  .metric-grid, .snapshot .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric-grid .metric:last-child:nth-child(odd) { grid-column: 1 / -1; }
}
@media (max-width: 18rem) {
  .decision-grid, .metric-grid, .snapshot .metric-grid { grid-template-columns: minmax(0, 1fr); }
}
@page { margin: 12mm; }
@media print {
  :root { color-scheme: light; --bg: #fff; --paper: #fff; --subtle: #fff;
    --ink: #111; --muted: #222; --line: #777; --accent: #111;
    --clean-bg: #fff; --clean-ink: #111; --review-bg: #fff; --review-ink: #111; }
  body { font-size: 10pt; }
  main, footer { width: 100%; }
  .screen-only { display: none; }
  header, .panel { border-radius: 0; padding: .55rem; }
  .decision-grid, .snapshot-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .snapshot .metric-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .decision, .snapshot, .metric, .callout, table { break-inside: avoid; }
  h1 { font-size: 20pt; } h2 { font-size: 14pt; }
  h1, h2, h3, caption { break-after: avoid; }
  dd, .decision dd { font-size: 13pt; }
  th, td { font-size: 10pt; padding: .3rem .4rem; }
  [tabindex="-1"]:focus { outline: none; }
}
"""


def _safe(value) -> str:
    return escape(str(value), quote=True)


def _metric(key: str, title: str, value) -> str:
    return (f'<div class="metric"><dt>{_safe(title)}</dt>'
            f'<dd data-metric="{_safe(key)}">{_safe(value)}</dd></div>')


def _status(metric: str, code: str, *, gate: bool = False) -> str:
    # State names are fixed phrases. Never communicate status by color alone.
    if code == "clean":
        label = "No selected gate findings" if gate else "No local findings"
        css = "clean"
    else:
        label = "Gate findings present" if gate else "Local findings present"
        css = "findings"
    return (f'<span class="status {css}" data-state="{_safe(metric)}" '
            f'data-status="{css}">{label}</span>')


def _metrics(prefix, values, labels) -> str:
    return '<dl class="metric-grid">' + "".join(
        _metric(f"{prefix}.{key}" if prefix else key, title, values[key])
        for key, title in labels
    ) + '</dl>'


def _table(caption, row_heading, labels, columns, *, totals=False, css="") -> str:
    """Fixed labels and exact scalar report metrics in a semantic table."""
    lines = [
        f'<table class="{css}">', '<caption>' + _safe(caption) + '</caption>',
        '<thead><tr><th scope="col">' + _safe(row_heading) + '</th>',
    ]
    lines.extend(f'<th scope="col">{_safe(title)}</th>' for _, title, _ in columns)
    lines.extend(("</tr></thead>", "<tbody>"))
    for key, title in labels:
        lines.append(f'<tr><th scope="row">{_safe(title)}</th>')
        for prefix, _, values in columns:
            lines.append(f'<td data-metric="{_safe(prefix + "." + key)}">{_safe(values[key])}</td>')
        lines.append("</tr>")
    if totals:
        # Totals already appear as named metrics in the corresponding cards;
        # no second identifier for the same underlying report field.
        lines.append('<tr class="total-row"><th scope="row">Total</th>')
        for _, _, values in columns:
            lines.append(f'<td>{_safe(sum(values[key] for key, _ in labels))}</td>')
        lines.append("</tr>")
    lines.extend(("</tbody>", "</table>"))
    return "\n".join(lines)


def _snapshot(side, section) -> str:
    return "\n".join((
        '<article class="snapshot">',
        f'<h3>{side.capitalize()} catalog pair</h3>', _status(side, section["status"]),
        _metrics(side, section, (("base_keys", "Base keys"), ("target_keys", "Target keys"),
                                 ("finding_records", "Finding records"))),
        '</article>',
    ))


def render_html(report: dict) -> str:
    """Render the reviewed scalar count model only; never read catalog data."""
    before, after = report["before"], report["after"]
    gate, changes, transitions = report["gate"], report["changes"], report["previously_checked"]
    lines = [
        '<!doctype html>', '<html lang="en">', '<head>', '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
        '<title>Toris L10n Doctor | release comparison</title>',
        '<style>', _STYLE, '</style>', '</head>', '<body>',
        '<nav class="screen-only" aria-label="Release report sections">',
        '<a href="#overview">Overview</a> <a href="#findings">Findings</a> '
        '<a href="#changes">Changes</a> <a href="#coverage">Coverage</a> '
        '<a href="#gate">Selected gate</a>', '</nav>',
        '<main>', '<header id="overview" tabindex="-1" aria-labelledby="title">',
        '<p class="eyebrow">Localization snapshot review</p>',
        '<h1 id="title">Toris L10n Doctor release comparison</h1>',
        '<p class="note">Two explicit catalog pairs, counts only. No resource keys, translation copy, signatures or file paths.</p>',
        '<div class="decision-grid">',
        '<article class="decision" aria-label="After finding status"><h2>After findings</h2>',
        _status("after_overview", report["status"]),
        '<dl>' + _metric("after_overview.finding_records", "Finding records", after["finding_records"]) + '</dl>',
        '<p>All findings in the after snapshot.</p>', '</article>',
        '<article class="decision" aria-label="Selected gate status"><h2>Selected gate</h2>',
        _status("gate_overview", gate["status"], gate=True),
        '<dl>' + _metric("gate_overview.finding_records", "Selected finding records", gate["finding_records"]) + '</dl>',
        '<p>' + ("All after findings." if gate["fail_on"] == "after" else
                 "New identities and changed retained mismatches only.") + '</p>', '</article>', '</div>',
    ]
    if gate["status"] == "clean" and report["status"] == "findings":
        lines.append('<p class="callout review"><strong>The selected gate has no findings, but after findings remain.</strong> Review the after snapshot separately.</p>')
    lines.extend((
        _metrics("", report, (("format", "Catalog format"), ("placeholder_mode", "Placeholder mode"),
                               ("release_schema_version", "Report schema"))),
        _metrics("gate", gate, (("fail_on", "Gate policy"),)),
        '</header>',
        '<section class="panel" id="findings" tabindex="-1" aria-labelledby="findings-heading">',
        '<h2 id="findings-heading">Findings before and after</h2>',
        '<div class="snapshot-grid">', _snapshot("before", before), _snapshot("after", after), '</div>',
        _table("Count of local findings by code", "Finding code", _FINDINGS,
               (("before.finding_counts", "Before", before["finding_counts"]),
                ("after.finding_counts", "After", after["finding_counts"])), totals=True),
        '<p class="note">A count is not a measure of translation quality or severity.</p>', '</section>',
        '<section class="panel" id="changes" tabindex="-1" aria-labelledby="changes-heading">',
        '<h2 id="changes-heading">Finding identity changes</h2>',
        '<p class="note">Exact key and code are matched internally, not displayed.</p>',
        '<dl class="metric-grid">',
        _metric("changes.new.finding_records", "New", changes["new"]["finding_records"]),
        _metric("changes.resolved.finding_records", "Resolved", changes["resolved"]["finding_records"]),
        _metric("changes.retained.finding_records", "Retained", changes["retained"]["finding_records"]),
        '</dl>',
    ))
    if (before["finding_records"] == after["finding_records"] and
            changes["new"]["finding_records"] > 0):
        lines.append('<p class="callout"><strong>Equal totals, different finding identities.</strong> New and resolved findings can cancel in the total count.</p>')
    lines.extend((
        _table("Changed identities by finding code", "Finding code", _FINDINGS,
               (("changes.new.finding_counts", "New", changes["new"]["finding_counts"]),
                ("changes.resolved.finding_counts", "Resolved", changes["resolved"]["finding_counts"]),
                ("changes.retained.finding_counts", "Retained", changes["retained"]["finding_counts"])),
               totals=True, css="changes-table"),
        '<h3>Within retained findings</h3>',
        _metrics("changes", changes, (("changed_retained_mismatch", "Changed mismatch signatures"),
                                      ("unchanged_retained", "Other unchanged retained findings"))),
        '<p class="callout">Resolved means an identity is no longer observed under these checks, not necessarily that its translation was fixed. Changed mismatch signatures do not establish worsening. Retained or unchanged findings do not establish unchanged translation copy.</p>',
        '</section>',
        '<section class="panel" id="coverage" tabindex="-1" aria-labelledby="coverage-heading">',
        '<h2 id="coverage-heading">Placeholder coverage</h2>',
        _table("Coverage counts under the shared placeholder mode", "Coverage state", _COVERAGE,
               (("before.placeholder_coverage", "Before", before["placeholder_coverage"]),
                ("after.placeholder_coverage", "After", after["placeholder_coverage"]))),
        '<h3>Previously checked keys</h3>', _metrics("previously_checked", transitions, _TRANSITIONS),
        '<p class="callout">Coverage transitions are not extra gate findings. Previously checked keys can become unsupported, blank or no longer shared. Checked is not a correctness verdict; skipped and disabled are not passes.</p>',
        '</section>',
        '<section class="panel" id="gate" tabindex="-1" aria-labelledby="gate-heading">',
        '<h2 id="gate-heading">Selected gate result</h2>',
        _status("gate", gate["status"], gate=True),
        _metrics("gate", gate, (("finding_records", "Selected finding records"),)),
        _metrics("gate.finding_counts", gate["finding_counts"], _FINDINGS),
        '<p class="note">The command exit code follows the selected gate, not necessarily the after status. No gate findings is not a release-readiness certification.</p>',
        '<p class="screen-only"><a href="#overview">Back to overview</a></p>', '</section>',
        '</main>', '<footer><p>Read-only local comparison of explicitly selected catalogs. Review detailed pair checks privately when necessary; use separate app/runtime tests.</p></footer>',
        '</body>', '</html>',
    ))
    return "\n".join(lines)
