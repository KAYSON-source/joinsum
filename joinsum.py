"""Explain how a CSV left or inner join changes the sum of a left-hand column."""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

VERSION = "0.5.0"
AMOUNT = re.compile(r"([+-]?)([0-9]+)(?:\.([0-9]+))?")
SAMPLE_LIMIT = 5
DELIMITERS = {"comma": ",", "tab": "\t", "semicolon": ";"}
ENCODINGS = {"utf-8": "utf-8-sig", "utf-16": "utf-16", "gb18030": "gb18030", "cp1252": "cp1252"}


class InputError(ValueError):
    """The input cannot be audited under the documented rules."""


@dataclass
class Rows:
    count: int = 0
    lines: list = field(default_factory=list)

    def add(self, line):
        self.count += 1
        if len(self.lines) < SAMPLE_LIMIT:
            self.lines.append(line)


@dataclass
class Finding:
    key: tuple
    left: Rows = field(default_factory=Rows)
    right: Rows = field(default_factory=Rows)
    extra_rows: int = 0
    net: int = 0
    absolute: int = 0


def read_csv(path, required, delimiter, encoding="utf-8"):
    """Yield each record with its starting physical line and field values."""
    try:
        with open(path, encoding=ENCODINGS[encoding], newline="") as stream:
            reader = csv.reader(stream, delimiter=delimiter, strict=True)
            line = 1
            try:
                header = next(reader, [])
                if not header or any(not name.strip() for name in header):
                    raise InputError(f"{str(path)!r}: row 1 must contain nonblank headers")
                duplicates = [name for name, count in Counter(header).items() if count > 1]
                if duplicates:
                    raise InputError(f"{str(path)!r}: duplicate headers: {duplicates!r}")
                missing = [name for name in required if name not in header]
                if missing:
                    raise InputError(f"{str(path)!r}: missing columns: {missing!r}")
                indices = [header.index(name) for name in required]
                while True:
                    line = reader.line_num + 1
                    row = next(reader, None)
                    if row is None:
                        break
                    if not row:
                        continue
                    if len(row) != len(header):
                        raise InputError(
                            f"{str(path)!r}:{line}: expected {len(header)} fields, got {len(row)}"
                        )
                    yield line, tuple(row[index] for index in indices)
            except csv.Error as exc:
                raise InputError(f"{str(path)!r}:{line}: {exc}") from exc
    except UnicodeError as exc:
        raise InputError(f"{str(path)!r}: cannot decode file as {encoding}: {exc}") from exc
    except OSError as exc:
        raise InputError(f"{str(path)!r}: {exc}") from exc


def decimal_units(value, scale):
    match = AMOUNT.fullmatch(value.strip())
    if match:
        sign, whole, fraction = match.groups()
        fraction = fraction or ""
        if len(whole) <= 30 and len(fraction) <= scale:
            units = int(whole + fraction.ljust(scale, "0"))
            return -units if sign == "-" else units
    return None


def parse_amount(value, scale, path, line, column):
    units = decimal_units(value, scale)
    if units is not None:
        return units
    raise InputError(
        f"{str(path)!r}:{line}: {column!r} expects a decimal with up to "
        f"30 integer digits and {scale} fractional digits"
    )


def money(units, scale):
    sign = "-" if units < 0 else ""
    digits = str(abs(units)).zfill(scale + 1)
    return f"{sign}{digits[:-scale]}.{digits[-scale:]}" if scale else sign + digits


