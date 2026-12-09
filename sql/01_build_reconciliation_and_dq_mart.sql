-- ============================================================================
-- 项目：跨部门指标口径治理与数据质量监控闭环 (Enterprise Metric & DQ Governance)
-- 脚本：01_build_reconciliation_and_dq_mart.sql (DuckDB SQL)
-- 分层：ODS 原始层 -> DQC 10条质量检核层 -> Quarantine 异常隔离层 -> MDM/DWD 清洗层 -> 业财对账与经营集市层
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. ODS 原始接入层
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE ods_oms_orders AS
SELECT * FROM read_csv_auto(
    '{{RAW_DIR}}/raw_oms_orders.csv',
    header=true,
    types={'Order ID': 'VARCHAR', 'Customer ID': 'VARCHAR', 'Order Date': 'VARCHAR', 'Ship Date': 'VARCHAR', 'Region': 'VARCHAR'}
);

CREATE OR REPLACE TABLE ods_erp_finance_ledger AS
SELECT * FROM read_csv_auto(
    '{{RAW_DIR}}/raw_erp_finance_ledger.csv',
    header=true,
    types={'Order ID': 'VARCHAR', 'Customer ID': 'VARCHAR', 'Ship Date': 'VARCHAR'}
);

CREATE OR REPLACE TABLE ods_crm_customers AS
SELECT * FROM read_csv_auto(
    '{{RAW_DIR}}/raw_crm_customers.csv',
    header=true,
    types={'Customer ID': 'VARCHAR', 'Region': 'VARCHAR', 'Segment': 'VARCHAR'}
);

CREATE OR REPLACE TABLE ods_returns AS
SELECT * FROM read_csv_auto(
    '{{RAW_DIR}}/raw_returns.csv',
    header=true,
    types={'Order ID': 'VARCHAR', 'Returned': 'VARCHAR'}
);

CREATE OR REPLACE TABLE ods_dq_daily_monitor_log AS
SELECT * FROM read_csv_auto('{{RAW_DIR}}/raw_dq_daily_monitor_log.csv', header=true);

-- ----------------------------------------------------------------------------
-- 2. 预构建有效订单级 OMS 汇总（用于业财对账检核）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TEMP TABLE tmp_oms_valid_order_agg AS
WITH dedup AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY "Row ID" ORDER BY "Order Date") AS rn
    FROM ods_oms_orders
)
SELECT
    d."Order ID" AS order_id,
    MIN(TRY_CAST(d."Order Date" AS DATE)) AS order_date,
    MAX(TRY_CAST(d."Ship Date" AS DATE)) AS ship_date,
    ANY_VALUE(d."Customer ID") AS customer_id,
    ROUND(SUM(d.Sales), 2) AS oms_order_sales,
    ROUND(SUM(d.Profit), 2) AS oms_order_profit,
    MAX(CASE WHEN r.Returned = 'Yes' THEN 1 ELSE 0 END) AS is_returned
FROM dedup d
LEFT JOIN ods_returns r ON d."Order ID" = r."Order ID"
WHERE d.rn = 1
  AND d.IsTestAccount = 0
  AND d.Sales > 0
  AND d.Quantity > 0
GROUP BY d."Order ID";

-- ----------------------------------------------------------------------------
-- 3. DQC 自动化数据质量检核层（5 维 10 条规则，含 P0/P1/P2 分级与 SLA）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dqc_rule_results AS
-- DQ-01: 唯一性 (P0) - OMS 订单行主键重复
SELECT
    'DQ-01' AS rule_id, '唯一性' AS dimension, 'P0' AS severity, 2 AS sla_hours,
    'ods_oms_orders' AS table_name,
    'OMS 订单明细主键(Row ID)存在重复同步记录' AS rule_desc,
    '订单中心研发团队' AS data_owner,
    COUNT(*) AS checked_rows,
    COUNT(*) - COUNT(DISTINCT "Row ID") AS failed_rows,
    ROUND(100.0 * COUNT(DISTINCT "Row ID") / NULLIF(COUNT(*), 0), 2) AS pass_rate
