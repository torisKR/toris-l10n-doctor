# First release review in a separate game project

Two localization snapshots can have the same number of findings while the
actual errors are different. This walkthrough reuses a synthetic game UI
catalog and runs a reviewed, locally built single-file Python CLI **from a
different directory**. No package installation, API key, game engine or
app account is required.

Generate the count-only HTML report in step 2 to open locally in a browser.
The input and output are synthetic, not a real app, translation-quality
assessment or release authorization.

## 1. Prepare a new practice project

Git and Python 3.9+ are needed. Run the following in a trusted local parent
directory where neither new folder exists. Commands use `python3`; use
`python` with the same version on Windows or `py -3` with Python Launcher.

```sh
git clone --depth 1 https://github.com/torisKR/toris-l10n-doctor.git
mkdir l10n-game-demo
mkdir l10n-game-demo/tools
cd toris-l10n-doctor
git rev-parse HEAD
```

Review the cloned source, including the [archive builder](../scripts/build_zipapp.py),
runtime package and [MIT license](../LICENSE); keep the reviewed commit ID.
Build the archive straight into the new practice project. Copy only the
included synthetic release examples to its new `locale-review` directory.

<!-- test: build -->
```sh
python3 -B scripts/build_zipapp.py --output ../l10n-game-demo/tools/l10n-doctor.pyz
```

<!-- test: copy -->
```sh
python3 -B -c "import shutil; shutil.copytree('examples/release', '../l10n-game-demo/locale-review')"
```

Run the builder only from a reviewed trusted checkout with ordinary source
and output paths. The destination filesystem must support hardlinks, and
the builder refuses to overwrite an existing archive. The local copy
command is not a security sandbox or installer; choose real, trusted
non-link source and parent directories, and inspect a partially created
new directory if copying fails. No archive contains the example catalogs.

```sh
cd ../l10n-game-demo
```

The tool now runs in the separate practice project. You do not need the Kit
on its import path.

## 2. Catch a regression whose total stayed at three

Compare the two explicit JSON snapshots with the same named-placeholder
policy. Choose a **new** report output file. The redirection below works in
a POSIX shell; on Windows use Command Prompt for native stdout redirection
if your PowerShell version changes the encoding of redirected native output.

<!-- test: report -->
```sh
python3 -B tools/l10n-doctor.pyz compare-release --format json --before-base locale-review/before-en.json --before-target locale-review/before-ko.json --after-base locale-review/after-en.json --after-target locale-review/after-ko.json --placeholders named --fail-on new-or-changed --output html > release-review.html
```

Exit **1** is expected. Open the new `release-review.html` file locally.

| Observed count | Result |
| --- | ---: |
| Before findings | 3 |
| After findings | 3 |
| Resolved findings | 2 |
| New findings | 2 |
| Retained mismatches with changed signatures | 1 |
| New-or-changed gate findings | 3 |
| Previously checked, now unsupported | 1 |

The equal total masks a new missing key and a new blank translation; the
retained placeholder mismatch's signature also changed. One formerly
checked placeholder is now unsupported. That coverage transition is not
an extra finding or proof of a regression, but is a reason for review.
The incremental gate can pass even when the after catalog still contains
unchanged findings. Inspect both after and gate, not just the exit status.

## 3. Repair the selected translation and re-check

Release HTML is aggregate-only. For exact keys and placeholder signatures,
run the pair check privately in the same project:

<!-- test: inspect -->
```sh
python3 -B tools/l10n-doctor.pyz check --format json --base locale-review/after-en.json --target locale-review/after-ko.json --placeholders named --show-placeholder-coverage --output text
```

It exits 1 and identifies the missing `new_setting`, blank `subtitle`,
mismatched `welcome` and unsupported placeholder syntax in `hint`
(the last is coverage, not a fourth finding). The supplied
[corrected synthetic Korean catalog](../examples/release/after-ko-fixed.json)
restores the missing string and the expected `{player}` and `{n}` tokens.
It is not an automated translation or an edit of the original draft.

Verify the corrected snapshot with the full after-catalog gate:

<!-- test: fixed -->
```sh
python3 -B tools/l10n-doctor.pyz compare-release --format json --before-base locale-review/before-en.json --before-target locale-review/before-ko.json --after-base locale-review/after-en.json --after-target locale-review/after-ko-fixed.json --placeholders named --fail-on after --output json
```

Now the before still has 3 findings, the after has 0, all 6 shared keys
were checked, and the gate exits **0**. The older snapshot was not modified.
This is only the selected local validation, not a proof of correct
translations or working in-game UI.

## 4. Adapt to your own project

In your own trusted repository, use the archive from the reviewed source
commit with explicit local file paths and the intended language pair.
The tool does not fetch revisions, discover files, edit catalogs or run
the app. Keep key/signature diagnostics private; count-only reports contain
no raw resource keys, translation text, signatures or catalog paths.
Run the platform's actual localization and runtime checks separately.

