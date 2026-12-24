-- Grain: one row per selected company. Holds only the latest run's selection.
-- There is no profit column on purpose: see bronze.forbes_list. Amounts are USD billions.
CREATE TABLE IF NOT EXISTS silver.companies (
    company            VARCHAR PRIMARY KEY,
    rank               INTEGER NOT NULL,      -- companies can share a rank
    row_number         INTEGER NOT NULL,      -- breaks ties; points back to bronze.forbes_list
    headquarters       VARCHAR,
    country            VARCHAR,
    industry           VARCHAR,
    sales_usd_b        DECIMAL(18, 6),
    assets_usd_b       DECIMAL(18, 6),
    market_value_usd_b DECIMAL(18, 6),
    snapshot_checksum  VARCHAR NOT NULL,
    run_id             VARCHAR NOT NULL
);
