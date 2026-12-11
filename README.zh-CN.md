# JoinSum

JoinSum 检查 CSV 左连接或内连接是否会重复计入金额或丢弃记录，并把问题定位到原文件行号。适用于核对订单、退款和报表导出。

[English](README.md) · Python 3.9+ · 无第三方运行时依赖

## 安装命令

从 [GitHub 发布页](https://github.com/KAYSON-source/joinsum/releases/tag/v0.5.0) 下载 `.whl` 文件，在下载目录运行以下命令。安装后可以在任意目录运行 `joinsum`。

```sh
python3 -m pip install ./joinsum-0.5.0-py3-none-any.whl
joinsum --version
joinsum orders.csv customers.csv --key customer_id --amount amount
```

如果系统管理 Python 环境，请先创建并激活虚拟环境。Windows 上可用 `py -3 -m pip` 代替 `python3 -m pip`。如果已经克隆了源码，也可以在仓库根目录执行 `python3 -m pip install .`。

## 跑个例子

下载或克隆仓库，在仓库根目录运行：

```sh
python3 joinsum.py examples/orders.csv examples/customers.csv --key customer_id --amount amount
```

Windows 上如果没有 `python3` 命令，可以用 `py -3`。

示例中，客户 `C104` 在右表第 2、4 行都出现了，导致左表第 2、4、5 行的订单各被重复计入一次。记录从 5 行变为 8 行，金额从 532.50 变为 763.00，净增 230.50。重复计入项的绝对值之和是 280.50，便于识别被退款抵消的重复计入。

## 检查内连接

```sh
python3 joinsum.py examples/orders.csv examples/customers.csv --key customer_id --amount amount --join inner
```

内连接得到 7 行，合计 701.00。重复匹配增加 230.50，未匹配的客户 `C999` 使左表第 6 行的 62.00 被丢弃，合计净增 168.50。即使两个变化相抵，报告也会分别列出金额和行号。

JSON 里的 `net_delta` 是总额变化。内连接的 `duplicate_net_delta` 是重复计入的金额变化，减去带符号的 `dropped_left_amount` 就得到总额变化。被丢弃的退款金额为负，移除它会增加总额。`--top N` 分别限制列出的重复键和丢弃键数量。

## 用自己的文件

```sh
python3 joinsum.py 订单.csv 客户.csv --left-key 客户编号 --right-key 编号 --amount 实付金额
```

- 同名关联列用 `--key`，组合键重复传入对应参数。
- `--json` 输出 JSON。加 `--fail-on duplicate` 可在存在重复匹配时让命令返回退出码 1，加 `--fail-on unmatched` 可检查左表未匹配记录。
- 关联值按原文匹配，保留前导零、空格和大小写。空键不匹配。默认左连接保留未匹配的左表行，内连接丢弃这些行。
- 金额以点号作为小数分隔符，不含货币符号和千位分隔符。默认最多两位小数，可用 `--scale` 改为 0–6 位。
- 文件在本地读取，报告默认显示部分关联键值和行号。内存占用随右表唯一键和匹配问题数量增长，内连接还会记录未匹配的左表键。

## 在自动对账中设置金额阈值

```sh
joinsum 订单.csv 客户.csv --key 客户编号 --amount 实付金额 --join inner --max-absolute-impact 25.00 --json
```

JoinSum 会累加每笔重复计入金额的绝对值。内连接还会计入丢弃金额的绝对值。例如，多计 10.00、少计 10.00 时，净变化为零，累计影响金额为 20.00。累计影响金额超过阈值时，命令会先输出报告，再以状态码 1 退出。刚好等于阈值时通过此项检查。阈值的小数位数受 `--scale` 限制，也可与 `--fail-on` 一起使用。

## 隐藏报告中的关联键

```sh
joinsum 订单.csv 客户.csv --key 客户编号 --amount 实付金额 --join inner --redact-keys --json
```

`--redact-keys` 会隐藏重复和丢弃明细里的关联键值，组合键的每一列都会隐藏。终端显示 `[redacted]`，JSON 的 `key` 字段为 `null`。报告仍包含金额、行数和原表行号，检查退出码照常生效。输入错误消息仍可能包含路径和列名。

## 核对不同格式的导出文件

```sh
joinsum 订单.csv 客户.csv --key 客户编号 --amount 实付金额 \
  --left-encoding gb18030 --left-delimiter semicolon
```

这条命令读取 GB18030 编码、分号分隔的订单表，以及默认的 UTF-8 编码、逗号分隔的客户表。可用 `--encoding` 和 `--delimiter` 设置两边的共同格式，用 `--left-*` 或 `--right-*` 单独指定一边。

支持 `utf-8`（默认，可带 BOM）、`utf-16`（带 BOM）、`gb18030` 和 `cp1252`。分隔符可选 `comma`（逗号，默认）、`tab`（制表符）和 `semicolon`（分号）。
