# Amazon Listing Checker

[العربية](README.md) · [Project website](https://beit-el-shourbagy.github.io/amazon-listing-checker-ar/)

An open-source command-line tool that checks Amazon listing spreadsheets before upload, with Arabic and English issue messages. It helps sellers and catalog teams catch common errors before Amazon processing reports arrive.

## Checks

- Missing required columns or values: SKU, title, price, quantity, and main image
- Duplicate SKUs and product titles
- Repeated words in titles and titles longer than 200 characters
- Invalid price, quantity, weight, or dimensions
- Incomplete length, width, and height
- Invalid main-image URLs and WebP main images
- Invalid or WebP additional-image URLs in `other_image_url1`–`other_image_url8` columns (also `Other Image URL`, Arabic labels such as «رابط الصورة الإضافية 1», and Seller Central attribute IDs); empty additional-image cells are fine because additional images are optional

Supports CSV, XLSX, and XLSM files and searches the first rows for the listing header, which is useful with Amazon templates. It also recognises working-spreadsheet column names such as `amazon_title_ar`, `amazon_price_egp`, `website_current_price`, `weight_kg`, and `height_cm`, and plural image columns such as `image_urls` and `other_images` that pack several URLs into one cell separated by `|` or `;`. It also recognises Arabic working-list headers such as «الاسم» and «سعر الموقع (جنيه)», fill-in columns decorated with an emoji and a parenthetical unit such as «✍️ ارتفاع القطعة (سم)» and «✍️ الوزن (كجم)», and `depth_or_longest_cm` columns, and treats a dash-only cell («—») as empty. It also recognises source/time-qualified audit columns such as `catalog_title`, `main_image_used_or_catalog`, `submitted_other_images`, and `price_now`, while conditional or metadata columns such as `amazon_price_if_ready`, `is_in_stock_now`, and `weight_source` are not treated as a price, quantity, or weight. When both an Amazon and a website column are present, the Amazon column is checked, since that is what will be uploaded; a plain column wins over a qualified snapshot, which wins over a website column. Rewrite and fill-in sheets are recognised too: `new_title_ar` is the title being prepared and wins over plain, qualified, and website columns, while `old_title` is history and is never checked as the listing title; `published_depth_cm`, Arabic «الوزن المنشور (كجم)» / «الموديل» / «✍️ القطر أو الطول (سم)», and Seller Central package attributes such as `item_package_dimensions` and `item_package_weight` are checked as well, with item dimensions winning when a template carries both. Blocked and verification lists are recognised too: `sku_or_product_id` is the row identifier, `export_price` / `export_qty` / `export_image_url` are snapshots of the official export, upload-file values such as `xlsm_title`, `main_image_url_file`, and `all_file_image_urls` win over catalog and website snapshots because they are what Amazon received, image-audit columns such as `webp_urls` and `submitted_webp` are checked as additional images, and `longest_cm` completes the dimensions next to width and height. Long-format attribute reports and audits are recognised too: Amazon's Listing Quality report (Arabic «التوصيات» sheet, SKU labelled «رقم تخزين السلعة», one row per recommended attribute) and attribute audits (`attribute`, `filled_value`) repeat each product once per attribute, so they are not flagged for duplicate SKUs/titles or missing price, quantity, or image, and a title problem is reported once per product. When the preferred column's cell is empty for a row (such as `amazon_title_ar` prepared for only some rows next to a complete `website_title`, or export/submitted values present only for rows that reached Amazon), that row falls back to the next column instead of reporting a false missing value, while the preferred value is still the one checked wherever it exists. Cells holding `None` or `(None, None)` count as empty, like a dash.

## Install and run

```bash
pip install amazon-listing-checker-ar
amazon-listing-check listings.xlsx
amazon-listing-check listings.xlsx --format csv --output report.csv
amazon-listing-check listings.xlsx --format json --output report.json
```

Exit code `0` means no issues were found, `1` means issues were found, and `2` means the file could not be read.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Contributions for other Amazon marketplaces, templates, checks, and translations are welcome. Never attach private seller or customer data.

## License

MIT. See [LICENSE](LICENSE).
