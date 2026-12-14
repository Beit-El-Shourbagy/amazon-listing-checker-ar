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
    "title": {"title", "product title", "item name", "product name", "اسم المنتج", "عنوان المنتج", "اسم السلعة"},
    "price": {"price", "standard price", "your price", "السعر", "سعر البيع"},
    "quantity": {"quantity", "qty", "stock", "inventory", "الكمية", "المخزون"},
    "image": {"main image url", "image url", "main image", "صورة رئيسية", "رابط الصورة",
              "عنوان url الرئيسي للصورة", "رابط الصورة الرئيسية"},
    "weight": {"item weight", "package weight", "weight", "الوزن", "وزن المنتج", "وزن السلعة"},
    "length": {"item length", "package length", "length", "الطول", "طول المنتج", "طول السلعة",
               "طول الحافة الأطول للمنتج"},
    "width": {"item width", "package width", "width", "العرض", "عرض المنتج", "عرض السلعة",
              "عرض الحافة الأقصر للمنتج"},
    "height": {"item height", "package height", "height", "الارتفاع", "ارتفاع السلعة",
               "الارتفاع من الأعلى إلى الأسفل"},
}

# Amazon Seller Central templates (e.g. Amazon.eg) carry a machine-readable
# attribute-ID row under the localised label row, e.g.
# ``contribution_sku#1.value`` or
# ``purchasable_offer[marketplace_id=...]#1.our_price#1.schedule#1.value_with_tax``.
_ATTRIBUTE_PATTERNS = (
    ("sku", re.compile(r"^contribution_sku#")),
    ("title", re.compile(r"^item_name\[.*\]#\d+\.value$")),
    ("image", re.compile(r"^main_product_image_locator\[.*\]#\d+\.media_location$")),
    ("quantity", re.compile(r"^fulfillment_availability#\d+\.quantity$")),
    ("price", re.compile(r"^purchasable_offer\[.*\]#\d+\.our_price#\d+\.schedule#\d+\.value_with_tax$")),
    ("weight", re.compile(r"^item_weight\[.*\]#\d+\.value$")),
    ("length", re.compile(r"^(?:item_length_width_height|item_dimensions)\[.*\]#\d+\.length\.value$")),
    ("width", re.compile(r"^(?:item_length_width_height|item_dimensions)\[.*\]#\d+\.width\.value$")),
    ("height", re.compile(r"^(?:item_length_width_height|item_dimensions)\[.*\]#\d+\.height\.value$")),
)
REQUIRED = ("sku", "title", "price", "quantity", "image")
DIMENSIONS = ("length", "width", "height")

# Seller Central templates carry a record-action column («إجراء تفاصيل
# المنتج» / "Record Action", attribute ID ``::record_action``). A partial
# update («تحرير (تحديث جزئي)» / "Edit (Partial Update)") intentionally
# carries only the attributes being changed, and a delete row carries
# little more than the SKU, so the full-listing required fields must not
# be demanded from those rows. Values that ARE present are still checked.
_RECORD_ACTION_LABELS = {
    "record action", "product details action",
    "إجراء تفاصيل المنتج", "اجراء تفاصيل المنتج", "إجراء السجل",
}


def _record_action_column(headers: Iterable[object]) -> str | None:
    for header in headers:
        raw = str(header or "").strip().lower()
        if raw.startswith("::record_action") or raw.startswith("record_action"):
            return str(header)
        if _normalise_header(header) in _RECORD_ACTION_LABELS:
            return str(header)
    return None


def _is_partial_or_delete(value: object) -> bool:
    text = _text(value).casefold()
    return ("partial" in text or "تحديث جزئي" in text
            or text.startswith("delete") or text.startswith("حذف"))