FROM ods_oms_orders

UNION ALL
-- DQ-02: 准确性 (P0) - 测试账号订单混入生产表
SELECT
    'DQ-02', '准确性(业务隔离)', 'P0', 2, 'ods_oms_orders',
    '内部测试账号(TEST_CUST/QA_INTERNAL)订单混入生产销售表，虚增 GMV',
    '运营数据团队',
    COUNT(*),
    SUM(CASE WHEN IsTestAccount = 1 OR "Customer ID" LIKE 'TEST_%' OR "Customer ID" LIKE 'QA_%' THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN NOT (IsTestAccount = 1 OR "Customer ID" LIKE 'TEST_%' OR "Customer ID" LIKE 'QA_%') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_oms_orders

UNION ALL
-- DQ-03: 准确性 (P0) - 销售额 <= 0 或 数量 <= 0
SELECT
    'DQ-03', '准确性', 'P0', 2, 'ods_oms_orders',
    '订单销售额(Sales) <= 0 或商品数量(Quantity) <= 0',
    '订单中心研发团队',
    COUNT(*),
    SUM(CASE WHEN Sales <= 0 OR Quantity <= 0 THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN Sales > 0 AND Quantity > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_oms_orders

UNION ALL
-- DQ-04: 准确性 (P0) - 发货日期早于下单日期
SELECT
    'DQ-04', '准确性', 'P0', 2, 'ods_oms_orders',
    '发货日期(Ship Date)早于下单日期(Order Date)时间倒挂',
    '仓储物流团队',
    COUNT(*),
    SUM(CASE WHEN TRY_CAST("Ship Date" AS DATE) < TRY_CAST("Order Date" AS DATE) THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN TRY_CAST("Ship Date" AS DATE) >= TRY_CAST("Order Date" AS DATE) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_oms_orders

UNION ALL
-- DQ-05: 跨系统业财对账 (P0) - 有效非退单在 ERP 中漏同步
SELECT
    'DQ-05', '跨系统一致性(业财)', 'P0', 2, 'ods_erp_finance_ledger',
    'OMS 有效非退货订单在 ERP 财务实收总账中缺失(漏入账风险)',
    '财务结算与ERP团队',
    COUNT(*),
    SUM(CASE WHEN e."Order ID" IS NULL THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN e."Order ID" IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM tmp_oms_valid_order_agg o
LEFT JOIN ods_erp_finance_ledger e ON o.order_id = e."Order ID"
WHERE o.is_returned = 0

UNION ALL
-- DQ-06: 跨系统业财对账 (P0) - 同订单 OMS 与 ERP 金额尾差 > 1%
SELECT
    'DQ-06', '跨系统一致性(业财)', 'P0', 2, 'ods_erp_finance_ledger',
    'OMS 与 ERP 已关联订单实收金额差异超过 1%(金额尾差异常)',
    '财务结算与ERP团队',
    COUNT(*),
    SUM(CASE WHEN ABS(o.oms_order_sales - e.ErpRecognizedRevenue) / NULLIF(o.oms_order_sales, 0) > 0.01 THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN ABS(o.oms_order_sales - e.ErpRecognizedRevenue) / NULLIF(o.oms_order_sales, 0) <= 0.01 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM tmp_oms_valid_order_agg o
INNER JOIN ods_erp_finance_ledger e ON o.order_id = e."Order ID"
WHERE o.is_returned = 0

UNION ALL
-- DQ-07: 主数据一致性 (P1) - CRM 区域写法不规范
SELECT
    'DQ-07', '一致性(主数据)', 'P1', 24, 'ods_crm_customers',
    'CRM 客户区域(Region)未命中标准四大域(East/West/Central/South)',
    'CRM主数据管理员',
    COUNT(*),
    SUM(CASE WHEN Region NOT IN ('East', 'West', 'Central', 'South') THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN Region IN ('East', 'West', 'Central', 'South') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_crm_customers

UNION ALL
-- DQ-08: 主数据一致性 (P1) - CRM 客户分层写法不规范(非空行)
SELECT
    'DQ-08', '一致性(主数据)', 'P1', 24, 'ods_crm_customers',
    'CRM 客户分层(Segment)存在别名/大小写不规范写法',
    'CRM主数据管理员',
    COUNT(*),
    SUM(CASE WHEN Segment IS NOT NULL AND Segment NOT IN ('Consumer', 'Corporate', 'Home Office') THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN Segment IS NULL OR Segment IN ('Consumer', 'Corporate', 'Home Office') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_crm_customers

UNION ALL
-- DQ-09: 外键一致性 (P1) - OMS 非测试客户在 CRM 中缺失
SELECT
    'DQ-09', '一致性(外键)', 'P1', 24, 'ods_oms_orders',
    'OMS 正常订单客户 ID 在 CRM 客户主表中不存在(孤儿客户)',
    'CRM与订单协同团队',
    COUNT(DISTINCT "Customer ID"),
    COUNT(DISTINCT CASE WHEN "Customer ID" NOT IN (SELECT DISTINCT "Customer ID" FROM ods_crm_customers) THEN "Customer ID" END),
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN "Customer ID" IN (SELECT DISTINCT "Customer ID" FROM ods_crm_customers) THEN "Customer ID" END) / NULLIF(COUNT(DISTINCT "Customer ID"), 0), 2)
FROM ods_oms_orders
WHERE IsTestAccount = 0

UNION ALL
-- DQ-10: 完整性 (P2) - CRM 客户分层缺失
SELECT
    'DQ-10', '完整性', 'P2', 72, 'ods_crm_customers',
    'CRM 客户分层(Segment)为空值，影响分客群经营分析',
    '销售运营团队',
    COUNT(*),
    SUM(CASE WHEN Segment IS NULL THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN Segment IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_crm_customers;

-- ----------------------------------------------------------------------------
-- 4. Quarantine 异常隔离表（自动派发工单用）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE quarantine_erp_recon_diff AS
SELECT
    o.order_id,
    o.order_date,
    o.ship_date,
    o.customer_id,
    o.oms_order_sales,
    e.ErpRecognizedRevenue AS erp_recognized_revenue,
    ROUND(o.oms_order_sales - COALESCE(e.ErpRecognizedRevenue, 0), 2) AS recon_diff_amount,
    CASE
        WHEN e."Order ID" IS NULL THEN 'P0-ERP漏同步(未入账)'
        ELSE 'P0-业财金额尾差(>1%)'
    END AS recon_issue_type
FROM tmp_oms_valid_order_agg o
LEFT JOIN ods_erp_finance_ledger e ON o.order_id = e."Order ID"
WHERE o.is_returned = 0
  AND (
      e."Order ID" IS NULL
      OR ABS(o.oms_order_sales - e.ErpRecognizedRevenue) / NULLIF(o.oms_order_sales, 0) > 0.01
  );

-- ----------------------------------------------------------------------------
-- 5. MDM & DWD 治理清洗层
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dwd_crm_customers_clean AS
SELECT
    "Customer ID" AS customer_id,
    "Customer Name" AS customer_name,
    CASE
        WHEN TRIM(LOWER(Segment)) IN ('consumer', '个人消费者') THEN 'Consumer'
        WHEN TRIM(LOWER(Segment)) IN ('corporate', 'corp', '企业客户') THEN 'Corporate'
        WHEN TRIM(LOWER(Segment)) IN ('home office', 'homeoffice', 'soho') THEN 'Home Office'
        ELSE NULL
    END AS std_segment,
    CASE
        WHEN TRIM(LOWER(Region)) IN ('east', '美东-east') THEN 'East'
        WHEN TRIM(LOWER(Region)) IN ('west', '美西-west') THEN 'West'
        WHEN TRIM(LOWER(Region)) IN ('central', '中部-central') THEN 'Central'
        WHEN TRIM(LOWER(Region)) IN ('south') THEN 'South'
        ELSE 'Unknown'
    END AS std_region,
    State AS state,
    City AS city
FROM ods_crm_customers;

CREATE OR REPLACE TABLE dwd_oms_orders_clean AS
WITH dedup AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY "Row ID" ORDER BY "Order Date") AS rn
    FROM ods_oms_orders
)
SELECT
    d."Row ID" AS row_id,
    d."Order ID" AS order_id,
    TRY_CAST(d."Order Date" AS DATE) AS order_date,
    EXTRACT(YEAR FROM TRY_CAST(d."Order Date" AS DATE)) AS order_year,
    CASE
        WHEN TRY_CAST(d."Ship Date" AS DATE) < TRY_CAST(d."Order Date" AS DATE) THEN NULL
        ELSE TRY_CAST(d."Ship Date" AS DATE)
    END AS ship_date_valid,
    EXTRACT(YEAR FROM CASE
        WHEN TRY_CAST(d."Ship Date" AS DATE) < TRY_CAST(d."Order Date" AS DATE) THEN NULL
        ELSE TRY_CAST(d."Ship Date" AS DATE)
    END) AS ship_year_valid,
    CASE WHEN TRY_CAST(d."Ship Date" AS DATE) < TRY_CAST(d."Order Date" AS DATE) THEN 1 ELSE 0 END AS dq_ship_date_anomaly,
    d."Ship Mode" AS ship_mode,
    d."Customer ID" AS customer_id,
    COALESCE(c.std_region, d.Region, 'Unknown') AS std_region,
    COALESCE(c.std_segment, '待补录(缺失)') AS std_segment,
    d.Category AS category,
    d."Sub-Category" AS sub_category,
    d."Product ID" AS product_id,
    d."Product Name" AS product_name,
    d.Sales AS sales,
    d.Quantity AS quantity,
    d.Discount AS discount,
    d.Profit AS profit,
    CASE WHEN r.Returned = 'Yes' THEN 1 ELSE 0 END AS is_returned,
    r.ReturnReason AS return_reason
FROM dedup d
LEFT JOIN dwd_crm_customers_clean c ON d."Customer ID" = c.customer_id
LEFT JOIN ods_returns r ON d."Order ID" = r."Order ID"
WHERE d.rn = 1
  AND d.IsTestAccount = 0
  AND d.Sales > 0
  AND d.Quantity > 0;

-- ----------------------------------------------------------------------------
-- 6. 业务集市层（治理反哺业务：揭露高折扣负毛利品类与高退单损耗）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dm_subcategory_profit_diagnosis AS
SELECT
    category,
    sub_category,
    COUNT(DISTINCT order_id) AS order_cnt,
    ROUND(SUM(sales), 2) AS gmv_ordered,
    ROUND(SUM(CASE WHEN is_returned = 0 THEN sales ELSE 0 END), 2) AS net_revenue_non_returned,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_returned = 1 THEN order_id END) / NULLIF(COUNT(DISTINCT order_id), 0), 2) AS return_rate_pct,
    ROUND(100.0 * AVG(discount), 2) AS avg_discount_pct,
    ROUND(SUM(CASE WHEN is_returned = 0 THEN profit ELSE 0 END), 2) AS net_profit_non_returned,
    ROUND(100.0 * SUM(CASE WHEN is_returned = 0 THEN profit ELSE 0 END) / NULLIF(SUM(CASE WHEN is_returned = 0 THEN sales ELSE 0 END), 0), 2) AS net_margin_pct
FROM dwd_oms_orders_clean
GROUP BY category, sub_category
ORDER BY net_profit_non_returned ASC;
