# JoinSum

JoinSum 检查 CSV 左连接是否会重复计算金额，并把问题定位到原文件行号。适用于核对订单、退款和报表导出。

[English](README.md) · Python 3.9+ · 无第三方依赖

## 跑个例子

下载或克隆仓库，在仓库根目录运行：

```sh
python3 joinsum.py examples/orders.csv examples/customers.csv --key customer_id --amount amount
```

Windows 上如果没有 `python3` 命令，可以用 `py -3`。

示例中，客户 `C104` 在右表第 2、4 行都出现了，导致左表第 2、4、5 行的订单各被重复计入一次。记录从 5 行变为 8 行，金额从 532.50 变为 763.00，净增 230.50。重复计入项的绝对值之和是 280.50，便于识别被退款抵消的重复计入。

## 用自己的文件

```sh
python3 joinsum.py 订单.csv 客户.csv --left-key 客户编号 --right-key 编号 --amount 实付金额
```

- 同名关联列用 `--key`，组合键重复传入对应参数。
- `--json` 输出 JSON。加 `--fail-on duplicate` 可在存在重复匹配时让命令返回退出码 1，加 `--fail-on unmatched` 可检查左表未匹配记录。
- 支持 UTF-8（含 BOM）、逗号、制表符和分号分隔。两个文件使用同一种分隔符。
- 关联值按原文匹配，保留前导零、空格和大小写。空键不匹配，左表未匹配的行仍保留一次。
- 金额不含货币符号和千位分隔符。默认最多两位小数，可用 `--scale` 改为 0–6 位。
- 文件在本地读取，报告会显示部分关联键值和行号。首版支持左连接，内存占用随右表唯一键和匹配问题数量增长。
