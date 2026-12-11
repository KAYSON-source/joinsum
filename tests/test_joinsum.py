import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from joinsum import InputError, audit, make_report, parse_amount

ROOT = Path(__file__).resolve().parents[1]


class AuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.left = Path(temporary.name) / "left.csv"
        self.right = Path(temporary.name) / "right.csv"

    def test_demo(self):
        totals, findings = audit(
            ROOT / "examples/orders.csv", ROOT / "examples/customers.csv",
            ["customer_id"], ["customer_id"], "amount"
        )
        report = make_report(totals, findings, 2, 10)
        self.assertEqual(report["output_rows"], 8)
        self.assertEqual(report["output_amount"], "763.00")
        self.assertEqual(report["net_delta"], "230.50")
        self.assertEqual(report["absolute_duplicated_amount"], "280.50")
        self.assertEqual(report["unmatched_left_rows"], 1)
        self.assertEqual(report["findings"][0]["left_line_samples"], [2, 4, 5])
        self.assertEqual(report["findings"][0]["right_line_samples"], [2, 4])

    def test_composite_bom_blank_keys_leading_zero_and_multiline(self):
        self.left.write_text('\ufeffid,region,amount,note\n01,A,2.00,"line\nbreak"\n1,A,5,ok\n01,,8,ok\n')
        self.right.write_text("key,area\n01,A\n\n01,A\n01,\n01,\n1,A\n")
        totals, findings = audit(self.left, self.right, ["id", "region"], ["key", "area"], "amount")
        self.assertEqual(totals["unmatched_left_rows"], 1)
        self.assertEqual(totals["output_amount"], 1700)
        self.assertEqual(findings[0].left.lines, [2])
        self.assertEqual(findings[0].right.lines, [2, 4])

    def test_random_cases_against_materialized_joins(self):
        randomizer = random.Random(38)
        keys = ["A", "B", "C", ""]
        for _ in range(50):
            left = [(randomizer.choice(keys), randomizer.randrange(-5, 8)) for _ in range(20)]
            right = randomizer.choices(keys, k=12)
            self.left.write_text("id,amount\n" + "".join(f"{key},{amount}\n" for key, amount in left))
            self.right.write_text("id\n" + "".join(f'"{key}"\n' for key in right))
            matched = [amount for key, amount in left for item in right if key and item == key]
            dropped = [amount for key, amount in left if not key or key not in right]
            for join, materialized in (("left", matched + dropped), ("inner", matched)):
                totals, _ = audit(self.left, self.right, ["id"], ["id"], "amount", scale=0, join=join)
                self.assertEqual((totals["output_rows"], totals["output_amount"]),
                                 (len(materialized), sum(materialized)))
                self.assertEqual(totals["net_delta"], sum(materialized) - sum(amount for _, amount in left))

    def test_inner_cli_reports_offsetting_changes_and_source_lines(self):
        self.left.write_text('id,amount,note\nA,10,"two\nlines"\nB,10,missing\n')
        self.right.write_text("id\nA\nA\n")
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--key", "id", "--amount", "amount", "--join", "inner",
             "--json", "--fail-on", "unmatched"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertEqual(report["join_type"], "inner")
        self.assertEqual(report["output_rows"], 2)
        self.assertEqual(report["output_amount"], "20.00")
        self.assertEqual(report["net_delta"], "0.00")
        self.assertEqual(report["duplicate_net_delta"], "10.00")
        self.assertEqual(report["dropped_left_amount"], "10.00")
        self.assertEqual(report["findings"][0]["left_line_samples"], [2])
        self.assertEqual(report["dropped_findings"][0]["left_line_samples"], [4])

    def test_inner_unmatched_rows_do_not_trigger_duplicate_guard(self):
        self.left.write_text("id,amount\nA,-12\nB,4\n")
        self.right.write_text("id\n")
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--key", "id", "--amount", "amount", "--join", "inner",
             "--top", "1", "--json", "--fail-on", "duplicate"],
            capture_output=True, text=True, check=True,
        )
        report = json.loads(result.stdout)
        self.assertEqual(report["output_rows"], 0)
        self.assertEqual(report["net_delta"], "8.00")
        self.assertEqual(report["dropped_left_amount"], "-8.00")
        self.assertEqual(report["absolute_dropped_left_amount"], "16.00")
        self.assertEqual(report["duplicate_match_keys"], 0)
        self.assertEqual(report["dropped_left_keys"], 2)
        self.assertEqual([item["key"] for item in report["dropped_findings"]], [["A"]])

    def test_cli_mixed_encodings_and_delimiters(self):
        self.left.write_bytes('id;amount;note\r\n北京;2.50;"two\r\nlines"\r\n上海;4.00;ok\r\n'.encode("gb18030"))
        self.right.write_bytes("key\tname\r\n北京\tFirst\r\n北京\tSecond\r\n".encode("utf-16"))
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--left-key", "id", "--right-key", "key", "--amount", "amount",
             "--delimiter", "tab", "--left-delimiter", "semicolon",
             "--encoding", "gb18030", "--right-encoding", "utf-16", "--join", "inner", "--json"],
            capture_output=True, text=True, check=True,
        )
        report = json.loads(result.stdout)
        self.assertEqual(report["output_amount"], "5.00")
        self.assertEqual(report["findings"][0]["key"], ["北京"])
        self.assertEqual(report["findings"][0]["right_line_samples"], [2, 3])
        self.assertEqual(report["dropped_findings"][0]["left_line_samples"], [4])

    def test_cli_shared_encoding_and_right_delimiter_override(self):
        self.left.write_bytes("id,amount\nCafé,2\n".encode("cp1252"))
        self.right.write_bytes("id;name\nCafé;Café\nCafé;Autre\n".encode("cp1252"))
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--key", "id", "--amount", "amount", "--encoding", "cp1252",
             "--right-delimiter", "semicolon", "--json"],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(result.stdout)["net_delta"], "2.00")

    def test_cli_reports_file_and_encoding_on_decode_error(self):
        self.left.write_bytes(b"id,amount\nA,12\n")
        self.right.write_bytes(b"id\n\xff\n")
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--key", "id", "--amount", "amount", "--json"], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn(str(self.right), result.stderr)
        self.assertIn("cannot decode file as utf-8", result.stderr)

    def test_cli_redacts_composite_keys_in_json_and_terminal(self):
        self.left.write_text("id,site,amount\ncustomer-secret,site-secret,3\nmissing-secret,other-secret,4\n")
        self.right.write_text("id,site\ncustomer-secret,site-secret\ncustomer-secret,site-secret\n")
        command = [
            sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
            "--key", "id", "--key", "site", "--amount", "amount",
            "--join", "inner", "--fail-on", "duplicate",
        ]
        original = subprocess.run([*command, "--json"], capture_output=True, text=True)
        redacted = subprocess.run([*command, "--redact-keys", "--json"], capture_output=True, text=True)
        terminal = subprocess.run([*command, "--redact-keys"], capture_output=True, text=True)
        for result in (original, redacted, terminal):
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stderr, "")
        self.assertNotIn("-secret", redacted.stdout)
        self.assertNotIn("-secret", terminal.stdout)
        self.assertEqual(terminal.stdout.count("[redacted]"), 2)
        self.assertIn("Right lines: 2, 3", terminal.stdout)
        self.assertIn("Left lines: 3", terminal.stdout)
        expected = json.loads(original.stdout)
        self.assertEqual(expected["findings"][0]["key"], ["customer-secret", "site-secret"])
        self.assertEqual(expected["dropped_findings"][0]["key"], ["missing-secret", "other-secret"])
        expected["findings"][0]["key"] = None
        expected["dropped_findings"][0]["key"] = None
        self.assertEqual(json.loads(redacted.stdout), expected)

    def test_cli_impact_limit_includes_only_amounts_changed_by_the_join(self):
        self.left.write_text("id,amount\nA,10\nB,10\n")
        self.right.write_text("id\nA\nA\n")
        command = [
            sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
            "--key", "id", "--amount", "amount", "--json", "--top", "0",
        ]
        for join, limit, code, delta in (
            ("inner", "19.99", 1, "0.00"),
            ("inner", "20.00", 0, "0.00"),
            ("left", "10.00", 0, "10.00"),
            ("left", "0", 1, "10.00"),
        ):
            with self.subTest(join=join, limit=limit):
                result = subprocess.run(
                    [*command, "--join", join, "--max-absolute-impact", limit],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, code)
                self.assertEqual(json.loads(result.stdout)["net_delta"], delta)
                if code:
                    self.assertIn("exceeds limit", result.stderr)
                else:
                    self.assertEqual(result.stderr, "")

    def test_cli_rejects_invalid_limit_before_reading_files(self):
        command = [
            sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
            "--key", "id", "--amount", "amount", "--scale", "1",
        ]
        for limit in ("-1", "1.01", "NaN"):
            with self.subTest(limit=limit):
                result = subprocess.run(
                    [*command, "--max-absolute-impact", limit], capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("--max-absolute-impact expects a nonnegative decimal", result.stderr)

    def test_exact_large_decimal(self):
        self.assertEqual(parse_amount("999999999999999999999999999999.01", 2, "", 1, ""),
                         99999999999999999999999999999901)

    def test_invalid_row_errors_with_line_location(self):
        self.left.write_text("id,amount\nA,12\nB,1.001\n")
        self.right.write_text("id\nA\n")
        with self.assertRaisesRegex(InputError, r":3:.*2 fractional digits"):
            audit(self.left, self.right, ["id"], ["id"], "amount")

    def test_duplicate_headers_are_rejected(self):
        self.left.write_text("id,id,amount\nA,A,12\n")
        self.right.write_text("id\nA\n")
        with self.assertRaisesRegex(InputError, "duplicate headers"):
            audit(self.left, self.right, ["id"], ["id"], "amount")

    def test_cli_duplicate_failure_even_when_net_change_is_zero(self):
        self.left.write_text("id,amount\nA,12\nA,-12\n")
        self.right.write_text("id\nA\nA\n")
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--key", "id", "--amount", "amount", "--json", "--fail-on", "duplicate"],
            capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertEqual(report["net_delta"], "0.00")
        self.assertEqual(report["absolute_duplicated_amount"], "24.00")

    def test_cli_invalid_input_exits_without_partial_report(self):
        self.left.write_text("id,amount\nA,12,extra\n")
        self.right.write_text("id\nA\n")
        result = subprocess.run(
            [sys.executable, str(ROOT / "joinsum.py"), str(self.left), str(self.right),
             "--key", "id", "--amount", "amount", "--json"], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("expected 2 fields, got 3", result.stderr)


if __name__ == "__main__":
    unittest.main()
