"""
A 股早报自动生成程序
======================
功能：每个交易日上午 8 点自动获取 A 股市场数据，生成 Markdown 格式早报。
数据来源：新浪财经免费接口 (hq.sinajs.cn / vip.stock.finance.sina.com.cn)
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

import pandas as pd
import requests
import schedule

# ============================================================
# 配置项
# ============================================================
REPORT_HOUR = 8          # 每天几点生成报告（24 小时制）
REPORT_DIR = os.path.dirname(os.path.abspath(__file__))

# 请求头（新浪接口需要 Referer）
SINA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://finance.sina.com.cn",
}

# 大盘指数代码映射
INDEX_MAP = {
    "上证指数": "sh000001",
    "深证成指": "sz399001",
    "创业板指": "sz399006",
}

# API 地址
SINA_JS_URL = "https://hq.sinajs.cn/list={codes}"
SINA_JSON_URL = (
    "http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php"
    "/Market_Center.getHQNodeData"
)

# 请求超时（秒）
REQUEST_TIMEOUT = 15

# 行业板块指数代码映射（来源：新浪 hq.sinajs.cn，中证/深证行业指数）
SECTOR_CODES = {
    "中证银行": "sz399986",      "中证军工": "sz399622",
    "CSSW电子": "sz399811",      "中证医疗": "sz399989",
    "中证白酒": "sz399997",      "互联网":  "sz399805",
    "中证新能源": "sz399808",    "CSSW传媒": "sz399810",
    "中证医药": "sz399618",      "中证消费": "sz399617",
    "中证信息": "sz399620",      "中证环保": "sz399614",
    "中证国防": "sz399619",      "中证金融": "sz399621",
    "中证地产": "sz399637",      "中证农业": "sz399641",
    "信息安全": "sz399994",      "基建工程": "sz399995",
    "智能家居": "sz399996",      "中证煤炭": "sz399998",
    "高铁产业": "sz399807",      "工业4.0": "sz399803",
    "保险主题": "sz399809",      "养老产业": "sz399812",
    "有色金属": "sz399693",      "中证文化": "sz399654",
    "芯片国产": "sz399689",      "金融科技": "sz399699",
    "互联网EW": "sz399677",      "中证通信": "sz399704",
    "科技信息": "sz399687",      "中证材料": "sz399967",
    "证券公司": "sz399987",      "中证体育": "sz399804",
    "环境治理": "sz399806",      "中证创新": "sz399652",
    "中关村60": "sz399697",      "中证饮料": "sz399686",
}


# ============================================================
# 工具函数
# ============================================================

def _parse_sina_js(text: str) -> dict:
    """
    解析新浪 hq.sinajs.cn 返回的 JS 变量格式：
    var hq_str_CODE="field1,field2,...";
    返回 {code: [field_list]}
    """
    results = {}
    for match in re.finditer(r'var hq_str_(\w+)="([^"]*)"', text):
        code = match.group(1)
        data = match.group(2)
        results[code] = data.split(",")
    return results


def _fetch_sina_json(page: int = 1, num: int = 100,
                     sort: str = "symbol", asc: int = 1,
                     node: str = "hs_a") -> list:
    """从新浪 JSON API 获取股票/板块列表数据。"""
    params = {
        "page": page,
        "num": num,
        "sort": sort,
        "asc": asc,
        "node": node,
    }
    resp = requests.get(SINA_JSON_URL, params=params,
                        headers=SINA_HEADERS, timeout=REQUEST_TIMEOUT)
    resp.encoding = "gb2312"
    text = resp.text.strip()
    # 部分响应可能带有额外文本，尝试提取 JSON 数组
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if match:
        return json.loads(match.group())
    return json.loads(text)


def _format_volume(value) -> str:
    """将成交额数字格式化为易读的亿/万单位。"""
    if value is None or value == "-":
        return "-"
    try:
        value = float(value)
    except (ValueError, TypeError):
        return str(value)
    if pd.isna(value):
        return "-"
    if value >= 1e8:
        return f"{value / 1e8:.2f} 亿"
    elif value >= 1e4:
        return f"{value / 1e4:.2f} 万"
    else:
        return f"{value:.2f}"


# ============================================================
# 数据获取函数
# ============================================================

def get_index_data() -> dict:
    """
    获取三大指数的最近一个交易日数据。
    数据来源：新浪 hq.sinajs.cn
    返回字典：{指数名称: {"收盘价": float, "涨跌幅": str, "成交额": str}}
    """
    result = {}
    codes = ",".join(INDEX_MAP.values())
    url = SINA_JS_URL.format(codes=codes)

    try:
        resp = requests.get(url, headers=SINA_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.encoding = "gb2312"
        data = _parse_sina_js(resp.text)
    except Exception as e:
        print(f"  [警告] 请求指数数据失败: {e}")
        return {name: {"收盘价": "-", "涨跌幅": "-", "成交额": "-"}
                for name in INDEX_MAP}

    for name, code in INDEX_MAP.items():
        fields = data.get(code)
        if not fields or len(fields) < 10:
            result[name] = {"收盘价": "-", "涨跌幅": "-", "成交额": "-"}
            continue
        try:
            # 指数字段: [0]名称 [1]今开 [2]昨收 [3]当前价 [4]最高 [5]最低
            #            [6][7]预留 [8]成交量(手) [9]成交额(元) ...
            price = float(fields[3])
            prev_close = float(fields[2])
            amount = float(fields[9])
            pct = (price - prev_close) / prev_close * 100 if prev_close != 0 else 0
            result[name] = {
                "收盘价": price,
                "涨跌幅": f"{pct:+.2f}%",
                "成交额": _format_volume(amount),
            }
        except (ValueError, IndexError) as e:
            print(f"  [警告] 解析 {name}({code}) 数据失败: {e}")
            result[name] = {"收盘价": "-", "涨跌幅": "-", "成交额": "-"}

    return result


def get_market_overview() -> dict:
    """
    获取全市场涨跌家数统计及总成交额。
    通过新浪 JSON API 分页抓取 A 股列表并汇总（采样约 2000 只）。
    返回字典：{"上涨": int, "下跌": int, "平盘": int, "总成交额": str}
    """
    up = down = flat = 0
    total_amount = 0.0

    # 按代码顺序分页抓取，每页最多 100 只，总计约 2000 只
    all_stocks = []
    for page in range(1, 21):  # 最多 20 页
        try:
            page_data = _fetch_sina_json(page=page, num=100,
                                         sort="symbol", asc=1)
            if not page_data:
                break
            all_stocks.extend(page_data)
            if len(all_stocks) >= 2000:
                break
        except Exception as e:
            print(f"  [警告] 获取第 {page} 页股票数据失败: {e}")
            break
        if page > 1:
            time.sleep(0.25)

    # 统计涨跌
    for stock in all_stocks:
        try:
            pct = float(stock.get("changepercent", 0))
            amount = float(stock.get("amount", 0))
            total_amount += amount
            if pct > 0:
                up += 1
            elif pct < 0:
                down += 1
            else:
                flat += 1
        except (ValueError, TypeError):
            flat += 1

    return {
        "上涨": up,
        "下跌": down,
        "平盘": flat,
        "总成交额": _format_volume(total_amount) if total_amount > 0 else "-",
        "样本数": len(all_stocks),
    }


def get_top_gainers(limit: int = 5) -> list[dict]:
    """获取涨幅前 N 个股（剔除 ST/退市股）"""
    try:
        stocks = _fetch_sina_json(page=1, num=100, sort="changepercent",
                                  asc=0, node="hs_a")
    except Exception as e:
        print(f"  [警告] 获取领涨股失败: {e}")
        return []

    result = []
    for stock in stocks:
        name = stock.get("name", "")
        if "ST" in name or "退" in name:
            continue
        try:
            pct = float(stock.get("changepercent", 0))
            trade = stock.get("trade", "-")
            result.append({
                "名称": name,
                "代码": stock.get("symbol", "-"),
                "最新价": trade,
                "涨跌幅": f"{pct:+.2f}%",
            })
        except (ValueError, TypeError):
            continue
        if len(result) >= limit:
            break
    return result


def get_top_losers(limit: int = 5) -> list[dict]:
    """获取跌幅前 N 个股（剔除 ST/退市股）"""
    try:
        stocks = _fetch_sina_json(page=1, num=100, sort="changepercent",
                                  asc=1, node="hs_a")
    except Exception as e:
        print(f"  [警告] 获取领跌股失败: {e}")
        return []

    result = []
    for stock in stocks:
        name = stock.get("name", "")
        if "ST" in name or "退" in name:
            continue
        try:
            pct = float(stock.get("changepercent", 0))
            trade = stock.get("trade", "-")
            result.append({
                "名称": name,
                "代码": stock.get("symbol", "-"),
                "最新价": trade,
                "涨跌幅": f"{pct:+.2f}%",
            })
        except (ValueError, TypeError):
            continue
        if len(result) >= limit:
            break
    return result


def get_hot_sectors(limit: int = 10) -> list[dict]:
    """
    获取热门行业板块（按涨幅排序）。
    通过新浪 hq.sinajs.cn 批量查询中证/深证行业指数。
    """
    if not SECTOR_CODES:
        return []

    codes = ",".join(SECTOR_CODES.values())
    url = SINA_JS_URL.format(codes=codes)

    try:
        resp = requests.get(url, headers=SINA_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.encoding = "gb2312"
        raw = _parse_sina_js(resp.text)
    except Exception as e:
        print(f"  [警告] 获取板块数据失败: {e}")
        return []

    # 建立 code → 板块名称 反向映射
    code_to_name = {v: k for k, v in SECTOR_CODES.items()}

    entries = []
    for code, fields in raw.items():
        name = code_to_name.get(code, code)
        if len(fields) < 10:
            continue
        try:
            price = float(fields[3])
            prev_close = float(fields[2])
            pct = (price - prev_close) / prev_close * 100 if prev_close != 0 else 0
            entries.append((name, pct))
        except (ValueError, IndexError):
            continue

    # 按涨幅降序排列，取前 N
    entries.sort(key=lambda x: x[1], reverse=True)

    return [
        {"板块": name, "涨跌幅": f"{pct:+.2f}%", "领涨股": "-"}
        for name, pct in entries[:limit]
    ]


def get_market_sentiment(up_count: int, down_count: int, index_data: dict) -> str:
    """
    根据涨跌比和指数走势简单评估市场情绪。
    返回：情绪描述字符串
    """
    if up_count + down_count > 0:
        ratio = up_count / (up_count + down_count)
    else:
        ratio = 0.5

    sh_pct_str = index_data.get("上证指数", {}).get("涨跌幅", "0%")
    try:
        sh_pct = float(sh_pct_str.replace("%", ""))
    except ValueError:
        sh_pct = 0

    if ratio > 0.7 and sh_pct > 0.5:
        return "极度乐观 🟢🟢"
    elif ratio > 0.55 and sh_pct > 0:
        return "偏暖 🟢"
    elif ratio < 0.3 and sh_pct < -0.5:
        return "极度悲观 🔴🔴"
    elif ratio < 0.45 and sh_pct < 0:
        return "偏冷 🔴"
    else:
        return "中性 ⚪"


# ============================================================
# 报告生成
# ============================================================

def generate_report(data_date: str = None) -> str:
    """
    生成完整的 Markdown 格式早报内容。
    参数 data_date: 报告日期 YYYY-MM-DD，默认今天。
    """
    if data_date is None:
        data_date = datetime.now().strftime("%Y-%m-%d")

    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 开始获取数据...")

    # ---- 逐模块获取数据 ----
    print("  获取大盘指数...")
    index_data = get_index_data()

    print("  获取涨跌家数...")
    overview = get_market_overview()
    up_c = overview["上涨"]
    down_c = overview["下跌"]
    flat_c = overview["平盘"]

    print("  获取热门板块...")
    hot_sectors = get_hot_sectors(limit=10)

    print("  获取领涨/领跌个股...")
    top_gainers = get_top_gainers(limit=5)
    top_losers = get_top_losers(limit=5)

    print("  分析市场情绪...")
    sentiment = get_market_sentiment(up_c, down_c, index_data)

    # ---- 拼装 Markdown ----
    lines = []
    lines.append("# 📊 A 股市场早报")
    lines.append(f"**报告日期：{data_date}**")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 一、大盘指数
    lines.append("## 一、大盘指数")
    lines.append("")
    lines.append("| 指数 | 收盘价 | 涨跌幅 | 成交额 |")
    lines.append("|------|--------|--------|--------|")
    for name, info in index_data.items():
        lines.append(
            f"| {name} | {info['收盘价']} | {info['涨跌幅']} | {info['成交额']} |"
        )
    lines.append("")

    # 二、市场概况
    lines.append("## 二、市场概况")
    lines.append("")
    lines.append(f"- **上涨家数**：{up_c} 家")
    lines.append(f"- **下跌家数**：{down_c} 家")
    lines.append(f"- **平盘家数**：{flat_c} 家")
    lines.append(f"- **两市成交额**：{overview['总成交额']}")
    lines.append("")

    # 三、热门板块
    lines.append("## 三、热门行业板块 TOP10")
    lines.append("")
    if hot_sectors:
        lines.append("| 排名 | 板块 | 涨跌幅 | 领涨股 |")
        lines.append("|------|------|--------|--------|")
        for i, sector in enumerate(hot_sectors, 1):
            lines.append(
                f"| {i} | {sector['板块']} | {sector['涨跌幅']} | {sector['领涨股']} |"
            )
    else:
        lines.append("> 暂无板块数据")
    lines.append("")

    # 四、领涨个股
    lines.append("## 四、领涨个股 TOP5")
    lines.append("")
    if top_gainers:
        lines.append("| 排名 | 名称 | 代码 | 最新价 | 涨跌幅 |")
        lines.append("|------|------|------|--------|--------|")
        for i, stock in enumerate(top_gainers, 1):
            lines.append(
                f"| {i} | {stock['名称']} | {stock['代码']} | {stock['最新价']} | {stock['涨跌幅']} |"
            )
    else:
        lines.append("> 暂无个股数据")
    lines.append("")

    # 五、领跌个股
    lines.append("## 五、领跌个股 TOP5")
    lines.append("")
    if top_losers:
        lines.append("| 排名 | 名称 | 代码 | 最新价 | 涨跌幅 |")
        lines.append("|------|------|------|--------|--------|")
        for i, stock in enumerate(top_losers, 1):
            lines.append(
                f"| {i} | {stock['名称']} | {stock['代码']} | {stock['最新价']} | {stock['涨跌幅']} |"
            )
    else:
        lines.append("> 暂无个股数据")
    lines.append("")

    # 六、市场情绪
    lines.append("## 六、市场情绪")
    lines.append("")
    lines.append(f"**当前情绪判断：{sentiment}**")
    lines.append("")
    lines.append("> 以上数据基于涨跌家数比与上证指数走势综合判断，仅供参考。")
    lines.append("")

    # 尾部
    lines.append("---")
    lines.append("*报告由程序自动生成，数据来源：新浪财经 (hq.sinajs.cn)*")
    lines.append(f"*生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}*")
    lines.append("")

    return "\n".join(lines)


def save_report(content: str, data_date: str):
    """将报告内容写入 Markdown 文件。"""
    filename = os.path.join(REPORT_DIR, f"A股早报_{data_date}.md")
    with open(filename, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"  报告已保存至: {filename}")


def daily_task():
    """每日定时执行的任务函数。"""
    today = datetime.now().strftime("%Y-%m-%d")

    weekday = datetime.now().weekday()
    is_weekend = weekday >= 5

    if is_weekend:
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 今天是周末，A 股休市，数据可能为前一交易日数据。")

    try:
        report = generate_report(data_date=today)
        save_report(report, today)
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 早报生成完成！")
    except Exception as e:
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [错误] 生成早报时出现异常: {e}")
        import traceback
        traceback.print_exc()


def main():
    """程序入口。"""
    print("=" * 60)
    print("  A 股早报自动生成程序")
    print(f"  数据来源：新浪财经免费接口")
    print(f"  定时时间：每天 {REPORT_HOUR}:00")
    print(f"  报告目录：{REPORT_DIR}")
    print("  按 Ctrl+C 退出")
    print("=" * 60)
    print()

    print(">>> 首次运行（检查数据源是否正常）...")
    daily_task()
    print()

    schedule.every().day.at(f"{REPORT_HOUR:02d}:00").do(daily_task)
    print(f">>> 已设置定时任务：每天 {REPORT_HOUR:02d}:00 自动生成早报")
    print(">>> 程序保持运行中，等待定时触发...")
    print()

    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()
