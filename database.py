#!/usr/bin/env python3
"""
database.py
=============
Lightweight SQLite persistence for chat conversations, messages,
and kirayana shop products.

Schema:
    conversations(id, title, created_at)
    messages(id, conversation_id, role, content, created_at)
    products(id, product_name, category, unit, buy_price, sell_price,
             stock_qty, reorder_level, supplier, added_date,
             weekly_sold, weekly_profit)
"""

import sqlite3
import random
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("chat_history.db")

# ─── CONNECTION ───────────────────────────────────────────────────────────────
@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# ─── INIT ─────────────────────────────────────────────────────────────────────
def init_db():
    with get_connection() as conn:
        # Chat tables
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            )
        """)
        # Shop products table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name    TEXT    NOT NULL,
                category        TEXT    NOT NULL,
                unit            TEXT    NOT NULL,
                buy_price       REAL    NOT NULL,
                sell_price      REAL    NOT NULL,
                stock_qty       INTEGER NOT NULL DEFAULT 0,
                reorder_level   INTEGER NOT NULL DEFAULT 10,
                supplier        TEXT,
                added_date      TEXT,
                weekly_sold     INTEGER NOT NULL DEFAULT 0,
                weekly_profit   REAL    NOT NULL DEFAULT 0.0
            )
        """)
        # Seed products only if table is empty
        count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0:
            _seed_products(conn)


# ─── SEED DATA ────────────────────────────────────────────────────────────────
_PRODUCTS_LIST = [
    ("Basmati Chawal",      "Anaaj",   "kg"),
    ("Sella Chawal",        "Anaaj",   "kg"),
    ("Maida",               "Anaaj",   "kg"),
    ("Atta",                "Anaaj",   "kg"),
    ("Sooji",               "Anaaj",   "kg"),
    ("Besan",               "Anaaj",   "kg"),
    ("Moong Dal",           "Daal",    "kg"),
    ("Masoor Dal",          "Daal",    "kg"),
    ("Chana Dal",           "Daal",    "kg"),
    ("Urad Dal",            "Daal",    "kg"),
    ("Arhar Dal",           "Daal",    "kg"),
    ("Kabuli Chana",        "Daal",    "kg"),
    ("Sarson Ka Tel",       "Tel",     "liter"),
    ("Sunflower Tel",       "Tel",     "liter"),
    ("Canola Tel",          "Tel",     "liter"),
    ("Desi Ghee",           "Tel",     "kg"),
    ("Vanaspati Ghee",      "Tel",     "kg"),
    ("Cheeni",              "Mitha",   "kg"),
    ("Gur",                 "Mitha",   "kg"),
    ("Shahad",              "Mitha",   "bottle"),
    ("Namak",               "Masala",  "kg"),
    ("Haldi Powder",        "Masala",  "packet"),
    ("Lal Mirch Powder",    "Masala",  "packet"),
    ("Dhania Powder",       "Masala",  "packet"),
    ("Zeera",               "Masala",  "packet"),
    ("Garam Masala",        "Masala",  "packet"),
    ("Kali Mirch",          "Masala",  "packet"),
    ("Laung",               "Masala",  "packet"),
    ("Elaichi",             "Masala",  "packet"),
    ("Adrak Powder",        "Masala",  "packet"),
    ("Lipton Tea",          "Chai",    "packet"),
    ("Tapal Tea",           "Chai",    "packet"),
    ("Supreme Tea",         "Chai",    "packet"),
    ("Doodh Patti",         "Chai",    "packet"),
    ("Nescafe",             "Chai",    "jar"),
    ("Everyday Milk Powder","Dairy",   "packet"),
    ("Olpers Milk",         "Dairy",   "liter"),
    ("Nestle Milk",         "Dairy",   "liter"),
    ("Dahi",                "Dairy",   "kg"),
    ("Makhan",              "Dairy",   "packet"),
    ("Shaan Masala",        "Masala",  "packet"),
    ("National Masala",     "Masala",  "packet"),
    ("Shan Biryani Masala", "Masala",  "packet"),
    ("National Achar",      "Achar",   "bottle"),
    ("Shan Achar",          "Achar",   "bottle"),
    ("Mitchells Jam",       "Jam",     "bottle"),
    ("National Jam",        "Jam",     "bottle"),
    ("Tomato Ketchup",      "Sauce",   "bottle"),
    ("Chilli Sauce",        "Sauce",   "bottle"),
    ("Soya Sauce",          "Sauce",   "bottle"),
    ("Surf Excel",          "Safai",   "packet"),
    ("Arial Detergent",     "Safai",   "packet"),
    ("Vim Bar",             "Safai",   "piece"),
    ("Safeguard Soap",      "Safai",   "piece"),
    ("Lifebuoy Soap",       "Safai",   "piece"),
    ("Sunsilk Shampoo",     "Shampoo", "bottle"),
    ("Head Shoulders",      "Shampoo", "bottle"),
    ("Pantene Shampoo",     "Shampoo", "bottle"),
    ("Colgate Toothpaste",  "Dental",  "piece"),
    ("Sensodyne",           "Dental",  "piece"),
]

_PRICE_RANGES = {
    "Anaaj":   (80,  300),
    "Daal":    (150, 500),
    "Tel":     (300, 1200),
    "Mitha":   (100, 800),
    "Masala":  (30,  250),
    "Chai":    (150, 600),
    "Dairy":   (80,  400),
    "Achar":   (100, 350),
    "Jam":     (150, 400),
    "Sauce":   (80,  300),
    "Safai":   (50,  500),
    "Shampoo": (200, 800),
    "Dental":  (100, 400),
}

