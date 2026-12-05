"""Seed demo products + stock into Supabase. Idempotent: skips products
whose name already exists.

Usage: python scripts/seed_products.py   (requires SUPABASE_URL/KEY in .env)
"""
import os
import sys


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.models.product import Product  # noqa: E402
from app.models.stock import Stock  # noqa: E402

PRODUCTS = [
    {"name": "Gayo Green Beans (500g)", "description": "Biji hijau Arabika Gayo, grade 1, proses honey. Untuk home roasting.", "price": 120000, "category": "green-beans", "origin": "Aceh", "process": "Honey", "roast_level": None, "flavor_notes": "Kacang, cokelat, rempah", "weight": "500g", "type": "Arabika", "image_url": "https://ogeiydhgiehhqfamyeqw.supabase.co/storage/v1/object/public/product-images/products/gayo_green.jpeg"},
    {"name": "Toraja Sapan (200g)", "description": "Arabika Toraja sangrai medium, body sirupy, afterthought herbal.", "price": 98000, "category": "single-origin", "origin": "Sulawesi", "process": "Fully Washed", "roast_level": "Medium", "flavor_notes": "Karamel, herbal, tembakau manis", "weight": "200g", "type": "Arabika", "image_url": "https://ogeiydhgiehhqfamyeqw.supabase.co/storage/v1/object/public/product-images/products/toraja_roast.jpeg"},
    {"name": "Kamojang Lactic (200g)", "description": "Natural process Kamojang, profil fruity, fermentasi laktik halus.", "price": 125000, "category": "single-origin", "origin": "Jawa Barat", "process": "Natural", "roast_level": "Light", "flavor_notes": "Berry, anggur, manis fermentasi", "weight": "200g", "type": "Arabika", "image_url": "https://ogeiydhgiehhqfamyeqw.supabase.co/storage/v1/object/public/product-images/products/spesial_green.jpeg"},
    {"name": "KoMa House Blend (250g)", "description": "Blend house espresso, cokelat pekat, cocok untuk kopi susu.", "price": 85000, "category": "house-blend", "origin": "Nusantara", "process": "Blend", "roast_level": "Dark", "flavor_notes": "Cokelat, kacang, gula palem", "weight": "250g", "type": "Blend", "image_url": "https://ogeiydhgiehhqfamyeqw.supabase.co/storage/v1/object/public/product-images/products/morning_blend.jpeg"},
    {"name": "Gayo Anaerobic (200g)", "description": "Anaerobic natural Gayo, juicy dan kompleks.", "price": 145000, "category": "single-origin", "origin": "Aceh", "process": "Anaerobic Natural", "roast_level": "Light-Medium", "flavor_notes": "Tropis, winey, sirup", "weight": "200g", "type": "Arabika", "image_url": "https://ogeiydhgiehhqfamyeqw.supabase.co/storage/v1/object/public/product-images/products/gayo_roast.jpeg"},
]


def main():
    existing = {p["name"] for p in Product.get_all() or []}
    created = 0
    for spec in PRODUCTS:
        if spec["name"] in existing:
            print(f"skip (exists): {spec['name']}")
            continue
        product = Product.create(spec)
        if product:
            Stock.create({"product_id": product["id"], "quantity": 25, "min_stock": 10})
            created += 1
            print(f"created: {product['name']} (id={product['id']}, stock=25)")
    print(f"done — {created} created, {len(PRODUCTS) - created} skipped")


if __name__ == "__main__":
    main()
