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
