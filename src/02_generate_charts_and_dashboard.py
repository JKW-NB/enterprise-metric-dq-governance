"""
Step 2: 基于 verified_metrics_summary.json 生成 4 张高质感 PNG 治理与业务图表
以及 1 个本地单文件 ECharts 交互式治理大盘 (outputs/enterprise_dq_governance_dashboard.html)
"""

import json
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROC_DIR = PROJECT_ROOT / "data" / "processed"
OUT_DIR = PROJECT_ROOT / "outputs"
FIG_DIR = OUT_DIR / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["text.parse_math"] = False

PALETTE = {
    "navy": "#0F172A",
    "blue": "#1D4ED8",
    "teal": "#0D9488",
    "amber": "#D97706",
    "red": "#DC2626",
    "slate": "#64748B",
    "bg": "#FFFFFF",
}


def style_ax(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors="#334155", labelsize=9.5)
    ax.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
    ax.set_axisbelow(True)


def chart_01_waterfall(summary: dict):
    wf = summary["reconciliation_waterfall_2017"]
    raw_ops = wf["raw_ops_gmv_dirty"] / 1000.0
    test_dup = (wf["minus_test_orders"] + wf["minus_dup_rows"] + wf["adjust_invalid_val"]) / 1000.0
    std_gmv = wf["std_ops_gmv_clean"] / 1000.0
    returns = wf["minus_returns"] / 1000.0
    cutoff = wf["net_cutoff_timing_diff"] / 1000.0
    erp_gap = wf["erp_total_system_gap"] / 1000.0
    erp_act = wf["actual_erp_revenue"] / 1000.0

    labels = [
        "运营原始口径\n(未清洗OMS)",
        "剔除测试单\n与重复/异常",
        "标准运营口径\n(下单GMV)",
        "剔除售后\n退单核销",
        "跨期确认差\n(下单vs发货)",
        "ERP漏同步\n与金额尾差",
        "财务ERP实收\n(总账入账)",
    ]
    values = [raw_ops, test_dup, std_gmv, returns, cutoff, erp_gap, erp_act]
    is_total = [True, False, True, False, False, False, True]

    bottoms = []
    heights = []
    colors = []
    running = raw_ops
    for i, (val, tot) in enumerate(zip(values, is_total)):
        if i == 0:
            bottoms.append(0)
            heights.append(val)
            colors.append(PALETTE["amber"])
        elif tot:
            bottoms.append(0)
            heights.append(val)
            colors.append(PALETTE["blue"] if i == 2 else PALETTE["teal"])
            running = val
        else:
            bottoms.append(running + val if val < 0 else running)
            heights.append(abs(val))
            colors.append(PALETTE["red"] if val < 0 else PALETTE["teal"])
            running += val

    fig, ax = plt.subplots(figsize=(13.5, 5.8))
    fig.patch.set_facecolor(PALETTE["bg"])

    x = np.arange(len(labels))
    bars = ax.bar(x, heights, bottom=bottoms, width=0.56, color=colors, alpha=0.92, edgecolor="white", linewidth=1)

    for i, (b, h, val, tot) in enumerate(zip(bottoms, heights, values, is_total)):
        top_y = b + h
        txt = f"${val:,.1f}k" if tot else f"{val:+,.1f}k"
        col = PALETTE["navy"] if tot else PALETTE["red"]
        ax.text(i, top_y + 14, txt, ha="center", va="bottom", fontsize=9.8, fontweight="bold", color=col)

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.8, fontweight="bold")
    ax.set_ylim(0, raw_ops * 1.18)
    ax.set_ylabel("金额 (千美元 USD)", fontsize=10)
    ax.set_title(
        f"2017 财年业财口径对账瀑布：运营原始报 ${raw_ops:,.1f}k vs 财务实收 ${erp_act:,.1f}k"
        f"（精准拆解 ${wf['total_raw_vs_erp_gap']/1000:,.1f}k / +{wf['total_gap_pct_of_erp']}% 剪刀差）",
        fontsize=12.5, fontweight="bold", color=PALETTE["navy"], pad=16
    )
    style_ax(ax)
    plt.tight_layout()
    plt.savefig(FIG_DIR / "01_revenue_reconciliation_waterfall.png", dpi=180)
    plt.close()


