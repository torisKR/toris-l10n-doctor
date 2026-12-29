from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from l10n_doctor.parser import CatalogError, MAX_INPUT_BYTES, load_json_catalog


class JSONCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "strings.json"

    def parse(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.path.write_bytes(data)
        return load_json_catalog(self.path)

    def test_exact_multilingual_keys_and_values(self):
        source = (
            '{"z":"", "앱.시작":"게임 시작", "japanese":"こんにちは",'
            '"arabic":"مرحبا", "emoji":"\\uD83D\\uDE80",'
            '"é":"composed", "e\\u0301":"decomposed", " ":"space",'
            '"Key":"Upper", "key":"Lower", "line":"a\\nb\\t\\u0000"}'
        )
        result = self.parse(source)
        self.assertEqual(list(result), [
            "z", "앱.시작", "japanese", "arabic", "emoji", "é", "e\u0301",
            " ", "Key", "key", "line",
        ])
        self.assertEqual(result["앱.시작"], "게임 시작")
        self.assertEqual(result["japanese"], "こんにちは")
        self.assertEqual(result["arabic"], "مرحبا")
        self.assertEqual(result["emoji"], "🚀")
        self.assertEqual(result["é"], "composed")
        self.assertEqual(result["e\u0301"], "decomposed")
        self.assertEqual(result["z"], "")
        self.assertEqual(result["line"], "a\nb\t\x00")

    def test_empty_catalog_valid(self):
        self.assertEqual(self.parse(" \r\n{ }\t"), {})

    def test_duplicate_keys_including_equivalent_escapes(self):
        for source in ('{"x":"first","x":"last"}',
                       '{"a":"first","\\u0061":"last"}',
                       '{"é":"first","\\u00e9":"last"}',
                       '{"\\uD83D\\uDE80":"first","🚀":"last"}',
                       '{"nested":{"x":"first","x":"last"}}'):
            with self.subTest(source=source):
                with self.assertRaisesRegex(CatalogError, "duplicate"):
                    self.parse(source)

    def test_empty_key_rejected(self):
        with self.assertRaisesRegex(CatalogError, "must not be empty"):
            self.parse('{"":"translation"}')

    def test_non_string_values_rejected(self):
        for value in ("null", "false", "true", "42", "-1.25e-3", "NaN",
                      "Infinity", "-Infinity", "[]", '["a"]', "{}", '{"a":"b"}',
                      "1" * 10000):
            with self.subTest(value=value[:20]):
                with self.assertRaisesRegex(CatalogError, "values must be strings"):
                    self.parse('{"x":' + value + "}")

    def test_non_object_rejected(self):
        for source in ('"text"', '[]', '["a"]', 'true', 'false', 'null', '42'):
            with self.subTest(source=source):
                with self.assertRaises(CatalogError):
                    self.parse(source)

    def test_invalid_json_rejected(self):
        for source in ("", " \t ", "{", '{"x":}', '{"x":"a",}', '{"x":"a"}{}',
                       '{x:"a"}', '{"x":"a\nb"}', '{"x":"\\q"}',
                       '{"x":"\\udxx0"}'):
            with self.subTest(source=source):
                with self.assertRaisesRegex(CatalogError, "invalid JSON at line"):
                    self.parse(source)

    def test_invalid_utf8_and_bom_rejected(self):
        for source in (b'{"x":"\xff"}', b'{"x":"\xed\xa0\x80"}',
                       '{"x":"value"}'.encode("utf-16"), b'\xef\xbb\xbf{}'):
            with self.subTest(source=source):
                with self.assertRaisesRegex(CatalogError, "UTF-8"):
                    self.parse(source)

    def test_unpaired_surrogate_key_and_value_rejected(self):
        for source in ('{"\\uD800":"x"}', '{"x":"\\uDC00"}', '{"x":"a\\uD800b"}'):
            with self.subTest(source=source):
                with self.assertRaisesRegex(CatalogError, "unpaired Unicode surrogate"):
                    self.parse(source)

    def test_deep_nesting_rejected_as_catalog_error(self):
        source = "[" * 4000 + '""' + "]" * 4000
        with self.assertRaises(CatalogError):
            self.parse(source)

    def test_exact_size_limit(self):
        prefix, suffix = b'{"x":"', b'"}'
        count = MAX_INPUT_BYTES - len(prefix) - len(suffix)
        self.assertEqual(len(self.parse(prefix + b"x" * count + suffix)["x"]), count)
        with self.assertRaisesRegex(CatalogError, "4 MiB"):
            self.parse(prefix + b"x" * (count + 1) + suffix)

    def test_bounded_read_when_observed_sizes_are_small(self):
        # Simulate growth between stat and read without racing a real file.
        prefix, suffix = b'{"x":"', b'"}'
        count = MAX_INPUT_BYTES - len(prefix) - len(suffix) + 1
        self.path.write_bytes(prefix + b"x" * count + suffix)
        small = self.root / "small"
        small.write_bytes(b"{}")
        observed = small.stat()
        with patch.object(Path, "stat", return_value=observed), \
             patch("l10n_doctor.parser.os.fstat", return_value=observed):
            with self.assertRaisesRegex(CatalogError, "4 MiB"):
                load_json_catalog(self.path)

    def test_missing_and_non_regular_file_rejected(self):
        with self.assertRaisesRegex(CatalogError, "cannot access"):
            load_json_catalog(self.path)
        with self.assertRaisesRegex(CatalogError, "regular file"):
            load_json_catalog(self.root)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO unavailable on this platform")
    def test_fifo_rejected_without_blocking(self):
        fifo = self.root / "catalog.fifo"
        os.mkfifo(fifo)
        command = [
            sys.executable, "-B", "-c",
            "from pathlib import Path\n"
            "from l10n_doctor.parser import CatalogError, load_json_catalog\n"
            "import sys\n"
            "try:\n    load_json_catalog(Path(sys.argv[1]))\n"
            "except CatalogError as exc:\n    print(exc)\n"
            "else:\n    raise SystemExit(1)\n",
            str(fifo),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("regular file", result.stdout)

    def test_explicit_regular_file_symlink_if_supported(self):
        self.path.write_bytes(b'{"x":"value"}')
        link = self.root / "link.json"
        try:
            link.symlink_to(self.path)
        except (NotImplementedError, OSError):
            self.skipTest("symlink unavailable")
        self.assertEqual(load_json_catalog(link), {"x": "value"})

    def test_source_unchanged_after_success_and_failure(self):
        for data in (b'{"x":"value"}', b'{"x":"one","x":"two"}'):
            with self.subTest(data=data):
                self.path.write_bytes(data)
                before = self.path.stat()
                try:
                    load_json_catalog(self.path)
                except CatalogError:
                    pass
                self.assertEqual(self.path.read_bytes(), data)
                after = self.path.stat()
                self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
                self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_input_contents_not_echoed_in_diagnostic(self):
        with self.assertRaises(CatalogError) as ctx:
            self.parse('{"top\\n-secret":"one","top\\n-secret":"two"}')
        self.assertNotIn("secret", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
