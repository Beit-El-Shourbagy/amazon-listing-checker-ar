import csv
import tempfile
import unittest
from pathlib import Path

from amazon_listing_checker_ar import check_rows, load_rows


class CheckerTests(unittest.TestCase):
    def test_valid_row(self):
        rows = [{"SKU": "A-1", "Title": "نجفة ذهبية", "Price": 1000, "Quantity": 2,
                 "Main Image URL": "https://example.com/a.jpg", "Length": 40, "Width": 40, "Height": 50}]
        self.assertEqual(check_rows(rows), [])

    def test_detects_common_problems(self):
        rows = [
            {"SKU": "A-1", "Title": "نجفة نجفة", "Price": 0, "Quantity": 2,
             "Main Image URL": "https://example.com/a.webp", "Length": 40},
            {"SKU": "a-1", "Title": "نجفة نجفة", "Price": 100, "Quantity": 1,
             "Main Image URL": "not-a-url"},
        ]
        codes = {issue.code for issue in check_rows(rows)}
        self.assertTrue({"duplicate_sku", "duplicate_title", "repeated_title_words",
                         "invalid_number", "webp_main_image", "invalid_image_url",
                         "incomplete_dimensions"}.issubset(codes))

    def test_loads_csv_after_intro_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "listings.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["Amazon template"])
                writer.writerow(["SKU", "Title", "Price", "Quantity", "Main Image URL"])
                writer.writerow(["A-1", "Lamp", 10, 1, "https://example.com/a.jpg"])
            self.assertEqual(load_rows(path)[0]["SKU"], "A-1")

    def test_loads_amazon_eg_template_workbook(self):
        # Real Seller Central templates open on an instructions sheet; the
        # listings sheet has Arabic labels, an attribute-ID row, then an
        # example row before the actual products.
        from openpyxl import Workbook
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "template.xlsm"
            workbook = Workbook()
            workbook.active.title = "التعليمات"
            workbook.active.append(["استخدام نموذج ملف المخزون"])
            sheet = workbook.create_sheet("النموذج")
            sheet.append(["settings=feedType=256"])
            sheet.append(["استخدم العربية لملء هذا النموذج"])
            sheet.append(["هوية تفاصيل المنتج"])
            sheet.append(["SKU", "اسم السلعة", "عنوان URL الرئيسي للصورة", "الكمية (EG)",
                          "سعر البيع EGP (قم بالبيع على أمازون, EG)", "وزن السلعة",
                          "طول الحافة الأطول للمنتج", "عرض الحافة الأقصر للمنتج",
                          "الارتفاع من الأعلى إلى الأسفل"])
            sheet.append(["contribution_sku#1.value",
                          "item_name[marketplace_id=ARBP9OOSHTCHU][language_tag=ar_AE]#1.value",
                          "main_product_image_locator[marketplace_id=ARBP9OOSHTCHU]#1.media_location",
                          "fulfillment_availability#1.quantity",
                          "purchasable_offer[marketplace_id=ARBP9OOSHTCHU][audience=ALL]"
                          "#1.our_price#1.schedule#1.value_with_tax",
                          "item_weight[marketplace_id=ARBP9OOSHTCHU]#1.value",
                          "item_length_width_height[marketplace_id=ARBP9OOSHTCHU]#1.length.value",
                          "item_length_width_height[marketplace_id=ARBP9OOSHTCHU]#1.width.value",
                          "item_length_width_height[marketplace_id=ARBP9OOSHTCHU]#1.height.value"])
            sheet.append(["ABC123", "لوحة قماشية", "https://example.com/x.jpg", 1, 10, 1, 1, 1, 1])
            sheet.append(["SHB-1", "نجفة ذهبية", "https://example.com/a.jpg", 2, 1000, 3, 40, 40, 50])
            workbook.save(path)
            rows = load_rows(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["SKU"], "SHB-1")
            self.assertEqual(check_rows(rows), [])


