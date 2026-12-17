from datetime import date, timedelta
from db import query, execute


def get_rooms():
    return query("SELECT * FROM ut_rooms WHERE active=1 ORDER BY sort_order, code")


def get_types():
    return query("SELECT * FROM ut_meter_types WHERE active=1 ORDER BY sort_order")


def get_reading(room_id, type_id, record_date):
    return query(
        "SELECT * FROM ut_readings WHERE room_id=%s AND meter_type_id=%s AND record_date=%s",
        (room_id, type_id, record_date), fetch_one=True,
    )


def save_reading(room_id, type_id, record_date, remain, recharge, remark):
    execute(
        """
        INSERT INTO ut_readings (room_id, meter_type_id, record_date, remain, recharge, remark)
        VALUES (%s,%s,%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE remain=VALUES(remain), recharge=VALUES(recharge), remark=VALUES(remark)
        """,
        (room_id, type_id, record_date, remain, recharge, remark or ""),
    )


def compute_daily_rate(room_id, type_id, window_days=30):
    """
    用最近 window_days 天内相邻两次记录的差值算日均用量。
    两次记录之间的用量 = (上一次余量 + 上一次充值) - 这一次余量
    （因为 remain 记的是"充值前"的读数，充值后的真实余量是 remain+recharge）
    异常段（用量为负，说明中间漏录了充值）会被跳过，不计入平均。
    """
    rows = query(
        "SELECT record_date, remain, recharge FROM ut_readings "
        "WHERE room_id=%s AND meter_type_id=%s ORDER BY record_date ASC",
        (room_id, type_id),
    )
    if len(rows) < 2:
        return None
    cutoff = rows[-1]["record_date"] - timedelta(days=window_days)
    total_usage, total_days = 0.0, 0
    for prev, curr in zip(rows, rows[1:]):
        if curr["record_date"] < cutoff:
            continue
        days = (curr["record_date"] - prev["record_date"]).days
        if days <= 0:
            continue
        effective_prev = float(prev["remain"]) + float(prev["recharge"] or 0)
        usage = effective_prev - float(curr["remain"])
        if usage < 0:
            continue  # 数据异常段，跳过
        total_usage += usage
        total_days += days
    return (total_usage / total_days) if total_days > 0 else None


def get_rooms_admin():
    return query("SELECT * FROM ut_rooms ORDER BY sort_order, code")


def upsert_room(room_id, code, name, sort_order, active):
    if room_id:
        execute(
            "UPDATE ut_rooms SET code=%s, name=%s, sort_order=%s, active=%s WHERE id=%s",
            (code, name, sort_order, active, room_id),
        )
        return room_id
    _, new_id = execute(
        "INSERT INTO ut_rooms (code, name, sort_order, active) VALUES (%s,%s,%s,%s)",
        (code, name, sort_order, active),
    )
    # 新建房间时，自动给它配上所有启用中的类型（没有阈值/单价，之后在配置页里补）
    types = query("SELECT id FROM ut_meter_types WHERE active=1")
    for t in types:
        execute(
            "INSERT IGNORE INTO ut_room_meter_configs (room_id, meter_type_id) VALUES (%s,%s)",
            (new_id, t["id"]),
        )
    return new_id


def get_meter_types_admin():
    return query("SELECT * FROM ut_meter_types ORDER BY sort_order")


def update_meter_type(type_id, name, unit):
    execute("UPDATE ut_meter_types SET name=%s, unit=%s WHERE id=%s", (name, unit, type_id))


def get_room_type_configs_admin():
    return query(
        """
        SELECT rmc.id, rmc.room_id, rmc.meter_type_id, rmc.alert_threshold, rmc.unit_price, rmc.active,
               r.code AS room_code, r.name AS room_name,
               mt.code AS type_code, mt.name AS type_name, mt.unit AS type_unit
        FROM ut_room_meter_configs rmc
        JOIN ut_rooms r ON r.id = rmc.room_id
        JOIN ut_meter_types mt ON mt.id = rmc.meter_type_id
        ORDER BY r.sort_order, mt.sort_order
        """
    )


def update_room_type_config(config_id, alert_threshold, unit_price, active):
    execute(
        "UPDATE ut_room_meter_configs SET alert_threshold=%s, unit_price=%s, active=%s WHERE id=%s",
        (alert_threshold, unit_price, active, config_id),
    )