# Additional (\"other\") product images. Unlike the main image they are
# optional and a listing may carry several of them, one per column:
# classic flat files use ``other_image_url1`` … ``other_image_url8``,
# newer Seller Central templates use attribute IDs such as
# ``other_product_image_locator_1[marketplace_id=...]#1.media_location``,
# and localised templates label them e.g. «رابط الصورة الإضافية 1».
_OTHER_IMAGE_ATTRIBUTE = re.compile(
    r"^other_(?:product_)?image_(?:locator|url)(?:_\d+)?(?:\[.*\])?#\d+\.media_location$"
    r"|^other_image_url_?\d*$"
)
# Header labels after normalisation and after stripping a trailing
# column number, so «رابط الصورة الإضافية 2» and "Other Image URL2"
# both reduce to an entry below.
_OTHER_IMAGE_LABELS = {
    "other image url", "other image", "additional image url",
    "additional image", "alternate image url", "alternative image url",
    "secondary image url",
    "رابط الصورة الإضافية", "الصورة الإضافية", "رابط صورة إضافية",
    "صورة إضافية", "عنوان url للصورة الإضافية", "عنوان url لصورة إضافية",
    "رابط الصورة الأخرى", "الصورة الأخرى", "رابط صورة أخرى",
    "عنوان url للصورة الأخرى", "صور إضافية", "روابط الصور الإضافية",
    "رابط الصورة الثانية", "رابط الصورة الثالثة",
}
# Some templates number every image column: "Image URL1" is the main
# image and "Image URL2" onwards are additional images.
_NUMBERED_IMAGE_LABEL = re.compile(r"^(?:image url|رابط الصورة)\s*(\d+)$")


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


def _field_for_header(header: object) -> str | None:
    raw = str(header or "").strip().lower()
    for field, pattern in _ATTRIBUTE_PATTERNS:
        if pattern.match(raw):
            return field
    normalised = _normalise_header(header)
    for field, aliases in ALIASES.items():
        if normalised in aliases:
            return field
    numbered = _NUMBERED_IMAGE_LABEL.match(normalised)
    if numbered and int(numbered.group(1)) == 1:
        return "image"
    # Localised Amazon labels often carry a marketplace suffix, e.g.
    # «الكمية (EG)» or «سعر البيع EGP (قم بالبيع على أمازون, EG)».
    if normalised.startswith("الكمية"):
        return "quantity"
    if normalised.startswith("سعر البيع"):
        return "price"
    return None


def _field_map(headers: Iterable[object]) -> dict[str, str]:
    result: dict[str, str] = {}
    for header in headers:
        field = _field_for_header(header)
        if field is not None and field not in result:
            result[field] = str(header)
    return result


def _is_other_image_header(header: object) -> bool:
    raw = str(header or "").strip().lower()
    if _OTHER_IMAGE_ATTRIBUTE.match(raw):
        return True
    normalised = _normalise_header(header)
    numbered = _NUMBERED_IMAGE_LABEL.match(normalised)
    if numbered:
        return int(numbered.group(1)) >= 2
    # Drop a trailing column number: "other image url2",
    # «رابط الصورة الإضافية 2», or a "(2)" suffix added by load_rows
    # when a template repeats the same header label.
    label = re.sub(r"\s*\(?\d+\)?$", "", normalised).strip()
    return label in _OTHER_IMAGE_LABELS


def _other_image_columns(headers: Iterable[object]) -> list[str]:
    return [str(header) for header in headers if _is_other_image_header(header)]


def _is_attribute_row(row: Iterable[object]) -> bool:
    return any(str(value or "").strip().lower().startswith("contribution_sku#") for value in row)


