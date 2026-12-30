"""Run the exact README example; compare actual report and exit status."""

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
FILES = [EXAMPLES / name for name in ("en.json", "ko.json", "ko-fixed.json")]


ANDROID_FILES = [
    EXAMPLES / "android" / folder / "strings.xml"
    for folder in ("values", "values-ko", "values-ko-fixed")
]


def checked_run(target, expected_status, expected_findings):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "json",
         "--base", "examples/en.json", "--target", f"examples/{target}",
         "--placeholders", "named", "--output", "json"],
        cwd=ROOT, capture_output=True, timeout=20,
    )
    if result.returncode != expected_status or result.stderr:
        raise RuntimeError(f"Unexpected example exit status {result.returncode}: {result.stderr!r}")
    report = json.loads(result.stdout)
    actual = [(f["key"], f["code"]) for f in report["findings"]]
    if actual != expected_findings:
        raise RuntimeError(f"Unexpected example findings: {actual!r}")


def checked_android_text_example():
    # First Android README command uses the default human-readable output.
    result = subprocess.run(
        [sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "android",
         "--base", "examples/android/values/strings.xml",
         "--target", "examples/android/values-ko/strings.xml", "--placeholders", "printf"],
        cwd=ROOT, capture_output=True, timeout=20,
    )
    expected = [
        b"Toris L10n Doctor: findings",
        b"Base keys: 4 | Target keys: 4 | Findings: 4",
        b'- empty_translation "game_pause": Target is blank but base is nonblank.',
        b'- placeholder_mismatch "game_welcome": Supported placeholder signatures differ.',
        b'  Base: ["%1$s"] | Target: []',
        b'- extra_key "menu_legacy": Key is absent from base.',
        b'- missing_key "menu_sound": Key is missing from target.',
    ]
    if result.returncode != 1 or result.stderr or result.stdout.splitlines() != expected:
        raise RuntimeError("Unexpected Android text example report")


def checked_android_run(target, expected_status, expected_findings):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "android",
         "--base", "examples/android/values/strings.xml",
         "--target", f"examples/android/{target}/strings.xml",
         "--placeholders", "printf", "--output", "json"],
        cwd=ROOT, capture_output=True, timeout=20,
    )
    if result.returncode != expected_status or result.stderr:
        raise RuntimeError(f"Unexpected Android example exit status {result.returncode}: {result.stderr!r}")
    report = json.loads(result.stdout)
    actual = [(f["key"], f["code"]) for f in report["findings"]]
    if actual != expected_findings or (report["base_keys"], report["target_keys"]) != (4, 4):
        raise RuntimeError(f"Unexpected Android example report: {actual!r}")


