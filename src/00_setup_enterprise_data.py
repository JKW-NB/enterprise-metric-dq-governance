"""
Step 0: 下载真实 Superstore 零售/B2B 经营数据集，并拆分为模拟企业多系统数据底座（5 张原始表）
输出目录：data/raw/
  1. Sample - Superstore.csv          (Kaggle 原始公开经营数据集，约 9,994 行)
  2. raw_oms_orders.csv               (OMS 运营订单系统表：含重复行、测试单、负金额、日期倒挂)
  3. raw_erp_finance_ledger.csv       (ERP 财务实收总账表：按发货日确认收入、扣退单，含漏同步与金额尾差)
  4. raw_crm_customers.csv            (CRM 客户主数据表：含区域/分层脏写法、缺失值、孤儿客户缺口)
  5. raw_returns.csv                  (售后退单系统表：约 8% 订单退货，用于业财口径瀑布拆解)
  6. raw_dq_daily_monitor_log.csv     (近 30 天跨业务域 DQC 跑批与 SLA 响应日志：治理前 15 天 vs 治理后 15 天)
"""

import shutil
from pathlib import Path
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

LOCAL_SUPERSTORE_CSV = RAW_DIR / "Sample - Superstore.csv"
GITHUB_URLS = [
    "https://raw.githubusercontent.com/leonism/sample-superstore/master/data/superstore.csv",
    "https://raw.githubusercontent.com/jbrownlee/Datasets/master/superstore.csv",
]


def load_or_download_superstore() -> pd.DataFrame:
    if LOCAL_SUPERSTORE_CSV.exists():
        print(f"[INFO] 读取本地缓存 Superstore 数据集: {LOCAL_SUPERSTORE_CSV}")
        return pd.read_csv(LOCAL_SUPERSTORE_CSV, encoding="latin1")

    try:
        import kagglehub
        print("[INFO] 尝试通过 kagglehub 下载 Superstore 数据集...")
        cache_dir = Path(kagglehub.dataset_download("vivek468/superstore-dataset-final"))
        for f in cache_dir.rglob("*.csv"):
            shutil.copy2(f, LOCAL_SUPERSTORE_CSV)
            print(f"[INFO] 已从 kagglehub 复制至: {LOCAL_SUPERSTORE_CSV}")
            return pd.read_csv(LOCAL_SUPERSTORE_CSV, encoding="latin1")
    except Exception as e:
        print(f"[WARN] kagglehub 下载失败 ({e})，尝试 GitHub 镜像...")

    for url in GITHUB_URLS:
        try:
            print(f"[INFO] 正在拉取: {url}")
            df_raw = pd.read_csv(url, encoding="latin1")
            df_raw.to_csv(LOCAL_SUPERSTORE_CSV, index=False, encoding="latin1")
            return df_raw
        except Exception as e:
            print(f"[WARN] 镜像拉取失败: {e}")

    raise RuntimeError("无法自动下载 Superstore 数据集，请手动放置至 data/raw/Sample - Superstore.csv")


