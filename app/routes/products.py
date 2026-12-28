from decimal import Decimal, InvalidOperation
from flask import Blueprint, request, jsonify
from app.db import get_db_connection
from app.routes.auth import admin_required

products_bp = Blueprint("products", __name__, url_prefix="/api/products")


def _parse_price(raw):
    try:
        val = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if val < 0:
        return None
    return val.quantize(Decimal("0.01"))


def _parse_stock(raw):
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    if val < 0:
        return None
    return val


@products_bp.get("")
def list_products():
    q = (request.args.get("q") or "").strip()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            if q:
                pattern = f"%{q}%"
                cur.execute(
                    """
                    SELECT id, name, description, price, stock, image_url
                    FROM products
                    WHERE name ILIKE %s OR COALESCE(description, '') ILIKE %s
                    ORDER BY id DESC;
                    """,
                    (pattern, pattern),
                )
            else:
                cur.execute(
                    """
                    SELECT id, name, description, price, stock, image_url
                    FROM products
                    ORDER BY id DESC;
                    """
                )
            rows = cur.fetchall()

    items = [dict(r, price=str(r["price"])) for r in rows]
    return jsonify({"products": items}), 200


@products_bp.get("/<int:product_id>")
def get_product(product_id):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, description, price, stock, image_url
                FROM products
                WHERE id = %s;
                """,
                (product_id,),
            )
            row = cur.fetchone()

    if not row:
        return jsonify({"error": "Product not found"}), 404

    return jsonify({"product": dict(row, price=str(row["price"]))}), 200


@products_bp.post("")
@admin_required
def create_product():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    description = (data.get("description") or "").strip() or None
    image_url = (data.get("image_url") or "").strip() or None
    price = _parse_price(data.get("price"))
    stock = _parse_stock(data.get("stock", 0))

    if not name or price is None or stock is None:
        return jsonify({"error": "Valid name, non-negative price, and non-negative stock are required"}), 400

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO products (name, description, price, stock, image_url)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, name, description, price, stock, image_url;
                """,
                (name, description, price, stock, image_url),
            )
            row = cur.fetchone()

    return jsonify({"product": dict(row, price=str(row["price"]))}), 201


@products_bp.patch("/<int:product_id>")
@admin_required
def update_product(product_id):
    data = request.get_json(silent=True) or {}
    fields = []
    params = []

    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Name cannot be empty"}), 400
        fields.append("name = %s")
        params.append(name)

    if "description" in data:
        fields.append("description = %s")
        params.append((data.get("description") or "").strip() or None)

    if "image_url" in data:
        fields.append("image_url = %s")
        params.append((data.get("image_url") or "").strip() or None)

    if "price" in data:
        price = _parse_price(data.get("price"))
        if price is None:
            return jsonify({"error": "Invalid price"}), 400
        fields.append("price = %s")
        params.append(price)

    if "stock" in data:
        stock = _parse_stock(data.get("stock"))
        if stock is None:
            return jsonify({"error": "Invalid stock"}), 400
        fields.append("stock = %s")
        params.append(stock)

    if not fields:
        return jsonify({"error": "No valid fields to update"}), 400

    params.append(product_id)
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE products
                SET {", ".join(fields)}
                WHERE id = %s
                RETURNING id, name, description, price, stock, image_url;
                """,
                params,
            )
            row = cur.fetchone()

    if not row:
        return jsonify({"error": "Product not found"}), 404

    return jsonify({"product": dict(row, price=str(row["price"]))}), 200


@products_bp.delete("/<int:product_id>")
@admin_required
def delete_product(product_id):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM products WHERE id = %s RETURNING id;", (product_id,))
            deleted = cur.fetchone()

    if not deleted:
        return jsonify({"error": "Product not found"}), 404

    return jsonify({"deleted_id": deleted["id"]}), 200