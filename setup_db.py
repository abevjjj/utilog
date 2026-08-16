#!/usr/bin/env python3
"""
全新部署用的交互式建库脚本。

跟 migrate_water_power.sql 是两条不同的路：
  - 你有旧的 water_power 表、要保留历史数据迁移过来 -> 用 migrate_water_power.sql
  - 全新环境、没有旧数据，只想把 5 张 ut_ 表建出来 -> 用这个脚本（本文件）

用法：
    python3 setup_db.py

需要先装好 pymysql：
    pip install pymysql --break-system-packages

脚本会依次问：
  1. 数据库连接信息（host/port/user/password）
  2. 是在【现有数据库】里建表，还是【新建一个数据库】（可以自己起名）
  3. 打印机 IP/端口、每日提醒检查时间（写进 ut_system_config，回车用默认值）
  4. 要不要现在就加几个房间进去（可以跳过，之后去 /settings 页面加）

跑完会打印一段可以直接复制去 export 的环境变量，用来启动 app.py。
"""
import getpass
import sys

try:
    import pymysql
except ImportError:
    print("缺少 pymysql，请先运行: pip install pymysql --break-system-packages")
    sys.exit(1)


def ask(prompt_text, default=None):
    suffix = f"（默认: {default}）" if default is not None else ""
    val = input(f"{prompt_text}{suffix}: ").strip()
    return val if val else default