- JSON and the supported flat [Android](../README.md#android-simple-string-resources)
  or [Apple](../README.md#apple-plain-text-string-resources) catalogs may use
  this release comparison. Android Studio's [Translations Editor](https://developer.android.com/studio/write/translations-editor)
  and build/runtime checks remain separate.
- For [Godot spreadsheet CSV](../README.md#godot-simple-spreadsheet-localization-csv)
  or [singular POT/PO](../README.md#gettext-singular-pot-to-po-preflight),
  use their separate commands; this four-file release comparison does not
  support those formats. [Godot's internationalization guide](https://docs.godotengine.org/en/stable/tutorials/i18n/internationalizing_games.html)
  explains import, locale selection and placeholder use. Local source checks
  do not prove correct import, runtime formatting, or locale fallback.

## 5. Compare two known Git commits

If your existing translation backlog blocks unrelated changes, compare the
same selected language pair at two commits using the incremental gate.
Run this POSIX shell example from your trusted app repository root, with a
reviewed local archive already built as above. Both commits and their
catalog blobs must already exist in the local Git repository. Replace the
two full commit IDs and all four repository-relative paths with those you
have reviewed. Choose ordinary tracked catalogs, not links, directories or
Git LFS pointers; the example uses flat JSON with named placeholders.

```sh
(
  before='REPLACE_WITH_FULL_BEFORE_COMMIT_SHA'
  after='REPLACE_WITH_FULL_AFTER_COMMIT_SHA'
  before_base='locale/en.json'
  before_target='locale/ko.json'
  after_base='locale/en.json'
  after_target='locale/ko.json'

  umask 077
  export GIT_NO_LAZY_FETCH=1 GIT_NO_REPLACE_OBJECTS=1
  for rev in "$before" "$after"; do
    full=$(git rev-parse --verify --end-of-options "$rev^{commit}") || exit 2
    [ "$rev" = "$full" ] || { echo 'Use full lowercase commit IDs.' >&2; exit 2; }
  done
  scratch=$(mktemp -d) || exit 2
  trap 'status=$?; trap - 0; rm -rf -- "$scratch" || exit 2; exit "$status"' 0
  trap 'exit 2' HUP INT TERM
  git cat-file blob "$before:$before_base" > "$scratch/before-base.json" &&
  git cat-file blob "$before:$before_target" > "$scratch/before-target.json" &&
  git cat-file blob "$after:$after_base" > "$scratch/after-base.json" &&
  git cat-file blob "$after:$after_target" > "$scratch/after-target.json" || exit 2
  python3 -B tools/l10n-doctor.pyz compare-release --format json --before-base "$scratch/before-base.json" --before-target "$scratch/before-target.json" --after-base "$scratch/after-base.json" --after-target "$scratch/after-target.json" --placeholders named --fail-on new-or-changed --output json
)
```

[Git revision/path syntax](https://git-scm.com/docs/gitrevisions) and
[`git cat-file blob`](https://git-scm.com/docs/git-cat-file) read the selected
committed bytes, not the working-tree files. No checkout switch, history
inference or catalog discovery is needed. Use an ordinary local clone and
a trusted private temporary directory outside the project. A missing commit,
deleted path or failed scratch write exits 2 before the checker, with no
comparison report; do not mistake this for zero findings. The subshell removes its new scratch
directory on ordinary exit, including a finding-bearing exit. Keep Git
diagnostics private if paths are sensitive; inspect any scratch leftovers
after an abnormal termination or cleanup failure.

With the synthetic catalogs above, unchanged debt (3→3) gives gate exit 0;
the changed 3→3 case gives exit 1, and the corrected 3→0 case gives exit 0.
Review after findings and placeholder coverage separately. The example
compares only the four selected files under the stated policy; a passing
incremental gate is not full localization coverage, runtime verification
or release approval.

## 한국어 요약

기존 프로젝트를 건드리지 않고 새 실습 폴더에 검토한 소스로부터
`.pyz` 하나를 생성합니다. 가상 게임의 이전·이후 번역 발견 사항이
3건→3건으로 같은데도 신규 2건, 기존 서명 변경 1건이 있어 증분
게이트가 실패(exit 1)합니다. HTML은 숫자 집계만 제공합니다.

개별 파일 검사로 정확한 키와 미검사 플레이스홀더를 내부에서 확인하고,
이미 제공한 수정된 가상 한국어 파일로 전체 이후 게이트를 검사하면
6개 공통 키가 검사되고 이후 발견 0건, exit 0입니다. 실제 번역문
품질·런타임·출시 승인과는 별개이고 원본 및 이전 스냅샷은 수정되지
않습니다.

기존 번역 부채가 있는 Git 프로젝트에서는 [5절](#5-compare-two-known-git-commits)의
명시적 두 커밋과 네 파일 비교를 이용할 수 있습니다. 선택한 파일의
증분 게이트와 실제 이후 발견 사항을 함께 확인하세요.