def main():
    np.random.seed(2026)
    df = load_or_download_superstore()
    print(f"[OK] Superstore 原始数据加载成功：{len(df)} 行 × {df.shape[1]} 列")

    # 规范日期格式为 YYYY-MM-DD
    df["Order Date"] = pd.to_datetime(df["Order Date"]).dt.strftime("%Y-%m-%d")
    df["Ship Date"] = pd.to_datetime(df["Ship Date"]).dt.strftime("%Y-%m-%d")

    # 锁定一个完整年度（数据中最后一个完整自然年，通常为 2017 年）作为跨部门年度对账焦点，同时保留全量多年度数据
    df["OrderYear"] = pd.to_datetime(df["Order Date"]).dt.year
    focus_year = int(df["OrderYear"].max())
    print(f"[INFO] 数据时间跨度: {df['OrderYear'].min()} - {focus_year}，将 {focus_year} 年作为重点业财对账财年。")

    # ==========================================================
    # 表 1: 售后退单表 (raw_returns.csv) — 约 8% 订单退货
    # ==========================================================
    unique_orders = df[["Order ID", "Category", "Discount", "OrderYear"]].drop_duplicates(subset=["Order ID"]).copy()
    # 高折扣/家具类退单率略高，还原真实零售业务特征
    probs = np.where(unique_orders["Discount"] >= 0.3, 0.14, np.where(unique_orders["Category"] == "Furniture", 0.09, 0.065))
    returned_mask = np.random.rand(len(unique_orders)) < probs
    returns_df = unique_orders.loc[returned_mask, ["Order ID"]].copy()
    returns_df["Returned"] = "Yes"
    returns_df["ReturnReason"] = np.random.choice(
        ["商品破损/物流问题", "规格不符/选错型号", "客户取消/重复下单", "质量缺陷"],
        size=len(returns_df),
        p=[0.35, 0.30, 0.20, 0.15],
    )
    returns_path = RAW_DIR / "raw_returns.csv"
    returns_df.to_csv(returns_path, index=False, encoding="utf-8-sig")
    returned_order_set = set(returns_df["Order ID"])

    # ==========================================================
    # 表 2: OMS 运营订单明细表 (raw_oms_orders.csv)
    # ==========================================================
    oms = df[[
        "Row ID", "Order ID", "Order Date", "Ship Date", "Ship Mode",
        "Customer ID", "Region", "Category", "Sub-Category",
        "Product ID", "Product Name", "Sales", "Quantity", "Discount", "Profit"
    ]].copy()
    oms["IsTestAccount"] = 0

    # --- 注入 OMS 真实治理脏数据 ---
    # [DQ-01 唯一性 P0] 随机复制 14 条订单行造成 Row ID 重复
    dup_oms = oms.sample(14, random_state=42).copy()

    # [DQ-02 业务口径/脏数据 P1] 注入 38 条内部测试账号订单（聚焦在 focus_year，拉高运营未清洗口径）
    sample_for_test = oms[pd.to_datetime(oms["Order Date"]).dt.year == focus_year].sample(38, random_state=7).copy()
    sample_for_test["Row ID"] = np.arange(90001, 90001 + len(sample_for_test))
    sample_for_test["Order ID"] = [f"TEST-{focus_year}-{i:04d}" for i in range(1, len(sample_for_test) + 1)]
    sample_for_test["Customer ID"] = np.random.choice(["TEST_CUST_01", "TEST_CUST_02", "QA_INTERNAL_03"], size=len(sample_for_test))
    sample_for_test["Sales"] = np.round(np.random.uniform(800, 3500, size=len(sample_for_test)), 2)
    sample_for_test["Profit"] = np.round(sample_for_test["Sales"] * 0.18, 2)
    sample_for_test["IsTestAccount"] = 1

    # [DQ-03 准确性 P0] 10 条销售额 <= 0 或数量 <= 0 的异常单
    bad_val_idx = np.random.choice(oms.index, size=10, replace=False)
    oms.loc[bad_val_idx[:5], "Sales"] = [-120.5, 0.0, -45.0, -310.0, 0.0]
    oms.loc[bad_val_idx[5:], "Quantity"] = [0, -1, 0, -2, 0]

    # [DQ-04 准确性 P0] 18 条发货日期早于下单日期（时间倒挂）
    bad_ship_idx = np.random.choice(oms.index, size=18, replace=False)
    oms.loc[bad_ship_idx, "Ship Date"] = (
        pd.to_datetime(oms.loc[bad_ship_idx, "Order Date"]) - pd.Timedelta(days=3)
    ).dt.strftime("%Y-%m-%d")

    # [DQ-05 完整性 P2] 32 条 Region 缺失
    oms.loc[np.random.choice(oms.index, size=32, replace=False), "Region"] = np.nan

    oms_dirty = pd.concat([oms, dup_oms, sample_for_test], ignore_index=True)
    oms_path = RAW_DIR / "raw_oms_orders.csv"
    oms_dirty.to_csv(oms_path, index=False, encoding="utf-8-sig")

    # ==========================================================
    # 表 3: ERP 财务实收总账表 (raw_erp_finance_ledger.csv)
    # 财务口径：按 Ship Date 确认收入、剔除退单与测试单，按 Order ID 汇总入账
    # ==========================================================
    valid_for_erp = df[~df["Order ID"].isin(returned_order_set)].copy()
    erp = valid_for_erp.groupby(["Order ID", "Ship Date", "Customer ID"], as_index=False).agg(
        ErpRecognizedRevenue=("Sales", "sum"),
        ErpRecognizedProfit=("Profit", "sum"),
        ItemLines=("Row ID", "count"),
    )
    erp["ErpRecognizedRevenue"] = erp["ErpRecognizedRevenue"].round(2)
    erp["ErpRecognizedProfit"] = erp["ErpRecognizedProfit"].round(2)
    erp["AccountingStatus"] = "已入账"

    # [DQ-06 跨系统业财对账 P0] 故意制造 12 笔 focus_year 有效订单在 ERP 中漏同步 + 8 笔金额存在 >5% 尾差
    focus_erp_idx = erp[pd.to_datetime(erp["Ship Date"]).dt.year == focus_year].index
    drop_12_idx = np.random.choice(focus_erp_idx, size=12, replace=False)
    erp = erp.drop(index=drop_12_idx).reset_index(drop=True)

    remain_focus_idx = erp[pd.to_datetime(erp["Ship Date"]).dt.year == focus_year].index
    diff_8_idx = np.random.choice(remain_focus_idx, size=8, replace=False)
    erp.loc[diff_8_idx, "ErpRecognizedRevenue"] = (erp.loc[diff_8_idx, "ErpRecognizedRevenue"] * 0.88).round(2)

    erp_path = RAW_DIR / "raw_erp_finance_ledger.csv"
    erp.to_csv(erp_path, index=False, encoding="utf-8-sig")

    # ==========================================================
    # 表 4: CRM 客户主数据表 (raw_crm_customers.csv)
    # ==========================================================
    crm = df[["Customer ID", "Customer Name", "Segment", "Region", "State", "City"]].drop_duplicates(subset=["Customer ID"]).copy()

    # [DQ-07 主数据一致性 P1] 85 条 Region / Segment 写法不规范（大小写/空格/中文别名）
    dirty_reg_idx = np.random.choice(crm.index, size=55, replace=False)
    for idx in dirty_reg_idx:
        r = crm.loc[idx, "Region"]
        if r == "East":
            crm.loc[idx, "Region"] = np.random.choice(["EAST", "east ", "美东-East"])
        elif r == "West":
            crm.loc[idx, "Region"] = np.random.choice(["WEST", "west", "美西-West"])
        elif r == "Central":
            crm.loc[idx, "Region"] = np.random.choice(["CENTRAL", "中部-Central"])
        elif r == "South":
            crm.loc[idx, "Region"] = np.random.choice(["SOUTH", "south "])

    dirty_seg_idx = np.random.choice(crm.index, size=30, replace=False)
    for idx in dirty_seg_idx:
        s = crm.loc[idx, "Segment"]
        if s == "Consumer":
            crm.loc[idx, "Segment"] = np.random.choice(["consumer", "个人消费者"])
        elif s == "Corporate":
            crm.loc[idx, "Segment"] = np.random.choice(["CORP", "企业客户"])
        elif s == "Home Office":
            crm.loc[idx, "Segment"] = np.random.choice(["HomeOffice", "SOHO"])

    # [DQ-08 完整性 P2] 18 条客户分层 Segment 缺失
    crm.loc[np.random.choice(crm.index, size=18, replace=False), "Segment"] = np.nan

    # [DQ-09 外键一致性 P1] 删除 6 名客户制造 OMS->CRM 外键孤儿客户
    drop_cust_idx = np.random.choice(crm.index, size=6, replace=False)
    crm = crm.drop(index=drop_cust_idx).reset_index(drop=True)

    crm_path = RAW_DIR / "raw_crm_customers.csv"
    crm.to_csv(crm_path, index=False, encoding="utf-8-sig")

    # ==========================================================
    # 表 5: 30 天 DQC 自动化监控与工单 SLA 趋势日志 (raw_dq_daily_monitor_log.csv)
    # 模拟 Day 1-15（治理上线前：问题频发、SLA 响应慢）vs Day 16-30（治理上线后：健康分跃升、SLA 达标率提升）
    # ==========================================================
    dates = pd.date_range("2026-11-01", periods=30, freq="D")
    log_rows = []
    for i, dt in enumerate(dates):
        phase = "治理上线前(D1-D15)" if i < 15 else "治理上线后(D16-D30)"
        if i < 15:
            dq_score = round(float(np.random.uniform(86.5, 91.2)), 2)
            p0_cnt = int(np.random.choice([2, 3, 4, 5]))
            p1_cnt = int(np.random.randint(8, 16))
            p2_cnt = int(np.random.randint(12, 22))
            sla_met_pct = round(float(np.random.uniform(52.0, 68.0)), 1)
            mttr_hours = round(float(np.random.uniform(14.5, 28.0)), 1)
        else:
            # 治理上线后逐步收敛至高健康分
            progress = (i - 15) / 14.0
            dq_score = round(float(np.clip(94.5 + 4.8 * progress + np.random.uniform(-0.4, 0.4), 94.0, 99.6)), 2)
            p0_cnt = int(1 if i < 18 else 0)
            p1_cnt = int(max(1, round(7 - 5 * progress + np.random.uniform(-1, 1))))
            p2_cnt = int(max(2, round(10 - 6 * progress + np.random.uniform(-1, 1))))
            sla_met_pct = round(float(np.clip(86.0 + 11.5 * progress + np.random.uniform(-1.5, 1.5), 85.0, 99.0)), 1)
            mttr_hours = round(float(np.clip(5.2 - 3.0 * progress + np.random.uniform(-0.4, 0.4), 1.6, 5.8)), 1)

        log_rows.append({
            "monitor_date": dt.strftime("%Y-%m-%d"),
            "phase": phase,
            "daily_dq_score": dq_score,
            "p0_incidents": p0_cnt,
            "p1_incidents": p1_cnt,
            "p2_incidents": p2_cnt,
            "sla_met_rate_pct": sla_met_pct,
            "avg_mttr_hours": mttr_hours,
        })

    dq_log_df = pd.DataFrame(log_rows)
    dq_log_path = RAW_DIR / "raw_dq_daily_monitor_log.csv"
    dq_log_df.to_csv(dq_log_path, index=False, encoding="utf-8-sig")

    print("\n[DONE] 5 张模拟企业多系统数据表已生成：")
    print(f"  1. {oms_path.name:30s} -> {len(oms_dirty)} 行")
    print(f"  2. {erp_path.name:30s} -> {len(erp)} 行")
    print(f"  3. {crm_path.name:30s} -> {len(crm)} 行")
    print(f"  4. {returns_path.name:30s} -> {len(returns_df)} 行")
    print(f"  5. {dq_log_path.name:30s} -> {len(dq_log_df)} 行")


if __name__ == "__main__":
    main()
