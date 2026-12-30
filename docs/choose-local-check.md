# Choose the right local localization check

[한국어 요약](#한국어-요약)

Start with your original resource files and the formatter your app actually
uses. You do not have to convert files or remove valid translations to make
a check pass. Run the Doctor from its source checkout (Python 3.9+).

## 1. Choose by file structure, not the extension alone

| Your resources | Where to start |
| --- | --- |
| Flat JSON string maps | [`check --format json`](../README.md#quick-start). Use `named` for supported `{player}` syntax. |
| Android simple strings.xml | [`check --format android`](../README.md#android-simple-string-resources). Use `printf` for supported `%d` / `%1$s` syntax. |
| Android quantity groups, or strings and quantities together | [`check-plurals`](../README.md#android-plural-resource-preflight) or [`check-android-mixed`](../README.md#android-strings-and-plurals-in-one-file), respectively, for their documented subsets. Select your own required quantity policy. |
| Apple plain-text UTF-8 .strings | [`check --format apple`](../README.md#apple-plain-text-string-resources) for the supported subset, including missing, extra and blank strings. The Doctor's `printf` does not support Apple's object placeholders; see section 3. |
| Godot simple spreadsheet CSV | [`check-godot-csv`](../README.md#godot-simple-spreadsheet-localization-csv) for explicitly chosen language columns in supported CSV. |
| Gettext singular POT + PO | [`check-gettext`](../README.md#gettext-singular-pot-to-po-preflight) for the documented singular subset. If there is a plural entry, see section 4. |

For other structures (nested JSON, Apple .xcstrings/.stringsdict, Godot
context/plural CSV, etc.), choose tools that understand the original format.
Do not rename, flatten or filter inputs to bypass a refusal.

## 2. Decide what a result means

For the usual pair `check` command:

- Exit **0**: no local findings under the selected check. It does not mean
  every placeholder was compared or that the app will display correctly.
- Exit **1**: local findings to inspect and fix in the original project.
- Exit **2**: invalid arguments/input (including unsupported structures), or
  report output failure. Input refusal emits no comparison report; do not
  treat it as an empty successful result.

For `check`, add `--show-placeholder-coverage --output json` to see the
partition of shared keys. In `placeholder_coverage`, `checked_keys` means
both values were comparable in the **selected** grammar, even where no
placeholders were present. `skipped_unsupported` means the entire
placeholder comparison for that key was skipped, and
`skipped_empty_translation_keys` is already covered by the blank finding.
`not_checked_disabled_keys` means no placeholder check was requested.
Missing/extra keys are findings outside this partition. Per-key reports may
include your actual resource key identifiers and supported placeholder
signatures; keep them private if sensitive.

`none` disables comparison (the default), `named` does not check printf
tokens, and `printf` handles only `%s`, `%d`, supported positions and `%%`.
See [the grammar](../README.md#placeholder-modes). Other commands have their
own coverage contracts. Test language selection, fallbacks, formatting and
rendering in the app separately.

## 3. Apple: a clean result can still skip an object placeholder

Run the corrected synthetic Apple example with coverage:

```sh
python -B -m l10n_doctor check --format apple --base examples/apple/en.lproj/Localizable.strings --target examples/apple/ko-fixed.lproj/Localizable.strings --placeholders printf --show-placeholder-coverage --output json
```

Expected: exit 0, six shared keys, zero findings, five checked keys,
one skipped unsupported key (`game.welcome`, both sides use `%@`).

To see why reviewing skipped keys matters, use this second, deliberately
incomplete **synthetic** translation. The following POSIX shell commands
create new temporary files without editing your original resources.
On Windows you can save the same contents as UTF-8 in a new empty scratch
directory and substitute those quoted paths in the Python command.

```sh
triage_apple=$(mktemp -d) &&
cat > "$triage_apple/base.strings" <<'EOF' &&
"pilot" = "Pilot %@ ready";
"round" = "Round %d";
EOF
cat > "$triage_apple/target.strings" <<'EOF' &&
"pilot" = "파일럿 준비";
"round" = "%1$d 라운드";
EOF
python -B -m l10n_doctor check --format apple --base "$triage_apple/base.strings" --target "$triage_apple/target.strings" --placeholders printf --show-placeholder-coverage --output json
```

Expected: exit 0, two shared keys, zero findings, `round` checked,
`pilot` skipped (`base_unsupported: true`, `target_unsupported: false`).
The object placeholder was lost but is outside the chosen grammar.

**Use the right validator for Apple placeholders.** Apple's
[format specifiers](https://developer.apple.com/library/archive/documentation/Cocoa/Conceptual/Strings/Articles/formatSpecifiers.html)
distinguish `%@` (object) from `%s` (C string); do not replace one with
the other to satisfy this check. Positional object arguments such as
`%1$@` are also outside the Doctor's grammar.

- For modern String Catalogs, use Apple's
  [String Catalog editor diagnostics](https://developer.apple.com/documentation/xcode-release-notes/xcode-16-release-notes)
  and exercise the app in the actual target language.
- For a local Apple-resource parity check, [Locheck](https://github.com/Asana/locheck)
  documents legacy and modern Apple formats. After installing it according
  to its instructions, its `locheck discoverlproj "MyApp/Supporting Files" --base en`
  example discovers localizations inside the provided directory; choose your
  actual directory and base language. [i18n-gates](https://github.com/bakissalabs/i18n-gates)
  documents a Python-based Apple-format check for multi-platform CI.
- If already using Weblate, its
  [Objective-C check](https://docs.weblate.org/en/weblate-2026.12/user/checks.html)
  was introduced in version 5.17 for Apple strings and stringsdict.

These routes are documented by their providers; the alternative toolchains
were not executed for these examples.

## 4. Godot/gettext: valid plural files need a different check

Godot gettext projects can mix singular and plural entries. The singular
checker refuses the **entire** file on encountering a plural entry.
Try this original synthetic pair in a new scratch directory. Its template
has two empty plural slots while Japanese declares one translation form.

```sh
triage_po=$(mktemp -d) &&
cat > "$triage_po/messages.pot" <<'EOF' &&
msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\n"

msgid "Spark ready"
msgstr ""

#, c-format
msgid "%d spark"
msgid_plural "%d sparks"
msgstr[0] ""
msgstr[1] ""
EOF
cat > "$triage_po/ja.po" <<'EOF' &&
msgid ""
msgstr ""
"Project-Id-Version: Synthetic arcade\n"
"PO-Revision-Date: 2026-12-30 00:00+0000\n"
"Last-Translator: Example Translator <translator@example.invalid>\n"
"Language-Team: Japanese <team@example.invalid>\n"
"Language: ja\n"
"MIME-Version: 1.0\n"
"Content-Type: text/plain; charset=UTF-8\n"
"Content-Transfer-Encoding: 8bit\n"
"Plural-Forms: nplurals=1; plural=0;\n"

msgid "Spark ready"
msgstr "火花の準備完了"

#, c-format
msgid "%d spark"
msgid_plural "%d sparks"
msgstr[0] "火花%d個"
EOF
python -B -m l10n_doctor check-gettext --template "$triage_po/messages.pot" --translation "$triage_po/ja.po" --placeholders printf --output json
```

Expected: exit 2, zero stdout bytes (no JSON report) and this stderr:

```text
error: template gettext catalog: "gettext plural entries are outside the supported subset"
```

A different error (including scratch creation/write failure) is not the
expected refusal. This diagnostic does not say the translation is malformed.
Neither the template's slot count nor the tool determines a target locale's
rule.

**Keep the original plural entries.** For an installed GNU gettext toolset,
the [Godot gettext guide](https://docs.godotengine.org/en/stable/tutorials/i18n/localization_using_gettext.html)
recommends compiler validation. GNU documents [`msgfmt` compiler checks](https://www.gnu.org/software/gettext/manual/gettext.pdf#page=136)
and [`msgcmp` template coverage](https://www.gnu.org/software/gettext/manual/gettext.pdf#page=111).
After creating the scratch pair:

```sh
msgfmt --check --statistics -o /dev/null "$triage_po/ja.po" &&
msgcmp --no-fuzzy-matching "$triage_po/ja.po" "$triage_po/messages.pot"
```

The second command runs only if the compiler check succeeds; review a
compiler failure before checking coverage. `msgfmt` compiles a MO artifact;
the explicit POSIX output discards it.
On Windows, use a new unused temporary MO path outside your project
instead of `/dev/null`. For your project, substitute the original,
explicit PO/POT paths. This compiler check covers applicable header,
domain and format constraints; msgcmp checks the source-message coverage
without approximate matches. A successful compiler check alone does not
prove complete fuzzy/untranslated review, correctness of every placeholder,
linguistic quality or Godot runtime behavior. Test
representative integer counts in the game. GNU diagnostics may expose raw
text or paths, so keep sensitive output private. These GNU alternative
commands are documented, not locally executed in this example.

## 한국어 요약

- 평면 JSON, Android 단순 문자열·복수형·혼합 XML, Apple 단순
  .strings, Godot 단순 CSV, gettext 단수형 POT/PO는 위 표에서
  해당하는 명령과 지원 범위를 확인하세요. 확장자만으로 형식을
  판단하거나 원본을 평탄화하지 않습니다.
- 종료 코드 0은 선택한 검사에서 발견 사항이 없다는 뜻입니다.
  `--show-placeholder-coverage --output json`으로 `check`의
  실제 비교 여부를 확인하세요. 미지원 또는 검사 비활성은 검증
  완료가 아닙니다. 종료 코드 2(입력 거부)는 결과 보고서 없음입니다.
- Apple `%@`와 `%1$@`는 기존 printf 검사 범위 밖입니다.
  [3절](#3-apple-a-clean-result-can-still-skip-an-object-placeholder)의
  합성 예제처럼 누락도 비교되지 않을 수 있습니다. Xcode String
  Catalog 진단, Locheck, i18n-gates 또는 Weblate의 Objective-C
  검사를 해당 원본 형식에 맞게 이용하고 실제 앱에서 확인하세요.
- Godot의 복수형 POT/PO는 정상 파일이어도 단수형 검사에서 거부될
  수 있습니다. [4절](#4-godotgettext-valid-plural-files-need-a-different-check)의
  GNU gettext `msgfmt --check` 및 `msgcmp --no-fuzzy-matching`
  명령으로 원본을 별도로 검토하세요. 복수형을 삭제하거나
  검사 통과를 위해 다른 형식으로 변환하지 않습니다.
- 어떤 정적 검사도 번역 의미·실제 화면·런타임 동작을 보장하지
  않습니다. 외부 도구 진단에는 원문·경로가 포함될 수 있으므로
  공개 CI에 공유하기 전에 확인하세요.