def ask_choice(prompt_text, options):
    print(prompt_text)
    for i, opt in enumerate(options, 1):
        print(f"  {i}) {opt}")
    while True:
        raw = input(f"请输入 1-{len(options)}: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw)
        print("输入无效，再来一次。")


def ask_yes_no(prompt_text, default_yes=True):
    hint = "Y/n" if default_yes else "y/N"
    raw = input(f"{prompt_text} ({hint}): ").strip().lower()
    if not raw:
        return default_yes
    return raw in ("y", "yes")


SCHEMA_SQL = [
    """
    CREATE TABLE IF NOT EXISTS ut_rooms (
        id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
        code        VARCHAR(20)  NOT NULL,
        name        VARCHAR(50)  DEFAULT NULL,
        sort_order  INT          NOT NULL DEFAULT 0,
        active      TINYINT(1)   NOT NULL DEFAULT 1,
        created_at  DATETIME     DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY uq_rooms_code (code)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS ut_meter_types (
        id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
        code        VARCHAR(10)  NOT NULL,
        name        VARCHAR(20)  NOT NULL,
        unit        VARCHAR(10)  NOT NULL,
        decimals    TINYINT      NOT NULL DEFAULT 0,
        sort_order  INT          NOT NULL DEFAULT 0,
        active      TINYINT(1)   NOT NULL DEFAULT 1,
        PRIMARY KEY (id),
        UNIQUE KEY uq_meter_types_code (code)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS ut_room_meter_configs (
        id               INT UNSIGNED NOT NULL AUTO_INCREMENT,
        room_id          INT UNSIGNED NOT NULL,
        meter_type_id    INT UNSIGNED NOT NULL,
        alert_threshold  FLOAT        DEFAULT NULL,
        unit_price       FLOAT        DEFAULT NULL,
        active           TINYINT(1)   NOT NULL DEFAULT 1,
        PRIMARY KEY (id),
        UNIQUE KEY uq_room_meter (room_id, meter_type_id),
        CONSTRAINT fk_rmc_room FOREIGN KEY (room_id) REFERENCES ut_rooms(id),
        CONSTRAINT fk_rmc_type FOREIGN KEY (meter_type_id) REFERENCES ut_meter_types(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS ut_readings (
        id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
        room_id        INT UNSIGNED NOT NULL,
        meter_type_id  INT UNSIGNED NOT NULL,
        record_date    DATE         NOT NULL,
        remain         FLOAT        NOT NULL,
        recharge       FLOAT        NOT NULL DEFAULT 0,
        remark         TEXT,
        created_at     DATETIME     DEFAULT CURRENT_TIMESTAMP,
        updated_at     DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY uq_readings_room_type_date (room_id, meter_type_id, record_date),
        KEY idx_readings_lookup (room_id, meter_type_id, record_date),
        CONSTRAINT fk_readings_room FOREIGN KEY (room_id) REFERENCES ut_rooms(id),
        CONSTRAINT fk_readings_type FOREIGN KEY (meter_type_id) REFERENCES ut_meter_types(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS ut_system_config (
        `key`       VARCHAR(50) NOT NULL,
        `value`     TEXT,
        updated_at  DATETIME    DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (`key`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS ut_alert_log (
        id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
        room_id        INT UNSIGNED NOT NULL,
        meter_type_id  INT UNSIGNED NOT NULL,
        alert_date     DATE         NOT NULL,
        created_at     DATETIME     DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY uq_alert (room_id, meter_type_id, alert_date)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]


def run_sql(cur, sql, params=None):
    cur.execute(sql, params or ())


def main():
    print("=" * 50)
    print("水电燃气管理系统 - 全新部署建库脚本")
    print("=" * 50)
    print("（如果你是要从旧的 water_power 表迁移历史数据，")
    print(" 请改用 migrate_water_power.sql，不要用这个脚本）\n")

    host = ask("数据库主机", "127.0.0.1")
    port = int(ask("端口", "3306"))
    user = ask("用户名", "root")
    password = getpass.getpass("密码（不回显，直接输入后回车）: ")

    choice = ask_choice(
        "\n要把表建在哪？",
        ["在现有数据库里创建表", "新建一个数据库（自己起名）"],
    )

    try:
        if choice == 2:
            db_name = ask("新数据库名称", "ysy")
            conn = pymysql.connect(host=host, port=port, user=user, password=password, charset="utf8mb4")
            with conn.cursor() as cur:
                run_sql(cur, f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                             f"CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci")
            conn.select_db(db_name)
            print(f"数据库 `{db_name}` 已就绪。")
        else:
            db_name = ask("现有数据库名称", "ysy")
            conn = pymysql.connect(host=host, port=port, user=user, password=password,
                                    database=db_name, charset="utf8mb4")
            print(f"已连接到现有数据库 `{db_name}`。")
    except pymysql.err.OperationalError as e:
        print(f"\n连接/创建数据库失败：{e}")
        sys.exit(1)

    conn.autocommit(True)

    # 建表
    with conn.cursor() as cur:
        for sql in SCHEMA_SQL:
            run_sql(cur, sql)
    print("5 张 ut_ 表（含 ut_alert_log）已建好，已存在的表不受影响（IF NOT EXISTS）。")

    # 默认类型
    with conn.cursor() as cur:
        run_sql(cur, """
            INSERT INTO ut_meter_types (code, name, unit, decimals, sort_order) VALUES
                ('power', '电', '度', 0, 1),
                ('water', '水', '立方米', 0, 2),
                ('gas',   '燃气', '立方米', 2, 3)
            ON DUPLICATE KEY UPDATE name = VALUES(name)
        """)
    print("默认类型（电/水/燃气）已写入。")

    # 系统配置
    print("\n--- 系统配置（回车用默认值，之后也可以在 /settings 页面里改）---")
    printer_ip = ask("打印机 IP", "192.168.1.234")
    printer_port = ask("打印机端口", "9100")
    alert_time = ask("每日提醒检查时间", "08:00")

    with conn.cursor() as cur:
        for k, v in [
            ("printer_ip", printer_ip),
            ("printer_port", printer_port),
            ("alert_check_time", alert_time),
            ("default_alert_threshold_power", "300"),
            ("default_alert_threshold_water", "20"),
            ("default_alert_threshold_gas", "30"),
        ]:
            run_sql(
                cur,
                "INSERT INTO ut_system_config (`key`,`value`) VALUES (%s,%s) "
                "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)",
                (k, v),
            )
    print("系统配置已写入。")

    # 可选：现在就加房间
    print("\n--- 添加房间（可跳过，之后去 /settings 页面加）---")
    if ask_yes_no("现在要添加房间吗？"):
        with conn.cursor() as cur:
            run_sql(cur, "SELECT id FROM ut_meter_types WHERE active=1")
            type_ids = [row[0] for row in cur.fetchall()]

        sort_order = 0
        while True:
            code = ask("房间代码（直接回车结束添加）", "")
            if not code:
                break
            name = ask("显示名称", code)
            with conn.cursor() as cur:
                run_sql(
                    cur,
                    "INSERT INTO ut_rooms (code, name, sort_order, active) VALUES (%s,%s,%s,1) "
                    "ON DUPLICATE KEY UPDATE name=VALUES(name)",
                    (code, name, sort_order),
                )
                run_sql(cur, "SELECT id FROM ut_rooms WHERE code=%s", (code,))
                room_id = cur.fetchone()[0]
                for type_id in type_ids:
                    run_sql(
                        cur,
                        "INSERT IGNORE INTO ut_room_meter_configs (room_id, meter_type_id) VALUES (%s,%s)",
                        (room_id, type_id),
                    )
            print(f"  已添加房间：{name}（{code}），已为它配好水/电/燃气三个类型的配置项")
            sort_order += 1

    conn.close()

    print("\n" + "=" * 50)
    print("建库完成。启动 app.py 前先设置好这几个环境变量：")
    print("=" * 50)
    print(f"""
export WPG_DB_HOST={host}
export WPG_DB_PORT={port}
export WPG_DB_USER={user}
export WPG_DB_PASSWORD=你刚才输入的密码   # 出于安全考虑没有打印出来，自己填
export WPG_DB_NAME={db_name}
""")
    print("然后：pip install -r requirements.txt && python3 app.py")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已取消。")
        sys.exit(1)
