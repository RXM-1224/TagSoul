"""Build the offline index. Run as python -m tools.build_bge_index."""
import argparse
from pathlib import Path

from tagsoul_advisor.config import Settings
from tagsoul_advisor.embeddings import OllamaEncoder, catalog_texts, text_hash, unit_vector, write_json
from tagsoul_catalog import Catalog


def main() -> None:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=settings.catalog_db)
    parser.add_argument("--out", type=Path, default=settings.bge_index)
    parser.add_argument("--ollama-url", default=settings.ollama_url)
    args = parser.parse_args()
    catalog = Catalog(args.catalog)
    version = catalog.version()
    texts = catalog_texts(catalog)
    encoder = OllamaEncoder(args.ollama_url, settings.bge_model, timeout=120)
    digest = encoder.digest()
    products = {}
    records = list(texts.items())
    for offset in range(0, len(records), 12):
        batch = records[offset:offset + 12]
        vectors = encoder.embed([text for _, text in batch])
        for (product_id, text), vector in zip(batch, vectors, strict=True):
            products[product_id] = {"vector": unit_vector(vector, 1024), "text_hash": text_hash(text)}
    if not products or catalog.version() != version or catalog_texts(catalog) != texts or encoder.digest() != digest:
        raise SystemExit("Catalog or encoder changed during indexing, or catalog is empty.")
    name = f"{encoder.model}-{version}-{digest[:12]}"
    write_json(args.out, {"index_version": name, "encoder": encoder.model, "model_digest": digest,
                          "dim": 1024, "catalog_version": version, "products": products})
    print(f"{name}: {len(products)} products, 1024 dimensions -> {args.out}")


if __name__ == "__main__":
    main()
