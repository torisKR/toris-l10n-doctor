# Toris L10n Doctor

Offline localization checks for indie apps, games and AI-assisted development.

Catch forgotten translation keys, stale keys, blank required translations and
changes to supported placeholder signatures before a build reaches players.
Compare two explicit resource files; the tool does not translate or edit them.

**Start here:** [Quick start](#quick-start) · [Choose the right local check](docs/choose-local-check.md) ·
[Review a release in your own project](docs/FIRST_RELEASE_REVIEW.md) ·
[What it checks](#what-it-checks) ·
[JSON contract](#json-contract) · [AI agent skill](skills/l10n-doctor/SKILL.md) ·
[한국어 안내](#한국어-안내)

A translation review can go from 3 findings to 3 findings while introducing
new errors. The [external game-project walkthrough](docs/FIRST_RELEASE_REVIEW.md)
builds a local single-file CLI, creates a count-only HTML review, locates
new issues and verifies a corrected catalog. Try it with synthetic files
before adapting it to your own localization workflow.

## Quick start

Use Git and Python 3.9 or later (a currently maintained Python version is
recommended). Clone the source into a new local folder and review it before
running any code:

```sh
git clone --depth 1 https://github.com/torisKR/toris-l10n-doctor.git
cd toris-l10n-doctor
```

No runtime dependencies, API key, package installation, or network connection
are needed to run from this source checkout. Use `python3` instead of
`python` on macOS/Linux if needed, or `py -3` on Windows with Python Launcher;
check that the selected interpreter is Python 3.9 or later.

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

### Android simple string resources

For the supported subset of Android strings.xml, select `--format android`
explicitly. Here is the same synthetic workflow with Android-style indexed
format arguments:

```sh
python -B -m l10n_doctor check --format android --base examples/android/values/strings.xml --target examples/android/values-ko/strings.xml --placeholders printf
```

The command exits 1 with `game_pause` (empty), `game_welcome` (placeholder
signature differs), `menu_legacy` (extra), and `menu_sound` (missing). Compare
the corrected set:

```sh
python -B -m l10n_doctor check --format android --base examples/android/values/strings.xml --target examples/android/values-ko-fixed/strings.xml --placeholders printf --output json
```

It exits 0, with four keys in each file and an empty findings array. Reports
and exit codes have the same contract as for JSON. Compare one explicit file
pair; directory qualifiers, resource merging and locale fallback are not
inferred.

### Android plural resource preflight

Use the separate `check-plurals` command when an Android app or game keeps
quantity strings in explicit plural-only XML files (for example,
`res/values/plurals.xml` and `res/values-ko/plurals.xml`):

```sh
python -B -m l10n_doctor check-plurals --base examples/plurals/values/plurals.xml --target examples/plurals/values-ko/plurals.xml --base-require one --placeholders printf --output json
```

This synthetic game draft exits 1 with five finding records: one missing
group, one extra group, one missing required target `other` item, one
blank target item, and one supported placeholder mismatch. The corrected
Korean draft uses only `other` and exits 0:

```sh
python -B -m l10n_doctor check-plurals --base examples/plurals/values/plurals.xml --target examples/plurals/values-ko-fixed/plurals.xml --base-require one --placeholders printf
```

This is a local check, not an Android plural-rule engine. The official
[quantity strings guide](https://developer.android.com/guide/topics/resources/string-resource#Plurals)
explains that languages use different grammatical categories (for
example, Korean uses `other` while English distinguishes `one`).
The Android [ResourcesImpl source](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/master/core/java/android/content/res/ResourcesImpl.java)
shows a lookup of the selected quantity followed by `other` within the
resolved resource. That fallback motivates the Doctor's conservative
local requirement below; it does not simulate resource resolution.

- Both sides require an explicit `other` item per **present** group.
  If your translator or project's own rule profile requires additional
  categories, add `--base-require one` or `--target-require few` etc.
  Repeat each option for additional distinct categories; specifying
  `other` once explicitly is fine. Options are local policy, not locale tags
  or inferred language rules. The six supported category names are
  `zero`, `one`, `two`, `few`, `many`, `other`.
- Compare group IDs between the two explicit files. Groups present on only
  one side are missing or extra findings; absent groups do not create
  fictitious missing-category records. For every present group, separately
  check that side's required categories and flag blank explicit items.
  Category membership can differ by language: an item present only in
  one file is **not** itself a parity finding.
- The default placeholder mode is `none`. Opt-in `--placeholders printf`
  uses the existing narrow `%s`/`%d` grammar only on matching
  group+quantity identities with two nonblank decoded values. It does not
  infer how different categories correspond or compare a missing category
  with `other`. Unsupported syntax, blank items and disabled checks are
  counted as skipped/disabled, not passes. Even a supported comparison is
  not proof that app formatting calls are correct.
- This command accepts only UTF-8 XML 1.0 without a BOM, up to 4 MiB
  and 20,000 plural groups per file. The root must be attribute-free
  `<resources>`, with only direct `<plurals name="...">` groups and
  direct `<item quantity="...">` plain-text children. Each group must
  contain at least one item; an empty root is valid. Names use the same
  conservative ASCII identifier grammar as simple Android strings
  (1–256 characters); exact names and quantity values are unique.
  Comments are allowed outside items. XML predefined/numeric entities
  are decoded; DTDs/entity declarations, namespaces, CDATA, processing
  instructions, other attributes, mixed resource types, nested markup,
  Android escape/quote regions and leading resource references are
  refused, not silently skipped. Unsupported input is exit 2. No AAPT,
  resource merging, runtime quantities, CLDR/ICU rule validation or
  translation correctness checks are performed.
- All reports default to count-only text (or opt-in `--output json`).
  Add `--details` for the exact group IDs and quantity in each finding,
  and handle that detailed report privately; raw text, signatures and paths
  are never reported. Input paths are explicit trusted regular files
  (including explicitly selected links to ordinary regular files), no
  folder discovery, writes or network. Invalid arguments or either invalid
  input exit 2 with stderr only and no partial report. Valid comparison
  exits 1 on local findings or 0 otherwise.

The separate plural JSON contract uses `plural_schema_version: 1`,
`status`, the required category lists by side, `placeholder_mode`,
base/target/shared group counts, base/target/base-only/target-only item
counts, `quantity_counts` (per-side number of groups with each explicit
category), `finding_records` and `finding_counts` (seven fixed codes
including zero counts). `placeholder_coverage` partitions shared
group+quantity items into `checked`, `skipped_unsupported`,
`skipped_blank` and `not_checked_disabled`, with `shared_items`
as the total. Optional `findings` contains only `code`, `group`
and `quantity` (null for missing/extra groups), in exact group-name
order, group availability first, then base and target category checks
in the six-category order above, then shared-category placeholder checks.
The counts and exit code do not change when details are requested.

Existing `check --format android`, `check-many` and `check-manifest`
with that format remain string-only and refuse plural/mixed XML. This
new explicit command supports text/JSON only; it does not flatten
plurals into the flat catalog or HTML batch schema.

### Android strings and plurals in one file

The official [Android string-resource guide](https://developer.android.com/guide/topics/resources/string-resource)
allows strings and plural groups together inside one resource XML file.
Use the separate `check-android-mixed` command when the team maintains that
layout. There is no need to split a supported file into generated files.

```sh
python -B -m l10n_doctor check-android-mixed --base examples/android-mixed/values/strings.xml --target examples/android-mixed/values-ko/strings.xml --base-require one --placeholders printf --output json
```

The synthetic Korean draft exits 1 with four string findings (missing,
extra, blank, placeholder mismatch) and four plural findings (missing
group, extra group, missing required `other`, placeholder mismatch).
The corrected draft exits 0 despite English having `one` and `other`
while Korean has only `other`:

```sh
python -B -m l10n_doctor check-android-mixed --base examples/android-mixed/values/strings.xml --target examples/android-mixed/values-ko-fixed/strings.xml --base-require one --placeholders printf
```

- Each input is one explicit trusted regular file (4 MiB, no discovery,
  no writes or network). It must be BOM-free UTF-8 XML 1.0 with one
  attribute-free `<resources>` root and only the two supported direct
  children from the simple-string and plural-only subsets above. An empty
  root and files containing only one of the two types are also valid.
  Each file permits up to 20,000 string keys and 20,000 plural groups,
  subject to the 4 MiB limit. All other resource types (including
  `string-array`), unexpected attributes, nested markup, declarations
  or Android quote/escape/reference regions are refused, never ignored.
  XML declaration for XML 1.0 and UTF-8 is optional; DTDs, declared
  entities, namespaces, processing instructions and CDATA are refused.
- Resource identity is **type + name**: `R.string.coins` and
  `R.plurals.coins` are separate. Names are unique within their own type;
  the same name can appear in both. A resource moving between types is
  not a rename or a parity match. Per-type order in the source file is
  irrelevant. String findings and placeholder coverage use the existing
  string policy; plural findings and coverage use the existing
  `check-plurals` local rules (including `other` for every present
  group and optional distinct side-specific required quantities).
- `--placeholders none` (default) or `printf` applies to both types.
  The narrow grammar checks shared string keys and same-group+quantity
  items under their respective policies. No locale inference, fallback
  simulation, AAPT, resource merging or runtime-format verification.
- The default text and optional JSON report are count-only. The new JSON
  contract has `android_mixed_schema_version: 1`, `status`,
  `placeholder_mode`, total `finding_records`, a `strings` section
  with key counts, the four existing string finding counts and count-only
  placeholder coverage, and a `plurals` section identical to the
  count-only plural JSON report above. Total records are the sum of both
  sections, not distinct names. Add `--details` for one optional
  top-level `findings` array with only `resource_type` (`string` or
  `plurals`), `name`, `quantity` (null for strings and group-level
  findings), and `code`. Rows are strings first, then plurals, in each
  policy's existing deterministic order. Handle identifiers privately;
  raw values, placeholder signatures and paths never appear.
- Valid input exits 0 or 1 according to the combined finding count;
  either unsupported or invalid input or invalid arguments exits 2
  with no partial report. The existing `check --format android`,
  `check-many`, `check-manifest` and `check-plurals` still retain their
  original string-only or plural-only behavior.

### Apple plain-text string resources

For an app or game using manually managed iOS or macOS
`Localizable.strings` source files, select `--format apple` explicitly.
The included synthetic arcade game's Korean draft has intentional findings:

```sh
python -B -m l10n_doctor check --format apple --base examples/apple/en.lproj/Localizable.strings --target examples/apple/ko.lproj/Localizable.strings --placeholders printf --show-placeholder-coverage --output json
```

It exits 1: `game.pause` is blank, `game.score` has a supported placeholder
mismatch, `menu.legacy` is extra, and `menu.sound` is missing. The
`game.welcome` key uses Apple's `%@`, which is **not** part of this
tool's printf grammar; coverage marks it unsupported, not verified.
Check the corrected synthetic catalog:

```sh
python -B -m l10n_doctor check --format apple --base examples/apple/en.lproj/Localizable.strings --target examples/apple/ko-fixed.lproj/Localizable.strings --placeholders printf
```

It exits 0 under these limited checks with no findings (the `%@` format
still needs runtime testing). No Xcode, Foundation, or Apple device
is required to run these local dictionary comparisons.

### Godot simple spreadsheet localization CSV

Use `check-godot-csv` when your game team keeps several language columns
in a single localization spreadsheet exported as CSV, instead of splitting
one file per language. The official [Godot 4.5 spreadsheet guide](https://docs.godotengine.org/en/4.5/tutorials/i18n/localization_using_spreadsheets.html)
describes the first column as keys and the remaining columns as locale
or comment columns. Godot 4.6 also introduced distinct
[plural and context CSV structures](https://docs.godotengine.org/en/4.6/tutorials/i18n/localization_using_spreadsheets.html);
those are **not** supported by this limited command.

```sh
python -B -m l10n_doctor check-godot-csv --file examples/godot/translations.csv --base-locale en --target-locale ko --target-locale ja --placeholders named --output json
```

The synthetic game draft contains five logical data rows, three locale
columns and a translator comment column. It exits 1 with four findings:
one blank base cell, two blank selected target cells and one supported
placeholder mismatch. The corrected draft exits 0:

```sh
python -B -m l10n_doctor check-godot-csv --file examples/godot/translations-fixed.csv --base-locale en --target-locale ko --target-locale ja --placeholders named
```

The file is read once. Select the exact header label for the reference and
repeat `--target-locale` for each of 1–64 distinct intended targets; header
order and target-argument order do not alter the result. The command does
not infer language from filenames, validate engine-supported locales, or
compare unselected locale values or comment copy.

Supported CSV subset and local rules:

- One explicit trusted regular file, at most 4 MiB, UTF-8 without a BOM,
  comma-delimited, LF or CRLF line endings (not bare CR). Double-quoted
  cells support commas, line breaks and doubled quotes; a quote may only
  open a field, and only a delimiter, record ending or EOF may follow
  its closing quote. NUL bytes, invalid encodings, malformed quotes,
  extra/short records, blank data records and unsupported structures
  invalidate the entire file. No delimiter detection, XLSX, dynamic
  spreadsheet calculation or other CSV dialect is supported.
- The top-left header cell is ignored. The remaining headers must be
  ordinary ASCII locale-like labels (1–64 characters, beginning with
  an ASCII letter, followed by alphanumeric segments separated by a
  single underscore or hyphen), or comment headers beginning with an
  underscore and containing only ASCII letters, digits, underscores or
  hyphens (1–64 characters). This is a local spelling restriction, not
  a supported-locale list. Duplicate headers ignoring ASCII case and
  duplicate or overlapping base/target selections ignoring ASCII case
  are refused. Selection is exact and case-sensitive. Unsupported
  special columns (`?plural`, `?context`) or `?pluralrule` data metadata
  are refused, not flattened. All columns must have valid CSV structure
  and matching widths even when not selected.
- The table permits at most 128 columns including the key and comments,
  and 20,000 data records. A header-only table is valid. Each row requires
  a nonblank key, exact and case-sensitive; duplicates are errors, with
  no trimming or Unicode normalization of identity.
- Each blank or whitespace-only base cell is one local finding, and
  every blank or whitespace-only selected target cell is a separate
  finding, even if the base is blank. Because this table shares one key
  column, these are **not** missing/extra key reports. Each selected
  target's count excludes the base finding. There is no fallback
  simulation. Opt-in `--placeholders named|printf` uses the existing
  narrow grammar for two nonblank values in the same row. Blank,
  unsupported and disabled comparisons are counted separately, not
  considered successes. A checked comparison can still mismatch;
  none of these checks proves runtime localization or formatting.
- The default text report and opt-in JSON report are **count-only**,
  with explicit selected locale labels. Add `--details` for logical CSV
  record number (`row`, header is row 1), `locale` and `code` only.
  A quoted multiline field remains one logical record, so this is not
  a physical text-line number. A key may itself be source copy in
  Godot; neither keys, values, placeholder signatures, comment copy
  nor file paths appear, even in details. Select non-sensitive locale
  labels. At most 100,000 complete detail records are permitted; if
  exceeded, the command still validates all records, then exits 2
  without a report. Rerun count-only or select fewer target locales.
  No CSV output or formula evaluation is performed.
- Valid input exits 0 when no local findings are recorded or 1 otherwise.
  Invalid arguments, selection, input or exceeded details bound exit 2
  atomically. No input write, directory discovery, network, Godot
  importer/project settings, locale fallback or runtime verification.

The separate JSON contract is `godot_csv_schema_version: 1`,
`status`, `base_locale`, `placeholder_mode`, `data_rows`,
`locale_columns`, `comment_columns`, `target_count`,
`finding_records`, and `finding_counts` for `blank_base_cell`,
`blank_target_cell` and `placeholder_mismatch`, including zeros.
`placeholder_coverage` partitions `comparisons` (data rows × selected
targets) into `checked`, `skipped_blank`, `skipped_unsupported` and
`not_checked_disabled`. `targets` contains rows in sorted exact-label
order with per-target finding counts (blank target and mismatch only)
and the same coverage partition. Optional `findings` rows are ordered by
logical row number, base finding first, then the selected target labels
in sorted order. Count-only and detailed reports have the same counts
when details fit the bound.

Existing file-pair `check`, `check-many`, `check-manifest` and Android
plural/mixed modes retain their separate format contracts.

### Gettext singular POT to PO preflight

Game and app teams often keep a source message template and one translated
PO file per language. The [GNU gettext PO format](https://www.gnu.org/software/gettext/manual/gettext.pdf#page=27)
describes separate message identities and optional contexts; the
[Godot 4.5 gettext workflow](https://docs.godotengine.org/en/4.5/tutorials/i18n/localization_using_gettext.html)
also uses POT/PO files and notes that fuzzy translations require review.
This separate command handles only the documented **singular** subset.

```sh
python -B -m l10n_doctor check-gettext --template examples/gettext/messages.pot --translation examples/gettext/ko.po --placeholders printf --output json
```

The synthetic arcade game draft exits 1: one missing entry, one extra
entry, one blank translation, one fuzzy entry and one supported
placeholder mismatch. The corrected PO exits 0:

```sh
python -B -m l10n_doctor check-gettext --template examples/gettext/messages.pot --translation examples/gettext/ko-fixed.po --placeholders printf
```

The two identical `Start` source strings in different contexts are
separate messages. The tool requires both explicit files, does not infer
the locale or read project files, and never writes a translation.

Supported source subset:

- Each explicit trusted regular file is at most 4 MiB, BOM-free UTF-8,
  with LF or CRLF line endings and no NUL/bare CR characters. Directives
  are `msgid` then `msgstr`, optionally preceded by `msgctxt`, with one
  double-quoted fragment on the directive line and optional immediately
  following double-quoted continuation lines. Fragments concatenate
  exactly. Only the escapes `\"`, `\\`, `\n`, `\r`, `\t` are supported;
  unsupported escapes, unescaped ASCII controls inside strings,
  repeated/out-of-order fields and trailing characters are refused.
  No arbitrary code parsing or evaluation takes place.
- One current identity is the exact pair (optional context, source
  message). Absent context and explicit empty context are distinct,
  as documented in [GNU gettext contexts](https://www.gnu.org/software/gettext/manual/gettext.pdf#page=32).
  Identities are case-sensitive and not normalized; duplicates fail.
  Each file permits at most 20,000 current non-header entries.
  A complete entry may be followed by another without a blank line.
- The empty `msgid` is reserved for an **optional first header** with
  no context. This local reader excludes header metadata from counts.
  If the header includes a Content-Type field, it must be a single
  ordinary `text/plain; charset=UTF-8` declaration (case-insensitive;
  quoted charset accepted). A template may also declare `CHARSET`
  as its placeholder. It is not a general metadata or MIME validator;
  other header fields remain opaque. A header-only file is a valid
  empty local catalog; an empty/comment-only file is refused.
  Header absence is not a gettext/Godot importer validity verdict.
- A current template message must have an empty `msgstr` and no
  fuzzy flag; a fuzzy first header is allowed but excluded. Ordinary
  translator comments and `#.`, `#:`, `#|` comments are opaque metadata.
  Flag lines `#,` accept distinct `fuzzy`, `no-wrap` and ordinary
  lowercase ASCII names ending in `-format`; only `fuzzy` is interpreted.
  Unknown markers/flags, obsolete `#~` entries, plural `msgid_plural`
  or indexed `msgstr[...]` entries, domain directives, binary MO
  and other unsupported syntax invalidate the entire input, never
  silently flatten or drop entries. This is not a complete GNU PO
  parser, `msgfmt`/compiler or Godot runtime/import validator.

Local findings and reports:

- Find missing/extra exact message identities against the template.
  Every present current blank/whitespace-only translation and every
  current fuzzy translation is a separate local finding, even if the
  entry is extra or both conditions apply. Missing entries do not
  create invented translation findings. Header metadata is excluded.
- Optional `--placeholders named|printf` uses the existing narrow
  signature grammar on shared nonblank, nonfuzzy current messages.
  Fuzzy entries are skipped even when nonblank; if both fuzzy and
  blank, coverage counts the comparison once as fuzzy skipped.
  Blank, unsupported and disabled comparisons are distinct; a
  checked comparison may still mismatch, and none proves runtime
  correctness. Compiler format flags are not interpreted as a
  formatting-language selection.
- Default text and optional JSON are count-only. Source messages
  and contexts can themselves be application text, so **even details**
  omit msgid/msgctxt/msgstr, comments, header metadata, paths and
  placeholder signatures. Add `--details` for a code and the logical
  template/translation entry ordinals (header counts as entry 1 if
  present; not physical source-line numbers). A missing/extra side
  uses null. Rows follow template entry order, followed by extra
  entries in translation order; blank precedes fuzzy on one entry.
- Valid comparison exits 0 with no local findings or 1 with findings.
  Either invalid argument or unsupported/invalid file exits 2 with
  no partial report. No network, locale inference, file discovery,
  translation generation, writing, compiler or Godot project access.

The separate JSON contract has `gettext_schema_version: 1`,
`status`, `placeholder_mode`, `template_entries`, `translation_entries`,
`context_entries` (per-side count of explicit contexts including empty),
`header_present` (per-side boolean), `finding_records`, and fixed
`finding_counts` for `missing_entry`, `extra_entry`, `blank_translation`,
`fuzzy_translation`, and `placeholder_mismatch`, including zeros.
`placeholder_coverage` partitions `shared_entries` into `checked`,
`skipped_fuzzy`, `skipped_blank`, `skipped_unsupported` and
`not_checked_disabled`. Optional `findings` rows consist only of
`code`, `template_entry` and `translation_entry`. Counts do not change
when details are requested.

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

- `--format json` expects a UTF-8 JSON object without a BOM, with unique
  nonempty string keys and string values. Empty objects and empty values
  are allowed. Nested objects, arrays, unpaired Unicode surrogates,
  duplicate keys and nonstring values are invalid.
- `--format android` expects UTF-8 XML 1.0 without a BOM. Only the
  simple string-only subset below is supported; it is not all Android XML.
- `--format apple` expects BOM-free UTF-8 quoted key/value pairs in the
  plain-text `.strings` subset below; no compiled resource formats.
- Each input is limited to 4 MiB. Only explicit regular files (or explicit
  symlinks to regular files) in trusted, stationary directories are supported.
  This is not a filesystem sandbox or protection against concurrent path races.
- Apple property-list strings files, String Catalogs (`.xcstrings`),
  `.stringsdict`, nested/ICU message objects, Unity CSV and other formats
  are not parsed by the file-pair or batch modes. Select the resource format explicitly for **both** inputs;
  there is no extension detection or cross-format comparison command.
- No resource values are sent anywhere or changed. Findings include exact key
  identifiers and, when applicable, supported placeholder labels; keep reports
  private if these identifiers themselves are sensitive. The `-B` option also
  avoids ordinary Python import-cache writes.

#### Supported Android subset

- One unnamespaced `<resources>` root without attributes, containing only
  direct `<string name="...">plain text</string>` children (empty/self-closing
  strings and an empty root are valid). No other attributes are supported,
  including `translatable` or `formatted`. The conservative name grammar is
  an ASCII letter or underscore followed by up to 255 ASCII letters,
  digits or underscores; duplicate names are invalid. Names compare exactly.
- Ordinary XML character data is decoded, including XML predefined and
  numeric character references when the decoded value is in the supported
  subset. XML whitespace between strings and comments outside strings
  are allowed. Text outside a string, comments within strings, namespaces,
  CDATA, processing instructions, nested/styled XML, plurals, arrays, and
  other resource elements cause the entire input to fail.
- DTDs and declared entities are rejected before expansion; no external
  entity lookup or network fetch is performed. An XML declaration, if
  supplied, must be version 1.0 and may declare UTF-8. Literal NUL bytes
  (including BOM-less UTF-16/32 encodings) and invalid XML character
  references are rejected rather than decoded as another encoding.
- To avoid guessing Android's post-XML interpretation, this subset refuses
  text containing a backslash, apostrophe or double quote, or beginning
  (after whitespace) with `@` or `?`. This includes XML character references
  that decode to such excluded text. Android-specific escapes, quotes and
  resource references need separate handling rather than a partial result.
- Comparison uses XML-decoded text, with normal XML line-ending handling,
  not compiled resources. No Android whitespace collapse, resource-reference
  resolution, locale fallback, Gradle, AAPT, or runtime formatter is run.
  Missing keys describe the explicit file pair, not whether Android would
  fall back to a default. Any unsupported XML/input above exits 2 with
  stderr only, not a partial comparison.

See the official [Android string resource guide](https://developer.android.com/guide/topics/resources/string-resource)
and [localization guide](https://developer.android.com/guide/topics/resources/localization)
for the broader platform behavior. The supported subset here is deliberately
smaller: platform escaping and multi-resource XML are not implemented.
Use the separate `check-plurals` command above for supported plain-text
plural groups in explicit plural-only files.

#### Supported Apple subset

This intentionally narrow reader follows the quoted source-file style in
Apple's [String Resources guide](https://developer.apple.com/library/archive/documentation/Cocoa/Conceptual/LoadingResources/Strings/Strings.html).
It does not implement the general OpenStep property-list grammar or
Apple's complete runtime/resource handling.

- BOM-free UTF-8 only. Each entry is a double-quoted nonempty key, an
  equals sign, a double-quoted value, and a semicolon. Empty catalogs
  (including comment-only files) and empty values are allowed. Punctuation
  inside a quoted string is literal; comments are not parsed inside strings.
- Space, tab, CR, LF and non-nesting `/* ... */` comments are allowed
  between tokens. Unterminated comments, line comments (`//` outside
  strings), unquoted or single-quoted tokens, implicit values such as
  `"key";`, missing separators, lists, dictionaries, and XML or binary
  property lists are refused.
- Inside a quoted token, supported escapes are `\"`, `\\`, `\n`, `\r`,
  `\t`, and uppercase `\U` followed by exactly four ASCII hex digits.
  Each Unicode escape consumes four digits as a UTF-16 code unit (any
  following digit is ordinary text). An adjacent escaped high/low surrogate
  pair becomes its Unicode scalar; an unpaired surrogate is invalid.
  Literal Unicode text is supported. All other escapes, raw line breaks,
  raw tab/control characters inside strings, raw Unicode line/paragraph
  separators inside strings, and decoded C0/C1 controls other than CR, LF
  and tab are refused. NUL or other disallowed control characters are
  refused even in comments. No UTF-16/32, BOM, or automatic encoding guesses.
- Keys compare **after** escape decoding, with no trimming, case folding
  or Unicode normalization. Two distinct source spellings of the same
  decoded key are duplicates and invalidate the whole file. Invalid or
  unsupported syntax produces exit 2 and no partial report.
- No resource-table merging, bundle discovery, locale fallback, Xcode
  compilation, String Catalog extraction, or runtime formatter is run.
  Apple's `%@`, positional object arguments such as `%1$@`, and other
  unsupported format specifiers are skipped under the existing `printf`
  policy. Use `--show-placeholder-coverage` (count-only in batch) to
  identify such unverified comparisons, and validate with the actual app.

The format is selected explicitly, not inferred from filename extension.
As with JSON/Android, the reader accepts trusted explicit regular files
or explicit symlinks to regular files, with the 4 MiB per-file bound.
Apple's broader parser can accept other syntax; refusal here means outside
the Doctor's subset, not necessarily invalid for Xcode.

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

### Show placeholder coverage

Use the opt-in `--show-placeholder-coverage` flag to see whether each shared
key actually reached the selected placeholder comparison:

```sh
python -B -m l10n_doctor check --format json --base examples/en.json --target examples/ko.json --placeholders named --show-placeholder-coverage --output json
```

The example still exits 1 with the original four findings. Only when this
flag is present, JSON adds the following `placeholder_coverage` object to
the original report (schema version stays 1):

```json
{
  "mode": "named",
  "shared_keys": 3,
  "checked_keys": ["game.start", "game.welcome"],
  "skipped_unsupported": [],
  "skipped_empty_translation_keys": ["game.pause"],
  "not_checked_disabled_keys": []
}
```

The four arrays partition every key present in **both** catalogs, sorted by
exact Unicode key within each group. Keys missing from either catalog are
outside coverage and still appear as their original findings.

- `checked_keys`: both values were supported under the selected mode and their
  signatures were compared, including mismatches and empty signatures.
  An intentionally blank base or two blank values can reach this comparison;
  even a key without placeholders can be checked.
- `skipped_unsupported`: at least one value used unsupported syntax under the
  selected mode. Each row records only `key`, `base_unsupported` and
  `target_unsupported` (booleans), so users know where to review. Neither
  value's text or partial token signature is reported for a skipped key.
- `skipped_empty_translation_keys`: the existing empty-translation finding
  takes precedence, so no placeholder comparison runs for this key.
- `not_checked_disabled_keys`: for `--placeholders none`, every remaining
  shared key is listed here. No lexer runs and no unsupported syntax is inferred.

Text output appends a summary and escaped key labels for the same groups.
The flag changes neither finding codes, status nor exit status; an unsupported
key can coexist with a clean report (exit 0). This is a diagnostic about the
**selected narrow grammar**, not validation of another formatter, message
syntax, translation, or runtime behavior. For example, the named mode does
not interpret percent directives. Without the flag, JSON and text report
content remains unchanged. As the flag reveals shared keys that a normal
report may omit, use only local/private reports if identifiers are sensitive.

The same option applies to supported Android string resources:

```sh
python -B -m l10n_doctor check --format android --base examples/android/values/strings.xml --target examples/android/values-ko/strings.xml --placeholders printf --show-placeholder-coverage --output json
```

This example reports three shared keys: `game_welcome` and `menu_play`
are compared; `game_pause` has the existing empty-translation finding.
The option describes signatures in the XML-decoded values of a **valid**
input pair. Unsupported XML structure or encoding still exits 2 without
a report; only an unsupported placeholder dialect inside a supported
resource value is recorded as a skipped key.

## Summarize multiple explicit targets

Compare one base with several known locale catalogs when preparing a
localization release. The opt-in `check-many` command produces a compact
count-only report instead of repeating every resource key across large
translations:

```sh
python -B -m l10n_doctor check-many --format json --base examples/en.json --target ko-before examples/ko.json --target ko-after examples/ko-fixed.json --placeholders named --output json
```

The synthetic example exits 1: one target has four findings, the other is
clean. Omit `--output json` for text with one summary line per target.
Repeat `--target LABEL PATH` for **1–64** explicit target comparisons;
each label must have 1–64 ASCII letters, digits, hyphens or underscores,
start with a letter or digit, and be unique ignoring ASCII case. Labels are
chosen by you, not inferred from files, paths or runtime locale eligibility.
Labels retain their exact spelling and results sort by label, regardless of
argument order. To supply a dash-leading filename, use its relative form
such as `./-draft.json` or an absolute path.

All catalogs use the same explicit `--format json`, `--format android` or
`--format apple` and the respective format-specific subset and 4 MiB
per-file limit. The base is loaded once as a reference; each explicitly supplied target is processed
separately, even if different labels refer to the same file. No folders are
discovered or changed. Single-value options cannot be repeated. An invalid
argument or any unreadable/unsupported catalog invalidates the entire batch:
exit 2 with only safe diagnostics on stderr and no partial report. Valid
inputs exit 0 if all comparisons have no findings, or 1 if any has findings.

The same conservative `--placeholders none|named|printf` policy applies
(default `none`), with the same findings and shared-key coverage decisions
as an individual `check`. Coverage **counts** are always included in a
batch, not the key lists or individual signatures. Each comparison's
`shared_keys` is partitioned into `checked`, `skipped_unsupported`,
`skipped_empty_translation`, and `not_checked_disabled`. Checked includes
supported comparisons even if they found a mismatch or both signatures are
empty; skipped or disabled are not passes. A clean exit under the local
checks is not runtime validation.

The batch JSON contract is separate from the individual check's unchanged
schema:

- `batch_schema_version: 1`, `status`, `format`, `placeholder_mode`,
  `base_keys`, `target_count`.
- `summary`: `clean_targets`, `finding_targets`, `target_keys` (sum over
  targets), `finding_records`, `finding_counts` (all four existing codes,
  including zero counts), and `placeholder_coverage` (the five count
  fields above).
- `targets`: sorted rows with `label`, `status`, `target_keys`,
  `finding_records`, `finding_counts`, and `placeholder_coverage` for each
  comparison.

All summary findings and coverage counts are **sums over comparisons**,
not a deduplicated count of project resource keys. The report contains your
explicit labels and numeric counts, not resource keys, translation text,
placeholder signatures or catalog paths. Choose labels appropriate for a
shared report. For actual keys or supported placeholder differences, rerun
the relevant pair with `check` (optionally
`--show-placeholder-coverage`) and handle that detailed report privately.

### Offline HTML batch report

For a human release review, use the optional `html` output on either
`check-many` or `check-manifest`. It is the existing compact batch report
rendered as a self-contained HTML document; it has the same findings,
coverage counts, label order, and exit status as text or JSON.

```sh
python -B -m l10n_doctor check-many --format json --base examples/en.json --target ko-before examples/ko.json --target ko-after examples/ko-fixed.json --placeholders named --output html > ../l10n-batch-report.html
python -B -m l10n_doctor check-manifest examples/android/check-manifest.json --output html > ../l10n-android-report.html
python -B -m l10n_doctor check-manifest examples/apple/check-manifest.json --output html > ../l10n-apple-report.html
```

Open the resulting document in a browser. The overview shows the configured
format and placeholder mode, base size, target counts and finding totals.
Each target card shows the same count-only finding and coverage categories
as JSON. All three explicit resource formats use the same count-only
layout; Apple's unsupported object placeholders (such as `%@`) still count
as skipped under the existing `printf` mode. Section links and a target index
support keyboard navigation;
the index starts collapsed for more than eight targets. Responsive layout,
light/dark appearance, and print styling are included. No script, external
asset, network request, or hidden catalog discovery is needed. Explicit
labels are shown, but no catalog paths, resource keys, translation text or
placeholder signatures. Choose non-sensitive labels before sharing. The
same coverage limitations apply; checked is not a correctness verdict.

The command writes to stdout only. The shell redirection in these examples
is the caller's choice; keep reports outside catalog inputs. Exit 1 means
the valid report contains findings; exit 2 means invalid input or output
failure and invalid input never produces a partial HTML report. Text
remains the default; JSON is unchanged and remains the machine-readable
contract. Detailed single-pair `check` continues to support text and JSON
only.

## Reuse a release manifest in CI

For repeatable multi-locale checks, keep the exact comparison inputs in a
local JSON file instead of rebuilding long command lines on each release.
For example, an app or game repository can put `translation-check.json`
at its root, next to a `locale` directory:

```json
{
  "schema_version": 1,
  "format": "json",
  "base": "locale/en.json",
  "targets": [
    {"label": "ko-KR", "path": "locale/ko.json"},
    {"label": "ja-JP", "path": "locale/ja.json"}
  ],
  "placeholders": "named"
}
```

Run `python -B -m l10n_doctor check-manifest translation-check.json --output json`
from an available tool checkout/import location. Actual synthetic examples
in this repository use JSON, Android and Apple source catalogs:

```sh
python -B -m l10n_doctor check-manifest examples/check-manifest.json --output json
python -B -m l10n_doctor check-manifest examples/android/check-manifest.json
python -B -m l10n_doctor check-manifest examples/apple/check-manifest.json --output json
```

All three examples exit 1 (one clean target, one target with four findings).
The report is exactly the corresponding `check-many` text, JSON or
opt-in HTML report. The same count-only fields, labels, placeholder modes
and exit statuses apply; omit the output option for text. The reference
catalog is read once;
each explicitly listed target is a separate comparison. Invalid manifest,
path or catalog (even a late target) exits 2 with a safe diagnostic on
stderr and no partial report. Paths, resource keys, values and signatures
are omitted; explicit valid target labels are report metadata.

The manifest is one explicit plain regular UTF-8 JSON file without a BOM,
at most 128 KiB. The manifest leaf cannot be a symlink or reparse point.
The exact top-level fields are `schema_version` (integer 1), `format`
(`json`, `android` or `apple`), `base` (path), `targets` (1–64 objects with exactly
`label` and `path`), and optional `placeholders` (`none` by default, `named`
or `printf`). Duplicate keys, duplicate labels ignoring ASCII case,
unknown fields, unsupported values and malformed JSON are errors. Labels
use the same restrictions as `check-many`.

All catalog paths are **relative to the containing directory of the
manifest**, not the current working directory. Use forward slashes and
ordinary nonempty path components, with at most 1,024 characters per path.
Unicode names and internal spaces are supported. Absolute paths, drive or
backslash paths, dot/parent or empty components, control/format characters,
Windows device names, trailing dots/spaces, and reserved filename
characters (`: * ? " < > |`) are rejected for portability. Put the manifest
at a common ancestor of the intended catalogs. Each explicit catalog path
must resolve inside that directory; a link resolving outside is refused.
Existing catalog format restrictions and 4 MiB per-file limits still apply.
No folders are discovered, and no file is written or uploaded. This is
for a trusted, stationary local project, **not a race-proof sandbox** or
an authorization boundary for untrusted manifests.

### Example GitHub Actions gate

If your repository already contains a reviewed copy of the tool at
`tools/l10n-doctor` (for example, vendor the `l10n_doctor/` package from a
specific reviewed commit), the following small workflow checks the same
manifest every time. The process has no install-time dependencies and
needs no credentials; the only checkout is the current repository, with
credential persistence disabled. Review the vendored source and manifest
before using them. Do not use secrets or privileged self-hosted runners
for untrusted code; do not switch this example to `pull_request_target`.
The compact report goes to the job log; no artifact is uploaded by this
workflow. The command exits 1 on findings or 2 on invalid input, so both
make the gate fail visibly.

```yaml
name: Localization gate
on: [pull_request, push]
permissions:
  contents: read
jobs:
  localization:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - uses: actions/setup-python@83679a892e2d95755f2dac6acb0bfd1e9ac5d548
        with:
          python-version: '3.12'
      - name: Check explicit localization release scope
        env:
          PYTHONPATH: tools/l10n-doctor
        run: python -B -m l10n_doctor check-manifest translation-check.json --output json
```

If a maintainer or CI needs details for one failing locale, run the
corresponding explicit `check` separately and keep the detailed report
private. Do not treat exit 0 as runtime localization verification.

For an existing translation backlog, [compare two explicit Git commits](docs/FIRST_RELEASE_REVIEW.md#5-compare-two-known-git-commits)
with the optional new-or-changed gate instead of treating every existing
finding as a new regression.

## Compare two release snapshots

A project may already have translation findings while a team fixes them.
A plain before/after count can hide a new missing key when a different
missing key is fixed. Compare one explicit language pair from each of two
snapshots with the same local checks:

```sh
python -B -m l10n_doctor compare-release --format json --before-base examples/release/before-en.json --before-target examples/release/before-ko.json --after-base examples/release/after-en.json --after-target examples/release/after-ko.json --placeholders named --fail-on new-or-changed --output json
```

The synthetic game has **three before and three after findings**, but
two resolved, two new and one retained. The retained placeholder mismatch's
normalized signatures changed. This example exits 1 under either gate;
the `new-or-changed` gate counts the two new findings plus that changed
retained mismatch, not just a difference in total count.

Select four explicit trusted stationary local files in the same format
(`json`, `android` or `apple`, using the exact existing flat-catalog
subsets and the 4 MiB per-file limit). Relative paths use the caller's
working directory. The four roles may intentionally point to the same
file; each role is read once. The caller, not the tool, chooses matching
language pairs and selects the same placeholder mode for both snapshots.
No Git checkout, revision selection, locale inference, file discovery,
writes or network connections are performed. Do not pass plural/mixed
Android XML, Godot CSV or gettext files to this command.

Choose the gate deliberately:

| `--fail-on` | Exit 1 when |
| --- | --- |
| `after` (default) | Any after finding exists, including retained findings |
| `new-or-changed` | A finding identity is new, or a retained supported mismatch's normalized signature pair changed |

Use the default for a clean-catalog release gate. The explicitly opted-in
incremental gate can exit 0 while the after snapshot still has findings;
always examine `after` as well as `gate`. A finding identity is its
exact case-sensitive, unnormalized key and existing finding code. A
different code at the same key is one resolved and one new identity.
A renamed key is not inferred to be the same key. A retained finding
does not establish the translation is unchanged. A changed retained
placeholder mismatch means the normalized base or target signature pair
differs; it does **not** mean worsening, severity or changed raw prose.

Count-only text (default), JSON and HTML reports always show before/after
finding totals and placeholder coverage. The separate `release_schema_version: 1`
JSON contract has `status` equal to after status (not gate status),
`format`, `placeholder_mode`, and `before` and `after` sections with
status, base/target key counts, finding counts and the five existing
batch coverage counts. Under `changes`, `new`, `resolved` and
`retained` each have `finding_records` and four fixed `finding_counts`
codes (including zeroes). `changed_retained_mismatch` and
`unchanged_retained` partition retained findings. The `gate` object
has `fail_on`, its own status, finding record total and counts by code.
The exit code follows the gate.

The separate `previously_checked` object partitions formerly checked
keys into still checked, now skipped for unsupported syntax, now skipped
due to the existing blank-translation finding, or no longer shared.
These transitions are **not** additional gate findings; examine them
even if the gate is clean. For example, a changed placeholder expression
can become unsupported and therefore stop being checked. Shared,
checked, disabled and skipped counts describe the existing narrow
comparison, not actual translation quality, runtime formatting,
completeness or proof that a release is safe.

No resource keys, original copy, signatures or file paths are emitted
in any report format; there is no detail option. Use aggregate sharing
when authorized, and rerun the existing explicit `check` privately if
actual keys/signatures are required. An invalid argument or any invalid
catalog, including the last role, exits 2 with a safe diagnostic and
no partial report. These reports assess only the four selected files;
keep source files unmodified and verify the complete app separately.

### Visual release review

For a designer, localization reviewer or QA teammate who needs the same
before/after counts in a readable review document, choose HTML explicitly:

```sh
python -B -m l10n_doctor compare-release --format json --before-base examples/release/before-en.json --before-target examples/release/before-ko.json --after-base examples/release/after-en.json --after-target examples/release/after-ko.json --placeholders named --fail-on new-or-changed --output html > ../l10n-release-report.html
```

Open the locally redirected HTML in a browser. The example still exits 1;
saving or viewing the report does not change the selected gate. The
report separates the after status and selected gate at the top, compares
finding counts by code, shows new/resolved/retained identities and retained
mismatch changes, and displays shared placeholder coverage and previously
checked transitions separately. Equal totals may hide different
identities. A gate with no findings can still have after findings;
coverage transitions do not become extra gate findings.

HTML contains the same scalar counts as JSON, not a new validation rule.
It is self-contained, responsive, dark-mode and print friendly, with
keyboard-accessible section navigation and semantic comparison tables.
No JavaScript, external fonts, network requests, original resource keys,
translation copy, placeholder signatures or file paths are included.
Only stdout is written by the CLI; shell redirection in the example is
an explicit separate action. Invalid input still exits 2 without a report.
Default text, JSON and the existing batch HTML contracts remain unchanged.

## Build a portable single-file CLI locally

If your app/game repository is separate from the source checkout, you can
build a local source-only Python archive rather than copy the package
directory or set `PYTHONPATH`. See the [complete external-project release
walkthrough](docs/FIRST_RELEASE_REVIEW.md), or from a reviewed L10n Doctor
checkout:

```sh
python -B scripts/build_zipapp.py --output ../l10n-doctor.pyz
python -B ../l10n-doctor.pyz check --format json --base examples/en.json --target examples/ko-fixed.json --placeholders named --output json
```

The second command exits 0 with the existing clean pair JSON report.
Move or copy that one archive into your project's tools directory, and
invoke it from the app repository (for example):

```sh
python -B tools/l10n-doctor.pyz check-manifest translation-check.json --output json
```

It supports the same explicit commands, arguments, outputs, exit codes and
relative path rules as `python -B -m l10n_doctor`, including Apple,
Android plural-only and mixed-resource checks, Godot CSV, singular gettext,
release comparison, and offline HTML batch reports. A manifest still resolves its declared paths beside itself;
direct catalog paths still resolve from the caller's working directory.
See the [Python zip application format](https://docs.python.org/3.9/library/zipapp.html).
The archive is Python source, **not** a standalone native executable:
a suitable Python 3.9+ interpreter is required. Run it with Python as
shown, not by relying on shell execution or a shebang. No package
installation, interpreter bundle, dependency downloads, network or
credentials are involved.

Build behavior and limits:

- Only one explicit new `--output` path is accepted. The basename is
  a portable ASCII name starting with a letter or digit, using letters,
  digits, dash, underscore or dots before the lowercase `.pyz` extension
  (1–96 characters in the stem, excluding reserved device names).
  The existing parent directory must be ordinary, not a direct link or
  reparse point. Choose a new filename; no existing file, directory or
  dangling link is replaced. The builder creates the complete temporary
  file in that directory and publishes it with an exclusive hardlink.
  **The output filesystem must support hardlinks.** If it does not,
  the build refuses rather than fall back to a replacing rename or a
  partly written final file. This is not a crash-durability guarantee.
- The source location is the directory containing the builder's
  `scripts/` parent, not the caller's cwd. An exact allowlist includes
  the current runtime package's 18 Python files, the MIT `LICENSE`
  and a fixed root `__main__.py` startup file. It does not search the
  checkout, import its package when building, or bundle examples,
  catalogs, caches, Git metadata, configuration or arbitrary other files.
  All allowlisted source leaves must be ordinary regular single-link
  files, not symlinks, reparse points or hardlinks. Each read is bounded
  to 1 MiB, all allowlisted source bytes to 4 MiB total; the small fixed
  bootstrap and ZIP headers are additional.
- ZIP member names and ordering, timestamps, metadata and compression
  method are fixed. Identical trusted source **bytes** produce identical
  archive bytes across builds (including file mtime changes). Source
  checkouts that transform line endings are different bytes. Review and
  retain the source commit when sharing a built archive; this builder
  does not validate arbitrary Python code, provide a signature or
  publish a release or install anything.
- The builder exits 0 on successful creation, or 2 with a concise
  diagnostic on failure. It does not write to source files. Use trusted,
  stationary source and destination directories; this is not a sandbox
  for a concurrently changing or hostile filesystem. The application
  inside preserves the normal read-only catalog and report contracts.

## CI and automation

Run the command as a build-project preflight. It works offline; don't pass
shell-generated or untrusted paths without the normal project review.

Example from an already available source checkout:

```sh
python -B -m l10n_doctor check --format json --base examples/en.json --target examples/ko-fixed.json --placeholders named --output json
```

| Exit status | Meaning |
| --- | --- |
| 0 | No findings under the selected gate (compare-release may opt into new/changed only) |
| 1 | At least one finding under the selected gate; CI can fail intentionally |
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
Input validation errors exit 2 with only diagnostics on stderr. The
opt-in coverage field described above is absent unless explicitly requested;
it never appears in a failed input report.

## AI agents

[skills/l10n-doctor/SKILL.md](skills/l10n-doctor/SKILL.md) provides a
project-local skill for invoking the command, interpreting findings instead
of inventing translations, requesting explicit approval before mutation and
re-running the exact input pair. Adapt it to your agent's skill loader;
no external account or model is required by the tool.

## 한국어 안내

[원본 형식별 검사 선택 및 미지원 입력 대응 안내](docs/choose-local-check.md#한국어-요약)

인디 앱·게임에서 UI 문자열을 추가·수정할 때 기준 언어와 번역 언어의
키가 달라지거나, 번역이 비어 있거나, `{player}` 같은 변수 토큰이
사라지는 실수를 배포 전 확인하는 오프라인 도구입니다.

위 예제를 실제 실행하면 누락·추가·빈 번역·플레이스홀더 불일치 4건을
발견합니다. 수정된 `ko-fixed.json`으로 재실행하면 0건입니다.
원본 파일은 수정하지 않습니다.

**[별도 게임 프로젝트에서 첫 출시 번역 검수](docs/FIRST_RELEASE_REVIEW.md)**:
검토한 소스에서 `.pyz` 한 파일을 만들고 가상 게임의 이전·이후 JSON을
비교합니다. 전체 3건→3건이어도 신규 2건과 기존 불일치의 서명 변경을
찾아내며, 수정된 번역으로 재검사하면 0건입니다. HTML 보고서는 실제
가상 비교 결과이며, 파일 경로·키·번역문을 포함하지 않습니다.

- 평면 JSON 문자열 맵과 `--format android`의 제한된 XML 단순 문자열
  부분집합을 지원합니다. Android 파일은 속성 없는 `<resources>` 아래
  name만 있는 직접 `<string>` 항목만 허용합니다. 배열·복수형·스타일
  태그·추가 속성·DTD/엔티티 선언·Android 이스케이프/인용/참조는
  파일 전체를 거부합니다. XML 복호화 후의 문자만 비교하며 AAPT,
  리소스 병합·기본 언어 폴백, Android 또는 ICU 런타임 검증 도구가
  아닙니다.
- `check-plurals`는 별도 명시적 복수형 전용 XML 파일을 검사합니다.
  존재하는 그룹의 `other` 항목 및 개발자가 지정한 각 파일의 로컬 필수
  수량을 검사하며, 언어별 수량 목록이 같은지 강제하지 않습니다. 기본은
  숫자 집계만, `--details`를 추가하면 그룹 ID·수량만 표시합니다.
  명시적 `printf` 검사는 같은 그룹+수량 항목끼리만 수행하며, CLDR/ICU
  규칙·Android 폴백·AAPT·런타임을 검증하지 않습니다.
- `check-android-mixed`는 하나의 Android XML 파일 안에 있는 단순
  문자열과 복수형을 파일 분리 없이 함께 검사합니다. 타입과 이름을
  별개로 비교해 `R.string.coins`와 `R.plurals.coins`를 혼동하지
  않습니다. 기본 집계는 타입별 숫자와 전체 발견 건수만 출력하며,
  `--details`는 타입·이름·수량·코드만 표시합니다. 다른 리소스
  타입이나 미지원 구문이 포함되면 전체를 거부합니다.
- `--format apple`은 BOM 없는 UTF-8의 큰따옴표 키·값, 세미콜론,
  C 스타일 블록 주석 및 문서에 명시한 제한된 이스케이프만 지원합니다.
  iOS/macOS `Localizable.strings` 소스 파일의 비교용이며, plist·
  `.xcstrings`·`.stringsdict`·UTF-16 파일과 Xcode 런타임은 지원하지
  않습니다. Apple `%@` 형식은 기존 printf 검사에서 미지원으로
  표시되므로 실제 앱에서 별도 검증해야 합니다.
- 별도 앱 저장소에서는 검토한 소스에서
  `python -B scripts/build_zipapp.py --output ../l10n-doctor.pyz`로
  하나의 로컬 실행 파일을 만들 수 있습니다. Python 3.9 이상에서
  `python -B l10n-doctor.pyz` 뒤에 기존 명령을 그대로 사용합니다.
  외부 설치나 의존성이 없고, 입력 카탈로그·캐시·Git 메타데이터는
  포함하지 않습니다. 새 출력 파일만 만들며 원본은 변경하지 않습니다.
  출력 파일시스템은 하드링크를 지원해야 합니다.
- Godot 게임의 다국어 CSV는 `check-godot-csv --file translations.csv
  --base-locale en --target-locale ko --target-locale ja`처럼 명시한
  하나의 파일과 언어 열만 검사합니다. 빈 기준·번역 셀, 지원되는
  플레이스홀더 차이를 세며, `--details`는 논리 CSV 행 번호(헤더=1),
  언어 열 및 코드만 표시합니다. 키 자체가 원문일 수 있으므로 어떤
  출력에도 키·번역문·경로·서명을 포함하지 않습니다. 복수형/context
  CSV, 다른 구분자 및 미지원 구조는 전체를 거부하고 Godot 런타임
  검증을 주장하지 않습니다.
- GNU gettext의 단순 단수형 POT·PO는
  `check-gettext --template messages.pot --translation ko.po`로
  검사합니다. 문맥이 있는 동일 문장도 각각 별도 메시지로 구분하며,
  누락·추가·빈 번역·fuzzy 검토 필요 상태를 집계합니다.
  `--details`는 논리 항목 순번과 코드만 표시하고 원문·문맥·경로는
  출력하지 않습니다. 복수형·obsolete·MO 등 미지원 구문은 전체를
  거부하며 GNU/Godot 컴파일이나 런타임 검증 도구가 아닙니다.
- 플레이스홀더 검사는 기본적으로 꺼져 있습니다. 프로젝트 문법에 맞춰
  `named` 또는 `printf`를 선택하고, 미지원 문법은 해당 키의
  플레이스홀더 검사에서 생략되는 점에 유의하세요.
- 여러 명시적 번역 파일은
  `check-many --format json --base BASE.json --target ko-KR KO.json --target ja-JP JA.json`처럼
  비교할 수 있습니다. 각 대상의 숫자 집계만 출력하며 파일 경로·키·
  번역문은 노출하지 않습니다. 대상은 1–64개이며 합계는 비교별 합산
  (고유 키 수 아님)입니다. 잘못된 입력 하나라도 있으면 전체 보고서 없이
  종료 코드 2입니다.
- `check-many`와 `check-manifest`의 `--output html`은 JSON·Android·Apple
  비교 결과를 같은 숫자 집계의 오프라인 HTML로 제공합니다. 대상별 카드, 키보드 탐색, 모바일·
  다크 모드·인쇄 레이아웃을 제공하며 경로·리소스 키·번역문·서명을
  노출하지 않습니다. 기존 기본 텍스트·JSON 및 종료 코드도 유지합니다.
- 반복 배포 검사는 `check-manifest translation-check.json --output json`으로
  실행할 수 있습니다. 명시한 매니페스트와 파일만 읽으며 모든 파일 경로는
  매니페스트가 있는 폴더 기준입니다. 상위/절대 경로 및 폴더 외부로 연결된
  파일은 거부합니다. 기존 배치와 동일한 숫자 집계 및 종료 코드를 사용합니다.
- `--show-placeholder-coverage` 옵션은 공통 키의 실제 검사/미지원
  문법으로 인한 생략(기준·번역 파일 구분)/빈 번역 우선/검사 비활성화
  상태를 보여줍니다. 발견 사항이나 종료 코드를 변경하지 않으며 런타임
  문법 검증을 보장하지 않습니다. 민감한 공통 키를 외부에 공유하지 마세요.
- `compare-release`는 같은 JSON·Android·Apple 형식과 검사 정책으로
  명시한 이전/이후 기준·번역 파일 네 개를 비교합니다. 총 발견 건수가
  같아도 신규·해결·유지 및 유지 서명 변경 건수를 구분합니다. 기본
  `--fail-on after`는 이후 발견 전체를 실패로 처리하고, 명시적
  `new-or-changed`는 신규 및 서명이 바뀐 유지 불일치만 실패로
  처리합니다. 게이트 0이어도 이후 발견이 남을 수 있으며, 이전에
  검사했던 키의 검사 생략 전환도 별도로 확인하세요. 원문·키·서명·
  경로는 출력하지 않습니다. `--output html`은 게이트와 이후 발견
  상태를 구분한 오프라인 비교 표, 모바일·다크 모드·인쇄 레이아웃 및
  키보드 탐색을 제공합니다. 숫자와 종료 코드의 의미는 동일합니다.
- 종료 코드 0은 선택한 게이트에서 발견 사항 없음, 1은 게이트 발견
  사항 있음, 2는 입력/인수 또는 출력 오류입니다.
- GitHub Actions 및 AI 작업에서 실제 결과에 따라 검토하되,
  누락 번역을 임의로 자동 작성하거나 원본을 변경하지 않습니다.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Please include a minimal synthetic
fixture and actual command/exit status when reporting an issue. MIT licensed.
