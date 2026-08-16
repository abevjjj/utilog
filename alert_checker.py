#!/usr/bin/env python3
"""
定时阈值检查 + 打印提醒。

不常驻，靠 crontab 或 systemd timer 按 ut_system_config.alert_check_time
设定的时间点触发一次，逻辑：
  1. 复用 services.get_dashboard_data() 算出每个房间/类型的预计当前余量
  2. 余量 <= 阈值 的项，如果今天还没提醒过，就打印一张提醒小票
  3. 打印成功后记一条 ut_alert_log，同一天同一房间同一类型不会重复打印

部署方式（和现有打印服务一致，用 systemd 或 crontab 二选一）：

  crontab -e 加一行（假设 alert_check_time 设的是 08:00）：
    0 8 * * * cd /path/to/wpg_app && WPG_DB_HOST=127.0.0.1 WPG_DB_USER=root \
      WPG_DB_PASSWORD=xxx WPG_DB_NAME=ysy /usr/bin/python3 alert_checker.py >> /var/log/wpg_alert.log 2>&1

  或者写个 systemd service + timer，OnCalendar 设成对应时间点，
  ExecStart 指向这个脚本，环境变量放 EnvironmentFile。

手动测试：直接在项目目录下跑
  python3 alert_checker.py
不管当前是不是设定的提醒时间点，只要有余量低于阈值且今天没打过，就会打印。
"""
import sys
from datetime import date, datetime

from db import query, execute, get_config
import services as svc
import escpos


def ensure_alert_log_table():
    execute(
        """
        CREATE TABLE IF NOT EXISTS ut_alert_log (
            id INT UNSIGNED NOT NULL AUTO_INCREMENT,
            room_id INT UNSIGNED NOT NULL,
            meter_type_id INT UNSIGNED NOT NULL,
            alert_date DATE NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (id),
            UNIQUE KEY uq_alert (room_id, meter_type_id, alert_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """
    )


def already_alerted_today(room_id, type_id, today):
    row = query(
        "SELECT id FROM ut_alert_log WHERE room_id=%s AND meter_type_id=%s AND alert_date=%s",
        (room_id, type_id, today), fetch_one=True,
    )
    return row is not None


def mark_alerted(room_id, type_id, today):
    execute(
        "INSERT IGNORE INTO ut_alert_log (room_id, meter_type_id, alert_date) VALUES (%s,%s,%s)",
        (room_id, type_id, today),
    )


def main():
    ensure_alert_log_table()
    today = date.today()

    items = svc.get_dashboard_data()
    low_items = [it for it in items if it.get("has_data") and it.get("is_low")]
    to_print = [
        it for it in low_items
        if not already_alerted_today(it["room_id"], it["meter_type_id"], today)
    ]

    if not to_print:
        print(f"[{datetime.now()}] 低余量项 {len(low_items)} 个，今天已全部提醒过或没有需要提醒的，跳过打印")
        return

    printer_ip = get_config("printer_ip", "192.168.1.234")
    printer_port = int(get_config("printer_port", "9100"))

    ticket_items = [
        dict(
            room_name=it.get("room_name") or it["room_code"],
            type_name=it["type_name"],
            unit=it["type_unit"],
            est_current=it["est_current"],
            alert_threshold=it["alert_threshold"],
            days_left=it.get("days_left"),
        )
        for it in to_print
    ]
    data = escpos.build_alert_ticket(
        ticket_items, dt_str=datetime.now().strftime("%Y-%m-%d %H:%M")
    )

    try:
        escpos.send_to_printer(data, printer_ip, printer_port)
    except Exception as e:
        print(f"[{datetime.now()}] 打印失败: {e}", file=sys.stderr)
        sys.exit(1)

    names = [f"{it['room_name']}{it['type_name']}" for it in to_print]
    print(f"[{datetime.now()}] 已打印提醒：{', '.join(names)}")
    for it in to_print:
        mark_alerted(it["room_id"], it["meter_type_id"], today)


if __name__ == "__main__":
    main()
