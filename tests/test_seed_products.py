import importlib.util
from pathlib import Path


SEED_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_products.py"


def load_seed_products():
    spec = importlib.util.spec_from_file_location("seed_products", SEED_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seeded_products_include_public_image_urls(monkeypatch):
    seed_products = load_seed_products()
    created = []

    monkeypatch.setattr(seed_products.Product, "get_all", lambda: [])
    monkeypatch.setattr(
        seed_products.Product,
        "create",
        lambda payload: created.append(payload) or {"id": len(created), "name": payload["name"]},
    )
    monkeypatch.setattr(seed_products.Stock, "create", lambda payload: payload)

    seed_products.main()

    assert len(created) == 5
    assert all(
        product["image_url"].startswith(
            "https://ogeiydhgiehhqfamyeqw.supabase.co/storage/v1/object/public/product-images/products/"
        )
        for product in created
    )