def audit(
    left_path, right_path, left_keys, right_keys, amount_column, scale=2, delimiter=",", *,
    join="left", left_delimiter=None, right_delimiter=None, left_encoding="utf-8", right_encoding="utf-8",
):
    right_index = {}
    for line, key in read_csv(right_path, right_keys, right_delimiter or delimiter, right_encoding):
        if all(key):
            right_index.setdefault(key, Rows()).add(line)

    totals = Counter()
    findings = {}
    left_columns = [*left_keys, amount_column]
    for line, fields in read_csv(left_path, left_columns, left_delimiter or delimiter, left_encoding):
        key, value = fields[:-1], fields[-1]
        amount = parse_amount(value, scale, left_path, line, amount_column)
        totals["left_rows"] += 1
        totals["left_amount"] += amount
        right = right_index.get(key)
        if right is None:
            totals["unmatched_left_rows"] += 1
            if join == "inner":
                dropped = findings.get(key)
                if dropped is None:
                    dropped = findings[key] = Finding(key)
                dropped.left.add(line)
                dropped.net += amount
                dropped.absolute += abs(amount)
                totals["dropped_left_amount"] += amount
                totals["absolute_dropped_left_amount"] += abs(amount)
            continue
        extra = right.count - 1
        if extra == 0:
            continue
        finding = findings.get(key)
        if finding is None:
            finding = findings[key] = Finding(key, right=right)
        finding.left.add(line)
        finding.extra_rows += extra
        finding.net += amount * extra
        finding.absolute += abs(amount) * extra
        totals["extra_rows"] += extra
        totals["net_delta"] += amount * extra
        totals["absolute_duplicated_amount"] += abs(amount) * extra

    totals["output_rows"] = totals["left_rows"] + totals["extra_rows"]
    if join == "inner":
        totals["duplicate_net_delta"] = totals["net_delta"]
        totals["output_rows"] -= totals["unmatched_left_rows"]
        totals["net_delta"] -= totals["dropped_left_amount"]
    totals["output_amount"] = totals["left_amount"] + totals["net_delta"]
    ordered = sorted(
        findings.values(),
        key=lambda item: (-item.absolute, -(item.extra_rows or item.left.count), item.key),
    )
    return totals, ordered


def make_report(totals, findings, scale, top, *, join="left", redact_keys=False):
    duplicates = [item for item in findings if item.right.count]
    report = {
        "left_rows": totals["left_rows"],
        "output_rows": totals["output_rows"],
        "extra_rows": totals["extra_rows"],
        "unmatched_left_rows": totals["unmatched_left_rows"],
        "duplicate_match_keys": len(duplicates),
    }
    for key in ("left_amount", "output_amount", "net_delta", "absolute_duplicated_amount"):
        report[key] = money(totals[key], scale)
    report["findings"] = [
        {
            "key": None if redact_keys else item.key,
            "left_matches": item.left.count,
            "right_matches": item.right.count,
            "extra_rows": item.extra_rows,
            "net_delta": money(item.net, scale),
            "absolute_duplicated_amount": money(item.absolute, scale),
            "left_line_samples": item.left.lines,
            "right_line_samples": item.right.lines,
        }
        for item in duplicates[:top]
    ]
    if join == "inner":
        dropped = [item for item in findings if not item.right.count]
        report.update(
            join_type=join,
            duplicate_net_delta=money(totals["duplicate_net_delta"], scale),
            dropped_left_amount=money(totals["dropped_left_amount"], scale),
            absolute_dropped_left_amount=money(totals["absolute_dropped_left_amount"], scale),
            dropped_left_keys=len(dropped),
            dropped_findings=[
                {
                    "key": None if redact_keys else item.key,
                    "dropped_rows": item.left.count,
                    "dropped_amount": money(item.net, scale),
                    "absolute_dropped_amount": money(item.absolute, scale),
                    "left_line_samples": item.left.lines,
                }
                for item in dropped[:top]
            ],
        )
    return report


def format_key(key):
    return "[redacted]" if key is None else json.dumps(key, ensure_ascii=True)