def get_system_config_all():
    rows = query("SELECT `key`,`value` FROM ut_system_config")
    return {r["key"]: r["value"] for r in rows}


def update_system_config_bulk(updates):
    for k, v in updates.items():
        execute(
            "INSERT INTO ut_system_config (`key`,`value`) VALUES (%s,%s) "
            "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)",
            (k, v),
        )


def search_readings(start_date, end_date, room_id=None, type_id=None,
                    reading_only=False, limit=50, offset=0):
    """
    录入数据查询。room_id/type_id 为空表示不筛选；
    reading_only=True 只看纯抄表（充值量为0），否则抄表和充值记录都包含。
    返回 (rows, total)。
    """
    where = ["rd.record_date >= %s", "rd.record_date <= %s"]
    params = [start_date, end_date]
    if room_id:
        where.append("rd.room_id = %s")
        params.append(room_id)
    if type_id:
        where.append("rd.meter_type_id = %s")
        params.append(type_id)
    if reading_only:
        where.append("(rd.recharge IS NULL OR rd.recharge = 0)")
    where_sql = " AND ".join(where)

    total = query(
        f"SELECT COUNT(*) AS n FROM ut_readings rd WHERE {where_sql}", params, fetch_one=True
    )["n"]
    rows = query(
        f"""
        SELECT rd.id, rd.record_date, rd.remain, rd.recharge, rd.remark,
               r.code AS room_code, r.name AS room_name,
               mt.code AS type_code, mt.name AS type_name, mt.unit AS type_unit
        FROM ut_readings rd
        JOIN ut_rooms r ON r.id = rd.room_id
        JOIN ut_meter_types mt ON mt.id = rd.meter_type_id
        WHERE {where_sql}
        ORDER BY rd.record_date DESC, r.sort_order, r.code, mt.sort_order
        LIMIT %s OFFSET %s
        """,
        params + [limit, offset],
    )
    return rows, total


def get_readings_in_range(room_id, type_id, start_date=None, end_date=None):
    sql = "SELECT record_date, remain, recharge FROM ut_readings WHERE room_id=%s AND meter_type_id=%s"
    params = [room_id, type_id]
    if start_date:
        sql += " AND record_date>=%s"
        params.append(start_date)
    if end_date:
        sql += " AND record_date<=%s"
        params.append(end_date)
    sql += " ORDER BY record_date ASC"
    return query(sql, params)


def compute_usage_summary(room_id, type_id, start_date=None, end_date=None):
    """
    给定房间+类型+日期区间，算这段时间内的总用量/日均用量。
    区间内如果有多条记录，会把每相邻两条之间的用量累加起来一起算平均
    （而不是只看首尾两条），这样中途如果有充值也能正确处理。
    用量为负的异常段（说明漏录了充值）会跳过，并计入 skipped_segments 告知用户。
    """
    rows = get_readings_in_range(room_id, type_id, start_date, end_date)
    if len(rows) < 2:
        return None
    total_usage, total_days, skipped = 0.0, 0, 0
    for prev, curr in zip(rows, rows[1:]):
        days = (curr["record_date"] - prev["record_date"]).days
        if days <= 0:
            continue
        effective_prev = float(prev["remain"]) + float(prev["recharge"] or 0)
        usage = effective_prev - float(curr["remain"])
        if usage < 0:
            skipped += 1
            continue
        total_usage += usage
        total_days += days
    if total_days == 0:
        return None
    return dict(
        total_usage=round(total_usage, 2),
        total_days=total_days,
        daily_avg=round(total_usage / total_days, 3),
        record_count=len(rows),
        skipped_segments=skipped,
        first_date=rows[0]["record_date"],
        last_date=rows[-1]["record_date"],
    )


def get_recharge_room_defaults(type_id):
    """
    充值计算模块用：某个类型下所有启用房间的默认"当前余量"和"日均用量"，
    当前余量取最新一次读数的有效余量（remain+recharge），日均用量取近30天算法。
    """
    combos = query(
        """
        SELECT rmc.room_id, r.code AS room_code, r.name AS room_name
        FROM ut_room_meter_configs rmc
        JOIN ut_rooms r ON r.id = rmc.room_id
        WHERE rmc.meter_type_id=%s AND rmc.active=1 AND r.active=1
        ORDER BY r.sort_order, r.code
        """,
        (type_id,),
    )
    result = []
    for c in combos:
        latest = query(
            "SELECT remain, recharge FROM ut_readings WHERE room_id=%s AND meter_type_id=%s "
            "ORDER BY record_date DESC LIMIT 1",
            (c["room_id"], type_id), fetch_one=True,
        )
        current_remain = float(latest["remain"]) + float(latest["recharge"] or 0) if latest else 0.0
        rate = compute_daily_rate(c["room_id"], type_id) or 0.0
        result.append(dict(
            room_id=c["room_id"], room_code=c["room_code"], room_name=c["room_name"] or c["room_code"],
            current_remain=round(current_remain, 2), daily_rate=round(rate, 3),
        ))
    return result


