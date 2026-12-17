from datetime import date, datetime, timedelta
from flask import Flask, render_template, request, jsonify

import services as svc

app = Flask(__name__)


@app.route("/")
def dashboard():
    data = svc.get_dashboard_data()
    return render_template("dashboard.html", items=data, today=date.today())


@app.route("/entry")
def entry():
    rooms = svc.get_rooms()
    types = svc.get_types()
    return render_template(
        "entry.html", rooms=rooms, types=types, today=date.today().isoformat()
    )


@app.route("/api/reading/check")
def api_check_reading():
    room_id = request.args.get("room_id", type=int)
    type_id = request.args.get("type_id", type=int)
    record_date = request.args.get("date")
    if not (room_id and type_id and record_date):
        return jsonify(error="缺少参数"), 400
    try:
        d = datetime.strptime(record_date, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(error="日期格式错误"), 400

    row = svc.get_reading(room_id, type_id, d)
    if row:
        return jsonify(
            exists=True,
            remain=row["remain"],
            recharge=row["recharge"],
            remark=row["remark"] or "",
        )
    return jsonify(exists=False)


@app.route("/api/reading/save", methods=["POST"])
def api_save_reading():
    payload = request.get_json(force=True) or {}
    room_id = payload.get("room_id")
    type_id = payload.get("type_id")
    record_date = payload.get("date")
    remain = payload.get("remain")
    recharge = payload.get("recharge") or 0
    remark = payload.get("remark") or ""

    if not (room_id and type_id and record_date and remain is not None):
        return jsonify(ok=False, error="必填项不能为空（房间/类型/日期/读数）"), 400
    try:
        d = datetime.strptime(record_date, "%Y-%m-%d").date()
        remain = float(remain)
        recharge = float(recharge)
    except ValueError:
        return jsonify(ok=False, error="数值格式错误"), 400

    svc.save_reading(room_id, type_id, d, remain, recharge, remark)
    return jsonify(ok=True)


@app.route("/records")
def records_page():
    rooms = svc.get_rooms()
    types = svc.get_types()
    return render_template("records.html", rooms=rooms, types=types)


@app.route("/api/records/query")
def api_records_query():
    start = request.args.get("start")
    end = request.args.get("end")
    room_id = request.args.get("room_id", type=int)
    type_id = request.args.get("type_id", type=int)
    mode = request.args.get("mode", "all")  # all=含抄表和充值, reading=仅抄表
    offset = request.args.get("offset", default=0, type=int)
    limit = 50
    if not (start and end):
        return jsonify(ok=False, error="请选择起止日期"), 400
    try:
        start_d = datetime.strptime(start, "%Y-%m-%d").date()
        end_d = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(ok=False, error="日期格式错误"), 400
    if start_d > end_d:
        return jsonify(ok=False, error="起始日期不能晚于结束日期"), 400

    rows, total = svc.search_readings(
        start_d, end_d, room_id=room_id, type_id=type_id,
        reading_only=(mode == "reading"), limit=limit, offset=max(offset, 0),
    )
    items = [
        dict(
            id=r["id"],
            date=r["record_date"].isoformat(),
            room=r["room_name"] or r["room_code"],
            type_code=r["type_code"],
            type_name=r["type_name"],
            unit=r["type_unit"],
            remain=r["remain"],
            recharge=r["recharge"] or 0,
            remark=r["remark"] or "",
        )
        for r in rows
    ]
    return jsonify(ok=True, items=items, total=total, has_more=offset + len(items) < total)


@app.route("/usage")
def usage_page():
    rooms = svc.get_rooms()
    types = svc.get_types()
    return render_template("usage.html", rooms=rooms, types=types)


@app.route("/api/usage/query")
def api_usage_query():
    room_id = request.args.get("room_id", type=int)
    type_id = request.args.get("type_id", type=int)
    start = request.args.get("start")
    end = request.args.get("end")
    if not (room_id and type_id and start and end):
        return jsonify(error="请选择房间/类型/起止日期"), 400
    try:
        start_d = datetime.strptime(start, "%Y-%m-%d").date()
        end_d = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(error="日期格式错误"), 400
    if start_d > end_d:
        return jsonify(error="起始日期不能晚于结束日期"), 400

    summary = svc.compute_usage_summary(room_id, type_id, start_d, end_d)
    if not summary:
        return jsonify(error="该区间内数据不足（至少需要2条记录）"), 400
    summary["first_date"] = summary["first_date"].isoformat()
    summary["last_date"] = summary["last_date"].isoformat()
    return jsonify(ok=True, **summary)


@app.route("/trend")
def trend_page():
    rooms = svc.get_rooms()
    types = svc.get_types()
    return render_template("trend.html", rooms=rooms, types=types)


@app.route("/api/trend/data")
def api_trend_data():
    room_id = request.args.get("room_id", type=int)
    type_id = request.args.get("type_id", type=int)
    start = request.args.get("start")
    end = request.args.get("end")
    if not (room_id and type_id and start and end):
        return jsonify(error="缺少参数"), 400
    try:
        start_d = datetime.strptime(start, "%Y-%m-%d").date()
        end_d = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(error="日期格式错误"), 400

    rows = svc.get_readings_in_range(room_id, type_id, start_d, end_d)
    points = [
        dict(
            date=r["record_date"].isoformat(),
            remain=r["remain"],
            recharge=r["recharge"],
            effective=round(float(r["remain"]) + float(r["recharge"] or 0), 2),
        )
        for r in rows
    ]
    return jsonify(ok=True, points=points)


@app.route("/recharge")
def recharge_page():
    # 充值计算模块仅覆盖 电/水（按你原始需求），不包含燃气
    types = [t for t in svc.get_types() if t["code"] in ("power", "water")]
    return render_template("recharge.html", types=types)


@app.route("/api/recharge/defaults")
def api_recharge_defaults():
    type_id = request.args.get("type_id", type=int)
    if not type_id:
        return jsonify(error="缺少类型参数"), 400
    rooms = svc.get_recharge_room_defaults(type_id)
    return jsonify(ok=True, rooms=rooms)


@app.route("/api/recharge/calculate", methods=["POST"])
def api_recharge_calculate():
    payload = request.get_json(force=True) or {}
    rooms = payload.get("rooms") or []
    total_amount = payload.get("total_amount")
    type_name = payload.get("type_name", "")
    unit = payload.get("unit", "")

    if not rooms or total_amount is None:
        return jsonify(ok=False, error="缺少房间数据或充值总量"), 400
    try:
        total_amount = float(total_amount)
        for r in rooms:
            r["current_remain"] = float(r["current_remain"])
            r["daily_rate"] = float(r["daily_rate"])
    except (ValueError, KeyError):
        return jsonify(ok=False, error="数值格式错误"), 400

    allocations, days = svc.calculate_recharge(rooms, total_amount)
    if days is None:
        return jsonify(ok=False, error="所有房间日均用量均为0或数据不足，无法计算共同用尽天数"), 400

    exhaust_date = date.today() + timedelta(days=days)
    room_lines = []
    for r in rooms:
        room_lines.append(dict(
            room_id=r["room_id"],
            room_name=r["room_name"],
            amount=allocations.get(r["room_id"], 0.0),
        ))

    display_text = f"本次充值预计可以使用{days}天，用尽日期为：{exhaust_date.strftime('%Y年%m月%d日')}\n"
    display_text += "\n".join(f"{rl['room_name']}{type_name}充入：{rl['amount']}" for rl in room_lines)

    copy_text = f"本次充入{type_name}{total_amount}{unit}\n"
    copy_text += "\n".join(f"{rl['room_name']}{type_name}充入：{rl['amount']}" for rl in room_lines)

    return jsonify(
        ok=True, days=days, exhaust_date=exhaust_date.isoformat(),
        rooms=room_lines, display_text=display_text, copy_text=copy_text,
    )


@app.route("/settings")
def settings_page():
    rooms = svc.get_rooms_admin()
    types = svc.get_meter_types_admin()
    configs = svc.get_room_type_configs_admin()
    sysconf = svc.get_system_config_all()
    return render_template(
        "settings.html", rooms=rooms, types=types, configs=configs, sysconf=sysconf
    )


@app.route("/api/settings/room/save", methods=["POST"])
def api_save_room():
    payload = request.get_json(force=True) or {}
    room_id = payload.get("id")
    code = (payload.get("code") or "").strip()
    name = (payload.get("name") or "").strip()
    sort_order = payload.get("sort_order") or 0
    active = 1 if payload.get("active") else 0

    if not code:
        return jsonify(ok=False, error="房间代码不能为空"), 400
    try:
        new_id = svc.upsert_room(room_id, code, name, int(sort_order), active)
    except Exception as e:
        return jsonify(ok=False, error=f"保存失败（房间代码可能重复）：{e}"), 400
    return jsonify(ok=True, id=new_id)


@app.route("/api/settings/type/save", methods=["POST"])
def api_save_type():
    payload = request.get_json(force=True) or {}
    type_id = payload.get("id")
    name = (payload.get("name") or "").strip()
    unit = (payload.get("unit") or "").strip()
    if not (type_id and name and unit):
        return jsonify(ok=False, error="名称/单位不能为空"), 400
    svc.update_meter_type(type_id, name, unit)
    return jsonify(ok=True)


@app.route("/api/settings/room_type_config/save", methods=["POST"])
def api_save_room_type_config():
    payload = request.get_json(force=True) or {}
    config_id = payload.get("id")
    if not config_id:
        return jsonify(ok=False, error="缺少配置ID"), 400
    try:
        alert_threshold = payload.get("alert_threshold")
        alert_threshold = float(alert_threshold) if alert_threshold not in (None, "") else None
        unit_price = payload.get("unit_price")
        unit_price = float(unit_price) if unit_price not in (None, "") else None
    except ValueError:
        return jsonify(ok=False, error="阈值/单价格式错误"), 400
    active = 1 if payload.get("active") else 0
    svc.update_room_type_config(config_id, alert_threshold, unit_price, active)
    return jsonify(ok=True)


@app.route("/api/settings/system_config/save", methods=["POST"])
def api_save_system_config():
    payload = request.get_json(force=True) or {}
    updates = payload.get("updates") or {}
    if not updates:
        return jsonify(ok=False, error="没有要更新的配置"), 400
    svc.update_system_config_bulk({k: str(v) for k, v in updates.items()})
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5057, debug=True)