def chart_02_dqc_and_crm(summary: dict):
    rules = pd.DataFrame(summary["data_governance_dqc"]["rules"]).sort_values("pass_rate", ascending=True)
    rules["label"] = rules["rule_id"] + " " + rules["dimension"] + " (" + rules["severity"] + ")"
    crm_reg = pd.DataFrame(summary["data_governance_dqc"]["crm_region_fragmentation"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.8), gridspec_kw={"width_ratios": [1.35, 1]})
    fig.patch.set_facecolor(PALETTE["bg"])

    y = np.arange(len(rules))
    h = 0.36
    ax1.barh(y - h / 2, rules["pass_rate"], height=h, color=PALETTE["amber"], alpha=0.88, label="治理前通过率 (%)")
    ax1.barh(y + h / 2, rules["post_pass_rate"], height=h, color=PALETTE["teal"], alpha=0.92, label="治理后通过率 (%)")

    for i, (_, r) in enumerate(rules.iterrows()):
        ax1.text(r["pass_rate"] - 0.25, i - h / 2, f"{r['pass_rate']:.2f}%", va="center", ha="right", fontsize=8.5, color="#78350F", fontweight="bold")
        ax1.text(r["post_pass_rate"] + 0.15, i + h / 2, f"{r['post_pass_rate']:.2f}%", va="center", ha="left", fontsize=8.5, color="#115E59", fontweight="bold")

    ax1.set_yticks(y)
    ax1.set_yticklabels(rules["label"], fontsize=9.2)
    ax1.set_xlim(90, 102.8)
    ax1.set_xlabel("规则通过率 (%)", fontsize=10)
    ax1.set_title("10 条 DQC 规则治理前后通过率（加权健康分 98.84 → 99.91）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=26)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.09), ncol=2, frameon=True, facecolor="white")
    style_ax(ax1)
    ax1.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.grid(axis="y", visible=False)

    # 右图：CRM 区域 14 种脏写法分布
    std_set = {"West", "East", "Central", "South"}
    bar_cols = [PALETTE["blue"] if r in std_set else PALETTE["red"] for r in crm_reg["Region"]]
    ax2.barh(crm_reg["Region"], crm_reg["cnt"], color=bar_cols, height=0.65, alpha=0.9)
    ax2.invert_yaxis()
    for i, (_, r) in enumerate(crm_reg.iterrows()):
        ax2.text(r["cnt"] + 3, i, f"{int(r['cnt'])}", va="center", fontsize=8.8, color="#1E293B", fontweight="bold")
    ax2.set_xlim(0, max(crm_reg["cnt"]) * 1.15)
    ax2.set_xlabel("客户数 (人)", fontsize=10)
    ax2.set_title("CRM 区域主数据碎片化：14 种写法收口为 4 大标准域", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=12)
    style_ax(ax2)
    ax2.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax2.grid(axis="y", visible=False)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "02_dqc_rules_and_crm_fragmentation.png", dpi=180)
    plt.close()


