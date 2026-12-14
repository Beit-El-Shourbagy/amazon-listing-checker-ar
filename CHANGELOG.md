# Changelog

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
