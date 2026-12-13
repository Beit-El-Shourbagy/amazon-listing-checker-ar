from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .checker import check_rows, load_rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="فحص ملفات منتجات أمازون قبل الرفع / Check Amazon listing files before upload")
    parser.add_argument("file", help="CSV, XLSX, or XLSM file")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text")
    parser.add_argument("--output", help="Write the report to this file")
    args = parser.parse_args(argv)

    try:
        rows = load_rows(args.file)
        issues = check_rows(rows)
    except Exception as exc:
        print(f"خطأ / Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        report = json.dumps({"rows": len(rows), "issues": [i.to_dict() for i in issues]}, ensure_ascii=False, indent=2)
    elif issues:
        lines = [f"تم فحص {len(rows)} منتجًا، ووجدنا {len(issues)} ملاحظة:"]
        lines += [f"- صف {i.row} | {i.sku or '-'} | {i.field}: {i.message_ar}" for i in issues]
        report = "\n".join(lines)
    else:
        report = f"تم فحص {len(rows)} منتجًا، ولم نجد مشاكل في الفحوصات الحالية."

    if args.output:
        Path(args.output).write_text(report + "\n", encoding="utf-8")
    else:
        print(report)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
