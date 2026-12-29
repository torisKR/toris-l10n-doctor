"""Self-contained, count-only HTML for the existing compact batch report."""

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
    ("skipped_empty_translation", "Empty translation"),
    ("not_checked_disabled", "Disabled"),
)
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
main, .page-nav, footer { width: min(100% - 2rem, 76rem); margin-inline: auto; }
.page-nav { display: flex; flex-wrap: wrap; gap: .3rem 1rem; padding: 1rem 0 .5rem; }
a { color: var(--accent); text-decoration-thickness: .09em; text-underline-offset: .18em;
  overflow-wrap: anywhere; }
a:focus, summary:focus, [tabindex="-1"]:focus { outline: 3px solid var(--focus); outline-offset: 3px; }
.page-nav a { padding: .45rem .1rem; }
.hero, .panel, .target-card { background: var(--paper); border: 1px solid var(--line);
  border-radius: .85rem; padding: clamp(1rem, 3vw, 1.65rem); min-width: 0; }
.hero { border-top: .35rem solid var(--accent); }
.eyebrow { color: var(--accent); font-size: .86rem; font-weight: 750;
  letter-spacing: .09em; text-transform: uppercase; margin: 0 0 .4rem; }
h1, h2, h3, h4, p, dd, dt { overflow-wrap: anywhere; }
h1 { font-size: clamp(1.75rem, 5vw, 2.5rem); line-height: 1.15; margin: 0 0 .65rem; }
h2 { font-size: 1.36rem; line-height: 1.25; margin: 0 0 .6rem; }
h3 { font-size: 1.2rem; line-height: 1.3; margin: 0; }
h4 { font-size: 1rem; margin: .7rem 0 .4rem; }
p { margin: .5rem 0; }
.note, .muted { color: var(--muted); }
.status { display: inline-block; border: 1px solid currentColor; border-radius: 100rem;
  padding: .23rem .7rem; font-size: .87rem; font-weight: 700; line-height: 1.4; }
.status.clean { background: var(--clean-bg); color: var(--clean-ink); }
.status.findings { background: var(--review-bg); color: var(--review-ink); }
.meta, .metrics { margin: .65rem 0 0; display: grid; gap: .45rem; }
.meta { grid-template-columns: repeat(auto-fit, minmax(min(100%, 8rem), 1fr)); }
.metrics { grid-template-columns: repeat(auto-fit, minmax(min(100%, 8rem), 1fr)); }
.metric { padding: .55rem .65rem; background: var(--subtle);
  border: 1px solid var(--line); border-radius: .45rem; min-width: 0; }
dt { font-size: .83rem; color: var(--muted); font-weight: 650; }
dd { margin: .1rem 0 0; font-size: 1.3rem; font-weight: 760; font-variant-numeric: tabular-nums; }
.meta dd { font-size: 1.04rem; }
.panel { margin-block: 1rem; }
.split { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }
.split .panel { margin: 0; }
.split .metrics { grid-template-columns: minmax(0, 1fr); gap: .35rem; }
.split .metric { display: grid; grid-template-columns: minmax(0, 1fr) auto;
  align-items: baseline; gap: .45rem; padding: .45rem .65rem; }
.split dd { margin: 0; font-size: 1.15rem; overflow-wrap: normal; }
.callout { border-inline-start: .24rem solid var(--accent); color: var(--muted);
  padding: .45rem .8rem; margin: .75rem 0 0; background: var(--subtle); }
.target-index { margin: .8rem 0 1.1rem; }
.target-index summary { font-weight: 700; cursor: pointer; padding: .45rem 0; width: fit-content; }
.target-index ul { list-style: none; padding: 0; margin: .3rem 0;
  display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr)); gap: .45rem; }
.target-index a { display: block; background: var(--subtle); border: 1px solid var(--line);
  border-radius: .4rem; padding: .53rem .65rem; min-height: 2.65rem; }
.target-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .85rem; }
.target-card { padding: 1rem; }
.target-card > .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.target-card:target { outline: 3px solid var(--focus); outline-offset: 2px; }
.target-heading { display: flex; flex-wrap: wrap; align-items: start;
  justify-content: space-between; gap: .5rem; }
.target-heading h3 { min-width: 0; }
.detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .65rem; }
.detail-grid .metrics { grid-template-columns: minmax(0, 1fr); gap: .25rem; }
.detail-grid .metric { display: grid; grid-template-columns: minmax(0, 1fr) auto;
  align-items: baseline; gap: .4rem; padding: .32rem .48rem; }
