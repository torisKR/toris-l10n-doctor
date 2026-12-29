"""Synthetic comparison policy fixtures; no real translation values."""

from __future__ import annotations

import itertools
import random
import unittest

from l10n_doctor.policy import compare_catalogs


def _pair(base: str, target: str, mode: str) -> list[dict]:
    return compare_catalogs({"line": base}, {"line": target}, placeholders=mode)


class CompareCatalogsTests(unittest.TestCase):
    def test_key_order_and_blank_policy(self) -> None:
        base = {
            "z_missing": "present",
            "b_blank": "nonblank",
            "a_shared_blank": "\u2003",
            "d_shared": "old",
            "h_expected_empty": "",
            "가": "something",
        }
        target = {
            "z_extra": "surplus",
            "h_expected_empty": "\t",
            "b_blank": "\u2003\t",
            "a_shared_blank": "",
            "d_shared": "translated",
            "다": "more",
        }
        before = (dict(base), dict(target))
        findings = compare_catalogs(base, target)
        self.assertEqual(
            [(f["key"], f["code"]) for f in findings],
            [
                ("b_blank", "empty_translation"),
                ("z_extra", "extra_key"),
                ("z_missing", "missing_key"),
                ("가", "missing_key"),
                ("다", "extra_key"),
            ],
        )
        self.assertEqual((base, target), before)
        self.assertTrue(all(set(f) == {"key", "code", "detail"} for f in findings))

    def test_empty_and_absent_have_no_redundant_placeholder_findings(self) -> None:
        for mode, placeholder in (("named", "{name}"), ("printf", "%1$s")):
            with self.subTest(mode=mode):
                findings = compare_catalogs(
                    {"blank": placeholder, "missing": placeholder},
                    {"blank": "\n", "extra": placeholder},
                    mode,
                )
                self.assertEqual(
                    [(f["key"], f["code"]) for f in findings],
                    [
                        ("blank", "empty_translation"),
                        ("extra", "extra_key"),
                        ("missing", "missing_key"),
                    ],
                )

    def test_no_placeholder_check_is_default(self) -> None:
        self.assertEqual(compare_catalogs({"k": "{x} %s"}, {"k": "plain"}), [])
        with self.assertRaises(ValueError):
            _pair("a", "b", "unsupported")

    def test_stable_output_under_key_insertion_order(self) -> None:
        base = dict([("b", "{b}"), ("a", "{a}"), ("c", "source")])
        target = dict([("d", "extra"), ("a", "{not_a}"), ("c", "")])
        expected = compare_catalogs(base, target, "named")
        for b_items in itertools.permutations(base.items()):
            for t_items in itertools.permutations(target.items()):
                self.assertEqual(compare_catalogs(dict(b_items), dict(t_items), "named"), expected)

    def test_unrelated_values_are_not_in_findings(self) -> None:
        findings = _pair("experimental private sentence {name}", "target top secret {other}", "named")
        self.assertEqual(len(findings), 1)
        self.assertNotIn("experimental private sentence", repr(findings))
        self.assertNotIn("target top secret", repr(findings))


class NamedPlaceholderTests(unittest.TestCase):
    def test_reordering_identifiers_and_nested_escapes(self) -> None:
        for base, target in [
            ("{name} has {count} coins", "{count} 동전, {name}"),
            ("{name} {name} {_id2}", "{_id2}: {name}/{name}"),
            ("{{not_a_token}}", "plain"),
            ("{{{actual}}}", "{actual}"),
            ("{{}} plain", "unrelated"),
            ("text with %s", "text with %d"),
            ("{{", "}}"),
        ]:
            with self.subTest(base=base, target=target):
                self.assertEqual(_pair(base, target, "named"), [])

    def test_missing_extra_case_and_count(self) -> None:
        cases = [
            ("{x}", "text", ["{x}"], []),
            ("text", "{x}", [], ["{x}"]),
            ("{x}", "{X}", ["{x}"], ["{X}"]),
            ("{a}{b}{a}", "{a}{b}", ["{a}", "{a}", "{b}"], ["{a}", "{b}"]),
            ("{a}", "{{a}}", ["{a}"], []),
            ("{{a}}", "{{{a}}}", [], ["{a}"]),
        ]
        for base, target, expected_base, expected_target in cases:
            with self.subTest(base=base, target=target):
                self.assertEqual(
                    _pair(base, target, "named"),
                    [
                        {
                            "code": "placeholder_mismatch",
                            "key": "line",
                            "detail": "Supported placeholder signatures differ.",
                            "base_placeholders": expected_base,
                            "target_placeholders": expected_target,
                        }
                    ],
                )

    def test_conservative_skip_for_unsupported_syntax(self) -> None:
        unsupported = [
            "broken {",
            "broken }",
            "{count, plural, one {item} other {items}}",
            "{name!r}",
            "{name:08}",
            "{obj.member}",
            "{list[0]}",
            "{0}",
            "{}",
            "{한글}",
            "{x y}",
            "{{name}",
            "{name}}",
            "{" + "x" * 65 + "}",
        ]
        for value in unsupported:
            with self.subTest(value=value):
                self.assertEqual(_pair("{source}", value + " {other}", "named"), [])
                self.assertEqual(_pair(value + " {other}", "{source}", "named"), [])
        name64 = "x" * 64
        self.assertEqual(
            _pair("{" + name64 + "}", "plain", "named")[0]["base_placeholders"],
            ["{" + name64 + "}"],
        )


