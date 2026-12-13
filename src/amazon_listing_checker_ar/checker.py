from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import urlparse

ALIASES = {
    "sku": {"sku", "seller sku", "item sku", "merchant sku", "كود المنتج", "رمز المنتج"},
    "title": {"title", "product title", "item name", "product name", "اسم المنتج", "عنوان المنتج"},
    "price": {"price", "standard price", "your price", "السعر", "سعر البيع"},
    "quantity": {"quantity", "qty", "stock", "inventory", "الكمية", "المخزون"},
    "image": {"main image url", "image url", "main image", "صورة رئيسية", "رابط الصورة"},
    "weight": {"item weight", "package weight", "weight", "الوزن", "وزن المنتج"},
    "length": {"item length", "package length", "length", "الطول"},
    "width": {"item width", "package width", "width", "العرض"},
    "height": {"item height", "package height", "height", "الارتفاع"},
}
REQUIRED = ("sku", "title", "price", "quantity", "image")
DIMENSIONS = ("length", "width", "height")


@dataclass(frozen=True)
class Issue:
    row: int
    sku: str
    field: str
    code: str
    message_ar: str
    message_en: str

    def to_dict(self) -> dict:
        return asdict(self)


def _normalise_header(value: object) -> str:
    text = str(value or "").strip().lower().replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", text)


def _field_map(headers: Iterable[object]) -> dict[str, str]:
    result: dict[str, str] = {}
    for header in headers:
        normalised = _normalise_header(header)
        for field, aliases in ALIASES.items():
            if normalised in aliases and field not in result:
                result[field] = str(header)
    return result


def load_rows(path: str | Path) -> list[dict[str, object]]:
    """Load CSV, XLSX, or XLSM and locate the most plausible header row."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            raw = list(csv.reader(handle))
    elif suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet = workbook.active
        raw = [list(row) for row in sheet.iter_rows(values_only=True)]
        workbook.close()
    else:
        raise ValueError("Supported formats: .csv, .xlsx, .xlsm")

    header_index = None
    best_score = 0
    for index, row in enumerate(raw[:15]):
        score = len(_field_map(row))
        if score > best_score:
            best_score, header_index = score, index
    if header_index is None or best_score == 0:
        raise ValueError("Could not find a listing header row")

    headers = [str(value).strip() if value is not None else "" for value in raw[header_index]]
    rows: list[dict[str, object]] = []
    for values in raw[header_index + 1 :]:
        if not any(value not in (None, "") for value in values):
            continue
        rows.append({headers[i]: values[i] if i < len(values) else None for i in range(len(headers)) if headers[i]})
    return rows


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _number(value: object) -> float | None:
    text = _text(value).replace(",", "").replace("EGP", "").replace("جنيه", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def check_rows(rows: list[Mapping[str, object]]) -> list[Issue]:
    if not rows:
        return [Issue(0, "", "file", "empty_file", "الملف لا يحتوي على منتجات.", "The file contains no products.")]
    fields = _field_map(rows[0].keys())
    issues: list[Issue] = []

    for field in REQUIRED:
        if field not in fields:
            issues.append(Issue(1, "", field, "missing_column", f"العمود المطلوب غير موجود: {field}.", f"Required column is missing: {field}."))

    sku_rows: dict[str, list[int]] = defaultdict(list)
    title_rows: dict[str, list[int]] = defaultdict(list)

    for offset, row in enumerate(rows, start=2):
        values = {field: row.get(column) for field, column in fields.items()}
        sku = _text(values.get("sku"))
        title = _text(values.get("title"))
        if sku:
            sku_rows[sku.casefold()].append(offset)
        if title:
            title_rows[re.sub(r"\s+", " ", title.casefold())].append(offset)

        for field in REQUIRED:
            if field in fields and not _text(values.get(field)):
                issues.append(Issue(offset, sku, field, "missing_value", f"قيمة مطلوبة ناقصة: {field}.", f"Required value is missing: {field}."))

        for field in ("price", "quantity", "weight", *DIMENSIONS):
            if field in fields and _text(values.get(field)):
                number = _number(values[field])
                if number is None or number <= 0:
                    issues.append(Issue(offset, sku, field, "invalid_number", f"قيمة {field} يجب أن تكون رقمًا أكبر من صفر.", f"{field} must be a number greater than zero."))

        if title:
            words = [w.casefold() for w in re.findall(r"[\w\u0600-\u06ff]+", title) if len(w) > 2]
            repeated = [word for word, count in Counter(words).items() if count > 1]
            if repeated:
                issues.append(Issue(offset, sku, "title", "repeated_title_words", f"كلمات مكررة في العنوان: {', '.join(repeated)}.", f"Repeated title words: {', '.join(repeated)}."))
            if len(title) > 200:
                issues.append(Issue(offset, sku, "title", "long_title", "العنوان أطول من 200 حرف.", "Title is longer than 200 characters."))

        image = _text(values.get("image"))
        if image:
            parsed = urlparse(image)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                issues.append(Issue(offset, sku, "image", "invalid_image_url", "رابط الصورة الرئيسية غير صالح.", "Main image URL is invalid."))
            elif parsed.path.lower().endswith(".webp"):
                issues.append(Issue(offset, sku, "image", "webp_main_image", "الصورة الرئيسية WebP؛ استخدم JPG أو PNG عند الحاجة.", "Main image is WebP; use JPG or PNG when required."))

        present_dimensions = [field for field in DIMENSIONS if field in fields and _text(values.get(field))]
        if 0 < len(present_dimensions) < 3:
            issues.append(Issue(offset, sku, "dimensions", "incomplete_dimensions", "المقاسات غير مكتملة؛ أدخل الطول والعرض والارتفاع.", "Dimensions are incomplete; provide length, width, and height."))

    for sku, locations in sku_rows.items():
        if len(locations) > 1:
            for row_number in locations:
                issues.append(Issue(row_number, sku, "sku", "duplicate_sku", "كود SKU مكرر في الملف.", "SKU is duplicated in the file."))
    for title, locations in title_rows.items():
        if len(locations) > 1:
            for row_number in locations:
                issues.append(Issue(row_number, "", "title", "duplicate_title", "عنوان المنتج مكرر في الملف.", "Product title is duplicated in the file."))

    return sorted(issues, key=lambda issue: (issue.row, issue.field, issue.code))