def print_report(report):
    join = report.get("join_type", "left")
    duplicate_delta = report.get("duplicate_net_delta", report["net_delta"])
    print(f"Before join:         {report['left_rows']:>12,} rows  |  {report['left_amount']}")
    output_label = f"After {join} join:"
    print(f"{output_label:<21}{report['output_rows']:>12,} rows  |  {report['output_amount']}")
    print(f"Duplicated:          {report['extra_rows']:>12,} rows  |  {duplicate_delta} net change")
    print(f"Absolute duplicated amount: {report['absolute_duplicated_amount']}")
    if join == "inner":
        print(f"Dropped:             {report['unmatched_left_rows']:>12,} rows  |  {report['dropped_left_amount']} removed")
        print(f"Absolute dropped amount: {report['absolute_dropped_left_amount']}")
        print(f"Net change in total: {report['net_delta']}")
    else:
        print(f"Unmatched left rows (retained): {report['unmatched_left_rows']:,}")

    if report["duplicate_match_keys"]:
        shown = len(report["findings"])
        print(f"\nDuplicate match keys: {report['duplicate_match_keys']:,} (showing {shown})")
    for item in report["findings"]:
        key = format_key(item["key"])
        left_lines = ", ".join(map(str, item["left_line_samples"]))
        right_lines = ", ".join(map(str, item["right_line_samples"]))
        print(f"  {key}  +{item['extra_rows']:,} rows  |  {item['net_delta']} net change")
        print(
            f"    Left lines: {left_lines} ({item['left_matches']:,} matches)  "
            f"|  Right lines: {right_lines} ({item['right_matches']:,} matches)"
        )

    if report.get("dropped_left_keys"):
        shown = len(report["dropped_findings"])
        print(f"\nDropped left keys: {report['dropped_left_keys']:,} (showing {shown})")
        for item in report["dropped_findings"]:
            key = format_key(item["key"])
            left_lines = ", ".join(map(str, item["left_line_samples"]))
            print(f"  {key}  -{item['dropped_rows']:,} rows  |  {item['dropped_amount']} removed")
            print(f"    Left lines: {left_lines}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", help="CSV with the amount column")
    parser.add_argument("right", help="CSV to join onto the left table")
    parser.add_argument("--key", action="append", help="shared join column; repeat for composite keys")
    parser.add_argument("--left-key", action="append", help="left join column; pair with --right-key")
    parser.add_argument("--right-key", action="append", help="right join column; pair with --left-key")
    parser.add_argument("--amount", required=True, help="numeric column on the left to sum")
    parser.add_argument("--join", choices=("left", "inner"), default="left", help="join type (default: left)")
    parser.add_argument("--scale", type=int, choices=range(7), default=2, help="decimal places (default: 2)")
    parser.add_argument("--delimiter", choices=DELIMITERS, default="comma", help="shared delimiter (default: comma)")
    parser.add_argument("--encoding", choices=ENCODINGS, default="utf-8", help="shared encoding (default: UTF-8 with optional BOM)")
    for side in ("left", "right"):
        parser.add_argument(f"--{side}-delimiter", choices=DELIMITERS, help=f"override delimiter for the {side} file")
        parser.add_argument(f"--{side}-encoding", choices=ENCODINGS, help=f"override encoding for the {side} file")
    parser.add_argument("--top", type=int, default=10, help="maximum keys to show per finding type (default: 10)")
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    parser.add_argument("--redact-keys", action="store_true", help="hide join-key values in the report")
    parser.add_argument(
        "--fail-on", action="append", choices=("duplicate", "unmatched"), default=[],
        help="exit 1 after reporting the named condition; may be repeated",
    )
    parser.add_argument(
        "--max-absolute-impact", metavar="AMOUNT",
        help="exit 1 if the sum of absolute duplicated and dropped amounts exceeds AMOUNT",
    )
    parser.add_argument("--version", action="version", version=f"JoinSum {VERSION}")
    args = parser.parse_args(argv)

    if args.key and (args.left_key or args.right_key):
        parser.error("use --key or pair --left-key with --right-key")
    left_keys, right_keys = (args.key, args.key) if args.key else (args.left_key, args.right_key)
    if not left_keys or not right_keys or len(left_keys) != len(right_keys):
        parser.error("provide --key or an equal number of --left-key and --right-key arguments")
    if len(set(left_keys)) != len(left_keys) or len(set(right_keys)) != len(right_keys):
        parser.error("each join column must appear once per side")
    if args.top < 0:
        parser.error("--top must be nonnegative")
    impact_limit = None
    if args.max_absolute_impact is not None:
        impact_limit = decimal_units(args.max_absolute_impact, args.scale)
        if impact_limit is None or impact_limit < 0:
            parser.error(
                "--max-absolute-impact expects a nonnegative decimal with up to "
                f"30 integer digits and {args.scale} fractional digits"
            )

    try:
        totals, findings = audit(
            args.left, args.right, left_keys, right_keys, args.amount, args.scale, DELIMITERS[args.delimiter],
            join=args.join,
            left_delimiter=DELIMITERS.get(args.left_delimiter),
            right_delimiter=DELIMITERS.get(args.right_delimiter),
            left_encoding=args.left_encoding or args.encoding,
            right_encoding=args.right_encoding or args.encoding,
        )
    except InputError as exc:
        print(f"joinsum: {exc}", file=sys.stderr)
        return 2

    report = make_report(totals, findings, args.scale, args.top, join=args.join, redact_keys=args.redact_keys)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    absolute_impact = totals["absolute_duplicated_amount"] + totals["absolute_dropped_left_amount"]
    if impact_limit is not None and absolute_impact > impact_limit:
        print(
            f"joinsum: absolute impact {money(absolute_impact, args.scale)} "
            f"exceeds limit {money(impact_limit, args.scale)}",
            file=sys.stderr,
        )
        return 1
    return int(
        ("duplicate" in args.fail_on and report["duplicate_match_keys"] > 0)
        or ("unmatched" in args.fail_on and totals["unmatched_left_rows"] > 0)
    )


if __name__ == "__main__":
    sys.exit(main())