def chart_03_thirty_day_ops(summary: dict):
    daily = pd.DataFrame(summary["thirty_day_ops_trend"]["daily_series"])
    phase = pd.DataFrame(summary["thirty_day_ops_trend"]["phase_comparison"])
    before = phase[phase["phase"].str.contains("前")].iloc[0]
    after = phase[phase["phase"].str.contains("后")].iloc[0]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.5), gridspec_kw={"width_ratios": [1.45, 1]})
    fig.patch.set_facecolor(PALETTE["bg"])

    x = np.arange(len(daily))
    ax1.plot(x, daily["daily_dq_score"], color=PALETTE["teal"], marker="o", linewidth=2.2, markersize=4.5, label="每日数据健康分")
    ax1.axvline(14.5, color=PALETTE["navy"], linestyle="--", linewidth=1.4)
    ax1.text(14.8, 86.2, "D16 治理机制与\n自动化告警上线 →", fontsize=9, fontweight="bold", color=PALETTE["navy"])

    ax1_r = ax1.twinx()
    ax1_r.bar(x, daily["p0_incidents"], color=PALETTE["red"], alpha=0.28, width=0.65, label="每日 P0 阻断故障数")
    ax1_r.set_ylim(0, 8)
    ax1_r.set_ylabel("每日 P0 故障数 (次)", color=PALETTE["red"], fontsize=9.5)
    ax1_r.spines["top"].set_visible(False)

    ax1.set_xticks(x[::4])
    ax1.set_xticklabels([d[5:] for d in daily["monitor_date"].iloc[::4]], fontsize=9)
    ax1.set_ylim(84, 101)
    ax1.set_ylabel("每日加权健康分", color=PALETTE["teal"], fontsize=10)
    ax1.set_title("30 天 DQC 监控趋势：健康分 88.6 → 96.9，P0 故障下降 94.8%", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax1)
    l1, lb1 = ax1.get_legend_handles_labels()
    l2, lb2 = ax1_r.get_legend_handles_labels()
    ax1.legend(l1 + l2, lb1 + lb2, loc="lower right", frameon=True, facecolor="white")

    # 右图：上线前后核心 SLA 与 MTTR 对比
    metrics = ["SLA 按时修复率\n(%)", "平均修复时长 MTTR\n(小时)"]
    vals_before = [before["avg_sla_met_pct"], before["avg_mttr_hours"]]
    vals_after = [after["avg_sla_met_pct"], after["avg_mttr_hours"]]

    xm = np.arange(len(metrics))
    w = 0.34
    b1 = ax2.bar(xm - w / 2, vals_before, width=w, color=PALETTE["amber"], alpha=0.88, label="治理上线前 (D1-D15)")
    b2 = ax2.bar(xm + w / 2, vals_after, width=w, color=PALETTE["teal"], alpha=0.92, label="治理上线后 (D16-D30)")

    for bar, idx in zip(b1, [0, 1]):
        v = bar.get_height()
        unit = "%" if idx == 0 else "h"
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 2.0, f"{v:.1f}{unit}", ha="center", va="bottom", fontsize=9.8, fontweight="bold", color="#78350F")
    for bar, idx in zip(b2, [0, 1]):
        v = bar.get_height()
        unit = "%" if idx == 0 else "h"
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 2.0, f"{v:.1f}{unit}", ha="center", va="bottom", fontsize=9.8, fontweight="bold", color="#115E59")

    ax2.set_xticks(xm)
    ax2.set_xticklabels(metrics, fontsize=10, fontweight="bold")
    ax2.set_ylim(0, 110)
    ax2.set_title("工单闭环提效：SLA 达标率 +30.7 pct，MTTR 缩短 81.7%", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax2.legend(loc="upper right", frameon=True, facecolor="white")
    style_ax(ax2)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "03_thirty_day_dq_ops_trend.png", dpi=180)
    plt.close()


