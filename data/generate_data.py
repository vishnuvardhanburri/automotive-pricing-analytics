"""
Automotive Pricing Analytics — Synthetic Data Generator
Generates a realistic SQLite database simulating:
  - ERP (orders, SKUs, customers)
  - WMS (returns, inventory)
  - Quoting system
  - Contract management
  - e-Commerce channel
  - Pricing governance / matrix
Author: Vishnu Vardhan Burri (Xavira Tech Labs)
"""

import sqlite3
import random
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from faker import Faker
import os

fake = Faker()
random.seed(42)
np.random.seed(42)

DB_PATH = os.path.join(os.path.dirname(__file__), "../database/pricing_analytics.db")

# ── Constants ────────────────────────────────────────────────────────────────

CATEGORIES = {
    "CV Axles":        {"margin_band": (0.28, 0.42), "elasticity": -1.8},
    "Drive Shafts":    {"margin_band": (0.30, 0.45), "elasticity": -1.5},
    "Window Regulators":{"margin_band": (0.25, 0.40), "elasticity": -2.1},
    "Suspension":      {"margin_band": (0.22, 0.38), "elasticity": -1.9},
    "Driveline":       {"margin_band": (0.27, 0.41), "elasticity": -1.6},
    "Steering":        {"margin_band": (0.24, 0.39), "elasticity": -1.7},
}

VENDORS = [
    "Xavira Source Global", "AutoParts Intl", "DriveTech Manufacturing",
    "PrecisionAuto Co", "MotoSupply Ltd", "AlphaAxle Works",
    "StellarDrive Corp", "PrimeParts LLC"
]

CHANNELS = ["Wholesale", "Retail", "e-Commerce", "Fleet", "OEM"]

SEGMENTS = ["Tier 1 Distributor", "Regional Chain", "Independent Shop", "Online Retailer", "Fleet Account"]

REGIONS = ["West", "Southwest", "Midwest", "Southeast", "Northeast", "Central"]

TERRITORIES = {
    "West":      ["CA-North", "CA-South", "Pacific-NW"],
    "Southwest": ["AZ", "NV", "NM"],
    "Midwest":   ["IL", "OH", "MI"],
    "Southeast": ["FL", "GA", "NC"],
    "Northeast": ["NY", "PA", "MA"],
    "Central":   ["TX", "CO", "KS"],
}

RETURN_REASONS = [
    "Wrong Part Ordered", "Defective on Arrival", "Customer Returned",
    "Superseded Part", "Overstock Adjustment", "Damaged in Transit"
]

DISCOUNT_REASONS = [
    "Volume Commitment", "New Account Promo", "Competitive Match",
    "End-of-Life Clearance", "Contract Exception", "Sales Override"
]

PROMO_CODES = ["SUMMER24", "Q4PUSH", "NEWACCT", "FLEET10", "CLEARANCE", None, None, None]

PAYMENT_TERMS = ["Net 30", "Net 60", "2/10 Net 30", "Net 90", "COD"]

# ── Helpers ──────────────────────────────────────────────────────────────────

def random_date(start_days_ago=730, end_days_ago=0):
    start = datetime.now() - timedelta(days=start_days_ago)
    end   = datetime.now() - timedelta(days=end_days_ago)
    return start + (end - start) * random.random()

def round2(x):
    return round(float(x), 2)

# ── Schema ───────────────────────────────────────────────────────────────────

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- ERP: Dimension Tables
CREATE TABLE IF NOT EXISTS dim_sku (
    sku_id              INTEGER PRIMARY KEY,
    part_number         TEXT NOT NULL UNIQUE,
    description         TEXT NOT NULL,
    category            TEXT NOT NULL,
    vendor              TEXT NOT NULL,
    unit_cost           REAL NOT NULL,
    list_price          REAL NOT NULL,
    superseded_by       TEXT,
    is_active           INTEGER DEFAULT 1,
    created_at          TEXT
);

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id         INTEGER PRIMARY KEY,
    customer_name       TEXT NOT NULL,
    segment             TEXT NOT NULL,
    channel             TEXT NOT NULL,
    region              TEXT NOT NULL,
    territory           TEXT NOT NULL,
    payment_terms       TEXT NOT NULL,
    credit_limit        REAL,
    is_active           INTEGER DEFAULT 1,
    created_at          TEXT
);