def calculate_recharge(rooms, total_amount):
    """
    rooms: [{room_id, room_name, current_remain, daily_rate}, ...]
    total_amount: 本次要充值的总量

    目标：给每个房间分配充值量 x_i，使 (current_remain_i + x_i) / daily_rate_i 相等（同时用尽）。
    若某房间算出来 x_i < 0（该房间余量已经比"共同用尽天数"还富余，不需要分这次的钱），
    就把它从分配池里剔除（充入0），用剩下的房间和全部预算重新求解（迭代到没有负数为止）。

    返回：(allocations: {room_id: x_i}, days: 共同可用天数 或 None表示无法计算)
    """
    active = [dict(r) for r in rooms if r.get("daily_rate") and r["daily_rate"] > 0]
    excluded_ids = [r["room_id"] for r in rooms if not r.get("daily_rate") or r["daily_rate"] <= 0]
    allocations = {rid: 0.0 for rid in excluded_ids}

    if not active:
        return allocations, None

    while active:
        sum_remain = sum(r["current_remain"] for r in active)
        sum_rate = sum(r["daily_rate"] for r in active)
        if sum_rate <= 0:
            for r in active:
                allocations[r["room_id"]] = 0.0
            return allocations, None

        days = (total_amount + sum_remain) / sum_rate
        xs = {r["room_id"]: days * r["daily_rate"] - r["current_remain"] for r in active}
        negatives = [r for r in active if xs[r["room_id"]] < -1e-6]

        if not negatives:
            for r in active:
                allocations[r["room_id"]] = round(xs[r["room_id"]], 2)
            return allocations, round(days, 2)

        for r in negatives:
            allocations[r["room_id"]] = 0.0
        active = [r for r in active if r["room_id"] not in {x["room_id"] for x in negatives}]

    return allocations, None


def get_dashboard_data():
    combos = query(
        """
        SELECT rmc.room_id, rmc.meter_type_id, rmc.alert_threshold, rmc.unit_price,
               r.code AS room_code, r.name AS room_name,
               mt.code AS type_code, mt.name AS type_name, mt.unit AS type_unit
        FROM ut_room_meter_configs rmc
        JOIN ut_rooms r ON r.id = rmc.room_id
        JOIN ut_meter_types mt ON mt.id = rmc.meter_type_id
        WHERE rmc.active=1 AND r.active=1 AND mt.active=1
        ORDER BY r.sort_order, mt.sort_order
        """
    )
    today = date.today()
    result = []
    for c in combos:
        item = dict(c)
        latest = query(
            "SELECT record_date, remain, recharge FROM ut_readings "
            "WHERE room_id=%s AND meter_type_id=%s ORDER BY record_date DESC LIMIT 1",
            (c["room_id"], c["meter_type_id"]), fetch_one=True,
        )
        if not latest:
            item.update(has_data=False)
            result.append(item)
            continue

        rate = compute_daily_rate(c["room_id"], c["meter_type_id"])
        days_since = (today - latest["record_date"]).days
        effective_latest = float(latest["remain"]) + float(latest["recharge"] or 0)

        if rate and rate > 0:
            est_current = max(effective_latest - rate * days_since, 0)
            days_left = est_current / rate
            exhaust_date = today + timedelta(days=days_left)
        else:
            est_current = effective_latest
            days_left = None
            exhaust_date = None

        item.update(
            has_data=True,
            last_date=latest["record_date"],
            last_remain=latest["remain"],
            last_recharge=latest["recharge"],
            daily_rate=round(rate, 2) if rate else None,
            est_current=round(est_current, 1),
            days_left=round(days_left, 1) if days_left is not None else None,
            exhaust_date=exhaust_date,
            is_low=bool(
                c["alert_threshold"] is not None and est_current <= float(c["alert_threshold"])
            ),
        )
        result.append(item)
    return result
