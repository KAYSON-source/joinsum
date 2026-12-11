# JoinSum

**Find out why a CSV join changed your total, and trace the change back to the source rows.**

Joining orders to a customer export can silently count an order twice or drop it entirely. JoinSum predicts the result of a left or inner join, measures the impact on a numeric column, and tells you where to look.

[简体中文](README.zh-CN.md) · Python 3.9+ · No third-party runtime dependencies

## Install the command

Download the `.whl` file from the [GitHub release](https://github.com/KAYSON-source/joinsum/releases/tag/v0.5.0) and run these commands in its download directory:

```sh
python3 -m pip install ./joinsum-0.5.0-py3-none-any.whl
joinsum --version
joinsum orders.csv customers.csv --key customer_id --amount amount
```

Use an activated virtual environment if your system Python is managed by your OS. Windows users can use `py -3 -m pip` in place of `python3 -m pip`. From a source checkout, run `python3 -m pip install .` to build and install locally.

## Try it

Download or clone this repository and run the included example from its root:

```sh
python3 joinsum.py examples/orders.csv examples/customers.csv --key customer_id --amount amount
```

On Windows, use `py -3` if `python3` is unavailable.

```text
Before join:                    5 rows  |  532.50
After left join:                8 rows  |  763.00
Duplicated:                     3 rows  |  230.50 net change
Absolute duplicated amount: 280.50
Unmatched left rows (retained): 1

Duplicate match keys: 1 (showing 1)
  ["C104"]  +3 rows  |  230.50 net change
    Left lines: 2, 4, 5 (3 matches)  |  Right lines: 2, 4 (2 matches)
```

Here the two right-side matches for `C104` copy each of its three orders once, including a refund. Net change is the signed change in the total. Absolute duplicated amount adds the magnitudes of the duplicated values, so refunds cannot hide the activity.

## Audit an inner join

```sh
python3 joinsum.py examples/orders.csv examples/customers.csv --key customer_id --amount amount --join inner
```

The inner join yields 7 rows totaling 701.00. Duplicate matches add 230.50, while the unmatched order for `C999` drops 62.00 from left line 6. The net change is 168.50. The report shows both effects even when they cancel out.

With `--json`, `net_delta` is the total change. For an inner join, subtract the signed `dropped_left_amount` from `duplicate_net_delta` to get that total. A dropped refund has a negative amount and therefore increases the output total when removed. `dropped_findings` lists the affected keys and sample left-side line numbers. `--join left` is the default and uses the original JSON fields.

## Use it on your files

```sh
# Join using differently named columns and fail a pipeline on duplicate matches
python3 joinsum.py orders.csv customers.csv \
  --left-key customer_id --right-key id --amount amount --fail-on duplicate

# Join on a composite key and emit machine-readable output
python3 joinsum.py orders.csv customers.csv \
  --key customer_id --key region --amount amount --json
```

- Use `--scale 0` for integers or set up to six fractional digits.
- Use `--top N` to control how many duplicate keys and how many dropped keys are shown. Each list is ranked by absolute amount affected, then by affected row count. The report samples up to five starting file lines per side and key.
- `--fail-on duplicate` checks for duplicated **matches**, including ones with zero financial impact. `--fail-on unmatched` checks for unmatched left rows. Repeat the option to check both.
- Exit codes are `0` for a completed audit with no requested failures, `1` when a requested condition is found, and `2` for invalid input or usage. JSON amounts are fixed-point strings.

## Set an amount limit for CI

```sh
joinsum orders.csv customers.csv --key customer_id --amount amount --join inner --max-absolute-impact 25.00 --json
```

JoinSum sums the absolute values of duplicated amounts and, for an inner join, dropped amounts. For example, duplicating 10.00 and dropping 10.00 gives an impact of 20.00 and a net change of zero. An impact above the limit exits with code 1 after printing the report. An impact equal to the limit passes this check. Use the same decimal precision as `--scale`. You can combine the limit with `--fail-on` to check row-level conditions too.

## Hide join keys in a report

```sh
joinsum orders.csv customers.csv --key customer_id --amount amount --join inner --redact-keys --json
```

`--redact-keys` hides the values for all components of a join key in duplicate and dropped findings. JSON keeps the `key` field with a value of `null`. Terminal reports display `[redacted]`. Counts, amounts, sample source line numbers, and exit codes still work as usual. The option applies to reports. Input error messages can still include paths and column names.

## Join files with different export formats

```sh
joinsum orders.csv customers.csv --key customer_id --amount amount \
  --left-encoding gb18030 --left-delimiter semicolon
```

This reads a GB18030, semicolon-separated left file and a UTF-8, comma-separated right file. Set a common format with `--encoding` and `--delimiter`, or override either option for one file with the corresponding `--left-*` or `--right-*` flag.

Supported encodings are `utf-8` (default, with optional BOM), `utf-16` (with BOM), `gb18030`, and `cp1252`. Supported delimiters are `comma` (default), `tab`, and `semicolon`. Use the encoding and delimiter supplied by each exporter.

## What it calculates

JoinSum uses the first row as the header. Keys use exact, case-sensitive text equality, so `001` and `1` remain distinct. Empty key components never match. A left join keeps unmatched left rows once, and an inner join drops them. Amounts are signed decimal numbers such as `-25.00`, with a period as the decimal separator and no currency symbols, grouping separators, or implicit rounding. All calculations use integer arithmetic at the selected scale.

The tool reads both files locally and computes totals from key counts. It keeps unique right-hand keys and duplicate match findings in memory, plus unmatched left keys in inner mode. Reports include sample source line numbers and show join-key values by default.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

MIT licensed.