class PrintfPlaceholderTests(unittest.TestCase):
    def test_matching_signatures_and_escaped_percent(self) -> None:
        cases = [
            ("%s: %d", "%2$d -- %1$s"),
            ("%1$s %2$d", "%2$d %1$s"),
            ("%3$s %1$d %3$s", "%3$s %3$s %1$d"),
            ("%%", "none"),
            ("%%%s", "%1$s"),
            ("%%s", "text"),
            ("%%%1$s", "%1$s"),
            ("%9999$d", "%9999$d text"),
            ("{name} %s", "{other}: %1$s"),
        ]
        for base, target in cases:
            with self.subTest(base=base, target=target):
                self.assertEqual(_pair(base, target, "printf"), [])

    def test_argument_order_type_position_and_multiplicity(self) -> None:
        cases = [
            ("%s %d", "%d %s", ["%1$s", "%2$d"], ["%1$d", "%2$s"]),
            ("%d %d", "%1$d", ["%1$d", "%2$d"], ["%1$d"]),
            ("%1$s %1$s", "%1$s", ["%1$s", "%1$s"], ["%1$s"]),
            ("%s", "%2$s", ["%1$s"], ["%2$s"]),
            ("%1$s", "none", ["%1$s"], []),
            ("plain", "%1$d", [], ["%1$d"]),
            ("%10$d %2$s", "%2$d %10$s", ["%2$s", "%10$d"], ["%2$d", "%10$s"]),
            ("%s", "%%s", ["%1$s"], []),
        ]
        for base, target, expected_base, expected_target in cases:
            with self.subTest(base=base, target=target):
                findings = _pair(base, target, "printf")
                self.assertEqual(len(findings), 1)
                self.assertEqual(findings[0]["code"], "placeholder_mismatch")
                self.assertEqual(findings[0]["base_placeholders"], expected_base)
                self.assertEqual(findings[0]["target_placeholders"], expected_target)

    def test_mixed_unknown_or_unsupported_directives_skip(self) -> None:
        unsupported = [
            "%1$s %d",
            "%1$s %1$d",
            "%0$s",
            "%01$s",
            "%10000$s",
            "%10s",
            "%02d",
            "%.2f",
            "%f",
            "%+d",
            "%-s",
            "%lld",
            "%@",
            "%(name)s",
            "100%",
            "dangling %",
        ]
        for value in unsupported:
            with self.subTest(value=value):
                self.assertEqual(_pair("%s %d", value + " %1$d", "printf"), [])
                self.assertEqual(_pair(value + " %1$d", "%s %d", "printf"), [])

    def test_bounded_implicit_positions(self) -> None:
        value = "%d" * 10_000
        self.assertEqual(_pair(value, "plain", "printf"), [])
        smaller = "%d" * 9_999
        result = _pair(smaller, "plain", "printf")
        self.assertEqual(len(result[0]["base_placeholders"]), 9_999)
        self.assertEqual(result[0]["base_placeholders"][-1], "%9999$d")


class RandomizedPolicyOracleTests(unittest.TestCase):
    """Fixed-seed generated permutations and one-token losses."""

    def test_named_multisets(self) -> None:
        randomizer = random.Random(108)
        for size in range(1, 26):
            names = [randomizer.choice(("aa", "_b", "x", "y")) for _ in range(size)]
            original = " ".join("{" + n + "}" for n in names)
            permuted = names[:]
            randomizer.shuffle(permuted)
            translated = " ".join("{" + n + "}" for n in permuted)
            self.assertEqual(_pair(original, translated, "named"), [])
            removed = " ".join("{" + n + "}" for n in permuted[1:]) or "plain"
            self.assertEqual(_pair(original, removed, "named")[0]["code"], "placeholder_mismatch")

    def test_printf_position_model(self) -> None:
        randomizer = random.Random(112)
        for size in range(1, 26):
            types = [randomizer.choice(("s", "d")) for _ in range(size)]
            implicit = " ".join("%" + t for t in types)
            indexed = [f"%{i}${t}" for i, t in enumerate(types, 1)]
            randomizer.shuffle(indexed)
            self.assertEqual(_pair(implicit, " / ".join(indexed), "printf"), [])
            removed = " / ".join(indexed[:-1]) or "plain"
            self.assertEqual(_pair(implicit, removed, "printf")[0]["code"], "placeholder_mismatch")


if __name__ == "__main__":
    unittest.main()