class OtherImageTests(unittest.TestCase):
    BASE = {"SKU": "A-1", "Title": "نجفة ذهبية", "Price": 1000, "Quantity": 2,
            "Main Image URL": "https://example.com/main.jpg"}

    def test_valid_and_empty_other_images_pass(self):
        row = {**self.BASE,
               "other_image_url1": "https://example.com/extra-1.jpg",
               "other_image_url2": "https://example.com/extra-2.png",
               "other_image_url3": ""}
        self.assertEqual(check_rows([row]), [])

    def test_invalid_and_webp_other_images_are_reported(self):
        row = {**self.BASE,
               "Other Image URL1": "not-a-url",
               "Other Image URL2": "https://example.com/extra.webp",
               "Other Image URL3": "https://example.com/extra.jpg"}
        issues = check_rows([row])
        self.assertEqual({issue.code for issue in issues},
                         {"invalid_other_image_url", "webp_other_image"})
        self.assertTrue(all(issue.field == "other_image" for issue in issues))
        messages = " ".join(issue.message_en for issue in issues)
        self.assertIn("Other Image URL1", messages)
        self.assertIn("Other Image URL2", messages)

    def test_arabic_other_image_headers(self):
        row = {**self.BASE,
               "رابط الصورة الإضافية 1": "https://example.com/extra.webp",
               "عنوان URL للصورة الأخرى 2": "ftp://example.com/extra.jpg",
               "الصورة الإضافية 3": "https://example.com/extra.jpg"}
        codes = {issue.code for issue in check_rows([row])}
        self.assertEqual(codes, {"webp_other_image", "invalid_other_image_url"})

    def test_attribute_id_other_image_headers(self):
        row = {**self.BASE,
               "other_product_image_locator_1[marketplace_id=ARBP9OOSHTCHU]#1.media_location":
                   "https://example.com/extra.webp",
               "other_product_image_locator_2[marketplace_id=ARBP9OOSHTCHU]#1.media_location":
                   "https://example.com/extra.jpg"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["webp_other_image"])

    def test_numbered_image_columns(self):
        # "Image URL1" is the main image; "Image URL2"+ are additional.
        row = {"SKU": "A-1", "Title": "نجفة ذهبية", "Price": 1000, "Quantity": 2,
               "Image URL1": "https://example.com/main.jpg",
               "Image URL2": "not-a-url"}
        codes = {issue.code for issue in check_rows([row])}
        self.assertEqual(codes, {"invalid_other_image_url"})

    def test_repeated_other_image_header_in_csv(self):
        # Some templates repeat the same additional-image label; both
        # columns must survive loading and be checked.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "listings.csv"
            path.write_text(
                "SKU,Title,Price,Quantity,Main Image URL,Other Image URL,Other Image URL\n"
                "A-1,Lamp,10,1,https://example.com/main.jpg,"
                "https://example.com/extra.jpg,not-a-url\n",
                encoding="utf-8")
            rows = load_rows(path)
            codes = {issue.code for issue in check_rows(rows)}
            self.assertEqual(codes, {"invalid_other_image_url"})


class PartialUpdateTests(unittest.TestCase):
    # Real Amazon.eg partial-update files carry only the changed
    # attributes (e.g. generic keywords) plus SKU and record action.
    def test_arabic_partial_update_row_passes(self):
        row = {"SKU": "SHB-1", "نوع المنتج": "LAMP",
               "إجراء تفاصيل المنتج": "تحرير (تحديث جزئي)",
               "اسم السلعة": "", "سعر البيع EGP (قم بالبيع على أمازون, EG)": "",
               "الكمية (EG)": "", "عنوان URL الرئيسي للصورة": "",
               "الكلمات المفتاحية (Keywrods) العامة": "أباجورة مصباح طاولة"}
        self.assertEqual(check_rows([row]), [])

    def test_partial_update_without_full_columns_passes(self):
        rows = [{"SKU": "SHB-1", "Record Action": "Edit (Partial Update)",
                 "Generic Keywords": "table lamp"}]
        self.assertEqual(check_rows(rows), [])

    def test_partial_update_present_values_still_checked(self):
        row = {"SKU": "SHB-1", "Record Action": "Partial Update",
               "Price": 0, "Main Image URL": "not-a-url", "Length": 40}
        codes = {issue.code for issue in check_rows([row])}
        self.assertEqual(codes, {"invalid_number", "invalid_image_url"})

    def test_full_update_still_requires_fields(self):
        row = {"SKU": "SHB-1", "إجراء تفاصيل المنتج": "إنشاء أو استبدال (تحديث كامل)",
               "اسم السلعة": "", "سعر البيع EGP (قم بالبيع على أمازون, EG)": "",
               "الكمية (EG)": "", "عنوان URL الرئيسي للصورة": ""}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes.count("missing_value"), 4)

    def test_delete_row_only_needs_sku(self):
        row = {"SKU": "SHB-1", "::record_action": "delete"}
        self.assertEqual(check_rows([row]), [])


