-- Grain: one row per data row of one downloaded file. Values are the file's own text, unchanged.
-- profit_usd_b is unreliable: the Kaggle copy lost its minus signs, so losses look like profits.
CREATE TABLE IF NOT EXISTS bronze.forbes_list (
    checksum           VARCHAR NOT NULL,      -- SHA-256 of the file
    row_number         INTEGER NOT NULL,      -- position in the file, from 1, without the header
    rank               VARCHAR NOT NULL,
    company            VARCHAR NOT NULL,
    headquarters       VARCHAR NOT NULL,
    industry           VARCHAR NOT NULL,
    sales_usd_b        VARCHAR NOT NULL,
    profit_usd_b       VARCHAR NOT NULL,
    assets_usd_b       VARCHAR NOT NULL,
    market_value_usd_b VARCHAR NOT NULL,
    source             VARCHAR NOT NULL,
    retrieved_at       TIMESTAMPTZ NOT NULL,  -- when this pipeline first read the file
    run_id             VARCHAR NOT NULL,
    PRIMARY KEY (checksum, row_number)
);
