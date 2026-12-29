"""Run the exact README example; compare actual report and exit status."""

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
FILES = [EXAMPLES / name for name in ("en.json", "ko.json", "ko-fixed.json")]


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


if __name__ == "__main__":
    main()