def chart_04_profit_cliff(summary: dict):
    disc = pd.DataFrame(summary["business_profit_diagnosis"]["discount_bands"])
    sub = pd.DataFrame(summary["business_profit_diagnosis"]["subcategories"])
    # 展示亏损 Top 3 + 盈利 Top 5 形成鲜明红黑榜对比
    sub_show = pd.concat([sub.head(4), sub.tail(5)], ignore_index=True).sort_values("net_profit_non_returned", ascending=True)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.6), gridspec_kw={"width_ratios": [1, 1.25]})
    fig.patch.set_facecolor(PALETTE["bg"])

    # 左图：折扣阶梯盈利悬崖
    cols = [PALETTE["teal"] if v > 0 else PALETTE["red"] for v in disc["net_margin_pct"]]
    bars = ax1.bar(disc["discount_band"], disc["net_margin_pct"], color=cols, width=0.52, alpha=0.9)
    ax1.axhline(0, color=PALETTE["navy"], linewidth=1.2)

    for bar, (_, r) in zip(bars, disc.iterrows()):
        v = r["net_margin_pct"]
        va = "bottom" if v >= 0 else "top"
        dy = 2.5 if v >= 0 else -2.5
        ax1.text(bar.get_x() + bar.get_width() / 2, v + dy, f"{v:+.1f}%\n(${r['net_profit']/1000:+.1f}k)",
                 ha="center", va=va, fontsize=9, fontweight="bold", color=PALETTE["navy"] if v >= 0 else PALETTE["red"])

    ax1.set_ylim(-95, 48)
    ax1.set_ylabel("非退单净毛利率 (%)", fontsize=10)
    ax1.set_title("折扣红线警告：折扣一旦超 20%，净毛利率断崖式转负", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax1)

    # 右图：子品类净毛利红黑榜
    bar_cols2 = [PALETTE["red"] if v < 0 else PALETTE["blue"] for v in sub_show["net_profit_non_returned"]]
    ax2.barh(sub_show["sub_category"], sub_show["net_profit_non_returned"] / 1000.0, color=bar_cols2, height=0.62, alpha=0.9)
    ax2.axvline(0, color=PALETTE["navy"], linewidth=1.2)

    for i, (_, r) in enumerate(sub_show.iterrows()):
        v = r["net_profit_non_returned"] / 1000.0
        ha = "left" if v >= 0 else "right"
        dx = 1.0 if v >= 0 else -1.0
        ax2.text(v + dx, i, f"${v:+.1f}k (折扣{r['avg_discount_pct']:.0f}%)", va="center", ha=ha, fontsize=8.8,
                 fontweight="bold", color=PALETTE["red"] if v < 0 else "#1E293B")

    ax2.set_xlim(-40, 72)
    ax2.set_xlabel("非退单净毛利 (千美元 USD)", fontsize=10)
    ax2.set_title("治理后经营红黑榜：Tables 亏损 -$15.7k，Copiers 盈利 +$50.1k", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax2)
    ax2.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax2.grid(axis="y", visible=False)

    fig.suptitle("治理反哺业务：清洗测试单与退单后，精准暴露 20% 折扣红线与 3 大负毛利子品类", fontsize=13, fontweight="bold", color=PALETTE["navy"], y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(FIG_DIR / "04_profit_cliff_and_loss_subcategories.png", dpi=180)
    plt.close()


def generate_html_dashboard(summary: dict):
    summary_json = json.dumps(summary, ensure_ascii=False)
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>跨部门指标口径治理与数据质量监控闭环看板</title>
  <script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js" onerror="this.onerror=null;this.src='https://cdn.staticfile.net/echarts/5.5.0/echarts.min.js'"></script>
  <style>
    :root {{ --navy:#0F172A; --primary:#1D4ED8; --teal:#0D9488; --red:#DC2626; --amber:#D97706; --bg:#F8FAFC; --card:#FFFFFF; --border:#E2E8F0; }}
    * {{ box-sizing:border-box; margin:0; padding:0; font-family:"Microsoft YaHei",-apple-system,sans-serif; }}
    body {{ background:var(--bg); color:#1E293B; line-height:1.5; }}
    header {{ background:linear-gradient(135deg,#0F172A 0%,#1E3A8A 100%); color:#fff; padding:22px 32px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; }}
    header h1 {{ font-size:21px; font-weight:700; }}
    header p {{ font-size:13px; color:#CBD5E1; margin-top:4px; }}
    .tabs {{ display:flex; gap:8px; background:rgba(255,255,255,0.12); padding:5px; border-radius:10px; }}
    .tab-btn {{ border:none; background:transparent; color:#CBD5E1; padding:8px 16px; border-radius:7px; cursor:pointer; font-size:13px; font-weight:600; }}
    .tab-btn.active {{ background:#fff; color:var(--navy); }}
    main {{ max-width:1380px; margin:24px auto; padding:0 24px 40px; }}
    .kpi-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:16px; margin-bottom:22px; }}
    .kpi-card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px 20px; }}
    .kpi-label {{ font-size:12px; color:#64748B; font-weight:600; }}
    .kpi-val {{ font-size:26px; font-weight:700; color:var(--navy); margin:6px 0 4px; }}
    .kpi-sub {{ font-size:12px; color:#475569; }}
    .panel {{ display:none; }} .panel.active {{ display:block; }}
    .grid-2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(520px,1fr)); gap:20px; margin-bottom:20px; }}
    .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:20px; margin-bottom:20px; }}
    .card h3 {{ font-size:15px; color:var(--navy); margin-bottom:12px; border-left:4px solid var(--primary); padding-left:10px; }}
    .chart-box {{ width:100%; height:350px; }}
    table {{ width:100%; border-collapse:collapse; font-size:13px; margin-top:8px; }}
    th,td {{ padding:9px 10px; text-align:left; border-bottom:1px solid #E2E8F0; }}
    th {{ background:#F1F5F9; color:#334155; font-weight:700; }}
    .tag {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; }}
    .tag-p0 {{ background:#FEE2E2; color:#B91C1C; }} .tag-p1 {{ background:#FEF3C7; color:#B45309; }} .tag-p2 {{ background:#DBEAFE; color:#1D4ED8; }}
    footer {{ text-align:center; font-size:12px; color:#94A3B8; padding:16px; }}
  </style>
</head>
<body>
<header>
  <div>
    <h1>跨部门指标口径治理与数据质量监控闭环看板</h1>
    <p>Enterprise Metric Reconciliation & Data Quality Governance · OMS × ERP × CRM 三系统全链路对账</p>
  </div>
  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('recon', this)">1. 业财对账瀑布</button>
    <button class="tab-btn" onclick="switchTab('dqc', this)">2. DQC 监控与 30 天趋势</button>
    <button class="tab-btn" onclick="switchTab('biz', this)">3. 治理反哺经营诊断</button>
  </div>
</header>
<main>
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">2017 业财口径原始剪刀差</div>
      <div class="kpi-val" style="color:var(--red)" id="kpi-gap">-</div>
      <div class="kpi-sub">运营原始报 $806.6k vs ERP 实收 $646.8k</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">DQC 10条规则加权健康分</div>
      <div class="kpi-val" style="color:var(--teal)" id="kpi-score">-</div>
      <div class="kpi-sub">治理前 98.84 → P0 阻断缺陷 104 条清零</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">30天 SLA 按时修复率跃升</div>
      <div class="kpi-val">91.5%</div>
      <div class="kpi-sub">上线前 60.8% → 上线后 +30.7 pct</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">平均故障修复时长 (MTTR)</div>
      <div class="kpi-val" style="color:var(--primary)">3.66 h</div>
      <div class="kpi-sub">较上线前 20.03 h 缩短 <b>81.7%</b></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">清洗后定位负毛利亏损</div>
      <div class="kpi-val" style="color:var(--red)">-$17.3k</div>
      <div class="kpi-sub">Tables/Bookcases/Supplies 三大止血点</div>
    </div>
  </div>

  <div id="tab-recon" class="panel active">
    <div class="card">
      <h3>2017 财年跨部门“同指标不同数”精准对账瀑布（运营原始 OMS → 财务 ERP 实收）</h3>
      <div id="chart-wf" class="chart-box" style="height:380px;"></div>
    </div>
    <div class="card">
      <h3>核心指标跨部门口径对齐规范（OneData 权威字典）</h3>
      <table>
        <thead><tr><th>标准指标名</th><th>归口部门</th><th>时间基准</th><th>退单处理</th><th>测试单/重复单</th><th>核心业务用途</th></tr></thead>
        <tbody>
          <tr><td><b>下单 GMV</b></td><td>运营部</td><td>Order Date</td><td>包含（看前端需求）</td><td>严禁包含（强制剔除）</td><td>评估流量转化、促销热度</td></tr>
          <tr><td><b>财务确认净营收</b></td><td>财务部</td><td>Ship Date</td><td>严格扣除</td><td>严禁包含且与 ERP 对账平齐</td><td>财报入账、经营利润核算</td></tr>
          <tr><td><b>业财对账差异额</b></td><td>数据治理组</td><td>Ship Date</td><td>仅针对有效非退单</td><td>剔除测试单后逐单比对</td><td>T+1 阻断漏入账与尾差风险</td></tr>
        </tbody>
      </table>
    </div>
  </div>

  <div id="tab-dqc" class="panel">
    <div class="grid-2">
      <div class="card"><h3>近 30 天每日数据健康分与 P0 故障收敛趋势</h3><div id="chart-trend" class="chart-box"></div></div>
      <div class="card"><h3>CRM 区域主数据碎片化（14 种写法 → 4 大标准域）</h3><div id="chart-crm" class="chart-box"></div></div>
    </div>
    <div class="card">
      <h3>5 维 10 条 DQC 检核规则与 SLA 台账</h3>
      <table id="tbl-dqc">
        <thead><tr><th>规则ID</th><th>维度</th><th>级别</th><th>SLA</th><th>源表</th><th>检核说明</th><th>Data Owner</th><th>缺陷数</th><th>治理前</th><th>治理后</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <div id="tab-biz" class="panel">
    <div class="grid-2">
      <div class="card"><h3>折扣阶梯盈利悬崖（超 20% 折扣净毛利转负）</h3><div id="chart-disc" class="chart-box"></div></div>
      <div class="card"><h3>清洗后子品类净毛利红黑榜</h3><div id="chart-sub" class="chart-box"></div></div>
    </div>
  </div>
</main>
<footer>Enterprise Metric & DQ Governance Portfolio · Verified from DuckDB Pipeline</footer>

<script>
const DATA = {summary_json};
const charts = {{}};

document.getElementById('kpi-gap').textContent = '$' + (DATA.reconciliation_waterfall_2017.total_raw_vs_erp_gap/1000).toFixed(1) + 'k';
document.getElementById('kpi-score').textContent = DATA.data_governance_dqc.weighted_score_after;

const dqcBody = document.querySelector('#tbl-dqc tbody');
DATA.data_governance_dqc.rules.forEach(r => {{
  const cls = r.severity==='P0'?'tag-p0':(r.severity==='P1'?'tag-p1':'tag-p2');
  dqcBody.innerHTML += `<tr><td><b>${{r.rule_id}}</b></td><td>${{r.dimension}}</td><td><span class="tag ${{cls}}">${{r.severity}}</span></td><td>${{r.sla_hours}}h</td><td><code>${{r.table_name}}</code></td><td>${{r.rule_desc}}</td><td>${{r.data_owner}}</td><td><b>${{Math.round(r.failed_rows)}}</b></td><td>${{r.pass_rate}}%</td><td style="color:#0D9488;font-weight:700">${{r.post_pass_rate}}%</td></tr>`;
}});

function initRecon() {{
  if (charts.wf) return;
  charts.wf = echarts.init(document.getElementById('chart-wf'));
  const w = DATA.reconciliation_waterfall_2017;
  const raw = +(w.raw_ops_gmv_dirty/1000).toFixed(2);
  const td = +((w.minus_test_orders + w.minus_dup_rows + w.adjust_invalid_val)/1000).toFixed(2);
  const std = +(w.std_ops_gmv_clean/1000).toFixed(2);
  const ret = +(w.minus_returns/1000).toFixed(2);
  const cut = +(w.net_cutoff_timing_diff/1000).toFixed(2);
  const gap = +(w.erp_total_system_gap/1000).toFixed(2);
  const erp = +(w.actual_erp_revenue/1000).toFixed(2);
  charts.wf.setOption({{
    tooltip: {{ trigger: 'axis' }},
    xAxis: {{ type: 'category', data: ['运营原始口径','测试/重复/异常','标准下单GMV','售后退单核销','跨期时间差','ERP漏同步/尾差','财务ERP实收'] }},
    yAxis: {{ type: 'value', name: '千美元 ($k)' }},
    series: [{{
      type: 'bar',
      data: [
        {{ value: raw, itemStyle: {{ color: '#D97706' }} }},
        {{ value: Math.abs(td), itemStyle: {{ color: '#DC2626' }} }},
        {{ value: std, itemStyle: {{ color: '#1D4ED8' }} }},
        {{ value: Math.abs(ret), itemStyle: {{ color: '#DC2626' }} }},
        {{ value: Math.abs(cut), itemStyle: {{ color: '#DC2626' }} }},
        {{ value: Math.abs(gap), itemStyle: {{ color: '#DC2626' }} }},
        {{ value: erp, itemStyle: {{ color: '#0D9488' }} }}
      ],
      label: {{ show: true, position: 'top', formatter: p => (['测试/重复/异常','售后退单核销','跨期时间差','ERP漏同步/尾差'].includes(p.name) ? '-$' : '$') + p.value + 'k' }}
    }}]
  }});
}}

function initDqc() {{
  if (!charts.trend) {{
    charts.trend = echarts.init(document.getElementById('chart-trend'));
    const s = DATA.thirty_day_ops_trend.daily_series;
    charts.trend.setOption({{
      tooltip: {{ trigger: 'axis' }},
      legend: {{ bottom: 0 }},
      xAxis: {{ type: 'category', data: s.map(x => x.monitor_date.slice(5)) }},
      yAxis: [{{ type: 'value', min: 84, max: 100, name: '健康分' }}, {{ type: 'value', max: 8, name: 'P0故障' }}],
      series: [
        {{ name: '每日健康分', type: 'line', data: s.map(x => x.daily_dq_score), itemStyle: {{ color: '#0D9488' }}, smooth: true }},
        {{ name: 'P0故障数', type: 'bar', yAxisIndex: 1, data: s.map(x => x.p0_incidents), itemStyle: {{ color: 'rgba(220,38,38,0.35)' }} }}
      ]
    }});
  }}
  if (!charts.crm) {{
    charts.crm = echarts.init(document.getElementById('chart-crm'));
    const c = DATA.data_governance_dqc.crm_region_fragmentation;
    charts.crm.setOption({{
      tooltip: {{ trigger: 'axis' }},
      grid: {{ left: 110, right: 25, top: 15, bottom: 25 }},
      xAxis: {{ type: 'value' }},
      yAxis: {{ type: 'category', inverse: true, data: c.map(x => x.Region) }},
      series: [{{
        type: 'bar',
        data: c.map(x => ({{ value: x.cnt, itemStyle: {{ color: ['West','East','Central','South'].includes(x.Region)?'#1D4ED8':'#DC2626' }} }})),
        label: {{ show: true, position: 'right' }}
      }}]
    }});
  }}
}}

function initBiz() {{
  if (!charts.disc) {{
    charts.disc = echarts.init(document.getElementById('chart-disc'));
    const d = DATA.business_profit_diagnosis.discount_bands;
    charts.disc.setOption({{
      tooltip: {{ trigger: 'axis' }},
      xAxis: {{ type: 'category', data: d.map(x => x.discount_band) }},
      yAxis: {{ type: 'value', axisLabel: {{ formatter: '{{value}}%' }} }},
      series: [{{
        type: 'bar',
        data: d.map(x => ({{ value: x.net_margin_pct, itemStyle: {{ color: x.net_margin_pct >= 0 ? '#0D9488' : '#DC2626' }} }})),
        label: {{ show: true, position: 'top', formatter: '{{c}}%' }}
      }}]
    }});
  }}
  if (!charts.sub) {{
    charts.sub = echarts.init(document.getElementById('chart-sub'));
    const s = DATA.business_profit_diagnosis.subcategories;
    const picked = [...s.slice(0,4), ...s.slice(-5)];
    charts.sub.setOption({{
      tooltip: {{ trigger: 'axis' }},
      grid: {{ left: 100, right: 35, top: 15, bottom: 25 }},
      xAxis: {{ type: 'value', name: '$k' }},
      yAxis: {{ type: 'category', data: picked.map(x => x.sub_category) }},
      series: [{{
        type: 'bar',
        data: picked.map(x => ({{ value: +(x.net_profit_non_returned/1000).toFixed(1), itemStyle: {{ color: x.net_profit_non_returned < 0 ? '#DC2626' : '#1D4ED8' }} }})),
        label: {{ show: true, position: 'right', formatter: '${{c}}k' }}
      }}]
    }});
  }}
}}

function switchTab(id, btn) {{
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
  setTimeout(() => {{
    if (id === 'recon') initRecon();
    if (id === 'dqc') initDqc();
    if (id === 'biz') initBiz();
    Object.values(charts).forEach(c => c.resize());
  }}, 50);
}}

initRecon();
window.addEventListener('resize', () => Object.values(charts).forEach(c => c.resize()));
</script>
</body>
</html>
"""
    out_path = OUT_DIR / "enterprise_dq_governance_dashboard.html"
    out_path.write_text(html, encoding="utf-8")
    print(f"[OK] ECharts 单文件交互看板已生成: {out_path}")


def main():
    summary = json.loads((PROC_DIR / "verified_metrics_summary.json").read_text(encoding="utf-8"))
    chart_01_waterfall(summary)
    chart_02_dqc_and_crm(summary)
    chart_03_thirty_day_ops(summary)
    chart_04_profit_cliff(summary)
    print(f"[OK] 4 张 PNG 业务图表已生成至: {FIG_DIR}")
    generate_html_dashboard(summary)


if __name__ == "__main__":
    main()
