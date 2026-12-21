# Changelog

## 0.3.2

- Recognise sellers' working-spreadsheet column names, not only Amazon
  template labels: a channel prefix and/or a unit, currency, or
  language suffix is stripped before matching, so `amazon_title_ar`,
  `amazon_price_egp`, `website_current_price`, `weight_kg`, and
  `height_cm`/`width_cm`/`length_cm` are checked instead of falsely
  reporting the title or price column as missing. When a file carries
  both channels, the Amazon column wins over a plain column, which wins
  over a website column. `current price` / `sale price` /
  `regular price` / `final price`, `stock quantity` /
  `available quantity`, and `depth` are new aliases.
- Recognise Arabic working-list headers too: «الاسم», «سعر الموقع
  (جنيه)» / «سعر أمازون», and fill-in columns decorated with an emoji
  and a parenthetical unit («✍️ ارتفاع القطعة (سم)»,
  «✍️ القطر/العرض (سم)», «✍️ الطول/العمق (سم)», «✍️ الوزن (كجم)»).
  Parenthetical notes, emoji, and slash compounds no longer hide which
  field a column is, and an Arabic Amazon column wins over a website
  column. `depth_or_longest_cm`, `diameter` / «القطر», and
  `alternative_jpg_png` columns are recognised as well. A dash-only
  cell («—») now counts as empty instead of an invalid number.
- Check every URL inside plural image columns (`image_urls`,
  `other_images`, `images`, «صور المنتج», …) whose cells pack several
  URLs separated by `|` or `;`; each problem is still reported once per
  column and row, with a count when several URLs share it.
- Recognise source/time-qualified audit columns too: `catalog_title`,
  `title_catalog`, `main_image_used_or_catalog`,
  `submitted_main_image`, `submitted_other_images`, and
  `price_now` / `weight_now` are checked instead of falsely reporting
  the title, price, or image column as missing. A plain column wins
  over a qualified snapshot, which wins over a website column.
  Conditional and metadata columns stay unrecognised on purpose:
  `amazon_price_if_ready` (empty until a row is ready) must not
  replace a complete price column, and `is_in_stock_now` /
  `weight_source` are not a quantity or a weight.
  `length_depth_cm` / `depth_length_cm` and plural
  `additional_image_urls`-style columns are recognised as well.
- Recognise rewrite and fill-in sheets too: `new_title_ar` /
  `updated_title` is the title being prepared, so it wins over plain,
  catalog, and website columns, while `old_title` / `previous_title`
  is history and is never checked as the listing title.
  `published_depth_cm` and Arabic «الوزن المنشور (كجم)» are snapshots
  that complete a field when nothing plainer exists. Arabic fill
  sheets naming the product «الموديل» and asking for
  «✍️ القطر أو الطول (سم)» / «✍️ العرض (سم) — لو مستطيل» are
  recognised instead of falsely reporting the title as missing.
- Check package attributes in Seller Central templates:
  `item_package_dimensions[...]` length/width/height parts,
  single `item_length` / `item_width` / `item_height` attributes,
  and `item_package_weight[...]` are validated like item dimensions
  and weight; item dimensions win when a template carries both.

- Recognise blocked/verification lists too: `sku_or_product_id` is the
  row identifier (such a file previously did not load at all),
  `export_price` / `export_qty` / `export_image_url` are snapshots of
  the official export, and upload-file values (`xlsm_title`,
  `main_image_url_file`, `all_file_image_urls`) win over catalog and
  website snapshots because they are what Amazon received, and a
  submitted value beats an export/catalog snapshot of the same
  field (an export image column can be empty even when the
  submitted image is known). Image
  audits' `webp_urls` / `submitted_webp_images` / `submitted_webp`
  columns are checked as additional images, and `longest_cm`
  completes the dimensions next to width and height. Metadata such
  as `export_status`, `file_image_count`, and
  `longest_common_words` stays unrecognised.

- Recognise long-format attribute reports and audits too: Amazon's
  Listing Quality report (Arabic «التوصيات» sheet, SKU labelled
  «رقم تخزين السلعة», one row per recommended attribute with
  «اسم الصفة» / «مسار الصفة» / «نوع المشكلة») and sellers'
  attribute audits (`sku`, `attribute`, `filled_value`, ...) repeat
  the same SKU and title once per attribute and carry no price,
  quantity, or image. They are no longer treated as listing files
  (a real 6,101-row quality report produced 9,007 false duplicate
  and missing-column issues); only the SKU is required, duplicates
  are not flagged, and a title problem is reported once per product.
  «رقم تخزين السلعة» is recognised as the SKU in ordinary files too.
- Fall back per row when the preferred column's cell is empty: a
  working file may carry `amazon_title_ar` only for the rows already
  rewritten (57 of 1,455 in one real file, next to a complete
  `website_title`), and a verification list has export/submitted
  values only for rows that reached Amazon. The preferred value
  still wins wherever it exists, but an empty preferred cell no
  longer reports the title/price/image as missing when another
  column carries it (1,398 false missing titles in that one file).
  Script placeholders such as `None` and `(None, None)` now count
  as empty cells like a dash, instead of invalid numbers.

## 0.3.1

- Fixed false positives on partial-update and delete rows: rows whose
  record action is a partial update («تحرير (تحديث جزئي)» /
  "Edit (Partial Update)") or a delete no longer demand the full-listing
  required fields (title, price, quantity, main image) or complete
  dimensions, since such rows intentionally carry only the changed
  attributes. Values that are present are still validated, and a file
  made only of partial/delete rows may omit those columns entirely.

## 0.3.0

- Added checks for additional product images: every
  `other_image_url1`–`other_image_url8` column (also `Other Image URL`,
  Arabic labels such as «رابط الصورة الإضافية 1», numbered
  `Image URL2`+ columns, and Seller Central attribute IDs such as
  `other_product_image_locator_1[...]`) is validated with the same
  rules as the main image — the URL must be a valid http(s) link
  (`invalid_other_image_url`) and WebP files are flagged
  (`webp_other_image`). Empty additional-image cells are fine, since
  additional images are optional. Templates that repeat the same
  additional-image header label no longer lose the repeated columns
  when the file is loaded.

## 0.2.1

- Fixed reading real Amazon Seller Central templates (e.g. Amazon.eg): scan
  every sheet instead of only the active instructions sheet, recognise the
  Arabic label row and the machine-readable attribute-ID row
  (`contribution_sku#1.value`, `item_name[...]`, `purchasable_offer[...]`, …),
  and skip Amazon's example row before the actual products.

## 0.2.0

- Added CSV reports with `--format csv`, suitable for opening in Excel and sharing with a catalog team.
- Kept `--json` as a compatibility option and added `--format json`.

## 0.1.0

- First public release.
- Checks CSV, XLSX, and XLSM Amazon listing files for missing fields, duplicates, repeated title words, invalid numbers, incomplete dimensions, and main-image URL problems.
- Arabic and English issue messages.
