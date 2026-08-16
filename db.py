import os
import pymysql
import pymysql.cursors

# 数据库连接信息通过环境变量配置，不写死在代码里
DB_CONFIG = dict(
    host=os.environ.get("WPG_DB_HOST", "127.0.0.1"),
    port=int(os.environ.get("WPG_DB_PORT", "3306")),
    user=os.environ.get("WPG_DB_USER", "root"),
    password=os.environ.get("WPG_DB_PASSWORD", ""),
    database=os.environ.get("WPG_DB_NAME", "ysy"),
    charset="utf8mb4",
    cursorclass=pymysql.cursors.DictCursor,
    autocommit=True,
)


def get_conn():
    """获取一个新的数据库连接。每次请求用完即关，避免长连接占用。"""
    return pymysql.connect(**DB_CONFIG)


def query(sql, params=None, fetch_one=False):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.fetchone() if fetch_one else cur.fetchall()
    finally:
        conn.close()


def execute(sql, params=None):
    """执行 INSERT/UPDATE/DELETE，返回受影响行数和 lastrowid。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.rowcount, cur.lastrowid
    finally:
        conn.close()


def get_config(key, default=None):
    row = query("SELECT `value` FROM ut_system_config WHERE `key`=%s", (key,), fetch_one=True)
    return row["value"] if row else default


def set_config(key, value):
    execute(
        "INSERT INTO ut_system_config (`key`,`value`) VALUES (%s,%s) "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)",
        (key, value),
    )
