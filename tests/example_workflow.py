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


if __name__ == "__main__":
    main()
