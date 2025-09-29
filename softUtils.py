import requests
import time
import json
import logging
from datetime import datetime

# ===================== 日志配置 =====================
logging.basicConfig(filename='stock_monitor.log', level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')

# ===================== 判断是否为交易时间 =====================
def is_market_open():
    """判断当前是否在 A 股开盘时间（周一到周五的 9:30-11:30, 13:00-15:00）"""
    now = datetime.now()
    # 周六日直接返回 False
    if now.weekday() >= 5:
        return False

    current = now.hour * 100 + now.minute  # 例如 9:45 → 945
    # 上午 9:30–11:30，下午 13:00–15:00
    if (930 <= current <= 1130) or (1300 <= current <= 1500):
        return True
    return False

# ===================== PushPlus 推送函数 =====================
def send_pushplus(msg, token):
    url = "http://www.pushplus.plus/send"
    data = {
        "token": token,
        "title": "配对交易阈值差",
        "content": msg,
        "template": "html"
    }
    try:
        r = requests.post(url, json=data, timeout=5)
        print("PushPlus 返回:", r.status_code, r.text)
        if r.status_code != 200 or json.loads(r.text).get("code") != 200:
            logging.error(f"PushPlus 推送失败: {r.text}")
    except Exception as e:
        logging.error(f"PushPlus 推送异常: {e}")

# ===================== 获取股价及涨跌幅 =====================
def get_today_change_vs_prev_close(code):
    market = "sh" if code.startswith("6") else "sz"
    url = f"http://qt.gtimg.cn/q={market}{code}"
    try:
        r = requests.get(url, timeout=5).text
        fields = r.split('~')
        if len(fields) >= 5:
            latest_price = float(fields[3])
            prev_close = float(fields[4])
            name = fields[1]
            if prev_close != 0:
                change = (latest_price - prev_close) / prev_close
                return change, latest_price, name
    except Exception as e:
        logging.error(f"获取 {code} 涨跌幅和价格失败: {e}")
    return None, None, None

# ===================== HTML 推送消息格式 =====================
def format_push_message(stockA, stockB, priceA, priceB, nameA, nameB, changeA, changeB, spread, threshold, img_url=""):
    colorA = "red" if changeA > 0 else "green"
    colorB = "red" if changeB > 0 else "green"
    colorSpread = "red" if abs(spread) >= threshold else "black"
    img_html = f'<div style="text-align:center;"><img src="{img_url}" alt="提醒图" style="width:120px;height:auto;margin-bottom:10px;"></div>' if img_url else ""

    msg = f"""
    <div style="font-family:微软雅黑, Arial; line-height:1.5; background:#fefefe; padding:15px; border:1px solid #ddd; border-radius:10px;">
        {img_html}
        <h2 style="color:#333; text-align:center;">⚠️ 股票涨跌幅差提醒</h2>
        <table style="width:100%; border-collapse: collapse; margin-top:10px;">
            <tr>
                <th style="text-align:left; padding:5px;">股票</th>
                <th style="text-align:left; padding:5px;">公司</th>
                <th style="text-align:left; padding:5px;">最新价</th>
                <th style="text-align:left; padding:5px;">今日涨幅</th>
            </tr>
            <tr style="border-top:1px solid #ccc;">
                <td style="padding:5px;"><b>{stockA}</b></td>
                <td style="padding:5px; color:#555;">{nameA}</td>
                <td style="padding:5px;"><b>{priceA:.2f}</b></td>
                <td style="padding:5px; color:{colorA};">{changeA:.2%}</td>
            </tr>
            <tr style="border-top:1px solid #ccc;">
                <td style="padding:5px;"><b>{stockB}</b></td>
                <td style="padding:5px; color:#555;">{nameB}</td>
                <td style="padding:5px;"><b>{priceB:.2f}</b></td>
                <td style="padding:5px; color:{colorB};">{changeB:.2%}</td>
            </tr>
        </table>
        <div style="margin-top:10px; font-size:16px;">
            <b>差值:</b> <span style="color:{colorSpread}; font-size:18px;">{spread:.2%}</span> （阈值: {threshold:.2%}）
        </div>
        <div style="margin-top:10px; font-size:12px; color:#999;">
            更新时间: {time.strftime("%Y-%m-%d %H:%M:%S")}
        </div>
    </div>
    """
    return msg

# ===================== 读取配置文件 =====================
def load_config(file_path="config.json"):
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logging.error(f"读取配置文件失败: {e}")
        return None

# ===================== 批量监控 =====================
def monitor_stock_pairs(pairs, token, threshold=0.02, interval=60, img_url="", cooldown=1800):
    logging.info(f"开始批量监控 {len(pairs)} 对股票，每 {interval} 秒检查一次，冷却时间 {cooldown} 秒")
    last_alert_time = {}

    while True:
        try:
            if not is_market_open():
                print(f"[{time.strftime('%H:%M:%S')}] 非交易时间，跳过检查")
                time.sleep(interval)
                continue

            for stockA, stockB in pairs:
                changeA, priceA, nameA = get_today_change_vs_prev_close(stockA)
                changeB, priceB, nameB = get_today_change_vs_prev_close(stockB)

                if changeA is None or changeB is None:
                    continue

                spread = changeA - changeB
                logging.info(f"{stockA}({priceA:.2f}, {changeA:.2%}) vs {stockB}({priceB:.2f}, {changeB:.2%}), 差值: {spread:.2%}")
                print(f"[{time.strftime('%H:%M:%S')}] {stockA}({priceA:.2f}, {changeA:.2%}) vs {stockB}({priceB:.2f}, {changeB:.2%}), 差值: {spread:.2%}")

                if abs(spread) >= threshold:
                    pair_key = f"{stockA}-{stockB}"
                    now = time.time()
                    last_time = last_alert_time.get(pair_key, 0)

                    if now - last_time >= cooldown:
                        alert_msg = format_push_message(
                            stockA, stockB, priceA, priceB, nameA, nameB,
                            changeA, changeB, spread, threshold, img_url
                        )
                        send_pushplus(alert_msg, token)
                        last_alert_time[pair_key] = now
                    else:
                        logging.info(f"{pair_key} 已提醒过，冷却中，剩余 {int(cooldown - (now - last_time))} 秒")

            time.sleep(interval)
        except KeyboardInterrupt:
            logging.info("监控结束")
            print("监控结束")
            break
        except Exception as e:
            logging.error(f"监控异常: {e}")
            time.sleep(interval)

# ===================== 主函数 =====================
if __name__ == "__main__":
    config = load_config("config.json")
    if not config:
        print("读取配置失败，请检查 config.json")
        exit(1)

    stock_pairs = config.get("stock_pairs", [])
    threshold = config.get("threshold", 0.02)
    interval = config.get("interval", 60)
    pushplus_token = config.get("pushplus_token", "")
    img_url = config.get("img_url", "")
    cooldown = config.get("cooldown", 1800)  # 默认 30 分钟

    if not stock_pairs or not pushplus_token:
        print("请在 config.json 中配置 stock_pairs 和 pushplus_token")
        exit(1)

    monitor_stock_pairs(stock_pairs, pushplus_token, threshold, interval, img_url, cooldown)