.detail-grid dd { margin: 0; font-size: 1rem; overflow-wrap: normal; }
footer { margin-block: 1.2rem 2rem; color: var(--muted); font-size: .9rem; }
@media (max-width: 54rem) { .target-grid { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 37rem) {
  .split, .detail-grid { grid-template-columns: minmax(0, 1fr); }
  main, .page-nav, footer { width: min(100% - 1rem, 76rem); }
  .page-nav { gap: .25rem .65rem; }
}
@page { margin: 14mm; }
@media print {
  :root { color-scheme: light; --bg: #fff; --paper: #fff; --subtle: #fff;
    --ink: #111; --muted: #222; --line: #777; --accent: #111;
    --clean-bg: #fff; --clean-ink: #111; --review-bg: #fff; --review-ink: #111; }
  body { font-size: 10pt; background: #fff; }
  main, footer { width: 100%; }
  .screen-only { display: none; }
  .hero, .panel, .target-card { padding: .65rem; border-radius: 0; }
  .split, .target-grid { display: block; }
  .split .panel, .target-card { margin-block: .6rem; }
  .panel, .target-card { break-inside: avoid; }
  .targets-panel { break-inside: auto; padding: 0; border: 0; }
  .detail-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  h1 { font-size: 20pt; } h2 { font-size: 14pt; } h3 { font-size: 12pt; }
  h2, h3, h4 { break-after: avoid; }
  dd { font-size: 12pt; }
  a:focus, summary:focus, [tabindex="-1"]:focus, .target-card:target { outline: none; }
}
"""


def _safe(value) -> str:
    return escape(str(value), quote=True)


def _metrics(values, labels, css="metrics") -> str:
    items = [f'<dl class="{css}">']
    for key, title in labels:
        items.append(f'<div class="metric"><dt>{_safe(title)}</dt>'
                     f'<dd data-metric="{_safe(key)}">{_safe(values[key])}</dd></div>')
    items.append('</dl>')
    return '\n'.join(items)


def _status(code: str) -> str:
    # Use fixed text, never a color-only status or data-derived CSS class.
    if code == "clean":
        return '<span class="status clean" data-status="clean">No local findings</span>'
    return '<span class="status findings" data-status="findings">Findings present</span>'


def _target_card(row: dict, index: int) -> str:
    anchor = f"target-{index}"
    label = _safe(row["label"])
    return '\n'.join((
        f'<article class="target-card" id="{anchor}" tabindex="-1" aria-labelledby="{anchor}-heading">',
        '<div class="target-heading">',
        f'<h3 id="{anchor}-heading" data-target-label="true">{label}</h3>',
        _status(row["status"]), '</div>',
        _metrics(row, (("target_keys", "Target keys"), ("finding_records", "Finding records"))),
        '<div class="detail-grid">',
        '<section class="target-findings"><h4>Findings</h4>',
        _metrics(row["finding_counts"], _FINDINGS), '</section>',
        '<section class="target-coverage"><h4>Placeholder coverage</h4>',
        _metrics(row["placeholder_coverage"], _COVERAGE), '</section>',
        '</div>', '</article>',
    ))


def render_html(report: dict) -> str:
    """Render only the existing summary records, with no paths or raw copy."""
    summary = report["summary"]
    rows = report["targets"]
    open_index = " open" if len(rows) <= 8 else ""
    lines = [
        '<!doctype html>', '<html lang="en">', '<head>',
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>Toris L10n Doctor | batch report</title>', '<style>', _STYLE, '</style>', '</head>', '<body>',
        '<nav class="page-nav screen-only" aria-label="Report sections">',
        '<a href="#summary">Overview</a> <a href="#findings">Findings</a> '
        '<a href="#coverage">Placeholder coverage</a> <a href="#targets">Targets</a>', '</nav>',
        '<main>', '<header class="hero" id="summary" tabindex="-1" aria-labelledby="report-title">',
        '<p class="eyebrow">Localization release check</p>',
        '<h1 id="report-title">Toris L10n Doctor batch</h1>', _status(report["status"]),
        '<p class="note">Offline count-only report; resource keys, translation text, placeholder signatures and file paths are omitted.</p>',
        _metrics(report, (("format", "Catalog format"), ("placeholder_mode", "Placeholder mode"),
                          ("base_keys", "Base keys"), ("target_count", "Explicit targets")), "meta"),
        '</header>', '<section class="panel" aria-labelledby="totals-heading" id="totals">',
        '<h2 id="totals-heading">Release overview</h2>',
        _metrics(summary, (("clean_targets", "Clean targets"), ("finding_targets", "Targets with findings"),
                           ("target_keys", "Target-key records"), ("finding_records", "Finding records"))),
        '<p class="note">Totals sum per target comparison, not unique resource keys across locales.</p>', '</section>',
        '<div class="split">', '<section class="panel" id="findings" tabindex="-1" aria-labelledby="findings-heading">',
        '<h2 id="findings-heading">Finding totals</h2>', _metrics(summary["finding_counts"], _FINDINGS),
        '<p class="note">Four local finding codes. Review the corresponding target comparisons for any nonzero count.</p>', '</section>', '<section class="panel" id="coverage" tabindex="-1" aria-labelledby="coverage-heading">',
        '<h2 id="coverage-heading">Placeholder coverage totals</h2>',
        _metrics(summary["placeholder_coverage"], _COVERAGE),
        '<p class="callout">Checked is not a correctness verdict. Unsupported, empty-translation and disabled checks are not passes.</p>',
        '</section>', '</div>',
        '<section class="panel targets-panel" id="targets" tabindex="-1" aria-labelledby="targets-heading">',
        '<h2 id="targets-heading">Target comparisons</h2>',
        '<p class="note">Explicit labels, sorted by label. Each card shows the same counts as the compact JSON report.</p>',
        '<nav class="target-index screen-only" aria-label="Jump to a target">',
        f'<details{open_index}><summary>Jump to a target ({len(rows)})</summary><ul>',
    ]
    for index, row in enumerate(rows, 1):
        lines.append(f'<li><a href="#target-{index}">{_safe(row["label"])}</a></li>')
    lines.extend(('</ul></details></nav>', '<div class="target-grid">'))
    lines.extend(_target_card(row, index) for index, row in enumerate(rows, 1))
    lines.extend(('</div>', '<p class="screen-only"><a href="#summary">Back to overview</a></p>',
                  '</section>', '</main>',
                  '<footer><p>Read-only comparison. A clean result is not runtime localization validation. '
                  'Use an explicit pair check privately if detailed findings are needed.</p></footer>',
                  '</body>', '</html>'))
    return '\n'.join(lines)