def load_rows(path: str | Path) -> list[dict[str, object]]:
    """Load CSV, XLSX, or XLSM and locate the most plausible header row."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            sheets = [list(csv.reader(handle))]
    elif suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        # Seller Central templates open on an instructions/changes sheet;
        # the listings live on a later sheet («النموذج» / "Template"), so
        # scan every sheet instead of trusting the active one.
        sheets = [[list(row) for row in sheet.iter_rows(values_only=True)]
                  for sheet in workbook.worksheets]
        workbook.close()
    else:
        raise ValueError("Supported formats: .csv, .xlsx, .xlsm")

    raw: list[list[object]] = []
    header_index = None
    best_score = 0
    for sheet_rows in sheets:
        for index, row in enumerate(sheet_rows[:15]):
            score = len(_field_map(row))
            if score > best_score:
                best_score, header_index, raw = score, index, sheet_rows
    if header_index is None or best_score == 0:
        raise ValueError("Could not find a listing header row")

    headers = [str(value).strip() if value is not None else "" for value in raw[header_index]]
    start = header_index + 1
    # Amazon templates put an example row (SKU "ABC123", ...) right after
    # the attribute-ID row; when the label row was chosen instead, both
    # the attribute-ID row and the example row follow it.
    if _is_attribute_row(raw[header_index]):
        start += 1
    elif start < len(raw) and _is_attribute_row(raw[start]):
        start += 2

    # Some templates repeat a header label (e.g. several additional-image
    # columns with the same localised label); keep every column by
    # suffixing repeats instead of silently dropping them.
    seen: Counter[str] = Counter()
    unique_headers: list[str] = []
    for header in headers:
        if header:
            seen[header] += 1
            if seen[header] > 1:
                header = f"{header} ({seen[header]})"
        unique_headers.append(header)

    rows: list[dict[str, object]] = []
    for values in raw[start:]:
        if not any(value not in (None, "") for value in values):
            continue
        record: dict[str, object] = {}
        for i, header in enumerate(unique_headers):
            if header:
                record[header] = values[i] if i < len(values) else None
        rows.append(record)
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
    other_image_columns = _other_image_columns(rows[0].keys())
    action_column = _record_action_column(rows[0].keys())
    relaxed = [_is_partial_or_delete(row.get(action_column)) if action_column else False
               for row in rows]
    issues: list[Issue] = []

    # A file made only of partial-update/delete rows may legitimately
    # omit the full-listing columns altogether; only the SKU is required.
    required_columns = ("sku",) if all(relaxed) else REQUIRED
    for field in required_columns:
        if field not in fields:
            issues.append(Issue(1, "", field, "missing_column", f"العمود المطلوب غير موجود: {field}.", f"Required column is missing: {field}."))

    sku_rows: dict[str, list[int]] = defaultdict(list)
    title_rows: dict[str, list[int]] = defaultdict(list)

    for offset, row in enumerate(rows, start=2):
        is_relaxed = relaxed[offset - 2]
        values = {field: row.get(column) for field, column in fields.items()}
        sku = _text(values.get("sku"))
        title = _text(values.get("title"))
        if sku:
            sku_rows[sku.casefold()].append(offset)
        if title:
            title_rows[re.sub(r"\s+", " ", title.casefold())].append(offset)

        for field in REQUIRED:
            if is_relaxed and field != "sku":
                continue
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

        # Additional images are optional, so empty cells are fine; any
        # URL that is present gets the same checks as the main image.
        for column in other_image_columns:
            other_image = _text(row.get(column))
            if not other_image:
                continue
            parsed = urlparse(other_image)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                issues.append(Issue(offset, sku, "other_image", "invalid_other_image_url",
                                    f"رابط صورة إضافية غير صالح في العمود {column}.",
                                    f"Additional image URL in column {column} is invalid."))
            elif parsed.path.lower().endswith(".webp"):
                issues.append(Issue(offset, sku, "other_image", "webp_other_image",
                                    f"صورة إضافية WebP في العمود {column}؛ استخدم JPG أو PNG عند الحاجة.",
                                    f"Additional image in column {column} is WebP; use JPG or PNG when required."))

        # A partial update may legitimately change a single dimension.
        present_dimensions = [field for field in DIMENSIONS if field in fields and _text(values.get(field))]
        if not is_relaxed and 0 < len(present_dimensions) < 3:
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