class WorkingFileTests(unittest.TestCase):
    # Sellers prepare listings in working spreadsheets whose columns
    # carry a channel prefix and/or unit, currency, or language suffix
    # (amazon_title_ar, amazon_price_egp, weight_kg, height_cm, ...).
    def test_working_file_headers_are_recognised(self):
        row = {"sku": "A-1", "amazon_title_ar": "نجفة ذهبية",
               "amazon_price_egp": "10435.30", "quantity": 2,
               "main_image": "https://example.com/main.jpg",
               "weight_kg": "6", "height_cm": "160", "width_cm": "40",
               "length_cm": "40"}
        self.assertEqual(check_rows([row]), [])

    def test_website_current_price_is_a_price(self):
        row = {"sku": "A-1", "title": "نجفة ذهبية",
               "website_current_price": "", "quantity": 2,
               "main_image_url": "https://example.com/main.jpg"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["missing_value"])

    def test_amazon_columns_win_over_website_columns(self):
        # The Amazon title/price are what will be uploaded; a repeated
        # website title must not be flagged, and a broken Amazon price
        # must not hide behind a valid website price.
        row = {"sku": "A-1", "website_title": "نجفة نجفة",
               "amazon_title_ar": "نجفة ذهبية",
               "website_price_egp": "100", "amazon_price_egp": "0",
               "quantity": 2, "main_image": "https://example.com/main.jpg"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["invalid_number"])

    def test_arabic_working_list_headers_are_recognised(self):
        # Arabic completion/measurement lists name columns «الاسم» and
        # «سعر الموقع (جنيه)», and mark fill-in columns with a pencil
        # emoji plus a parenthetical unit: «✍️ ارتفاع القطعة (سم)»,
        # «✍️ القطر/العرض (سم)», «✍️ الطول/العمق (سم)»,
        # «✍️ الوزن (كجم)». A dash means "not needed here", not a value.
        row = {"SKU": "A-1", "الاسم": "أبليك نحاس كلاسيك",
               "رابط المنتج": "https://example.com/product/a-1/",
               "سعر الموقع (جنيه)": "12525.56", "الكمية": 2,
               "رابط الصورة الرئيسية": "https://example.com/main.jpg",
               "✍️ ارتفاع القطعة (سم)": "—", "✍️ القطر/العرض (سم)": "44",
               "✍️ الطول/العمق (سم)": "—", "✍️ الوزن (كجم)": "—"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["incomplete_dimensions"])

    def test_depth_or_longest_is_the_length(self):
        row = {"sku": "A-1", "amazon_title_ar": "مصباح أرضي",
               "amazon_price_egp": "10435.30", "quantity": 2,
               "main_image": "https://example.com/main.jpg",
               "height_cm": "160", "width_cm": "40",
               "depth_or_longest_cm": "40",
               "alternative_jpg_png": "https://example.com/alt.webp"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["webp_other_image"])

    def test_dash_placeholder_counts_as_empty(self):
        row = {"SKU": "A-1", "Title": "—", "Price": "—", "Quantity": 2,
               "Main Image URL": "https://example.com/main.jpg",
               "Weight": "–"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["missing_value", "missing_value"])

    def test_source_and_time_qualified_headers_are_recognised(self):
        # Audit/re-check lists qualify fields with where the value came
        # from or when it was taken: title_catalog, catalog_title,
        # main_image_used_or_catalog, submitted_other_images,
        # price_now, weight_now. Those columns carry the field, so
        # they are checked instead of reporting the column as missing.
        row = {"sku": "A-1", "title_catalog": "نجفة ذهبية",
               "price_now": "1000", "weight_now": "3",
               "main_image_catalog": "https://example.com/a.webp",
               "submitted_other_images":
                   "https://example.com/b.jpg | https://example.com/c.webp"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["missing_column", "webp_main_image",
                                 "webp_other_image"])
        row = {"sku": "A-2", "catalog_title": "أبليك نحاس كلاسيك",
               "website_price": "500",
               "main_image_used_or_catalog": "https://example.com/d.jpg",
               "length_depth_cm": "40", "width_cm": "40",
               "height_cm": "50",
               "additional_image_urls": "https://example.com/e.webp"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["missing_column", "webp_other_image"])

    def test_conditional_and_metadata_columns_are_not_fields(self):
        # amazon_price_if_ready is empty for rows that are not ready,
        # so it must not replace a complete price column; a boolean
        # is_in_stock_now is not a quantity and weight_source is not a
        # weight.
        row = {"sku": "A-1", "title": "نجفة ذهبية",
               "amazon_price_if_ready": "", "website_price": "500",
               "is_in_stock_now": "True", "weight_source": "catalog",
               "main_image": "https://example.com/a.jpg"}
        issues = check_rows([row])
        self.assertEqual([(issue.field, issue.code) for issue in issues],
                         [("quantity", "missing_column")])

    def test_plain_columns_win_over_qualified_over_website(self):
        base = {"sku": "A-1", "price": 1000, "quantity": 2,
                "main_image": "https://example.com/a.jpg"}
        # A plain title is the working value; the catalog snapshot
        # behind it does not hide its repeated words.
        row = {**base, "title": "نجفة نجفة", "catalog_title": "نجفة ذهبية"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["repeated_title_words"])
        # With no plain column, the catalog snapshot is checked
        # instead of the website title.
        row = {**base, "website_title": "نجفة نجفة",
               "catalog_title": "نجفة ذهبية"}
        self.assertEqual(check_rows([row]), [])

    def test_new_title_wins_and_old_title_is_history(self):
        # Rewrite sheets carry new_title_ar next to the website and
        # catalog titles it replaces; the new title is the one being
        # prepared. old_title is history, never the listing title.
        base = {"sku": "A-1", "price": 1000, "quantity": 2,
                "main_image": "https://example.com/a.jpg"}
        row = {**base, "old_title": "نجفة نجفة",
               "website_title": "نجفة نجفة",
               "catalog_title": "نجفة نجفة",
               "new_title_ar": "نجفة ذهبية"}
        self.assertEqual(check_rows([row]), [])
        row = {**base, "old_title": "نجفة ذهبية"}
        codes = [(issue.field, issue.code) for issue in check_rows([row])]
        self.assertEqual(codes, [("title", "missing_column")])

    def test_arabic_fill_sheet_headers_are_recognised(self):
        # Excluded-models fill sheets name the product «الموديل», carry
        # the published weight «الوزن المنشور (كجم)», and ask for
        # «✍️ القطر أو الطول (سم)» plus «✍️ العرض (سم) — لو مستطيل».
        row = {"SKU": "A-1", "الموديل": "نجفة نحاسية كلاسيك",
               "سعر الموقع (جنيه)": "1000", "الكمية": 2,
               "رابط الصورة الرئيسية": "https://example.com/a.jpg",
               "الوزن المنشور (كجم)": "0",
               "✍️ القطر أو الطول (سم)": "40",
               "✍️ العرض (سم) — لو مستطيل": "30",
               "✍️ الارتفاع (سم)": "50"}
        codes = [(issue.field, issue.code) for issue in check_rows([row])]
        self.assertEqual(codes, [("weight", "invalid_number")])

    def test_published_dimensions_are_a_snapshot(self):
        # published_depth_cm completes the dimensions when it is the
        # only depth column, but a plain depth_cm wins over it.
        base = {"sku": "A-1", "title": "نجفة ذهبية", "price": 1000,
                "quantity": 2, "main_image": "https://example.com/a.jpg",
                "height_cm": "50", "width_cm": "40"}
        row = {**base, "published_depth_cm": "40"}
        self.assertEqual(check_rows([row]), [])
        row = {**base, "published_depth_cm": "0", "depth_cm": "40"}
        self.assertEqual(check_rows([row]), [])

    def test_package_dimension_attributes_are_checked(self):
        # Some templates carry dimensions only as
        # item_package_dimensions[...] parts (and weight as
        # item_package_weight); those values are checked, but item
        # dimensions win when a template carries both.
        base = {"sku": "A-1", "title": "نجفة ذهبية", "price": 1000,
                "quantity": 2, "main_image": "https://example.com/a.jpg"}
        prefix = "item_package_dimensions[marketplace_id=X]#1"
        row = {**base, f"{prefix}.length.value": "40",
               f"{prefix}.width.value": "",
               f"{prefix}.height.value": "50",
               "item_package_weight[marketplace_id=X]#1.value": "0"}
        codes = [(issue.field, issue.code) for issue in check_rows([row])]
        self.assertEqual(codes, [("dimensions", "incomplete_dimensions"),
                                 ("weight", "invalid_number")])
        item = "item_length_width_height[marketplace_id=X]#1"
        row = {**base, f"{prefix}.length.value": "",
               f"{prefix}.width.value": "",
               f"{prefix}.height.value": "",
               f"{item}.length.value": "40",
               f"{item}.width.value": "40",
               f"{item}.height.value": "50"}
        self.assertEqual(check_rows([row]), [])

    def test_multi_url_image_cells_are_checked_per_url(self):
        row = {"SKU": "A-1", "Title": "نجفة ذهبية", "Price": 1000,
               "Quantity": 2, "Main Image URL": "https://example.com/main.jpg",
               "image_urls": ("https://example.com/a.jpg | "
                              "https://example.com/b.webp | "
                              "https://example.com/c.webp | not-a-url"),
               "other_images": "https://example.com/d.png;https://example.com/e.jpg"}
        issues = check_rows([row])
        self.assertEqual([issue.code for issue in issues],
                         ["invalid_other_image_url", "webp_other_image"])
        webp = next(issue for issue in issues if issue.code == "webp_other_image")
        self.assertIn("(2)", webp.message_en)

    def test_sku_or_product_id_is_the_identifier(self):
        # Blocked-models lists identify rows by sku_or_product_id
        # (the SKU when there is one, else the catalog product ID);
        # without it such a file does not even load as a listing file
        # and duplicate or missing identifiers go unchecked.
        rows = [{"sku_or_product_id": "A-1", "website_title": "نجفة ذهبية"},
                 {"sku_or_product_id": "a-1", "website_title": "أبليك نحاس"},
                 {"sku_or_product_id": "", "website_title": "مصباح أرضي"}]
        codes = [issue.code for issue in check_rows(rows)]
        self.assertEqual(codes.count("duplicate_sku"), 2)
        self.assertEqual(codes.count("missing_value"), 1)
        self.assertNotIn(("sku", "missing_column"),
                         [(issue.field, issue.code)
                          for issue in check_rows(rows)])

    def test_export_and_upload_file_columns_are_recognised(self):
        # Verification lists snapshot the official export
        # (export_price, export_qty, export_image_url) and compare the
        # upload file against the catalog (xlsm_title,
        # main_image_url_file, all_file_image_urls). The upload-file
        # values are what Amazon received, so they win over catalog
        # snapshots; export_status and file_image_count are metadata,
        # not a price, quantity, or image.
        row = {"sku": "A-1", "catalog_title": "نجفة نجفة",
               "xlsm_title": "نجفة ذهبية",
               "export_price": "1000", "export_qty": "2",
               "export_status": "Active", "file_image_count": "3",
               "catalog_main_image_url": "https://example.com/cat.webp",
               "main_image_url_file": "https://example.com/file.jpg",
               "all_file_image_urls": "https://example.com/extra.webp"}
        codes = [issue.code for issue in check_rows([row])]
        self.assertEqual(codes, ["webp_other_image"])
        # With no plainer column, the export snapshot is checked
        # instead of reporting price/quantity/image as missing.
        row = {"sku": "A-2", "title": "أبليك نحاس كلاسيك",
               "export_price": "0", "export_qty": "",
               "export_image_url": "https://example.com/a.webp"}
        codes = [(issue.field, issue.code) for issue in check_rows([row])]
        self.assertEqual(codes, [("image", "webp_main_image"),
                                 ("price", "invalid_number"),
                                 ("quantity", "missing_value")])
        # An empty export image column must not hide the submitted
        # main image that Amazon actually received.
        row = {"sku": "A-3", "title": "نجفة ذهبية", "price": 1000,
               "quantity": 2, "export_image_url": "",
               "submitted_main_image": "https://example.com/a.jpg",
               "catalog_main_image": "https://example.com/b.webp"}
        self.assertEqual(check_rows([row]), [])

    def test_webp_url_columns_are_other_images(self):
        # Image audits collect the offending URLs in webp_urls /
        # submitted_webp_images / submitted_webp columns; those URLs
        # must be flagged, not silently skipped.
        row = {"sku": "A-1", "title": "نجفة ذهبية", "price": 1000,
               "quantity": 2,
               "main_image": "https://example.com/main.jpg",
               "webp_urls": ("https://example.com/a.webp | "
                             "https://example.com/b.webp"),
               "submitted_webp": "https://example.com/c.webp"}
        issues = check_rows([row])
        self.assertEqual([issue.code for issue in issues],
                         ["webp_other_image", "webp_other_image"])
        self.assertIn("(2)", issues[0].message_en)

    def test_longest_completes_dimensions(self):
        # Orientation lists record the longest side as longest_cm
        # next to width and height; longest_common_words (a rewrite
        # overlap metric) is not a dimension.
        row = {"sku": "A-1", "title": "نجفة ذهبية", "price": 1000,
               "quantity": 2, "main_image": "https://example.com/a.jpg",
               "longest_cm": "40", "width_cm": "40", "height_cm": "50",
               "longest_common_words": "6"}
        self.assertEqual(check_rows([row]), [])


