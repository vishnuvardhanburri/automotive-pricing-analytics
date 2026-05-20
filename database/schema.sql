-- ─────────────────────────────────────────────────────────────────────────────
-- Automotive Pricing Analytics — Schema DDL
-- Xavira Tech Labs Pricing Intelligence Platform (Demo Schema)
--
-- Sources modeled:
--   ERP        → dim_sku, dim_customer, dim_region, fact_orders
--   WMS        → fact_returns, fact_inventory
--   Quoting    → fact_quotes, dim_competitor_price
--   Contracts  → fact_contracts
--   e-Commerce → fact_ecomm_orders
--   Governance → dim_pricing_matrix, fact_discount_exceptions
-- ─────────────────────────────────────────────────────────────────────────────

PRAGMA foreign_keys = ON;

-- ── ERP: Dimensions ──────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS dim_sku (
    sku_id          INTEGER PRIMARY KEY,
    part_number     TEXT    NOT NULL UNIQUE,
    description     TEXT    NOT NULL,
    category        TEXT    NOT NULL,   -- CV Axles | Drive Shafts | Window Regulators | Suspension | Driveline | Steering
    vendor          TEXT    NOT NULL,
    unit_cost       REAL    NOT NULL,
    list_price      REAL    NOT NULL,
    superseded_by   TEXT,               -- part_number of successor SKU
    is_active       INTEGER DEFAULT 1,
    created_at      TEXT
);

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id     INTEGER PRIMARY KEY,
    customer_name   TEXT    NOT NULL,
    segment         TEXT    NOT NULL,   -- Tier 1 Distributor | Regional Chain | Independent Shop | Online Retailer | Fleet Account
    channel         TEXT    NOT NULL,   -- Wholesale | Retail | e-Commerce | Fleet | OEM
    region          TEXT    NOT NULL,   -- West | Southwest | Midwest | Southeast | Northeast | Central
    territory       TEXT    NOT NULL,
    payment_terms   TEXT    NOT NULL,   -- Net 30 | Net 60 | 2/10 Net 30 | Net 90 | COD
    credit_limit    REAL,
    is_active       INTEGER DEFAULT 1,
    created_at      TEXT
);

CREATE TABLE IF NOT EXISTS dim_region (
    region_id       INTEGER PRIMARY KEY,
    region_name     TEXT    NOT NULL,
    territory       TEXT    NOT NULL,
    sales_rep       TEXT    NOT NULL
);

-- ── ERP: Facts ───────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_orders (
    order_id              INTEGER PRIMARY KEY,
    order_line_id         INTEGER NOT NULL,
    order_date            TEXT    NOT NULL,
    sku_id                INTEGER NOT NULL,
    customer_id           INTEGER NOT NULL,
    region_id             INTEGER NOT NULL,
    quantity              INTEGER NOT NULL,
    unit_cost             REAL    NOT NULL,
    list_price            REAL    NOT NULL,
    invoice_price         REAL    NOT NULL,
    discount_pct          REAL    NOT NULL,
    promo_discount        REAL    DEFAULT 0,
    rebate_amount         REAL    DEFAULT 0,
    freight_cost          REAL    DEFAULT 0,
    payment_term_discount REAL    DEFAULT 0,
    channel               TEXT    NOT NULL,
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (region_id)   REFERENCES dim_region(region_id)
);

-- ── WMS ──────────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_returns (
    return_id           INTEGER PRIMARY KEY,
    return_date         TEXT    NOT NULL,
    order_id            INTEGER NOT NULL,
    sku_id              INTEGER NOT NULL,
    customer_id         INTEGER NOT NULL,
    quantity_returned   INTEGER NOT NULL,
    return_reason       TEXT    NOT NULL,
    credit_issued       REAL    NOT NULL,
    restocking_fee      REAL    DEFAULT 0,
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

CREATE TABLE IF NOT EXISTS fact_inventory (
    inventory_id    INTEGER PRIMARY KEY,
    snapshot_date   TEXT    NOT NULL,
    sku_id          INTEGER NOT NULL,
    location        TEXT    NOT NULL,
    on_hand_qty     INTEGER NOT NULL,
    weeks_of_supply REAL    NOT NULL,
    unit_cost       REAL    NOT NULL,
    FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id)
);

