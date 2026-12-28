from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

from .checker import check_rows, load_rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="فحص ملفات منتجات أمازون قبل الرفع / Check Amazon listing files before upload")
    parser.add_argument("file", help="CSV, TSV/TXT (All Listings Report), XLSX, or XLSM file")
    parser.add_argument("--format", choices=("text", "json", "csv"), default="text", help="Report format")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text (compatibility option)")
    parser.add_argument("--output", help="Write the report to this file")
    args = parser.parse_args(argv)

    try:
        rows = load_rows(args.file)
        issues = check_rows(rows)
    except Exception as exc:
        print(f"خطأ / Error: {exc}", file=sys.stderr)
        return 2

    report_format = "json" if args.json else args.format
    if report_format == "json":
        report = json.dumps({"rows": len(rows), "issues": [i.to_dict() for i in issues]}, ensure_ascii=False, indent=2)
    elif report_format == "csv":
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=["row", "sku", "field", "code", "message_ar", "message_en"])
        writer.writeheader()
        writer.writerows(issue.to_dict() for issue in issues)
        report = buffer.getvalue().rstrip("\r\n")
    elif issues:
        lines = [f"تم فحص {len(rows)} منتجًا، ووجدنا {len(issues)} ملاحظة:"]
        lines += [f"- صف {i.row} | {i.sku or '-'} | {i.field}: {i.message_ar}" for i in issues]
        report = "\n".join(lines)
    else:
        report = f"تم فحص {len(rows)} منتجًا، ولم نجد مشاكل في الفحوصات الحالية."

    if args.output:
        Path(args.output).write_text(report + "\n", encoding="utf-8-sig" if report_format == "csv" else "utf-8")
    else:
        print(report)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
