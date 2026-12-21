import csv
import io
import unittest

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.processors.compare import build_report, parse_pack, to_csv, to_number, unit_price

VK = {"name": "Vasant Kunj", "city": "New Delhi"}
DW = {"name": "Dwarka", "city": "New Delhi"}


def obs(platform, location, **fields):
    return {"platform": platform, "source_url": fields.pop("url", "https://example.test/p"),
            "normalized": fields, "run_scope": {"location": location}}


ITEMS = [
    obs("blinkit", VK, product_name_raw="Lakme Sun Expert SPF 50 Sunscreen", brand_raw="Lakme", pack_size_raw="50 ml", price_raw=299, mrp_raw=399, stock_status_raw=1),
    obs("blinkit", DW, product_name_raw="Lakme Sun Expert SPF 50 Sunscreen", brand_raw="Lakme", pack_size_raw="50 ml", price_raw=349, mrp_raw=399, stock_status_raw=0),
    obs("zepto", [VK, DW], product_name_raw="Lakme Sun Expert SPF 50 Sunscreen", brand_raw="Lakme", pack_size_raw="50 ml", price_raw=319, mrp_raw=399, location_raw="Vasant Kunj, New Delhi", stock_status_raw=1),
    obs("blinkit", VK, product_name_raw="Minimalist SPF 50 Sunscreen", brand_raw="Minimalist", pack_size_raw="50 g", price_raw=399, mrp_raw=399),
    obs("amazon", None, product_name_raw="Neutrogena Ultra Sheer Sunscreen 88 ml (Pack of 2)", price_raw="₹1,099", mrp_raw="1,398"),
    obs("flipkart", None, product_name_raw="No price product", brand_raw="Mystery"),
]


class CompareTests(unittest.TestCase):
    def test_parsing_helpers(self):
        self.assertEqual(to_number("₹1,099"), 1099.0)
        self.assertIsNone(to_number(True))
        self.assertEqual(parse_pack("2 x 200 ml"), (400.0, "ml"))
        self.assertEqual(parse_pack("1 kg"), (1000.0, "g"))
        self.assertEqual(parse_pack("Sunscreen 88 ml (Pack of 2)"), (176.0, "ml"))
        self.assertEqual(parse_pack(None, 500), (500.0, "g"))
        self.assertEqual(unit_price(299, 50, "ml"), (598.0, "per 100 ml"))

    def test_report_compares_brands_markets_and_price_gaps(self):
        report = build_report(ITEMS)
        summary = report["summary"]
        self.assertEqual(summary["rows"], 6)
        self.assertEqual(summary["priced_rows"], 5)
        self.assertIn("Vasant Kunj, New Delhi", summary["localities"])
        self.assertIn("National", summary["localities"])

        lakme = next(row for row in report["brands"] if row["brand"] == "Lakme")
        self.assertEqual((lakme["listings"], lakme["min_price"], lakme["max_price"]), (3, 299, 349))
        self.assertEqual(lakme["platforms"], ["blinkit", "zepto"])
        self.assertEqual(lakme["in_stock_pct"], 67)
        neutrogena = next(row for row in report["brands"] if row["brand"] == "Neutrogena")
        self.assertTrue(neutrogena["inferred"])
        self.assertEqual(neutrogena["unit_basis"], "per 100 ml")

        (gap,) = report["price_gaps"]
        self.assertEqual((gap["min_price"], gap["max_price"], gap["spread"]), (299, 349, 50))
        self.assertTrue(gap["cross_platform"])
        self.assertEqual([offer["locality"] for offer in gap["offers"]], ["Vasant Kunj, New Delhi", "Vasant Kunj, New Delhi", "Dwarka, New Delhi"])

        self.assertEqual(summary["price_parity"], 0)
        parity = build_report([obs("blinkit", VK, product_name_raw="Tea", brand_raw="Tata", price_raw=10), obs("blinkit", DW, product_name_raw="Tea", brand_raw="Tata", price_raw=10)])
        self.assertEqual((parity["price_gaps"], parity["summary"]["price_parity"]), ([], 1))

        markets = {(row["platform"], row["locality"]): row for row in report["markets"]}
        self.assertEqual(markets[("blinkit", "Vasant Kunj, New Delhi")]["cheapest"]["price"], 299)
        self.assertEqual(markets[("flipkart", "National")]["median_price"], None)

    def test_pack_text_in_titles_does_not_block_a_cross_platform_match(self):
        report = build_report([
            obs("blinkit", VK, product_name_raw="Neutrogena Ultra Sheer Sunscreen", brand_raw="Neutrogena", pack_size_raw="88 ml", price_raw=649),
            obs("amazon", None, product_name_raw="Neutrogena Ultra Sheer Sunscreen 88 ml", price_raw=599),
        ])
        (gap,) = report["price_gaps"]
        self.assertEqual([offer["platform"] for offer in gap["offers"]], ["amazon", "blinkit"])

    def test_csv_export_neutralises_formulas(self):
        text = to_csv([obs("amazon", None, product_name_raw="=HYPERLINK(\"x\")", price_raw=10)])
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertTrue(rows[0]["product"].startswith("'="))
        self.assertEqual(rows[0]["locality"], "National")

    def test_report_routes_require_sign_in(self):
        client = TestClient(app)
        scan_id = "00000000-0000-4000-8000-000000000000"
        self.assertEqual(client.get(f"/api/scans/{scan_id}/report").status_code, 401)
        self.assertEqual(client.get(f"/api/scans/{scan_id}/export.csv").status_code, 401)


if __name__ == "__main__":
    unittest.main()
