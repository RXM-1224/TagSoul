import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from tagsoul_catalog import Catalog, eligible_products, import_catalog, rank_products
from tagsoul_catalog.api import create_app

DATA = Path(__file__).resolve().parents[1] / "data"


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.database = self.root / "test.sqlite"
        self.metadata = import_catalog(DATA, self.database)
        self.catalog = Catalog(self.database)

    def test_import_and_reimport(self):
        self.assertEqual((self.metadata["products"], self.metadata["artists"]), (60, 12))
        self.assertEqual(import_catalog(DATA, self.database), self.metadata)
        self.assertEqual(len(self.catalog.products()), 60)
        self.assertEqual(self.catalog.version(), self.metadata["catalog_version"])

    def test_bad_import_preserves_existing_catalog(self):
        copy = self.root / "bad"
        shutil.copytree(DATA, copy)
        filename = copy / "products.csv"
        with filename.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        rows[-1]["artist_id"] = "missing"
        with filename.open("w", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        with self.assertRaisesRegex(ValueError, "missing artist"):
            import_catalog(copy, self.database)
        self.assertEqual(len(self.catalog.products()), 60)
        self.assertIsNotNone(self.catalog.product("a07-r19"))

    def test_budget_inclusive_and_sold_out_exclusion(self):
        profile = {"scene": "outfit", "categories": ["耳饰"], "budget_max_fen": 9800}
        self.assertEqual([p["product_id"] for p in eligible_products(profile, self.catalog)], ["a03-r9"])
        self.assertEqual(eligible_products(profile | {"budget_max_fen": 9799}, self.catalog), [])
        self.assertEqual(self.catalog.product("a12-r9")["availability"], "sold_out")
        self.assertNotIn("a12-r9", {p["product_id"] for p in eligible_products({}, self.catalog)})

    def test_available_without_price_is_visible_but_excluded_from_purchase(self):
        product = self.catalog.product("a01-r16")
        self.assertEqual(product["availability"], "available")
        self.assertIsNone(product["price_fen"])
        self.assertEqual(eligible_products({}, [product]), [])

    def test_room_requires_known_width(self):
        profile = {"scene": "room", "categories": ["ornament", "vessel"], "max_width_cm": 20, "budget_max_fen": 18000}
        self.assertEqual({p["product_id"] for p in eligible_products(profile, self.catalog)}, {"a05-r12", "a07-r19"})
        self.assertNotIn("width", self.catalog.product("a06-r24")["dimensions_cm"])

    def test_earring_alias_and_unknown_wearing_type(self):
        earring = self.catalog.product("a03-r9")
        unknown = earring | {"product_id": "fixture", "wearing_type": None}
        p = {"excluded_wearing_types": ["耳针"]}
        self.assertEqual(eligible_products(p, [earring, unknown]), [])
        self.assertEqual(eligible_products({"required_wearing_types": ["耳针"]}, [earring, unknown]), [earring])

    def test_ranking_explains_and_orders_ties_stably(self):
        first = self.catalog.product("a03-r9")
        second = first | {"product_id": "test-tie"}
        third = first | {"product_id": "test-no-match", "styles": [], "colors": []}
        ranking = rank_products({"styles": ["自然风"], "colors": ["银白色"]}, [second, third, first])
        self.assertEqual([r["product_id"] for r in ranking], ["a03-r9", "test-tie", "test-no-match"])
        self.assertEqual(ranking[0]["score"], 1)
        self.assertEqual(ranking[0]["matched_features"], {"styles": ["自然"], "colors": ["银色"]})
        self.assertEqual(ranking[-1]["score"], 0)
        self.assertEqual(rank_products({}, []), [])

    def test_product_api_and_static_image(self):
        with TestClient(create_app(self.database, DATA / "images")) as client:
            response = client.get("/api/products", params={"scene": "outfit"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json()), 30)
            detail = client.get("/api/products/a03-r9").json()
            self.assertEqual(detail["price_fen"], 9800)
            self.assertTrue(detail["care_instructions"])
            self.assertNotIn("source_ref", detail)
            self.assertEqual(client.get(detail["image_url"]).status_code, 200)
            self.assertEqual(client.get("/api/products/missing").status_code, 404)
            self.assertEqual(client.get("/api/products", params={"scene": "invalid"}).status_code, 422)

    def test_artist_api_relationship(self):
        with TestClient(create_app(self.database, DATA / "images")) as client:
            self.assertEqual(len(client.get("/api/artists").json()), 12)
            detail = client.get("/api/artists/a03").json()
            self.assertEqual(set(detail["product_ids"]), {p["product_id"] for p in self.catalog.products(artist_id="a03")})
            self.assertEqual(len(detail["product_ids"]), 8)
            self.assertEqual(client.get(detail["image_url"]).status_code, 200)
            self.assertEqual(client.get("/api/artists/missing").status_code, 404)

    def test_handoff_examples_match_catalog(self):
        for name in ("advisor_outfit.json", "advisor_room.json"):
            sample = json.loads((DATA / "examples" / name).read_text(encoding="utf8"))
            for item in sample["items"]:
                product = self.catalog.product(item["product_id"])
                for field in ("price_fen", "image_url", "care_instructions", "artist_id"):
                    self.assertEqual(item[field], product[field])