CREATE TABLE IF NOT EXISTS dim_region (
    region_id           INTEGER PRIMARY KEY,
    region_name         TEXT NOT NULL,
    territory           TEXT NOT NULL,
    sales_rep           TEXT NOT NULL
);

-- ERP: Fact Tables
CREATE TABLE IF NOT EXISTS fact_orders (
    order_id            INTEGER PRIMARY KEY,
    order_line_id       INTEGER NOT NULL,
    order_date          TEXT NOT NULL,
    sku_id              INTEGER NOT NULL,
    customer_id         INTEGER NOT NULL,
    region_id           INTEGER NOT NULL,
    quantity            INTEGER NOT NULL,
    unit_cost           REAL NOT NULL,
    list_price          REAL NOT NULL,
    invoice_price       REAL NOT NULL,
    discount_pct        REAL NOT NULL,
    promo_discount      REAL DEFAULT 0,
    rebate_amount       REAL DEFAULT 0,
    freight_cost        REAL DEFAULT 0,
    payment_term_discount REAL DEFAULT 0,
    channel             TEXT NOT NULL,
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (region_id)   REFERENCES dim_region(region_id)
);

-- WMS: Returns
CREATE TABLE IF NOT EXISTS fact_returns (
    return_id           INTEGER PRIMARY KEY,
    return_date         TEXT NOT NULL,
    order_id            INTEGER NOT NULL,
    sku_id              INTEGER NOT NULL,
    customer_id         INTEGER NOT NULL,
    quantity_returned   INTEGER NOT NULL,
    return_reason       TEXT NOT NULL,
    credit_issued       REAL NOT NULL,
    restocking_fee      REAL DEFAULT 0,
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

-- WMS: Inventory
CREATE TABLE IF NOT EXISTS fact_inventory (
    inventory_id        INTEGER PRIMARY KEY,
    snapshot_date       TEXT NOT NULL,
    sku_id              INTEGER NOT NULL,
    location            TEXT NOT NULL,
    on_hand_qty         INTEGER NOT NULL,
    weeks_of_supply     REAL NOT NULL,
    unit_cost           REAL NOT NULL,
    FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id)
);

-- Quoting System
CREATE TABLE IF NOT EXISTS fact_quotes (
    quote_id            INTEGER PRIMARY KEY,
    quote_date          TEXT NOT NULL,
    customer_id         INTEGER NOT NULL,
    sku_id              INTEGER NOT NULL,
    quoted_price        REAL NOT NULL,
    list_price          REAL NOT NULL,
    discount_pct        REAL NOT NULL,
    quantity_requested  INTEGER NOT NULL,
    status              TEXT NOT NULL,   -- Won / Lost / Pending / Expired
    lost_reason         TEXT,
    competitor_price    REAL,
    closed_date         TEXT,
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id)
);

-- Competitor Pricing
CREATE TABLE IF NOT EXISTS dim_competitor_price (
    comp_price_id       INTEGER PRIMARY KEY,
    sku_id              INTEGER NOT NULL,
    competitor_name     TEXT NOT NULL,
    competitor_price    REAL NOT NULL,
    our_list_price      REAL NOT NULL,
    price_gap_pct       REAL NOT NULL,
    captured_date       TEXT NOT NULL,
    FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id)
);