class LongFormatReportTests(unittest.TestCase):
    # Amazon's Listing Quality report and attribute audits carry one
    # row per attribute, so SKU/title repeat legitimately and there
    # is no price, quantity, or image column to demand.
    def test_arabic_listing_quality_report_rows_pass(self):
        rows = [
            {"الحالة": "مُفعّل", "رقم تخزين السلعة": "SHB-1", "ASIN": "B0EXAMPLE1",
             "اسم المنتج": "نجفة ذهبية كلاسيك", "ميزة غير متوفرة": "المواد",
             "أدخل قيمة الميزة": "نحاس", "اسم الصفة": "material.value",
             "مسار الصفة": "material#1.value",
             "نوع المشكلة": "CATALOGQUALITY.INCOMPLETE_QUALITY_TAG"},
            {"الحالة": "مُفعّل", "رقم تخزين السلعة": "SHB-1", "ASIN": "B0EXAMPLE1",
             "اسم المنتج": "نجفة ذهبية كلاسيك", "ميزة غير متوفرة": "النمط",
             "أدخل قيمة الميزة": "كلاسيك", "اسم الصفة": "style.value",
             "مسار الصفة": "style#1.value",
             "نوع المشكلة": "CATALOGQUALITY.INCOMPLETE_QUALITY_TAG"},
        ]
        self.assertEqual(check_rows(rows), [])

    def test_attribute_audit_title_problems_reported_once(self):
        rows = [
            {"sku": "SHB-1", "attribute": "material",
             "filled_value": "نحاس", "title": "نجفة نجفة ذهبية"},
            {"sku": "SHB-1", "attribute": "style",
             "filled_value": "كلاسيك", "title": "نجفة نجفة ذهبية"},
            {"sku": "", "attribute": "style",
             "filled_value": "كلاسيك", "title": "أبليك نحاس"},
        ]
        codes = [(issue.field, issue.code) for issue in check_rows(rows)]
        self.assertEqual(codes, [("title", "repeated_title_words"),
                                 ("sku", "missing_value")])

    def test_stock_keeping_number_is_the_sku(self):
        rows = [{"رقم تخزين السلعة": "SHB-1", "اسم المنتج": "نجفة ذهبية",
                 "السعر": 1000, "الكمية": 2,
                 "رابط الصورة الرئيسية": "https://example.com/a.jpg"},
                {"رقم تخزين السلعة": "shb-1", "اسم المنتج": "أبليك نحاس",
                 "السعر": 500, "الكمية": 2,
                 "رابط الصورة الرئيسية": "https://example.com/b.jpg"}]
        codes = [issue.code for issue in check_rows(rows)]
        self.assertEqual(codes, ["duplicate_sku", "duplicate_sku"])


