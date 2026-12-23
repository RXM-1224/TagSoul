"""Import and query the TagSoul catalogue."""
import csv
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

ARRAY_FIELDS = ("scenes", "colors", "materials", "shapes", "styles", "finishes")
AVAILABILITY = {"available", "sold_out", "unknown"}
SCENES = {"outfit", "room"}
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS artists (artist_id TEXT PRIMARY KEY, payload TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS products (
        product_id TEXT PRIMARY KEY, artist_id TEXT NOT NULL REFERENCES artists(artist_id),
        payload TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS products_artist ON products(artist_id)",
    "CREATE TABLE IF NOT EXISTS catalog_meta (version TEXT NOT NULL)",
)


@contextmanager
def connect(database: Path, *, read_only: bool = False):
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) if read_only else sqlite3.connect(database)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            yield {key: (value or "").strip() for key, value in row.items()}


def checked_image(root, value, *, required=False):
    if not value and not required:
        return None
    path = PurePosixPath(value)
    if not path.parts or path.parts[0] != "images" or ".." in path.parts or "\\" in value:
        raise ValueError(f"invalid image path: {value!r}")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to((root / "images").resolve()) or not resolved.is_file():
        raise ValueError(f"missing catalogue image: {value}")
    return "/" + path.as_posix()


def clean_artist(row, root):
    artist = {key: row[key] for key in ("artist_id", "name", "bio")}
    styles = json.loads(row.get("creative_styles") or "[]")
    if not isinstance(styles, list) or not all(isinstance(s, str) and s.strip() for s in styles):
        raise ValueError("creative_styles must be a JSON string array")
    return artist | {"creative_styles": styles, "image_url": checked_image(root, row.get("image_path", ""))}


def clean_product(row, root):
    keys = ("product_id", "artist_id", "title", "category", "availability", "description")
    product = {key: row[key] for key in keys}
    if any(not product[key] for key in keys):
        raise ValueError("required product field missing")
    if product["availability"] not in AVAILABILITY:
        raise ValueError("invalid availability")
    price = int(row["price_fen"]) if row.get("price_fen") else None
    if price is not None and price <= 0:
        raise ValueError("invalid price for catalogue row")
    for field in ARRAY_FIELDS:
        values = json.loads(row.get(field) or "[]")
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError(f"{field} must be a JSON string array")
        product[field] = list(dict.fromkeys(values))
    if not product["scenes"] or not set(product["scenes"]) <= SCENES:
        raise ValueError("scenes must specify room and/or outfit")
    from math import isfinite
    dimensions = json.loads(row.get("dimensions_cm") or "{}")
    if not isinstance(dimensions, dict) or any(
        not isinstance(key, str) or not key.strip() or type(value) not in (int, float)
        or not isfinite(value) or value <= 0 for key, value in dimensions.items()
    ):
        raise ValueError("dimensions must contain positive centimetre measurements")
    return product | {
        "dimensions_cm": dimensions, "price_fen": price,
        "image_url": checked_image(root, row.get("image_path", ""), required=True),
        "wearing_type": row.get("wearing_type") or None,
        "care_instructions": row.get("care_instructions") or None,
    }


def import_catalog(source: Path, database: Path):
    source, database = Path(source), Path(database)
    version = json.loads((source / "catalog_meta.json").read_text(encoding="utf-8-sig"))["catalog_version"]
    if not isinstance(version, str) or not version.strip():
        raise ValueError("catalog_version is required")
    artists = {}
    for row in csv_rows(source / "artists.csv"):
        artist = clean_artist(row, source)
        key = artist["artist_id"]
        if not key or not artist["name"] or key in artists:
            raise ValueError(f"invalid or duplicate artist: {key!r}")
        artists[key] = artist
    products = {}
    for row in csv_rows(source / "products.csv"):
        try:
            product = clean_product(row, source)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"product {row.get('product_id')}: {exc}") from exc
        key = product["product_id"]
        if key in products or product["artist_id"] not in artists:
            raise ValueError(f"duplicate product or missing artist: {key}")
        products[key] = product
    if not artists or not products:
        raise ValueError("empty catalogue")
    database.parent.mkdir(parents=True, exist_ok=True)
    with connect(database) as db:
        db.execute("BEGIN IMMEDIATE")
        for sql in SCHEMA:
            db.execute(sql)
        for table in ("products", "artists", "catalog_meta"):
            db.execute(f"DELETE FROM {table}")
        db.executemany("INSERT INTO artists VALUES (?, ?)", (
            (key, json.dumps(value, ensure_ascii=False)) for key, value in artists.items()
        ))
        db.executemany("INSERT INTO products VALUES (?, ?, ?)", (
            (key, value["artist_id"], json.dumps(value, ensure_ascii=False)) for key, value in products.items()
        ))
        db.execute("INSERT INTO catalog_meta VALUES (?)", (version,))
    return {"catalog_version": version, "artists": len(artists), "products": len(products)}


class Catalog:
    def __init__(self, database: Path):
        self.database = Path(database)

    def version(self):
        with connect(self.database, read_only=True) as db:
            return db.execute("SELECT version FROM catalog_meta").fetchone()[0]

    def products(self, *, artist_id=None, scene=None, category=None, availability=None):
        with connect(self.database, read_only=True) as db:
            rows = (db.execute("SELECT payload FROM products ORDER BY product_id") if artist_id is None else
                    db.execute("SELECT payload FROM products WHERE artist_id=? ORDER BY product_id", (artist_id,)))
            products = [json.loads(row[0]) for row in rows]
        return [p for p in products if (scene is None or scene in p["scenes"])
                and (category is None or p["category"] == category)
                and (availability is None or p["availability"] == availability)]

    def product(self, product_id):
        with connect(self.database, read_only=True) as db:
            row = db.execute("SELECT payload FROM products WHERE product_id=?", (product_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def artists(self):
        with connect(self.database, read_only=True) as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM artists ORDER BY artist_id")]

    def artist(self, artist_id):
        with connect(self.database, read_only=True) as db:
            row = db.execute("SELECT payload FROM artists WHERE artist_id=?", (artist_id,)).fetchone()
            if row is None:
                return None
            artist = json.loads(row[0])
            artist["product_ids"] = [r[0] for r in db.execute(
                "SELECT product_id FROM products WHERE artist_id=? ORDER BY product_id", (artist_id,)
            )]
        return artist

