from decimal import Decimal
from flask import Blueprint, request, jsonify, session
from psycopg2 import Error as PgError
from app.db import get_db_connection
from app.routes.auth import login_required, admin_required

orders_bp = Blueprint("orders", __name__, url_prefix="/api")


def _parse_positive_int(raw):
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


@orders_bp.get("/cart")
@login_required
def get_cart():
    user_id = session["user_id"]
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    ci.id AS cart_item_id,
                    ci.product_id,
                    ci.quantity,
                    p.name,
                    p.price,
                    p.stock,
                    p.image_url,
                    (ci.quantity * p.price) AS line_total
                FROM cart_items ci
                JOIN products p ON p.id = ci.product_id
                WHERE ci.user_id = %s
                ORDER BY ci.id ASC;
                """,
                (user_id,),
            )
            rows = cur.fetchall()

    items = []
    subtotal = Decimal("0.00")
    for r in rows:
        line_total = Decimal(str(r["line_total"]))
        subtotal += line_total
        items.append(
            {
                "cart_item_id": r["cart_item_id"],
                "product_id": r["product_id"],
                "name": r["name"],
                "price": str(r["price"]),
                "stock": r["stock"],
                "image_url": r["image_url"],
                "quantity": r["quantity"],
                "line_total": str(line_total),
            }
        )

    return jsonify({"items": items, "subtotal": str(subtotal)}), 200


@orders_bp.post("/cart/items")
@login_required
def add_cart_item():
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}
    product_id = _parse_positive_int(data.get("product_id"))
    quantity = _parse_positive_int(data.get("quantity", 1))

    if not product_id or not quantity:
        return jsonify({"error": "Valid product_id and positive quantity are required"}), 400

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, stock FROM products WHERE id = %s;", (product_id,))
            product = cur.fetchone()
            if not product:
                return jsonify({"error": "Product not found"}), 404

            cur.execute(
                """
                INSERT INTO cart_items (user_id, product_id, quantity)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id, product_id)
                DO UPDATE SET quantity = cart_items.quantity + EXCLUDED.quantity
                RETURNING id, product_id, quantity;
                """,
                (user_id, product_id, quantity),
            )
            item = cur.fetchone()

            if item["quantity"] > product["stock"]:
                conn.rollback()
                return jsonify({"error": f"Only {product['stock']} units in stock"}), 409

    return jsonify({"item": dict(item)}), 201


@orders_bp.patch("/cart/items/<int:product_id>")
@login_required
def update_cart_item(product_id):
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}
    quantity = _parse_positive_int(data.get("quantity"))
    if not quantity:
        return jsonify({"error": "Quantity must be a positive integer"}), 400

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT stock FROM products WHERE id = %s;", (product_id,))
            product = cur.fetchone()
            if not product:
                return jsonify({"error": "Product not found"}), 404
            if quantity > product["stock"]:
                return jsonify({"error": f"Only {product['stock']} units in stock"}), 409

            cur.execute(
                """
                UPDATE cart_items
                SET quantity = %s
                WHERE user_id = %s AND product_id = %s
                RETURNING id, product_id, quantity;
                """,
                (quantity, user_id, product_id),
            )
            item = cur.fetchone()

    if not item:
        return jsonify({"error": "Cart item not found"}), 404

    return jsonify({"item": dict(item)}), 200


@orders_bp.delete("/cart/items/<int:product_id>")
@login_required
def remove_cart_item(product_id):
    user_id = session["user_id"]
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND product_id = %s RETURNING id;",
                (user_id, product_id),
            )
            deleted = cur.fetchone()

    if not deleted:
        return jsonify({"error": "Cart item not found"}), 404

    return jsonify({"removed_product_id": product_id}), 200


@orders_bp.post("/orders/checkout")
@login_required
def checkout():
    user_id = session["user_id"]

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT ci.product_id, ci.quantity, p.name, p.price, p.stock
                    FROM cart_items ci
                    JOIN products p ON p.id = ci.product_id
                    WHERE ci.user_id = %s
                    FOR UPDATE OF p;
                    """,
                    (user_id,),
                )
                cart_rows = cur.fetchall()

                if not cart_rows:
                    return jsonify({"error": "Your cart is empty"}), 400

                total_amount = Decimal("0.00")
                for row in cart_rows:
                    if row["quantity"] > row["stock"]:
                        conn.rollback()
                        return jsonify(
                            {"error": f"Insufficient stock for {row['name']} (available: {row['stock']})"}
                        ), 409
                    total_amount += Decimal(str(row["price"])) * row["quantity"]

                cur.execute(
                    """
                    INSERT INTO orders (user_id, total_amount, status)
                    VALUES (%s, %s, 'PLACED')
                    RETURNING id, user_id, total_amount, status, created_at;
                    """,
                    (user_id, total_amount),
                )
                order = cur.fetchone()

                for row in cart_rows:
                    cur.execute(
                        """
                        INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                        VALUES (%s, %s, %s, %s);
                        """,
                        (order["id"], row["product_id"], row["quantity"], row["price"]),
                    )
                    cur.execute(
                        """
                        UPDATE products
                        SET stock = stock - %s
                        WHERE id = %s;
                        """,
                        (row["quantity"], row["product_id"]),
                    )

                cur.execute("DELETE FROM cart_items WHERE user_id = %s;", (user_id,))

        return jsonify(
            {
                "order": {
                    "id": order["id"],
                    "user_id": order["user_id"],
                    "total_amount": str(order["total_amount"]),
                    "status": order["status"],
                    "created_at": order["created_at"].isoformat(),
                }
            }
        ), 201
    except PgError as exc:
        return jsonify({"error": f"Checkout failed: {exc.pgerror or str(exc)}"}), 500


