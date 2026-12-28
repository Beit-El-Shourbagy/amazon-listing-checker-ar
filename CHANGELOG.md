# Changelog

## 0.3.3

- Recognise draft rows, multi-size screening lists, and image
  status notes: draft/preparation rows name the prepared title
  `amazon_title_new` (a trailing "new" marks the replacement, like
  `new_title`) and carry `evidence` / `product_url` instead of a
  quantity, which is set in the upload template, so quantity is
  no longer demanded there while title, price, and image still
  are. An examined list may explain itself with `evidence` next
  to `status`, `result`, or `fetch_status` (a live re-check, its
  snapshot price blank where the fetch failed), and an inspection
  list may carry the image as a status column next to its
  `verdict` and `block_or_note`. A multi-size screening list
  (SKU, `sizes`, composite per-size prices, and a
  note/evidence/action column) is checked on the values present
  instead of being demanded image/price/quantity columns, while
  a blank SKU there is still reported. `displayed_price_egp`,
  `website_price_shown_egp`, `feed_price`, and
  `confirmed_height_cm` are recognised, a price carrying its
  currency unit ("2640.00 EGP") parses as a number, and an image
  cell holding a status note («لم تُصنع — …», «مرفوضة بصريًا:
  …», «نظيفة (من الصورة الرئيسية)») counts as a missing image,
  not an invalid URL. Found by running the checker on the
  batch draft rows, examined lists, multi-size lists, and
  inspection sheet from the previous days' catalog work.


- Recognise census / missing-models lists and plain SKU lists: a
  census sheet (SKU, name, prepared price, category, a `bucket`
  saying why each model is blocked, and a `needed` column saying
  what is still missing) carries no image or quantity column, so
  those are no longer demanded while the title, price, and SKU
  uniqueness it does carry are still checked. A plain
  one-SKU-per-line `.txt` with no header row (the already-uploaded
  / excluded SKUs a seller keeps between batches) is read as a
  SKU list and checked for duplicates instead of being rejected
  as a file with no listing header. Found by running the checker
  on the day's census sheets and excluded-SKU list.

- Read Seller Central's All Listings Report: it downloads as a
  tab-delimited `.txt` (`.tsv`, or a `.csv` that kept the tabs),
  with Arabic headers on Amazon.eg (`اسم-المنتج`, `sku-البائع`,
  `السعر`, `الكمية`, `الحالة`). It is a snapshot of what is live,
  not an upload file, and Amazon leaves its `image-url` column
  blank for every row, so a blank image there is no longer
  reported thousands of times; SKU, title, price, quantity, and
  duplicates are still checked, and an image URL that is present
  is still validated. A dimension import that also carries a
  `Sale price` column (empty where the price is not changing) is
  likewise a partial import, not a listing file missing its
  title, quantity, and image columns. Found by running the
  checker on a real 2,288-listing All Listings Report and the
  day's size-import sheet. Repeated-title-word checks also
  ignore stopwords ("with", "and", «على», «إلى»), which ordinary
  titles repeat grammatically; on that same report they were
  most of 941 repeated-word notes.

- Recognise big-batch preparation files: `amazon_price_x135` is
  the prepared Amazon price (markup multiplier suffix) and wins
  over `website_price`, `website_price_live` is a price, and the
  prepared main white-background image travels as a local path
  (`local_white` / `white_local` / `local_white_image`, accepted
  as an image at that stage) next to the URL it will have once
  uploaded (`expected_url`,
  `expected_url_verify_200_before_amazon_upload`, which wins).
  A media-upload list (SKU plus image columns only) and an
  examined/screening list (SKU, a snapshot price, and a
  status/verdict with its reason) are checked on the values
  present and SKU uniqueness, not demanded the full-listing
  columns. Found by running the checker on the day's big-batch
  upload files, processing summaries, audits, draft rows,
  media-upload lists, and examined lists.

- Recognise verification and fix lists and partial imports:
  `price_feed` and `live_price_egp` are prices, a fix list with
  `field_to_fix` / `what_is_missing` is one row per field (not
  duplicate SKUs/titles), and a partial import carrying only an
  identifier plus the dimensions/weight being changed is not
  demanded the full-listing columns. Arabic evidence cells
  «لا يوجد» / «غير مذكور» count as unknown rather than invalid
  numbers, and unit/approximate/Arabic-word values such as
  «حوالي 12 كجم» and «ثمانية كيلوجرام» parse as numbers. Found by
  running the checker on the day's upload files, verification
  lists, a 512-row fix list, and a dimension import.

- Recognise the template instruction row in Arabic Seller Central
  templates: after the ABC123 example row, the template carries a
  row whose SKU cell says «يجب حذف هذا السطر. استخدم فقط العربية
  لملء هذا النموذج...» with everything else empty. It is not a
  product, so it is no longer reported as four missing values
  (title, price, quantity, image); it is reported once as
  `template_instruction_row` — a row to delete before upload — and
  the real products around it are checked normally. The English
  wording ("This row must be deleted...") is recognised too. Found
  by running the checker on Amazon's own blank category templates
  and processing summaries.

- Recognise source-catalog exports listings are prepared from:
  WooCommerce `name` (below an explicit title column) and
  `stock_qty`, the Arabic WooCommerce export's «سعر التخفيض» /
  «السعر الافتراضي» prices and «الصور» gallery, full-catalog
  `dimension_length`/`dimension_width`/`dimension_height` and
  `source_website_price_egp`, and `english_item_name_draft`.
  Gallery cells separated by commas (WooCommerce `Images`) are
  checked URL by URL, not as one string. Variations sharing their
  parent's name (`parent` / «الأب» column) are one product family,
  not duplicate titles; unlinked duplicate titles are still
  flagged. Found by running the checker over every real Amazon
  working file plus the source exports behind them: 4,751 titles
  in one merged export had gone unchecked behind a false
  "missing title column" note.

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