def checked_apple_examples():
    root = EXAMPLES / "apple"
    paths = [root / folder / "Localizable.strings"
             for folder in ("en.lproj", "ko.lproj", "ko-fixed.lproj")]
    manifest = root / "check-manifest.json"
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths + [manifest]]
    expected = [
        ("game.pause", "empty_translation"),
        ("game.score", "placeholder_mismatch"),
        ("menu.legacy", "extra_key"),
        ("menu.sound", "missing_key"),
    ]
    for target, status, findings in ((paths[1], 1, expected), (paths[2], 0, [])):
        result = subprocess.run([
            sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "apple",
            "--base", str(paths[0]), "--target", str(target), "--placeholders", "printf",
            "--show-placeholder-coverage", "--output", "json",
        ], cwd=ROOT, capture_output=True, timeout=20)
        if result.returncode != status or result.stderr:
            raise RuntimeError("Unexpected Apple example exit status")
        report = json.loads(result.stdout)
        actual = [(finding["key"], finding["code"]) for finding in report["findings"]]
        if actual != findings or (report["base_keys"], report["target_keys"]) != (6, 6):
            raise RuntimeError("Unexpected Apple example findings")
        if report["placeholder_coverage"]["skipped_unsupported"] != [
                {"key": "game.welcome", "base_unsupported": True, "target_unsupported": True}]:
            raise RuntimeError("Apple object placeholder must remain unsupported")
    corrected_text = subprocess.run([
        sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "apple",
        "--base", "examples/apple/en.lproj/Localizable.strings",
        "--target", "examples/apple/ko-fixed.lproj/Localizable.strings",
        "--placeholders", "printf",
    ], cwd=ROOT, capture_output=True, timeout=20)
    if (corrected_text.returncode != 0 or corrected_text.stderr or
        corrected_text.stdout.splitlines() != [
            b"Toris L10n Doctor: clean", b"Base keys: 6 | Target keys: 6 | Findings: 0"]):
        raise RuntimeError("Unexpected Apple corrected text example")
    aggregate = subprocess.run([
        sys.executable, "-B", "-m", "l10n_doctor", "check-manifest",
        str(manifest), "--output", "json",
    ], cwd=ROOT, capture_output=True, timeout=20)
    if aggregate.returncode != 1 or aggregate.stderr:
        raise RuntimeError("Unexpected Apple release-manifest exit status")
    report = json.loads(aggregate.stdout)
    if (report["format"], report["summary"]["finding_records"],
        report["summary"]["placeholder_coverage"]["skipped_unsupported"]) != ("apple", 4, 2):
        raise RuntimeError("Unexpected Apple release-manifest totals")
    if [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths + [manifest]] != before:
        raise RuntimeError("Apple source example files were modified")
    print("Apple README example: expected findings, corrected catalog clean, object arguments skipped, inputs unchanged.")


def checked_plural_examples():
    root=EXAMPLES/"plurals"
    paths=[root/folder/"plurals.xml" for folder in ("values","values-ko","values-ko-fixed")]
    before=[(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]
    outcomes=[]
    for target,status in ((paths[1],1),(paths[2],0)):
        args=[sys.executable,"-B","-m","l10n_doctor","check-plurals",
              "--base",str(paths[0]),"--target",str(target),"--base-require","one",
              "--placeholders","printf"]
        result=subprocess.run(args+["--output","json"],cwd=ROOT,capture_output=True,timeout=20)
        if result.returncode!=status or result.stderr:
            raise RuntimeError("Unexpected plural example exit status")
        report=json.loads(result.stdout)
        if report["required_quantities"]!={"base":["one","other"],"target":["other"]}:
            raise RuntimeError("Unexpected plural required local policy")
        if report["finding_records"]!=(5 if status else 0) or "findings" in report:
            raise RuntimeError("Unexpected count-only plural report")
        text=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=20)
        if text.returncode!=status or text.stderr or "Resource IDs omitted" not in text.stdout.decode("utf-8"):
            raise RuntimeError("Unexpected plural text example")
        outcomes.append(report)
    if outcomes[0]["finding_counts"]!={"missing_group":1,"extra_group":1,
        "missing_required_base_quantity":0,"missing_required_target_quantity":1,
        "blank_base_item":0,"blank_target_item":1,"placeholder_mismatch":1}:
        raise RuntimeError("Unexpected plural finding kinds")
    if (outcomes[1]["base_only_items"],outcomes[1]["target_only_items"])!=(4,0):
        raise RuntimeError("Correct Korean quantity set must not create parity findings")
    if [(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]!=before:
        raise RuntimeError("Plural inputs were modified")
    print("Android plurals README example: five findings, corrected unequal quantity sets clean, inputs unchanged.")


def checked_mixed_android_examples():
    root = EXAMPLES / "android-mixed"
    paths = [root / folder / "strings.xml" for folder in ("values", "values-ko", "values-ko-fixed")]
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
    for target, status, totals in ((paths[1], 1, (4, 4)), (paths[2], 0, (0, 0))):
        args = [sys.executable, "-B", "-m", "l10n_doctor", "check-android-mixed",
                "--base", str(paths[0]), "--target", str(target), "--base-require", "one",
                "--placeholders", "printf"]
        result = subprocess.run(args + ["--output", "json"], cwd=ROOT, capture_output=True, timeout=20)
        if result.returncode != status or result.stderr:
            raise RuntimeError("Unexpected mixed Android example exit")
        report = json.loads(result.stdout)
        if ((report["strings"]["finding_records"], report["plurals"]["finding_records"]) != totals or
                report["finding_records"] != sum(totals) or "findings" in report):
            raise RuntimeError("Unexpected mixed Android count-only report")
        if report["plurals"]["required_quantities"] != {"base": ["one", "other"], "target": ["other"]}:
            raise RuntimeError("Unexpected mixed explicit plural policy")
        text = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=20)
        if (text.returncode != status or text.stderr or
                f"Total finding records: {sum(totals)}" not in text.stdout.decode("utf-8")):
            raise RuntimeError("Unexpected mixed Android text example")
    if [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths] != before:
        raise RuntimeError("Mixed Android inputs modified")
    print("Mixed Android README example: eight typed findings, corrected pair clean, inputs unchanged.")