@orders_bp.get("/orders")
@login_required
def list_orders():
    user_id = session["user_id"]
    is_admin = session.get("role") == "ADMIN"

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            if is_admin and request.args.get("all") == "1":
                cur.execute(
                    """
                    SELECT o.id, o.user_id, u.email, o.total_amount, o.status, o.created_at
                    FROM orders o
                    JOIN users u ON u.id = o.user_id
                    ORDER BY o.created_at DESC;
                    """
                )
            else:
                cur.execute(
                    """
                    SELECT o.id, o.user_id, u.email, o.total_amount, o.status, o.created_at
                    FROM orders o
                    JOIN users u ON u.id = o.user_id
                    WHERE o.user_id = %s
                    ORDER BY o.created_at DESC;
                    """,
                    (user_id,),
                )
            orders = cur.fetchall()

            order_ids = [o["id"] for o in orders]
            items_by_order = {oid: [] for oid in order_ids}
            if order_ids:
                cur.execute(
                    """
                    SELECT oi.order_id, oi.product_id, p.name, oi.quantity, oi.unit_price
                    FROM order_items oi
                    JOIN products p ON p.id = oi.product_id
                    WHERE oi.order_id = ANY(%s)
                    ORDER BY oi.id ASC;
                    """,
                    (order_ids,),
                )
                for item in cur.fetchall():
                    items_by_order[item["order_id"]].append(
                        {
                            "product_id": item["product_id"],
                            "name": item["name"],
                            "quantity": item["quantity"],
                            "unit_price": str(item["unit_price"]),
                        }
                    )

    result = [
        {
            "id": o["id"],
            "user_id": o["user_id"],
            "email": o["email"],
            "total_amount": str(o["total_amount"]),
            "status": o["status"],
            "created_at": o["created_at"].isoformat(),
            "items": items_by_order[o["id"]],
        }
        for o in orders
    ]
    return jsonify({"orders": result}), 200


@orders_bp.patch("/orders/<int:order_id>/status")
@admin_required
def update_order_status(order_id):
    data = request.get_json(silent=True) or {}
    status = (data.get("status") or "").strip().upper()
    allowed = {"PLACED", "PACKED", "SHIPPED", "DELIVERED"}
    if status not in allowed:
        return jsonify({"error": f"Status must be one of {sorted(allowed)}"}), 400

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE orders
                SET status = %s
                WHERE id = %s
                RETURNING id, status;
                """,
                (status, order_id),
            )
            row = cur.fetchone()

    if not row:
        return jsonify({"error": "Order not found"}), 404

    return jsonify({"order": dict(row)}), 200