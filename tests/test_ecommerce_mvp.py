import os
import pytest
from app.app import create_app
from app.db import get_db_connection

AJAX = {"X-Requested-With": "XMLHttpRequest"}


@pytest.fixture
def client():
    os.environ["FLASK_DEBUG"] = "1"
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def clean_test_records():
    yield
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE email LIKE 'pytest_%@example.com';")
            cur.execute("DELETE FROM products WHERE name LIKE 'Pytest %';")


def _register_and_login(client, email, password="Password123!"):
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
        headers=AJAX,
    )
    assert res.status_code == 201
    return res.get_json()["user"]


def _promote_admin(email):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET role = 'ADMIN' WHERE email = %s;", (email,))


def test_mutations_require_ajax_header(client):
    res = client.post("/api/auth/login", json={"email": "a@b.com", "password": "Password123!"})
    assert res.status_code == 403


def test_rbac_admin_routes_reject_regular_user(client):
    _register_and_login(client, "pytest_user@example.com")
    res = client.post(
        "/api/products",
        json={"name": "Pytest Item", "price": "10.00", "stock": 5},
        headers=AJAX,
    )
    assert res.status_code == 403


def test_cart_patch_checkout_decrement_and_insufficient_stock_rollback(client):
    admin_email = "pytest_admin@example.com"
    _register_and_login(client, admin_email)
    _promote_admin(admin_email)
    client.post("/api/auth/logout", headers=AJAX)
    client.post("/api/auth/login", json={"email": admin_email, "password": "Password123!"}, headers=AJAX)

    p_res = client.post(
        "/api/products",
        json={"name": "Pytest Widget", "price": "25.00", "stock": 3},
        headers=AJAX,
    )
    assert p_res.status_code == 201
    product_id = p_res.get_json()["product"]["id"]

    # Add 1, PATCH to 2
    assert client.post("/api/cart/items", json={"product_id": product_id, "quantity": 1}, headers=AJAX).status_code == 201
    patch_res = client.patch(f"/api/cart/items/{product_id}", json={"quantity": 2}, headers=AJAX)
    assert patch_res.status_code == 200
    assert patch_res.get_json()["item"]["quantity"] == 2

    # Checkout -> stock 3 -> 1
    co_res = client.post("/api/orders/checkout", headers=AJAX)
    assert co_res.status_code == 201
    order_id = co_res.get_json()["order"]["id"]
    assert co_res.get_json()["order"]["total_amount"] == "50.00"

    # Admin updates status
    st_res = client.patch(f"/api/orders/{order_id}/status", json={"status": "SHIPPED"}, headers=AJAX)
    assert st_res.status_code == 200
    assert st_res.get_json()["order"]["status"] == "SHIPPED"

    # Attempt to add 2 against remaining stock 1 -> 409 rollback
    over_res = client.post("/api/cart/items", json={"product_id": product_id, "quantity": 2}, headers=AJAX)
    assert over_res.status_code == 409