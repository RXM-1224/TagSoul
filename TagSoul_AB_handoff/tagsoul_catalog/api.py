from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from .catalog import Catalog


def create_router(catalog: Catalog):
    router = APIRouter(prefix="/api", tags=["catalog"])

    @router.get("/products")
    def list_products(scene: Literal["room", "outfit"] | None = None, category: str | None = None,
                      availability: Literal["available", "sold_out", "unknown"] | None = None,
                      artist_id: str | None = None):
        return catalog.products(scene=scene, category=category, availability=availability, artist_id=artist_id)

    @router.get("/products/{product_id}")
    def get_product(product_id: str):
        item = catalog.product(product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Product not found")
        return item

    @router.get("/artists")
    def list_artists():
        return catalog.artists()

    @router.get("/artists/{artist_id}")
    def get_artist(artist_id: str):
        item = catalog.artist(artist_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Artist not found")
        return item

    return router


def create_app(database: Path, image_dir: Path):
    app = FastAPI(title="TagSoul catalogue")
    app.include_router(create_router(Catalog(database)))
    app.mount("/images", StaticFiles(directory=image_dir), name="images")
    return app