-- ── Quoting ──────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_quotes (
    quote_id            INTEGER PRIMARY KEY,
    quote_date          TEXT    NOT NULL,
    customer_id         INTEGER NOT NULL,
    sku_id              INTEGER NOT NULL,
    quoted_price        REAL    NOT NULL,
    list_price          REAL    NOT NULL,
    discount_pct        REAL    NOT NULL,
    quantity_requested  INTEGER NOT NULL,
    status              TEXT    NOT NULL,   -- Won | Lost | Pending | Expired
    lost_reason         TEXT,
    competitor_price    REAL,
    closed_date         TEXT,
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id)
);

CREATE TABLE IF NOT EXISTS dim_competitor_price (
    comp_price_id       INTEGER PRIMARY KEY,
    sku_id              INTEGER NOT NULL,
    competitor_name     TEXT    NOT NULL,
    competitor_price    REAL    NOT NULL,
    our_list_price      REAL    NOT NULL,
    price_gap_pct       REAL    NOT NULL,
    captured_date       TEXT    NOT NULL,
    FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id)
);

-- ── Contracts ────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_contracts (
    contract_id           INTEGER PRIMARY KEY,
    customer_id           INTEGER NOT NULL,
    sku_id                INTEGER,           -- NULL = applies to all SKUs for this customer
    category              TEXT,
    price_floor           REAL    NOT NULL,  -- minimum price as % of list
    max_discount_pct      REAL    NOT NULL,
    rebate_threshold_qty  INTEGER,
    rebate_pct            REAL    DEFAULT 0,
    contract_start        TEXT    NOT NULL,
    contract_end          TEXT    NOT NULL,
    is_active             INTEGER DEFAULT 1,
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

-- ── e-Commerce ───────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_ecomm_orders (
    ecomm_order_id          INTEGER PRIMARY KEY,
    order_date              TEXT    NOT NULL,
    sku_id                  INTEGER NOT NULL,
    customer_id             INTEGER NOT NULL,
    quantity                INTEGER NOT NULL,
    list_price              REAL    NOT NULL,
    selling_price           REAL    NOT NULL,
    promo_code              TEXT,
    promo_discount          REAL    DEFAULT 0,
    payment_terms           TEXT    NOT NULL,
    payment_term_discount   REAL    DEFAULT 0,
    shipping_cost           REAL    NOT NULL,
    FOREIGN KEY (sku_id)      REFERENCES dim_sku(sku_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

-- ── Pricing Governance ───────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS dim_pricing_matrix (
    matrix_id           INTEGER PRIMARY KEY,
    category            TEXT    NOT NULL,
    segment             TEXT    NOT NULL,
    min_price_pct       REAL    NOT NULL,   -- minimum invoice price as % of list
    max_discount_pct    REAL    NOT NULL,
    requires_approval   INTEGER DEFAULT 0,
    approval_threshold  REAL,               -- discount % that triggers approval
    effective_date      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_discount_exceptions (
    exception_id            INTEGER PRIMARY KEY,
    order_id                INTEGER NOT NULL,
    sku_id                  INTEGER NOT NULL,
    customer_id             INTEGER NOT NULL,
    exception_date          TEXT    NOT NULL,
    approved_max_discount   REAL    NOT NULL,
    actual_discount_pct     REAL    NOT NULL,
    overage_pct             REAL    NOT NULL,
    reason                  TEXT    NOT NULL,
    approved_by             TEXT,
    status                  TEXT    NOT NULL,   -- Approved | Pending | Rejected
    FOREIGN KEY (order_id)    REFERENCES fact_orders(order_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);
