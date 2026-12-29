# Toris L10n Doctor

Offline localization checks for indie apps, games and AI-assisted development.

Catch forgotten translation keys, stale keys, blank required translations and
changes to supported placeholder signatures before a build reaches players.
Compare two explicit resource files; the tool does not translate or edit them.

**Start here:** [Quick start](#quick-start) · [What it checks](#what-it-checks) ·
[JSON contract](#json-contract) · [AI agent skill](skills/l10n-doctor/SKILL.md) ·
[한국어 안내](#한국어-안내)

## Quick start

Use Python 3.9 or later (a currently maintained Python version is recommended).
No runtime dependencies, API key, package installation, or network connection
are needed to run from this source checkout.

```sh
python -B -m l10n_doctor check --format json --base examples/en.json --target examples/ko.json --placeholders named --output text
```

Actual output for the included game UI example:

```text
Toris L10n Doctor: findings
Base keys: 4 | Target keys: 4 | Findings: 4
- empty_translation "game.pause": Target is blank but base is nonblank.
- placeholder_mismatch "game.welcome": Supported placeholder signatures differ.
  Base: ["{player}"] | Target: []
- extra_key "menu.legacy": Key is absent from base.
- missing_key "menu.sound": Key is missing from target.
```

The example intentionally exits **1**. After the developer fixes the four
findings, verify the corrected catalog:

```sh
python -B -m l10n_doctor check --format json --base examples/en.json --target examples/ko-fixed.json --placeholders named --output json
```

```json
{
  "schema_version": 1,
  "status": "clean",
  "base_keys": 4,
  "target_keys": 4,
  "findings": []
}
```

This command exits **0**. Replace the example paths with your own explicit
base and target paths. Run once per target language.

## What it checks

| Finding | Meaning |
| --- | --- |
| `missing_key` | Reference key not present in the target |
| `extra_key` | Target key not present in the reference |
| `empty_translation` | Target is empty/whitespace-only and base is nonblank |
| `placeholder_mismatch` | Supported placeholder signatures differ (opt-in) |

Keys are exact Unicode strings: case, whitespace and normalization are not
changed. Both base and target may intentionally contain blank strings; blank
target is only flagged when the base value is not blank. Missing/extra/blank
findings are not duplicated as placeholder findings.

### Input and scope

- Each file must be a UTF-8 JSON object without a BOM, with unique nonempty
  string keys and string values. Empty objects and empty values are allowed.
  Nested objects, arrays, unpaired Unicode surrogates, duplicate keys and
  nonstring values are invalid.
- Each input is limited to 4 MiB. Only explicit regular files (or explicit
  symlinks to regular files) in trusted, stationary directories are supported.
  This is not a filesystem sandbox or protection against concurrent path races.
- `--format json` is the only supported resource format today. Android XML,
  iOS strings, nested/ICU message objects, Unity CSV and other formats are not
  parsed by this initial version.
- No resource values are sent anywhere or changed. Findings include exact key
  identifiers and, when applicable, supported placeholder labels; keep reports
  private if these identifiers themselves are sensitive. The `-B` option also
  avoids ordinary Python import-cache writes.

### Placeholder modes

Default is `--placeholders none`. Choose a single mode only when it matches
your application's supported formatting dialect.

| Mode | Supported signatures |
| --- | --- |
| `none` | No placeholder comparison |
| `named` | `{player}`, `{count}`: case-sensitive ASCII identifiers, 1–64 characters with letter/underscore first. Order may vary, multiplicity is preserved. `{{` and `}}` are literal escapes. |
| `printf` | Only `%s`, `%d`, or explicit `%1$s`, `%2$d` (positions 1–9999, no leading zero); implicit positions normalize to 1-based positions, explicit order may vary, position/type/multiplicity must match. `%%` is literal. A string must not mix addressing styles or use conflicting types for one position. |

**Partial coverage:** if either value contains syntax unsupported by the
selected mode, that key's entire placeholder comparison is skipped to avoid
guessing from a partial match. Literal unmatched braces/percent signs,
ICU plural expressions, format specs (such as `{count:02}`), other printf
types/flags/precision, and mixed positional syntax are not validated. Thus
a clean result does **not** prove formatting or translation correctness at
runtime. Missing, extra and blank checks still run. Review unsupported
dialects with your application's own formatter and tests.

## CI and automation

Run the command as a build-project preflight. It works offline; don't pass
shell-generated or untrusted paths without the normal project review.

Example from an already available source checkout:

```sh
python -B -m l10n_doctor check --format json --base examples/en.json --target examples/ko-fixed.json --placeholders named --output json
```

| Exit status | Meaning |
| --- | --- |
| 0 | No findings under the checks performed |
| 1 | At least one finding; CI can fail intentionally |
| 2 | Invalid arguments/input or report output failure; input errors emit no report |

Use raw exit status rather than searching human-readable output. Text is the
default; use `--output json` for automation. CI runs actual subprocess entry
point and real file fixtures, not just imported helper functions. The included
workflow tests Ubuntu (Python 3.9 + 3.12), Windows and macOS (Python 3.12).
Local tests require no installation:

```sh
python -B -m unittest discover -s tests -v
python -B tests/example_workflow.py
```

## JSON contract

`schema_version` is 1. For a valid comparison, `status` is `clean` or
`findings`, counts include all parsed keys, and `findings` is sorted by
Unicode key (case-sensitive, no normalization). Each finding has `code`,
`key` and `detail`. Placeholder mismatches additionally include
`base_placeholders` and `target_placeholders` canonical label arrays,
including duplicates. In printf arrays, positions sort numerically.
Formatting uses escaped non-ASCII/control characters in both text keys and
JSON; parse JSON rather than treating escape sequences as key changes.
Input validation errors exit 2 with only diagnostics on stderr.

## AI agents

[skills/l10n-doctor/SKILL.md](skills/l10n-doctor/SKILL.md) provides a
project-local skill for invoking the command, interpreting findings instead
of inventing translations, requesting explicit approval before mutation and
re-running the exact input pair. Adapt it to your agent's skill loader;
no external account or model is required by the tool.

## 한국어 안내

인디 앱·게임에서 UI 문자열을 추가·수정할 때 기준 언어와 번역 언어의
키가 달라지거나, 번역이 비어 있거나, `{player}` 같은 변수 토큰이
사라지는 실수를 배포 전 확인하는 오프라인 도구입니다.

위 예제를 실제 실행하면 누락·추가·빈 번역·플레이스홀더 불일치 4건을
발견합니다. 수정된 `ko-fixed.json`으로 재실행하면 0건입니다.
원본 파일은 수정하지 않습니다.

- 현재 평면 JSON 문자열 맵만 지원하며 Android XML 또는 ICU 복수형
  등의 런타임 문법 검증은 지원하지 않습니다.
- 플레이스홀더 검사는 기본적으로 꺼져 있습니다. 프로젝트 문법에 맞춰
  `named` 또는 `printf`를 선택하고, 미지원 문법은 해당 키의
  플레이스홀더 검사에서 생략되는 점에 유의하세요.
- 종료 코드 0은 수행한 검사에서 문제 없음, 1은 발견 사항 있음,
  2는 입력/인수 또는 출력 오류입니다.
- GitHub Actions 및 AI 작업에서 실제 결과에 따라 검토하되,
  누락 번역을 임의로 자동 작성하거나 원본을 변경하지 않습니다.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Please include a minimal synthetic
fixture and actual command/exit status when reporting an issue. MIT licensed.