class PerRowFallbackTests(unittest.TestCase):
    # A recovered-candidates working file carries the prepared Amazon
    # title only for the rows already rewritten (57 of 1,455) next to
    # a complete website title; reporting the other 1,398 titles as
    # missing buried the real issues. The preferred column still wins
    # where it has a value; an empty preferred cell falls back to the
    # next column for that row.
    def test_empty_amazon_title_falls_back_to_website_title(self):
        rows = [
            {"sku": "SHB-1", "amazon_title_ar": "نجفة ذهبية لغرفة المعيشة",
             "website_title": "نجفة نجفة", "amazon_price_egp": 1000,
             "website_price_egp": 900, "quantity": 2,
             "main_image": "https://example.com/a.jpg"},
            {"sku": "SHB-2", "amazon_title_ar": "",
             "website_title": "أبليك نحاس للحائط", "amazon_price_egp": "",
             "website_price_egp": 500, "quantity": 2,
             "main_image": "https://example.com/b.jpg"},
        ]
        self.assertEqual(check_rows(rows), [])

    def test_fallback_value_is_still_checked(self):
        rows = [{"sku": "SHB-1", "submitted_main_image": "",
                 "catalog_main_image": "https://example.com/a.webp",
                 "catalog_title": "نجفة ذهبية", "export_price": "",
                 "price": -5, "export_qty": "", "quantity": 2}]
        codes = sorted(issue.code for issue in check_rows(rows))
        self.assertEqual(codes, ["invalid_number", "webp_main_image"])

    def test_none_tuple_placeholder_is_empty_not_invalid(self):
        # Working files generated by scripts leak Python placeholders
        # such as "(None, None)" for an unknown dimension range.
        rows = [{"sku": "SHB-1", "title": "نجفة ذهبية", "price": 1000,
                 "quantity": 2, "main_image": "https://example.com/a.jpg",
                 "height_cm": "(None, None)", "width_cm": "None",
                 "depth_cm": ""}]
        self.assertEqual(check_rows(rows), [])


if __name__ == "__main__":
    unittest.main()


class CliTests(unittest.TestCase):
    def test_csv_report(self):
        from amazon_listing_checker_ar.cli import main
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "listings.csv"
            output = Path(directory) / "report.csv"
            source.write_text("SKU,Title,Price,Quantity,Main Image URL\nA-1,Lamp,0,1,https://example.com/a.jpg\n", encoding="utf-8")
            self.assertEqual(main([str(source), "--format", "csv", "--output", str(output)]), 1)
            self.assertIn("invalid_number", output.read_text(encoding="utf-8-sig"))
