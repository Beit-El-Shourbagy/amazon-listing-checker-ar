from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import urlparse

ALIASES = {
    "sku": {"sku", "seller sku", "item sku", "merchant sku", "stock keeping unit",
            "كود المنتج", "رمز المنتج",
            # Seller Central reports (e.g. the Listing Quality report)
            # label the SKU «رقم تخزين السلعة» (stock-keeping number).
            "رقم تخزين السلعة",
            # Blocked-models lists fall back to the catalog product
            # ID when a row has no SKU yet: sku_or_product_id.
            "sku or product id", "product id or sku"},
    "title": {"title", "product title", "item name", "product name", "اسم المنتج", "عنوان المنتج", "اسم السلعة",
              "الاسم", "عنوان أمازون", "اسم أمازون", "عنوان الموقع", "اسم الموقع",
              "الموديل", "اسم الموديل", "العنوان الجديد"},
    "price": {"price", "standard price", "your price", "current price",
              "sale price", "regular price", "final price",
              "السعر", "سعر البيع", "سعر المنتج", "سعر الموقع", "سعر أمازون"},
    "quantity": {"quantity", "qty", "stock", "inventory", "stock quantity",
                 "available quantity", "الكمية", "المخزون"},
    "image": {"main image url", "image url", "main image", "صورة رئيسية", "رابط الصورة",
              "عنوان url الرئيسي للصورة", "رابط الصورة الرئيسية"},
    "weight": {"item weight", "package weight", "weight", "الوزن", "وزن المنتج", "وزن السلعة"},
    "length": {"item length", "package length", "length", "depth", "item depth",
               "package depth", "depth or longest", "longest side",
               "length depth", "depth length", "longest",
               "الطول", "طول المنتج", "طول السلعة", "العمق", "الطول العمق",
               "القطر أو الطول", "الطول أو القطر",
               "طول الحافة الأطول للمنتج"},
    "width": {"item width", "package width", "width", "diameter", "item diameter",
              "width diameter", "diameter width",
              "العرض", "عرض المنتج", "عرض السلعة", "القطر", "قطر المنتج", "القطر العرض",
              "القطر أو العرض", "العرض لو مستطيل",
              "عرض الحافة الأقصر للمنتج"},
    "height": {"item height", "package height", "height", "الارتفاع", "ارتفاع السلعة", "ارتفاع القطعة",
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
    ("weight", re.compile(r"^item_(?:package_)?weight\[.*\]#\d+\.value$")),
    # Dimensions arrive either as one compound attribute
    # (item_length_width_height / item_dimensions /
    # item_package_dimensions, with .length/.width/.height parts) or
    # as single attributes (item_length, item_width, ...).
    ("length", re.compile(r"^(?:item_length_width_height|item_dimensions|item_package_dimensions)\[.*\]#\d+\.length\.value$"
                          r"|^item_(?:length|depth)\[.*\]#\d+\.value$")),
    ("width", re.compile(r"^(?:item_length_width_height|item_dimensions|item_package_dimensions)\[.*\]#\d+\.width\.value$"
                         r"|^item_(?:width|diameter)\[.*\]#\d+\.value$")),
    ("height", re.compile(r"^(?:item_length_width_height|item_dimensions|item_package_dimensions)\[.*\]#\d+\.height\.value$"
                          r"|^item_height\[.*\]#\d+\.value$")),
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


# Amazon's Listing Quality report («التوصيات» sheet: «رقم تخزين
# السلعة», «اسم المنتج», «اسم الصفة», «مسار الصفة», «نوع المشكلة»)
# and sellers' attribute audits (sku, attribute, filled_value, ...)
# are long-format: one row per recommended/filled attribute, so the
# same SKU and title legitimately repeat across rows and there is no
# price, quantity, or image to demand. Treating such a file as a
# listing file produced thousands of false duplicate/missing issues
# on a real 6,101-row quality report. A column naming the attribute
# (or the issue type) is the marker; values that are present are
# still checked, title problems once per product.
_ATTRIBUTE_ROW_LABELS = {
    "attribute", "attribute name", "attribute path", "issue type",
    "اسم الصفة", "مسار الصفة", "الصفة", "نوع المشكلة",
}


def _is_long_format(headers: Iterable[object]) -> bool:
    return any(_normalise_header(header) in _ATTRIBUTE_ROW_LABELS
               for header in headers)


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
    # Plural working-file columns holding several URLs in one cell,
    # separated by "|" or ";" (e.g. ``image_urls``, ``other_images``).
    "image urls", "images", "product images", "gallery images",
    "other images", "additional images", "alternate images",
    "other image urls", "additional image urls", "alternate image urls",
    "alternative image urls", "secondary image urls", "all images",
    "alternative jpg png", "alt image", "alt image url",
    # Image audits collect the offending URLs by format
    # (webp_urls, submitted_webp_images, submitted_webp), and
    # upload-file comparisons list all_file_image_urls.
    "webp", "webp urls", "webp images", "webp image urls",
    "all file image urls", "file image urls", "file images",
    "صور المنتج", "روابط الصور", "الصور الإضافية",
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
    # Working lists decorate headers: a fill-in emoji («✍️ الوزن»),
    # a parenthetical unit or marketplace note («سعر الموقع (جنيه)»,
    # «الكمية (EG)»), and slash compounds («القطر/العرض»). None of
    # that changes which field the column is.
    text = str(value or "").strip().lower()
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"[^\w\s]", " ", text.replace("_", " "))
    return re.sub(r"\s+", " ", text).strip()


# Sellers' working spreadsheets (the files listings are prepared in
# before they reach an Amazon template) name columns with a channel
# prefix and/or a unit, currency, or language suffix: ``amazon_title_ar``,
# ``amazon_price_egp``, ``website_current_price``, ``weight_kg``,
# ``height_cm``. Strip those decorations before matching the aliases so
# such files are checked instead of falsely reporting the price or
# title column as missing.
_CHANNEL_PREFIXES = {"amazon", "website", "site", "web"}
_HEADER_SUFFIXES = {
    "egp", "sar", "aed", "kwd", "qar", "usd", "eur",
    "kg", "g", "gram", "grams", "cm", "mm", "m", "meter", "meters",
    "ar", "en", "arabic", "english", "العربية", "الإنجليزية",
    "المنشور", "المنشورة",
}
# Audit and re-check spreadsheets qualify a field with where the value
# came from or when it was taken: ``catalog_title``, ``title_catalog``,
# ``main_image_used_or_catalog``, ``submitted_main_image``,
# ``price_now`` / ``weight_now``. The qualifier does not change which
# field the column is, so it is stripped like a channel prefix.
# Conditional or metadata columns are deliberately not stripped:
# ``amazon_price_if_ready`` is empty for rows that are not ready, so it
# must not replace a complete price column, and ``weight_source`` /
# ``is_in_stock_now`` describe the data rather than carrying a weight
# or a quantity.
_QUALIFIER_PREFIXES = {"catalog", "catalogue", "submitted", "published",
                       "arabic", "english",
                       # Verification lists snapshot the official
                       # export (export_price, export_qty,
                       # export_image_url) and the upload file
                       # itself (xlsm_title).
                       "export", "xlsm"}
_QUALIFIER_SUFFIXES = {"catalog", "catalogue", "now", "used", "or",
                       # main_image_url_file: the image as it stands
                       # in the upload file, next to the catalog one.
                       "file"}
# Rewrite/audit sheets carry the replacement value next to the one it
# replaces: ``new_title_ar`` (712 rewritten titles in one real file)
# is the title being prepared, so it wins over a plain, catalog, or
# website column, while ``old_title`` / ``previous_title`` is history
# and must never be checked as the listing title at all.
_PREFERRED_PREFIXES = {"new", "updated", "revised"}
_STALE_TOKENS = {"old", "previous", "original", "former"}
_ARABIC_QUALIFIER_TOKENS = {"المنشور", "المنشورة"}


def _is_stale_header(header: object) -> bool:
    tokens = _normalise_header(header).split()
    return bool(tokens) and (tokens[0] in _STALE_TOKENS
                             or tokens[-1] in _STALE_TOKENS)


def _header_variants(normalised: str) -> list[str]:
    tokens = normalised.split()
    variants = [normalised]
    stripped = list(tokens)
    while len(stripped) > 1 and stripped[-1] in _HEADER_SUFFIXES | _QUALIFIER_SUFFIXES:
        stripped.pop()
        variants.append(" ".join(stripped))
    while len(stripped) > 1 and stripped[0] in _CHANNEL_PREFIXES | _QUALIFIER_PREFIXES | _PREFERRED_PREFIXES:
        stripped.pop(0)
        variants.append(" ".join(stripped))
    return variants


def _field_for_header(header: object) -> str | None:
    raw = str(header or "").strip().lower()
    for field, pattern in _ATTRIBUTE_PATTERNS:
        if pattern.match(raw):
            return field
    if _is_stale_header(header):
        return None
    normalised = _normalise_header(header)
    for variant in _header_variants(normalised):
        for field, aliases in ALIASES.items():
            if variant in aliases:
                return field
    for variant in _header_variants(normalised):
        numbered = _NUMBERED_IMAGE_LABEL.match(variant)
        if numbered and int(numbered.group(1)) == 1:
            return "image"
    # Localised Amazon labels often carry a marketplace suffix, e.g.
    # «الكمية (EG)» or «سعر البيع EGP (قم بالبيع على أمازون, EG)».
    if normalised.startswith("الكمية"):
        return "quantity"
    if normalised.startswith("سعر البيع"):
        return "price"
    return None


def _header_priority(header: object) -> int:
    # When a working file carries both channels (``website_title`` and
    # ``amazon_title_ar``), the Amazon column is the one being prepared
    # for upload, so it wins over a plain column. A replacement column
    # (``new_title_ar``) is the value being prepared next, so it wins
    # over plain, qualified, and website columns. A source/time
    # qualified column (``catalog_title``, ``price_now``,
    # ``published_depth_cm``) is a snapshot of the field, so a plain
    # column wins over it, but it still wins over a website column.
    # Package attributes (``item_package_dimensions``) describe the
    # box, not the product, so item dimensions win over them when a
    # template carries both.
    raw = str(header or "").strip().lower()
    tokens = _normalise_header(header).split()
    if tokens and (tokens[0] == "amazon" or "أمازون" in tokens):
        return 0
    if tokens and tokens[0] in _PREFERRED_PREFIXES:
        return 1
    if tokens and (tokens[0] == "xlsm" or tokens[-1] == "file"):
        # The value as it stands in the upload file (xlsm_title,
        # main_image_url_file) is what Amazon received, so it wins
        # over catalog/export snapshots and website columns.
        return 1
    if tokens and (tokens[0] in _CHANNEL_PREFIXES or "الموقع" in tokens):
        return 5
    if tokens and tokens[0] == "submitted":
        # What was actually submitted beats export/catalog snapshots
        # of the same field (an export image column can be empty
        # even for listings whose submitted image is known).
        return 3
    if raw.startswith("item_package_"):
        return 4
    if any(token in _QUALIFIER_PREFIXES | _QUALIFIER_SUFFIXES
           | _ARABIC_QUALIFIER_TOKENS for token in tokens):
        return 4
    return 2


def _field_map(headers: Iterable[object]) -> dict[str, str]:
    result: dict[str, str] = {}
    priorities: dict[str, int] = {}
    for header in headers:
        field = _field_for_header(header)
        if field is None:
            continue
        priority = _header_priority(header)
        if field not in result or priority < priorities[field]:
            result[field] = str(header)
            priorities[field] = priority
    return result


def _field_columns(headers: Iterable[object]) -> dict[str, list[str]]:
    # Every column naming a field, best first. A working file often
    # carries the prepared Amazon value only for the rows already
    # done (one real recovered-candidates file had ``amazon_title_ar``
    # for 57 of 1,455 rows next to a complete ``website_title``), and
    # a verification list has export/submitted values only for the
    # rows that reached Amazon. Checking only the winning column
    # reported those rows' titles/prices/images as missing by the
    # thousand, so each row falls back to the next column when the
    # preferred cell is empty; the preferred value still wins
    # wherever it exists.
    columns: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
    for index, header in enumerate(headers):
        field = _field_for_header(header)
        if field is not None:
            columns[field].append((_header_priority(header), index, str(header)))
    return {field: [name for _, _, name in sorted(entries)]
            for field, entries in columns.items()}


def _is_other_image_header(header: object) -> bool:
    raw = str(header or "").strip().lower()
    if _OTHER_IMAGE_ATTRIBUTE.match(raw):
        return True
    if _is_stale_header(header):
        return False
    normalised = _normalise_header(header)
    for variant in _header_variants(normalised):
        numbered = _NUMBERED_IMAGE_LABEL.match(variant)
        if numbered:
            return int(numbered.group(1)) >= 2
        # Drop a trailing column number: "other image url2",
        # «رابط الصورة الإضافية 2», or a "(2)" suffix added by load_rows
        # when a template repeats the same header label. Qualified
        # audit columns (``submitted_other_images``,
        # ``catalog_image_urls``) reduce to a label the same way.
        label = re.sub(r"\s*\(?\d+\)?$", "", variant).strip()
        if label in _OTHER_IMAGE_LABELS:
            return True
    return False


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


_PLACEHOLDERS = {"-", "–", "—", "−", "n/a", "na", "none", "null", "nan"}
# Script-generated working files leak Python placeholders for an
# unknown range, e.g. a dimension cell holding "(None, None)".
_PLACEHOLDER_TUPLE = re.compile(
    r"^\(\s*(?:none|null|nan)?\s*(?:,\s*(?:none|null|nan)?\s*)+\)$")


def _text(value: object) -> str:
    # Sellers mark a cell that does not apply with a dash; that is an
    # empty cell, not an invalid number or a one-character title.
    text = "" if value is None else str(value).strip()
    if text.casefold() in _PLACEHOLDERS or _PLACEHOLDER_TUPLE.match(text.casefold()):
        return ""
    return text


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
    field_columns = _field_columns(rows[0].keys())
    other_image_columns = _other_image_columns(rows[0].keys())
    action_column = _record_action_column(rows[0].keys())
    relaxed = [_is_partial_or_delete(row.get(action_column)) if action_column else False
               for row in rows]
    long_format = _is_long_format(rows[0].keys())
    issues: list[Issue] = []

    # A file made only of partial-update/delete rows, or a long-format
    # attribute report/audit, may legitimately omit the full-listing
    # columns altogether; only the SKU is required.
    required_columns = ("sku",) if all(relaxed) or long_format else REQUIRED
    for field in required_columns:
        if field not in fields:
            issues.append(Issue(1, "", field, "missing_column", f"العمود المطلوب غير موجود: {field}.", f"Required column is missing: {field}."))

    sku_rows: dict[str, list[int]] = defaultdict(list)
    title_rows: dict[str, list[int]] = defaultdict(list)
    seen_titles: set[tuple[str, str]] = set()

    for offset, row in enumerate(rows, start=2):
        is_relaxed = relaxed[offset - 2] or long_format
        values = {field: next((row.get(column) for column in columns
                                if _text(row.get(column))), None)
                  for field, columns in field_columns.items()}
        sku = _text(values.get("sku"))
        title = _text(values.get("title"))
        # In a long-format report the same product repeats once per
        # attribute; that is not a duplicated listing.
        if sku and not long_format:
            sku_rows[sku.casefold()].append(offset)
        if title and not long_format:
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

        # A long-format report repeats the title on every attribute
        # row; report its problems once per product, not per row.
        title_key = (sku.casefold(), re.sub(r"\s+", " ", title.casefold()))
        if title and not (long_format and title_key in seen_titles):
            seen_titles.add(title_key)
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
        # Working files often pack several URLs into one cell separated
        # by "|" or ";" (``image_urls``, ``other_images``); check every
        # URL, but report each problem once per column and row.
        for column in other_image_columns:
            cell = _text(row.get(column))
            if not cell:
                continue
            urls = [part.strip() for part in re.split(r"[|;\n]", cell) if part.strip()]
            invalid = [url for url in urls
                       if urlparse(url).scheme not in {"http", "https"}
                       or not urlparse(url).netloc]
            webp = [url for url in urls if url not in invalid
                    and urlparse(url).path.lower().endswith(".webp")]
            if invalid:
                count = f" ({len(invalid)})" if len(invalid) > 1 else ""
                issues.append(Issue(offset, sku, "other_image", "invalid_other_image_url",
                                    f"رابط صورة إضافية غير صالح في العمود {column}{count}.",
                                    f"Additional image URL in column {column} is invalid{count}."))
            if webp:
                count = f" ({len(webp)})" if len(webp) > 1 else ""
                issues.append(Issue(offset, sku, "other_image", "webp_other_image",
                                    f"صورة إضافية WebP في العمود {column}{count}؛ استخدم JPG أو PNG عند الحاجة.",
                                    f"Additional image in column {column} is WebP{count}; use JPG or PNG when required."))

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
