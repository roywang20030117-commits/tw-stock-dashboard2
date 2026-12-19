import requests
import os

# You must set this environment variable for Line Notify to work
LINE_NOTIFY_TOKEN = os.environ.get('LINE_NOTIFY_TOKEN', '')

def send_line_notify(message):
    """
    Sends a message to LINE Notify using the provided token.
    """
    if not LINE_NOTIFY_TOKEN:
        print("LINE_NOTIFY_TOKEN not set, skipping notification.")
        return False
        
    url = "https://notify-api.line.me/api/notify"
    headers = {
        "Authorization": f"Bearer {LINE_NOTIFY_TOKEN}"
    }
    data = {
        "message": message
    }
    
    response = requests.post(url, headers=headers, data=data)
    if response.status_code == 200:
        print("LINE Notify sent successfully.")
        return True
    else:
        print(f"Failed to send LINE Notify: {response.status_code} {response.text}")
        return False

def format_co_buy_report(date_str, rankings):
    """
    Formats the rankings list into a readable message.
    """
    if not rankings:
        return f"\n【台股籌碼戰情室】\n{date_str} 無三大法人合買個股（或資料尚未更新）。"
        
    msg = f"\n【台股籌碼戰情室 - 三大法人合買榜】\n📅 日期: {date_str}\n"
    msg += "================\n"
    
    for rank, stock in enumerate(rankings, 1):
        msg += f"🏅 No.{rank} {stock['stock_name']} ({stock['stock_id']})\n"
        msg += f"   外資: +{stock['foreign_buy']}張\n"
        msg += f"   投信: +{stock['trust_buy']}張\n"
        msg += f"   自營: +{stock['dealer_buy']}張\n"
        msg += f"   🔥 共計: {stock['total_buy']}張\n"
        msg += "----------------\n"
        
    msg += "👉 更多詳情請查看您的財經儀表板！"
    return msg

def send_daily_report(date_str, rankings):
    msg = format_co_buy_report(date_str, rankings)
    send_line_notify(msg)
