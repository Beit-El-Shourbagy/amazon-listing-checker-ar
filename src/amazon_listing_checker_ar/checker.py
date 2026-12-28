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
            "sku or product id", "product id or sku",
            # The Arabic All Listings Report labels it «sku-البائع».
            "sku البائع"},
    # A bare "name" is the title in source-catalog exports
    # (WooCommerce/Magento); it ranks below an explicit title column
    # in _header_priority so a brand/category "name" never wins.
    "title": {"title", "product title", "item name", "product name", "name",
              "اسم المنتج", "عنوان المنتج", "اسم السلعة",
              "الاسم", "عنوان أمازون", "اسم أمازون", "عنوان الموقع", "اسم الموقع",
              "الموديل", "اسم الموديل", "العنوان الجديد"},
    "price": {"price", "standard price", "your price", "current price",
              "sale price", "regular price", "final price",
              "السعر", "سعر البيع", "سعر المنتج", "سعر الموقع", "سعر أمازون",
              # Arabic WooCommerce export: sale / regular price.
              "سعر التخفيض", "السعر الافتراضي"},
    "quantity": {"quantity", "qty", "stock", "inventory", "stock quantity",
                 "available quantity", "stock qty", "الكمية", "المخزون"},
    "image": {"main image url", "image url", "main image", "صورة رئيسية", "رابط الصورة",
              "عنوان url الرئيسي للصورة", "رابط الصورة الرئيسية",
              # Big-batch preparation files carry the prepared main
              # white-background image as a local path (local_white /
              # white_local / local_white_image) and the URL it will
              # have once uploaded (expected_url, sometimes spelled
              # out as expected_url_verify_200_before_amazon_upload).
              "local white", "white local", "local white image",
              "white image", "expected url", "expected image url"},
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
    # Fix/missing lists are one row per field to fix or missing
    # thing (field_to_fix, what_is_missing), so the same product
    # legitimately repeats; a real 512-row fix list over 301
    # products produced 830 false duplicate issues.
    "field to fix", "what is missing", "missing field",
}


def _is_long_format(headers: Iterable[object]) -> bool:
    return any(_normalise_header(header) in _ATTRIBUTE_ROW_LABELS
               for header in headers)


# Arabic Seller Central templates carry a second template row after
# the ABC123 example row: «يجب حذف هذا السطر. استخدم فقط العربية
# لملء هذا النموذج...» in the SKU cell, everything else empty. It is
# not a product, so reporting it as four missing values (title,
# price, quantity, image) only confuses; report it once, as a row to
# delete before upload, and check the real products around it.
_INSTRUCTION_ROW_PREFIXES = (
    "يجب حذف هذا السطر", "يجب حذف هذا الصف",
    "this row must be deleted", "this row should be deleted",
    "delete this row",
)


def _is_template_instruction_row(sku: str) -> bool:
    return sku.casefold().startswith(_INSTRUCTION_ROW_PREFIXES)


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
    "صور المنتج", "روابط الصور", "الصور الإضافية", "الصور",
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
                       # Full-catalog dumps: dimension_length/width/
                       # height and source_website_price_egp.
                       "dimension", "dimensions", "source",
                       # Verification lists snapshot the official
                       # export (export_price, export_qty,
                       # export_image_url) and the upload file
                       # itself (xlsm_title).
                       "export", "xlsm",
                       # Verification lists snapshot the live page
                       # price (live_price_egp).
                       "live",
                       # Draft/screening lists qualify a value by
                       # how it was obtained or shown:
                       # confirmed_height_cm, displayed_price_egp,
                       # feed_price (the price in the feed).
                       "confirmed", "displayed", "feed"}