_SUPPLIERS = [
    "Ali Traders", "Rehman Store", "Karachi Whole Sale",
    "Punjab Suppliers", "Lahore Mart",
]

_SIZES = ["250g", "500g", "1kg", "2kg", "5kg", "Small", "Large", "Regular"]


def _seed_products(conn):
    from datetime import timedelta
    rows = []
    for i in range(300):
        name, category, unit = _PRODUCTS_LIST[i % len(_PRODUCTS_LIST)]
        if random.random() > 0.5:
            name = f"{name} ({random.choice(_SIZES)})"

        low, high  = _PRICE_RANGES.get(category, (50, 500))
        buy_price  = round(random.uniform(low, high), 2)
        sell_price = round(buy_price * random.uniform(1.10, 1.35), 2)
        stock_qty  = random.randint(0, 200)
        reorder    = random.randint(5, 30)
        supplier   = random.choice(_SUPPLIERS)
        start      = datetime.now() - timedelta(days=180)
        added_date = (start + timedelta(days=random.randint(0, 180))).strftime("%Y-%m-%d")

        weekly_sold   = random.randint(0, 50)
        weekly_profit = round(weekly_sold * (sell_price - buy_price), 2)

        rows.append((name, category, unit, buy_price, sell_price,
                     stock_qty, reorder, supplier, added_date,
                     weekly_sold, weekly_profit))

    conn.executemany("""
        INSERT INTO products
            (product_name, category, unit, buy_price, sell_price,
             stock_qty, reorder_level, supplier, added_date,
             weekly_sold, weekly_profit)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, rows)
    print("✅ 300 products seeded.")


# ─── CHAT FUNCTIONS ───────────────────────────────────────────────────────────
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_title(first_message: str, max_len: int = 40) -> str:
    text = " ".join(first_message.split())
    if len(text) <= max_len:
        return text
    return text[:max_len].rsplit(" ", 1)[0] + "..."


def create_conversation(first_message: str) -> int:
    title = make_title(first_message)
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO conversations (title, created_at) VALUES (?, ?)",
            (title, _now()),
        )
        return cursor.lastrowid


def add_message(conversation_id: int, role: str, content: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) "
            "VALUES (?, ?, ?, ?)",
            (conversation_id, role, content, _now()),
        )


def list_conversations() -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, title, created_at FROM conversations ORDER BY id DESC"
        ).fetchall()
        return [dict(row) for row in rows]


def get_messages(conversation_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT role, content, created_at FROM messages "
            "WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def delete_conversation(conversation_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))


# ─── SHOP QUERY FUNCTIONS ─────────────────────────────────────────────────────
def get_shop_summary() -> dict:
    """Total weekly sold, profit, aur top categories."""
    with get_connection() as conn:
        totals = conn.execute("""
            SELECT
                COUNT(*)                    AS total_products,
                SUM(weekly_sold)            AS total_weekly_sold,
                ROUND(SUM(weekly_profit),2) AS total_weekly_profit
            FROM products
        """).fetchone()

        top_categories = conn.execute("""
            SELECT category,
                   SUM(weekly_sold)             AS sold,
                   ROUND(SUM(weekly_profit), 2) AS profit
            FROM products
            GROUP BY category
            ORDER BY profit DESC
            LIMIT 5
        """).fetchall()

        return {
            "totals": dict(totals),
            "top_categories": [dict(r) for r in top_categories],
        }


def get_weekly_by_category(category: str) -> dict:
    """Kisi ek category ka weekly sold aur profit."""
    with get_connection() as conn:
        row = conn.execute("""
            SELECT category,
                   SUM(weekly_sold)             AS total_sold,
                   ROUND(SUM(weekly_profit), 2) AS total_profit
            FROM products
            WHERE LOWER(category) = LOWER(?)
            GROUP BY category
        """, (category,)).fetchone()
        return dict(row) if row else {}


def get_product_info(keyword: str) -> list[dict]:
    """Kisi product ka naam, price, stock, weekly sold aur profit."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT product_name, category, unit,
                   buy_price, sell_price, stock_qty,
                   weekly_sold, weekly_profit, supplier
            FROM products
            WHERE LOWER(product_name) LIKE LOWER(?)
            ORDER BY weekly_profit DESC
            LIMIT 10
        """, (f"%{keyword}%",)).fetchall()
        return [dict(r) for r in rows]


def get_top_selling_products(limit: int = 10) -> list[dict]:
    """Sabse zyada bikne wale products."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT product_name, category, weekly_sold,
                   ROUND(weekly_profit, 2) AS weekly_profit
            FROM products
            ORDER BY weekly_sold DESC
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_top_profit_products(limit: int = 10) -> list[dict]:
    """Sabse zyada profit dene wale products."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT product_name, category, weekly_sold,
                   ROUND(weekly_profit, 2) AS weekly_profit
            FROM products
            ORDER BY weekly_profit DESC
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_low_stock_products(limit: int = 10) -> list[dict]:
    """Kam stock wale products."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT product_name, category, stock_qty, reorder_level
            FROM products
            WHERE stock_qty <= reorder_level
            ORDER BY stock_qty ASC
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_all_products_for_graph() -> list[dict]:
    """Graph ke liye saari categories ka data."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT category,
                   SUM(weekly_sold)             AS weekly_sold,
                   ROUND(SUM(weekly_profit), 2) AS weekly_profit
            FROM products
            GROUP BY category
            ORDER BY weekly_profit DESC
        """).fetchall()
        return [dict(r) for r in rows]