-- Contract Management
CREATE TABLE IF NOT EXISTS fact_contracts (
    contract_id         INTEGER PRIMARY KEY,
    customer_id         INTEGER NOT NULL,
    sku_id              INTEGER,          -- NULL = applies to all SKUs for customer
    category            TEXT,
    price_floor         REAL NOT NULL,
    max_discount_pct    REAL NOT NULL,
    rebate_threshold_qty INTEGER,
    rebate_pct          REAL DEFAULT 0,
    contract_start      TEXT NOT NULL,
    contract_end        TEXT NOT NULL,
    is_active           INTEGER DEFAULT 1,
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

-- e-Commerce Orders
CREATE TABLE IF NOT EXISTS fact_ecomm_orders (
    ecomm_order_id      INTEGER PRIMARY KEY,
    order_date          TEXT NOT NULL,
    sku_id              INTEGER NOT NULL,
    customer_id         INTEGER NOT NULL,
    quantity            INTEGER NOT NULL,
    list_price          REAL NOT NULL,
    selling_price       REAL NOT NULL,
    promo_code          TEXT,
    promo_discount      REAL DEFAULT 0,
    payment_terms       TEXT NOT NULL,
    payment_term_discount REAL DEFAULT 0,
    shipping_cost       REAL NOT NULL,
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

-- Pricing Governance
CREATE TABLE IF NOT EXISTS dim_pricing_matrix (
    matrix_id           INTEGER PRIMARY KEY,
    category            TEXT NOT NULL,
    segment             TEXT NOT NULL,
    min_price_pct       REAL NOT NULL,    -- % of list price floor
    max_discount_pct    REAL NOT NULL,
    requires_approval   INTEGER DEFAULT 0,
    approval_threshold  REAL,
    effective_date      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_discount_exceptions (
    exception_id        INTEGER PRIMARY KEY,
    order_id            INTEGER NOT NULL,
    sku_id              INTEGER NOT NULL,
    customer_id         INTEGER NOT NULL,
    exception_date      TEXT NOT NULL,
    approved_max_discount REAL NOT NULL,
    actual_discount_pct REAL NOT NULL,
    overage_pct         REAL NOT NULL,
    reason              TEXT NOT NULL,
    approved_by         TEXT,
    status              TEXT NOT NULL,    -- Approved / Pending / Rejected
    FOREIGN KEY (order_id)    REFERENCES fact_orders(order_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);
"""

# ── Generators ───────────────────────────────────────────────────────────────

def generate_dim_sku(n=300):
    rows = []
    categories = list(CATEGORIES.keys())
    part_nums = set()
    for i in range(1, n + 1):
        cat = random.choice(categories)
        cost = round2(random.uniform(18, 220))
        margin = random.uniform(*CATEGORIES[cat]["margin_band"])
        list_price = round2(cost / (1 - margin))
        pn = f"XV-{cat[:2].upper()}-{random.randint(10000,99999)}"
        while pn in part_nums:
            pn = f"XV-{cat[:2].upper()}-{random.randint(10000,99999)}"
        part_nums.add(pn)
        superseded = f"XV-{cat[:2].upper()}-{random.randint(10000,99999)}" if random.random() < 0.08 else None
        rows.append((
            i, pn,
            f"{cat} Assembly - {fake.word().title()} Series",
            cat, random.choice(VENDORS),
            cost, list_price, superseded,
            1 if random.random() > 0.05 else 0,
            random_date(900, 400).strftime("%Y-%m-%d")
        ))
    return rows

def generate_dim_customer(n=80):
    rows = []
    for i in range(1, n + 1):
        region = random.choice(REGIONS)
        territory = random.choice(TERRITORIES[region])
        segment = random.choice(SEGMENTS)
        channel = random.choice(CHANNELS)
        rows.append((
            i,
            fake.company() + " " + random.choice(["Auto", "Parts", "Distribution", "Supply", "Motors"]),
            segment, channel, region, territory,
            random.choice(PAYMENT_TERMS),
            round2(random.uniform(25000, 500000)),
            1,
            random_date(1200, 500).strftime("%Y-%m-%d")
        ))
    return rows

def generate_dim_region():
    rows = []
    rid = 1
    for region, territories in TERRITORIES.items():
        for territory in territories:
            rows.append((
                rid, region, territory,
                fake.name()
            ))
            rid += 1
    return rows

def generate_fact_orders(skus, customers, regions, n=8000):
    rows = []
    region_map = {(r[1], r[2]): r[0] for r in regions}  # (region, territory) -> region_id

    for i in range(1, n + 1):
        sku = random.choice(skus)
        cust = random.choice(customers)
        region_name = cust[6]   # region
        territory   = cust[7]   # territory
        rid = region_map.get((region_name, territory), 1)

        cat = sku[3]
        list_price = sku[6]
        unit_cost  = sku[5]
        qty        = random.randint(1, 50)
        channel    = cust[4]

        # Segment-based discount  (cust[3] = segment)
        seg_discount = {
            "Tier 1 Distributor": random.uniform(0.15, 0.28),
            "Regional Chain":     random.uniform(0.10, 0.22),
            "Independent Shop":   random.uniform(0.05, 0.15),
            "Online Retailer":    random.uniform(0.08, 0.18),
            "Fleet Account":      random.uniform(0.12, 0.25),
        }.get(cust[3], random.uniform(0.08, 0.20))

        # Occasionally push exceptions
        if random.random() < 0.07:
            seg_discount = min(seg_discount * random.uniform(1.4, 1.9), 0.55)

        invoice_price      = round2(list_price * (1 - seg_discount))
        promo_discount     = round2(list_price * random.uniform(0, 0.04)) if random.random() < 0.15 else 0
        rebate_amount      = round2(invoice_price * qty * random.uniform(0.01, 0.03)) if random.random() < 0.20 else 0
        freight_cost       = round2(random.uniform(2, 18) * qty)
        pt_discount        = round2(invoice_price * 0.02) if cust[8] == "2/10 Net 30" and random.random() < 0.4 else 0

        order_date = random_date(730, 0)
        rows.append((
            i, i,
            order_date.strftime("%Y-%m-%d"),
            sku[0], cust[0], rid, qty,
            unit_cost, list_price, invoice_price,
            round2(seg_discount),
            promo_discount, rebate_amount, freight_cost, pt_discount,
            channel
        ))
    return rows

def generate_fact_returns(orders, skus_map, n=600):
    rows = []
    order_sample = random.sample(orders, min(n, len(orders)))
    for i, order in enumerate(order_sample, 1):
        qty_ret = random.randint(1, max(1, order[6] // 2))
        credit  = round2(order[9] * qty_ret)
        restocking = round2(credit * random.uniform(0, 0.10)) if random.random() < 0.3 else 0
        ret_date = (datetime.strptime(order[2], "%Y-%m-%d") + timedelta(days=random.randint(7, 90))).strftime("%Y-%m-%d")
        rows.append((
            i, ret_date, order[0], order[3], order[4],
            qty_ret, random.choice(RETURN_REASONS),
            credit, restocking
        ))
    return rows

def generate_fact_inventory(skus):
    rows = []
    locations = ["Los Angeles, CA", "Dallas, TX", "Chicago, IL", "Atlanta, GA", "Newark, NJ", "Phoenix, AZ"]
    iid = 1
    snap = datetime.now().strftime("%Y-%m-%d")
    for sku in skus:
        for loc in random.sample(locations, random.randint(1, 4)):
            qty = random.randint(0, 500)
            wos = round2(qty / max(random.uniform(5, 40), 1))
            rows.append((iid, snap, sku[0], loc, qty, wos, sku[5]))
            iid += 1
    return rows

def generate_fact_quotes(skus, customers, n=2000):
    rows = []
    statuses = ["Won"] * 40 + ["Lost"] * 35 + ["Pending"] * 15 + ["Expired"] * 10
    lost_reasons = ["Price Too High", "Competitor Won", "No Decision", "Spec Mismatch", "Budget Cut"]
    competitors  = ["CompetitorA Parts", "GlobalAuto Supply", "FastAxle Dist.", "PremiumDrive Co"]

    for i in range(1, n + 1):
        sku  = random.choice(skus)
        cust = random.choice(customers)
        list_p = sku[6]
        disc   = random.uniform(0.05, 0.35)
        quoted = round2(list_p * (1 - disc))
        status = random.choice(statuses)
        comp_price = round2(list_p * random.uniform(0.75, 1.10)) if random.random() < 0.60 else None
        q_date = random_date(365, 0)
        closed = (q_date + timedelta(days=random.randint(3, 45))).strftime("%Y-%m-%d") if status != "Pending" else None

        rows.append((
            i,
            q_date.strftime("%Y-%m-%d"),
            cust[0], sku[0],
            quoted, list_p,
            round2(disc),
            random.randint(1, 100),
            status,
            random.choice(lost_reasons) if status == "Lost" else None,
            comp_price,
            closed
        ))
    return rows

def generate_dim_competitor_price(skus, n=800):
    rows = []
    competitors = ["CompetitorA Parts", "GlobalAuto Supply", "FastAxle Dist.", "PremiumDrive Co", "BudgetParts Inc"]
    for i in range(1, n + 1):
        sku = random.choice(skus)
        comp_price = round2(sku[6] * random.uniform(0.72, 1.15))
        gap_pct    = round2((sku[6] - comp_price) / comp_price * 100)
        rows.append((
            i, sku[0],
            random.choice(competitors),
            comp_price, sku[6], gap_pct,
            random_date(180, 0).strftime("%Y-%m-%d")
        ))
    return rows

def generate_fact_contracts(customers, skus, n=120):
    rows = []
    for i in range(1, n + 1):
        cust = random.choice(customers)
        cat  = random.choice(list(CATEGORIES.keys()))
        sku  = random.choice(skus) if random.random() < 0.4 else None
        floor = round2(random.uniform(0.60, 0.85))
        max_disc = round2(random.uniform(0.10, 0.30))
        start = random_date(400, 100)
        end   = start + timedelta(days=random.randint(180, 730))
        rows.append((
            i, cust[0],
            sku[0] if sku else None,
            cat,
            floor, max_disc,
            random.randint(50, 500) if random.random() < 0.5 else None,
            round2(random.uniform(0.01, 0.04)) if random.random() < 0.4 else 0,
            start.strftime("%Y-%m-%d"),
            end.strftime("%Y-%m-%d"),
            1 if end > datetime.now() else 0
        ))
    return rows

def generate_fact_ecomm_orders(skus, customers, n=1500):
    ecomm_customers = [c for c in customers if c[4] == "e-Commerce"]
    if len(ecomm_customers) < 5:
        ecomm_customers = customers[:20]
    rows = []
    for i in range(1, n + 1):
        sku  = random.choice(skus)
        cust = random.choice(ecomm_customers)
        list_p = sku[6]
        promo  = random.choice(PROMO_CODES)
        promo_disc = round2(list_p * random.uniform(0.05, 0.15)) if promo else 0
        sell_p = round2(list_p - promo_disc)
        pt     = random.choice(PAYMENT_TERMS)
        pt_disc = round2(sell_p * 0.02) if pt == "2/10 Net 30" and random.random() < 0.3 else 0
        shipping = round2(random.uniform(5, 35))
        rows.append((
            i,
            random_date(365, 0).strftime("%Y-%m-%d"),
            sku[0], cust[0],
            random.randint(1, 20),
            list_p, sell_p, promo, promo_disc,
            pt, pt_disc, shipping
        ))
    return rows

def generate_dim_pricing_matrix():
    rows = []
    mid = 1
    for cat in CATEGORIES:
        for seg in SEGMENTS:
            min_pct  = round2(random.uniform(0.60, 0.75))
            max_disc = round2(random.uniform(0.15, 0.32))
            requires = 1 if max_disc > 0.25 else 0
            threshold = round2(max_disc * 0.85) if requires else None
            rows.append((
                mid, cat, seg, min_pct, max_disc, requires, threshold,
                "2024-01-01"
            ))
            mid += 1
    return rows

def generate_fact_discount_exceptions(orders, pricing_matrix, customers_map, skus_map):
    matrix_map = {(r[1], r[2]): r[4] for r in pricing_matrix}  # (cat, seg) -> max_discount
    rows = []
    eid = 1
    for order in orders:
        actual_disc = order[10]
        sku = skus_map.get(order[3])
        cust = customers_map.get(order[4])
        if not sku or not cust:
            continue
        cat = sku[3]
        seg = cust[3]
        max_disc = matrix_map.get((cat, seg), 0.30)
        if actual_disc > max_disc:
            overage = round2(actual_disc - max_disc)
            rows.append((
                eid, order[0], order[3], order[4],
                order[2],
                round2(max_disc), round2(actual_disc), overage,
                random.choice(DISCOUNT_REASONS),
                fake.name() if random.random() < 0.6 else None,
                random.choice(["Approved", "Approved", "Pending", "Rejected"])
            ))
            eid += 1
    return rows

# ── Main Build ────────────────────────────────────────────────────────────────

def build_database():
    print("🔧 Building automotive pricing database...")
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    cur  = conn.cursor()
    cur.executescript(SCHEMA_SQL)
    conn.commit()

    print("  ✓ Schema created")

    # Dimensions
    skus      = generate_dim_sku(300)
    customers = generate_dim_customer(80)
    regions   = generate_dim_region()
    pm        = generate_dim_pricing_matrix()

    cur.executemany("INSERT INTO dim_sku VALUES (?,?,?,?,?,?,?,?,?,?)", skus)
    cur.executemany("INSERT INTO dim_customer VALUES (?,?,?,?,?,?,?,?,?,?)", customers)
    cur.executemany("INSERT INTO dim_region VALUES (?,?,?,?)", regions)
    cur.executemany("INSERT INTO dim_pricing_matrix VALUES (?,?,?,?,?,?,?,?)", pm)
    conn.commit()
    print("  ✓ Dimension tables loaded")

    # Facts
    orders    = generate_fact_orders(skus, customers, regions, 8000)
    returns   = generate_fact_returns(orders, {s[0]: s for s in skus})
    inventory = generate_fact_inventory(skus)
    quotes    = generate_fact_quotes(skus, customers, 2000)
    comp      = generate_dim_competitor_price(skus, 800)
    contracts = generate_fact_contracts(customers, skus, 120)
    ecomm     = generate_fact_ecomm_orders(skus, customers, 1500)

    skus_map  = {s[0]: s for s in skus}
    custs_map = {c[0]: c for c in customers}
    exceptions = generate_fact_discount_exceptions(orders, pm, custs_map, skus_map)

    cur.executemany("INSERT INTO fact_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", orders)
    cur.executemany("INSERT INTO fact_returns VALUES (?,?,?,?,?,?,?,?,?)", returns)
    cur.executemany("INSERT INTO fact_inventory VALUES (?,?,?,?,?,?,?)", inventory)
    cur.executemany("INSERT INTO fact_quotes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", quotes)
    cur.executemany("INSERT INTO dim_competitor_price VALUES (?,?,?,?,?,?,?)", comp)
    cur.executemany("INSERT INTO fact_contracts VALUES (?,?,?,?,?,?,?,?,?,?,?)", contracts)
    cur.executemany("INSERT INTO fact_ecomm_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", ecomm)
    cur.executemany("INSERT INTO fact_discount_exceptions VALUES (?,?,?,?,?,?,?,?,?,?,?)", exceptions)
    conn.commit()
    print("  ✓ Fact tables loaded")

    # Summary
    for tbl in [
        "dim_sku","dim_customer","dim_region","dim_pricing_matrix",
        "fact_orders","fact_returns","fact_inventory","fact_quotes",
        "dim_competitor_price","fact_contracts","fact_ecomm_orders",
        "fact_discount_exceptions"
    ]:
        cnt = cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        print(f"    {tbl}: {cnt:,} rows")

    conn.close()
    print(f"\n✅ Database ready: {DB_PATH}")

if __name__ == "__main__":
    build_database()