_QUALIFIER_SUFFIXES = {"catalog", "catalogue", "now", "used", "or", "draft", "feed", "live",
                       # Draft rows name the replacement value with a
                       # trailing "new" (amazon_title_new) and a
                       # snapshot price with "shown"
                       # (website_price_shown_egp).
                       "new", "shown",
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
    # A prepared channel price names its markup multiplier:
    # amazon_price_x135 is the Amazon price at website x 1.35.
    while len(stripped) > 1 and (stripped[-1] in _HEADER_SUFFIXES | _QUALIFIER_SUFFIXES
                                 or re.fullmatch(r"x\d+", stripped[-1])):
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
    if normalised.split()[:2] == ["expected", "url"]:
        return "image"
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
    if tokens == ["name"]:
        return 4
    if tokens and (tokens[0] == "amazon" or "أمازون" in tokens):
        return 0
    if tokens and tokens[0] in _PREFERRED_PREFIXES:
        return 1
    if "new" in tokens:
        # amazon_title_new / title_new is the replacement being
        # prepared, so it wins over a plain column like new_title.
        return 1
    if tokens and (tokens[0] == "xlsm" or tokens[-1] == "file"):
        # The value as it stands in the upload file (xlsm_title,
        # main_image_url_file) is what Amazon received, so it wins
        # over catalog/export snapshots and website columns.
        return 1
    if tokens and (tokens[0] in _CHANNEL_PREFIXES or "الموقع" in tokens):
        return 5
    if tokens and tokens[0] == "expected":
        # The URL the prepared image will have once uploaded beats
        # the local path it travels as before upload.
        return 3
    if tokens and tokens[0] in {"local", "white"}:
        return 4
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
    """Load CSV, TSV/TXT, XLSX, or XLSM and locate the header row."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv", ".txt"}:
        # Seller Central's All Listings Report downloads as a
        # tab-delimited .txt; a .csv saved from it keeps the tabs.
        with path.open(newline="", encoding="utf-8-sig") as handle:
            sample = handle.read(8192)
            handle.seek(0)
            first_line = sample.splitlines()[0] if sample.splitlines() else ""
            delimiter = "\t" if suffix in {".tsv", ".txt"} or \
                first_line.count("\t") > first_line.count(",") else ","
            sheets = [list(csv.reader(handle, delimiter=delimiter))]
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
        raise ValueError("Supported formats: .csv, .tsv, .txt, .xlsx, .xlsm")

    raw: list[list[object]] = []
    header_index = None
    best_score = 0
    for sheet_rows in sheets:
        for index, row in enumerate(sheet_rows[:15]):
            score = len(_field_map(row))
            if score > best_score:
                best_score, header_index, raw = score, index, sheet_rows
    if header_index is None or best_score == 0:
        # Sellers keep already-uploaded / excluded SKUs as a plain
        # one-SKU-per-line list with no header row at all. That is
        # checkable (SKU uniqueness), not an unreadable file.
        values = [str(row[0]).strip() for sheet_rows in sheets
                  for row in sheet_rows
                  if len(row) == 1 and str(row[0] or "").strip()]
        if len(values) >= 2 and all(not any(ch.isspace() for ch in value)
                                     for value in values):
            return [{"sku": value} for value in values]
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


_TITLE_STOPWORDS = {
    "and", "with", "for", "the", "of", "in", "on", "by", "per",
    "from", "to", "or", "an", "at", "as", "is", "are",
    "على", "إلى", "الى", "في", "من", "عن", "مع", "ذو", "ذات",
    "بين", "عند", "بعد", "قبل", "غير", "أو", "او", "ثم",
}


_PLACEHOLDERS = {"-", "–", "—", "−", "n/a", "na", "none", "null", "nan",
                 # Arabic evidence cells say the value is unknown:
                 # «لا يوجد» (none) / «غير مذكور» (not stated).
                 "لا يوجد", "لا توجد", "غير مذكور", "غير مذكورة",
                 "غير معروف", "غير معروفة", "لا شيء"}
# Preparation files put a status note in the image cell when no
# image exists yet («لم تُصنع — محجوب بيانات», «مرفوضة — محتاجة
# تصوير على أبيض», "not made yet - blocked"). That is a missing
# image, not an invalid URL.
_STATUS_NOTE_PREFIXES = (
    "لم تُصنع", "لم تصنع", "مرفوضة", "مرفوض", "نظيفة",
    "not made", "not yet made", "rejected", "clean",
)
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
    # «غير مذكور؛ معروض بجانب آخر» still states no value.
    for placeholder in _PLACEHOLDERS:
        if text.casefold().startswith(placeholder) and \
                text[len(placeholder):len(placeholder) + 1] in "؛;,،(":
            return ""
    for prefix in _STATUS_NOTE_PREFIXES:
        rest = text[len(prefix):].lstrip() if text.casefold().startswith(prefix) else ""
        # «مرفوضة بصريًا: …» / «مرفوضة كلها: …» put one adverb
        # between the status word and its separator.
        if rest and (rest[0] in "؛;,،(—–-:"
                     or re.match(r"^\S+\s*[:：—–-]", rest)):
            return ""
    return text


_ARABIC_NUMBER_WORDS = {
    "واحد": 1, "واحدة": 1, "اثنان": 2, "اثنين": 2, "اتنين": 2,
    "ثلاثة": 3, "ثلاث": 3, "أربعة": 4, "اربعة": 4, "أربع": 4,
    "خمسة": 5, "خمس": 5, "ستة": 6, "ست": 6, "سبعة": 7, "سبع": 7,
    "ثمانية": 8, "ثماني": 8, "تسعة": 9, "تسع": 9, "عشرة": 10, "عشر": 10,
    "عشرون": 20, "ثلاثون": 30, "أربعون": 40, "خمسون": 50,
    "ستون": 60, "سبعون": 70, "ثمانون": 80, "تسعون": 90,
    "مائة": 100, "مئة": 100,
}
_UNIT_WORDS = re.compile(
    r"\b(?:egp|kg|g|cm|mm|m)\b|كيلوجرام|كيلوغرام|كجم|كيلو|"
    r"سنتيمتر|سنتي|سم|متر|جرام|غرام|جم|جنيه|قطعة|قطع|حوالي|تقريبًا|تقريبا",
    re.IGNORECASE)


def _number(value: object) -> float | None:
    # Evidence cells carry the unit (and sometimes an approximation
    # or an Arabic number word): «حوالي 12 كجم (وزن تقريبي)»,
    # «ثمانية كيلوجرام», «40 سم». The number is still the value.
    text = _text(value).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    text = re.sub(r"\([^)]*\)", " ", text)
    text = _UNIT_WORDS.sub(" ", text.replace(",", ""))
    text = re.sub(r"\s+", " ", text).strip()
    if text in _ARABIC_NUMBER_WORDS:
        return float(_ARABIC_NUMBER_WORDS[text])
    try:
        return float(text)
    except ValueError:
        return None


# Source-catalog exports carry parent products and their variations
# (WooCommerce "parent" / «الأب», holding the parent SKU or "id:123").
# Variations legitimately share the parent's name, so a shared title
# inside one parent family is not a duplicated listing.
_PARENT_LABELS = {"parent", "parent id", "parent sku", "parent product id",
                  "الأب", "الاب"}
_ID_LABELS = {"id", "product id", "المعرف"}


def _parent_column(headers: Iterable[object]) -> str | None:
    for header in headers:
        if _normalise_header(header) in _PARENT_LABELS:
            return str(header)
    return None


def _identifier(value: object) -> str:
    text = _text(value).casefold()
    return text[3:].strip() if text.startswith("id:") else text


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
    # A partial import file (e.g. a WooCommerce dimension update:
    # ID, SKU, width, height) carries an identifier plus only the
    # optional fields being changed and none of the full-listing
    # columns, so those must not be demanded; present values and
    # SKU uniqueness are still checked.
    # The same holds for a media-upload list (SKU plus the image
    # columns being uploaded, no title/price/quantity) and for an
    # examined/screening list (SKU, a snapshot price, and a
    # status/verdict with its reason): present values and SKU
    # uniqueness are checked, full-listing columns are not demanded.
    normalised_headers = {_normalise_header(header) for header in rows[0].keys()}
    # A census / missing-models list is the same screening shape
    # with the title and prepared price it does carry: a bucket
    # saying why each model is blocked and a needed column saying
    # what is still missing, and no image or quantity column.
    examined_list = (bool(normalised_headers
                          & {"status", "verdict", "bucket", "result",
                             "fetch status"})
                     and bool(normalised_headers
                              & {"reason", "needed", "what is needed",
                                 "evidence", "evidence short", "note",
                                 "block or note"})
                     and "quantity" not in fields
                     # An inspection list may carry the image as a
                     # status column next to its verdict and
                     # block_or_note; that is still screening, not
                     # an upload file. A present image URL/path is
                     # still validated below.
                     and ("image" not in fields
                          or "block or note" in normalised_headers))
    # A multi-size screening list (SKU, the sizes a model comes in,
    # composite per-size prices, and a note/evidence/action column)
    # records why a model is held for one-size-per-listing; it is
    # not an upload file missing image/price/quantity columns. A
    # blank SKU there is still reported.
    multi_size_list = (bool(normalised_headers & {"sizes", "sizes cm"})
                       and bool(normalised_headers
                                & {"note", "evidence", "action",
                                   "price per size"})
                       and not any(field in fields
                                   for field in ("image", "quantity")))
    # Preparation/draft rows (the title/price/image being prepared,
    # with evidence, the source product URL, a verdict, or a
    # pending-before-upload note) set stock in the upload template,
    # so a missing quantity column there is the stage, not a
    # defect. Title/price/image are still demanded and checked.
    preparation_list = bool(normalised_headers
                            & {"evidence", "product url", "verdict",
                               "block or note", "pending before upload",
                               "pending owner decision", "pending"})
    # A SKU-only list (already-uploaded / excluded SKUs) is checked
    # for SKU uniqueness; it never claimed the listing columns.
    sku_only_list = set(fields) == {"sku"} and not other_image_columns
    # Seller Central's All Listings Report is a snapshot of what is
    # live (listing-id/«رقم-العرض», asin1, status/«الحالة»), not an
    # upload file, and Amazon leaves its image-url column blank for
    # every row. Demanding an image there reports thousands of
    # false missing images; the fields it does carry (SKU, title,
    # price, quantity, duplicates) are still checked, and an image
    # URL that is present is still validated.
    all_listings_report = (
        bool(normalised_headers & {"asin1", "asin", "listing id", "رقم العرض"})
        and bool(normalised_headers & {"status", "الحالة", "add delete",
                                       "إضافة حذف"}))
    # A dimension-import template may also carry a "Sale price"
    # column, empty on the rows whose price is not changing and
    # filled on the one whose is; identifier plus the fields being
    # changed (dimensions/weight/image, and that price) is still a
    # partial import, not a listing file missing its title,
    # quantity, and image columns. Present values are checked.
    if ("sku" in fields
            and not any(field in fields for field in ("title", "quantity"))
            and (any(field in fields for field in ("weight", "image", *DIMENSIONS))
                 or other_image_columns)
            or ("sku" in fields and examined_list)
            or ("sku" in fields and multi_size_list)
            or sku_only_list):
        relaxed = [True] * len(rows)
    issues: list[Issue] = []

    # A file made only of partial-update/delete rows, or a long-format
    # attribute report/audit, may legitimately omit the full-listing
    # columns altogether; only the SKU is required.
    required_columns = ("sku",) if all(relaxed) or long_format else REQUIRED
    if all_listings_report and not all(relaxed):
        required_columns = tuple(field for field in required_columns
                                 if field != "image")
    if preparation_list and not all(relaxed):
        required_columns = tuple(field for field in required_columns
                                 if field != "quantity")
    for field in required_columns:
        if field not in fields:
            issues.append(Issue(1, "", field, "missing_column", f"العمود المطلوب غير موجود: {field}.", f"Required column is missing: {field}."))

    sku_rows: dict[str, list[int]] = defaultdict(list)
    title_rows: dict[str, list[int]] = defaultdict(list)
    seen_titles: set[tuple[str, str]] = set()
    parent_column = _parent_column(rows[0].keys())
    id_columns = [str(header) for header in rows[0].keys()
                  if _normalise_header(header) in _ID_LABELS]
    row_identifiers: dict[int, set[str]] = {}
    row_parent: dict[int, str] = {}

    for offset, row in enumerate(rows, start=2):
        is_relaxed = relaxed[offset - 2] or long_format
        values = {field: next((row.get(column) for column in columns
                                if _text(row.get(column))), None)
                  for field, columns in field_columns.items()}
        sku = _text(values.get("sku"))
        title = _text(values.get("title"))
        if _is_template_instruction_row(sku):
            issues.append(Issue(offset, "", "sku", "template_instruction_row",
                                "هذا صف تعليمات من قالب أمازون وليس منتجًا؛ احذفه قبل الرفع.",
                                "This is an Amazon template instruction row, not a product; delete it before upload."))
            continue
        # In a long-format report the same product repeats once per
        # attribute; that is not a duplicated listing.
        if sku and not long_format:
            sku_rows[sku.casefold()].append(offset)
        if title and not long_format:
            title_rows[re.sub(r"\s+", " ", title.casefold())].append(offset)
        identifiers = {_identifier(sku)} if sku else set()
        identifiers.update(_identifier(row.get(column)) for column in id_columns)
        row_identifiers[offset] = {value for value in identifiers if value}
        row_parent[offset] = _identifier(row.get(parent_column)) if parent_column else ""

        for field in REQUIRED:
            if is_relaxed and field != "sku":
                continue
            if all_listings_report and field == "image":
                continue
            if preparation_list and field == "quantity":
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
            # Grammar repeats stopwords ("with", "and", «على»,
            # «إلى») in ordinary titles; only a repeated content
            # word is keyword stuffing worth reporting.
            words = [w.casefold() for w in re.findall(r"[\w\u0600-\u06ff]+", title)
                     if len(w) > 2 and w.casefold() not in _TITLE_STOPWORDS]
            repeated = [word for word, count in Counter(words).items() if count > 1]
            if repeated:
                issues.append(Issue(offset, sku, "title", "repeated_title_words", f"كلمات مكررة في العنوان: {', '.join(repeated)}.", f"Repeated title words: {', '.join(repeated)}."))
            if len(title) > 200:
                issues.append(Issue(offset, sku, "title", "long_title", "العنوان أطول من 200 حرف.", "Title is longer than 200 characters."))

        image = _text(values.get("image"))
        if image:
            parsed = urlparse(image)
            # Preparation files carry the main image as a local file
            # path before it is uploaded; that is a real image at
            # that stage, not an invalid URL.
            local_path = (parsed.scheme not in {"http", "https"}
                          and ("/" in image or "\\" in image)
                          and image.lower().endswith(
                              (".jpg", ".jpeg", ".png", ".webp", ".gif")))
            if not local_path and (parsed.scheme not in {"http", "https"} or not parsed.netloc):
                issues.append(Issue(offset, sku, "image", "invalid_image_url", "رابط الصورة الرئيسية غير صالح.", "Main image URL is invalid."))
            elif image.lower().split("?")[0].endswith(".webp"):
                issues.append(Issue(offset, sku, "image", "webp_main_image", "الصورة الرئيسية WebP؛ استخدم JPG أو PNG عند الحاجة.", "Main image is WebP; use JPG or PNG when required."))

        # Additional images are optional, so empty cells are fine; any
        # URL that is present gets the same checks as the main image.
        # Working files often pack several URLs into one cell separated
        # by "|" or ";" (``image_urls``, ``other_images``), and
        # WooCommerce exports separate gallery URLs with commas;
        # check every
        # URL, but report each problem once per column and row.
        for column in other_image_columns:
            cell = _text(row.get(column))
            if not cell:
                continue
            urls = [part.strip() for part in
                    re.split(r"[|;\n]|,\s*(?=https?://)", cell) if part.strip()]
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
                # A variation sharing its parent's title (or siblings
                # sharing a parent) is one product family, not a
                # duplicated listing; flag only unlinked duplicates.
                linked = any(
                    other != row_number and (
                        (row_parent[row_number]
                         and row_parent[row_number] in row_identifiers[other])
                        or (row_parent[other]
                            and row_parent[other] in row_identifiers[row_number])
                        or (row_parent[row_number]
                            and row_parent[row_number] == row_parent[other]))
                    for other in locations)
                if not linked:
                    issues.append(Issue(row_number, "", "title", "duplicate_title", "عنوان المنتج مكرر في الملف.", "Product title is duplicated in the file."))

    return sorted(issues, key=lambda issue: (issue.row, issue.field, issue.code))
