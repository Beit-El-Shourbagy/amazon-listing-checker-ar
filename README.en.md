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

Supports CSV, XLSX, and XLSM files and searches the first rows for the listing header, which is useful with Amazon templates.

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