def checked_godot_examples():
    paths = [EXAMPLES / "godot" / name for name in ("translations.csv","translations-fixed.csv")]
    before = [(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]
    for path,status,counts in (
        (paths[0],1,{"blank_base_cell":1,"blank_target_cell":2,"placeholder_mismatch":1}),
        (paths[1],0,{"blank_base_cell":0,"blank_target_cell":0,"placeholder_mismatch":0}),
    ):
        args = [sys.executable,"-B","-m","l10n_doctor","check-godot-csv","--file",str(path),
                "--base-locale","en","--target-locale","ko","--target-locale","ja","--placeholders","named"]
        result = subprocess.run(args+["--output","json"],cwd=ROOT,capture_output=True,timeout=20)
        if result.returncode!=status or result.stderr:
            raise RuntimeError("Unexpected Godot CSV example exit")
        report=json.loads(result.stdout)
        if (report["finding_counts"]!=counts or report["finding_records"]!=sum(counts.values()) or
                report["data_rows"]!=5 or report["target_count"]!=2 or "findings" in report):
            raise RuntimeError("Unexpected Godot CSV count-only report")
        text=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=20)
        if text.returncode!=status or text.stderr or f"Finding records: {sum(counts.values())}".encode() not in text.stdout:
            raise RuntimeError("Unexpected Godot CSV text example")
    if [(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]!=before:
        raise RuntimeError("Godot CSV example inputs modified")
    print("Godot README example: four cell findings, corrected multilingual CSV clean, inputs unchanged.")


def checked_gettext_examples():
    paths=[EXAMPLES/"gettext"/name for name in ("messages.pot","ko.po","ko-fixed.po")]
    before=[(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]
    for path,status,count in ((paths[1],1,5),(paths[2],0,0)):
        args=[sys.executable,"-B","-m","l10n_doctor","check-gettext","--template",str(paths[0]),
              "--translation",str(path),"--placeholders","printf"]
        result=subprocess.run(args+["--output","json"],cwd=ROOT,capture_output=True,timeout=20)
        if result.returncode!=status or result.stderr:
            raise RuntimeError("Unexpected gettext example exit")
        report=json.loads(result.stdout)
        if (report["finding_records"]!=count or report["template_entries"]!=5 or
                report["translation_entries"]!=5 or report["context_entries"]!={"template":2,"translation":2}
                or "findings" in report):
            raise RuntimeError("Unexpected gettext example counts")
        if status and (any(value!=1 for value in report["finding_counts"].values()) or
                       report["placeholder_coverage"]["skipped_fuzzy"]!=1):
            raise RuntimeError("Unexpected gettext missing/extra/blank/fuzzy/placeholder findings")
        text=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=20)
        if text.returncode!=status or text.stderr or f"Finding records: {count}".encode() not in text.stdout:
            raise RuntimeError("Unexpected gettext text example")
    if [(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]!=before:
        raise RuntimeError("Gettext example inputs modified")
    print("Gettext README example: five current entry findings, corrected singular PO clean, inputs unchanged.")


def checked_release_examples():
    paths=[EXAMPLES/"release"/name for name in
           ("before-en.json","before-ko.json","after-en.json","after-ko.json")]
    before=[(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]
    args=[sys.executable,"-B","-m","l10n_doctor","compare-release","--format","json",
          "--before-base",str(paths[0]),"--before-target",str(paths[1]),
          "--after-base",str(paths[2]),"--after-target",str(paths[3]),
          "--placeholders","named"]
    result=subprocess.run(args+["--fail-on","new-or-changed","--output","json"],
                          cwd=ROOT,capture_output=True,timeout=20)
    if result.returncode!=1 or result.stderr:
        raise RuntimeError("Unexpected release comparison status")
    report=json.loads(result.stdout)
    changes=report["changes"]
    if (report["before"]["finding_records"]!=3 or report["after"]["finding_records"]!=3 or
            changes["new"]["finding_records"]!=2 or changes["resolved"]["finding_records"]!=2 or
            changes["retained"]["finding_records"]!=1 or changes["changed_retained_mismatch"]!=1 or
            report["gate"]["finding_records"]!=3):
        raise RuntimeError("Unexpected equal-total release comparison")
    if report["previously_checked"]!={"total":5,"still_checked":1,"now_skipped_unsupported":1,
                                       "now_skipped_empty_translation":1,"no_longer_shared":2}:
        raise RuntimeError("Unexpected release coverage transitions")
    html=subprocess.run(args+["--fail-on","new-or-changed","--output","html"],
                        cwd=ROOT,capture_output=True,timeout=20)
    if (html.returncode!=1 or html.stderr or b"Equal totals, different finding identities" not in html.stdout
            or b'data-metric="changes.new.finding_records">2</dd>' not in html.stdout
            or b'data-metric="changes.resolved.finding_records">2</dd>' not in html.stdout
            or b'data-metric="changes.changed_retained_mismatch">1</dd>' not in html.stdout):
        raise RuntimeError("Unexpected release HTML example")
    # An unchanged snapshot retains its backlog; the explicit incremental
    # gate succeeds while the after report remains finding-bearing.
    held=args.copy()
    held[held.index("--after-base")+1]=str(paths[0])
    held[held.index("--after-target")+1]=str(paths[1])
    result=subprocess.run(held+["--fail-on","new-or-changed"],cwd=ROOT,capture_output=True,timeout=20)
    if result.returncode!=0 or result.stderr or b"after findings" not in result.stdout or b"Gate (new-or-changed): clean" not in result.stdout:
        raise RuntimeError("Unexpected retained-only release gate")
    if [(p.read_bytes(),p.stat().st_mtime_ns) for p in paths]!=before:
        raise RuntimeError("Release example inputs modified")
    print("Release README example: equal finding totals, two new/two resolved/one changed retained, unchanged backlog opt-in gate clean.")


def main():
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in FILES]
    checked_run("ko.json", 1, [
        ("game.pause", "empty_translation"),
        ("game.welcome", "placeholder_mismatch"),
        ("menu.legacy", "extra_key"),
        ("menu.sound", "missing_key"),
    ])
    checked_run("ko-fixed.json", 0, [])
    after = [(p.read_bytes(), p.stat().st_mtime_ns) for p in FILES]
    if after != before:
        raise RuntimeError("Source example files were modified")
    print("README example: expected findings, fixed catalog clean, inputs unchanged.")
    before_android = [(p.read_bytes(), p.stat().st_mtime_ns) for p in ANDROID_FILES]
    checked_android_text_example()
    checked_android_run("values-ko", 1, [
        ("game_pause", "empty_translation"),
        ("game_welcome", "placeholder_mismatch"),
        ("menu_legacy", "extra_key"),
        ("menu_sound", "missing_key"),
    ])
    checked_android_run("values-ko-fixed", 0, [])
    if [(p.read_bytes(), p.stat().st_mtime_ns) for p in ANDROID_FILES] != before_android:
        raise RuntimeError("Android source example files were modified")
    print("Android README example: expected findings, fixed catalog clean, inputs unchanged.")
    checked_apple_examples()
    checked_plural_examples()
    checked_mixed_android_examples()
    checked_godot_examples()
    checked_gettext_examples()
    checked_release_examples()


if __name__ == "__main__":
    main()
