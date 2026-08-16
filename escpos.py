"""
ESC/POS 指令构造工具。

注意：这里用的是 FS & 进入中文模式 + GB18030 编码这一套目前比较通用的组合，
以及 GS V 1 半切、ESC d n 走纸这几个常见指令。如果你在 printing-infrastructure /
thermal-printer-proxy 里已经踩过坑、验证过某些指令跟你这台 SPRT POS891/892
不兼容（比如切纸指令、GB18030 selector 之类），直接把下面标了 # 可能需要按你
的打印机调整 的几行换成你已验证过的字节序列即可，其余逻辑不用动。
"""
import socket

ESC = b"\x1b"
GS = b"\x1d"
FS = b"\x1c"

INIT = ESC + b"@"
CHINESE_MODE_ON = FS + b"&"          # 可能需要按你的打印机调整
ALIGN_LEFT = ESC + b"a" + b"\x00"
ALIGN_CENTER = ESC + b"a" + b"\x01"
BOLD_ON = ESC + b"E" + b"\x01"
BOLD_OFF = ESC + b"E" + b"\x00"
FONT_DOUBLE = GS + b"!" + b"\x11"    # 宽高各放大一倍
FONT_NORMAL = GS + b"!" + b"\x00"
CUT_PARTIAL = GS + b"V" + b"\x01"    # 可能需要按你的打印机调整（部分机型用 GS V 66 0）


def feed(n):
    return ESC + b"d" + bytes([n])


def text(s):
    return s.encode("gb18030", errors="replace")


def build_alert_ticket(items, dt_str, title="水电燃气充值提醒"):
    """
    items: [{room_name, type_name, unit, est_current, alert_threshold, days_left}, ...]
    """
    buf = bytearray()
    buf += INIT
    buf += CHINESE_MODE_ON
    buf += ALIGN_CENTER
    buf += FONT_DOUBLE + BOLD_ON
    buf += text(title + "\n")
    buf += FONT_NORMAL + BOLD_OFF
    buf += text("-" * 24 + "\n")
    buf += ALIGN_LEFT

    for it in items:
        buf += BOLD_ON
        buf += text(f"{it['room_name']} {it['type_name']}\n")
        buf += BOLD_OFF
        buf += text(f"  当前余量: {it['est_current']}{it['unit']}\n")
        if it.get("alert_threshold") is not None:
            buf += text(f"  提醒阈值: {it['alert_threshold']}{it['unit']}\n")
        if it.get("days_left") is not None:
            buf += text(f"  预计可用: {it['days_left']} 天\n")
        buf += text("-" * 24 + "\n")

    buf += text(f"打印时间: {dt_str}\n")
    buf += feed(3)
    buf += CUT_PARTIAL
    return bytes(buf)


def send_to_printer(data, ip, port, timeout=5):
    with socket.create_connection((ip, port), timeout=timeout) as s:
        s.sendall(data)
