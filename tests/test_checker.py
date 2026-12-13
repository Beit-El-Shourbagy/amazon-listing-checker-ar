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
