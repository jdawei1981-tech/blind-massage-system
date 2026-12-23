"""Domain service layer for the Blind Massage Shop API."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any


class APIError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ---------- Services ----------

def list_services(conn: sqlite3.Connection, active_only: bool = True) -> list[dict[str, Any]]:
    sql = "SELECT * FROM services"
    if active_only:
        sql += " WHERE active = 1"
    sql += " ORDER BY id ASC"
    return _rows_to_dicts(conn.execute(sql).fetchall())


def create_service(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    if not name:
        raise APIError("服务项目名称不能为空")
    try:
        duration = int(payload["duration_minutes"])
        price = float(payload["price"])
        commission_rate = float(payload.get("commission_rate", 0.40))
    except (KeyError, TypeError, ValueError):
        raise APIError("时长、价格和提成比例必须为有效数字")
    if duration <= 0 or price < 0 or not (0 <= commission_rate <= 1):
        raise APIError("时长需大于0，价格不能为负，提成比例需在 0 到 1 之间")

    description = str(payload.get("description", "")).strip()
    try:
        cur = conn.execute(
            """
            INSERT INTO services (name, duration_minutes, price, commission_rate, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, duration, price, commission_rate, description),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        raise APIError(f"服务项目「{name}」已存在", 409)
    return dict(conn.execute("SELECT * FROM services WHERE id = ?", (cur.lastrowid,)).fetchone())


# ---------- Rooms ----------

def list_rooms(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows_to_dicts(conn.execute("SELECT * FROM rooms ORDER BY id ASC").fetchall())


def update_room_status(conn: sqlite3.Connection, room_id: int, status: str) -> dict[str, Any]:
    if status not in ("available", "occupied", "cleaning"):
        raise APIError("床位状态必须为 available、occupied 或 cleaning")
    row = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if not row:
        raise APIError("未找到该床位", 404)
    conn.execute("UPDATE rooms SET status = ? WHERE id = ?", (status, room_id))
    conn.commit()
    return dict(conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone())


# ---------- Therapists ----------

def list_therapists(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows_to_dicts(
        conn.execute("SELECT * FROM therapists ORDER BY queue_order ASC, id ASC").fetchall()
    )


def create_therapist(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    if not name:
        raise APIError("技师姓名不能为空")
    phone = str(payload.get("phone", "")).strip()
    specialty = str(payload.get("specialty", "全身推拿")).strip() or "全身推拿"
    voice_enabled = 1 if payload.get("voice_enabled", True) else 0
    max_order = conn.execute("SELECT COALESCE(MAX(queue_order), 0) FROM therapists").fetchone()[0]
    cur = conn.execute(
        """
        INSERT INTO therapists (name, phone, specialty, queue_order, voice_enabled)
        VALUES (?, ?, ?, ?, ?)
        """,
        (name, phone, specialty, max_order + 1, voice_enabled),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM therapists WHERE id = ?", (cur.lastrowid,)).fetchone())


def update_therapist_status(conn: sqlite3.Connection, therapist_id: int, status: str) -> dict[str, Any]:
    if status not in ("available", "busy", "off_duty"):
        raise APIError("技师状态必须为 available、busy 或 off_duty")
    row = conn.execute("SELECT * FROM therapists WHERE id = ?", (therapist_id,)).fetchone()
    if not row:
        raise APIError("未找到该技师", 404)
    conn.execute("UPDATE therapists SET status = ? WHERE id = ?", (status, therapist_id))
    conn.commit()
    return dict(conn.execute("SELECT * FROM therapists WHERE id = ?", (therapist_id,)).fetchone())


# ---------- Appointments (顾客 H5 预约端) ----------

def list_appointments(
    conn: sqlite3.Connection,
    status: str | None = None,
    therapist_id: int | None = None,
    date_prefix: str | None = None,
) -> list[dict[str, Any]]:
    sql = """
        SELECT a.*,
               s.name AS service_name,
               s.duration_minutes,
               s.price AS service_price,
               t.name AS therapist_name
        FROM appointments a
        JOIN services s ON s.id = a.service_id
        LEFT JOIN therapists t ON t.id = a.therapist_id
        WHERE 1=1
    """
    params: list[Any] = []
    if status:
        sql += " AND a.status = ?"
        params.append(status)
    if therapist_id is not None:
        sql += " AND a.therapist_id = ?"
        params.append(therapist_id)
    if date_prefix:
        sql += " AND a.scheduled_at LIKE ?"
        params.append(f"{date_prefix}%")
    sql += " ORDER BY a.scheduled_at ASC, a.id DESC"
    return _rows_to_dicts(conn.execute(sql, params).fetchall())


def create_appointment(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    customer_name = str(payload.get("customer_name", "")).strip()
    customer_phone = str(payload.get("customer_phone", "")).strip()
    scheduled_at = str(payload.get("scheduled_at", "")).strip()
    if not customer_name or not customer_phone or not scheduled_at:
        raise APIError("顾客姓名、手机号和预约时间均为必填项")

    try:
        service_id = int(payload["service_id"])
    except (KeyError, TypeError, ValueError):
        raise APIError("请选择有效的服务项目")

    service = conn.execute("SELECT id FROM services WHERE id = ? AND active = 1", (service_id,)).fetchone()
    if not service:
        raise APIError("所选服务项目不存在或已下架", 404)

    therapist_id = payload.get("therapist_id")
    if therapist_id is not None:
        try:
            therapist_id = int(therapist_id)
        except (TypeError, ValueError):
            raise APIError("技师 ID 无效")
        therapist = conn.execute("SELECT id FROM therapists WHERE id = ?", (therapist_id,)).fetchone()
        if not therapist:
            raise APIError("所选技师不存在", 404)

    notes = str(payload.get("notes", "")).strip()
    cur = conn.execute(
        """
        INSERT INTO appointments (customer_name, customer_phone, service_id, therapist_id, scheduled_at, status, notes)
        VALUES (?, ?, ?, ?, ?, 'pending', ?)
        """,
        (customer_name, customer_phone, service_id, therapist_id, scheduled_at, notes),
    )
    conn.commit()
    return _get_appointment_by_id(conn, cur.lastrowid)


def _get_appointment_by_id(conn: sqlite3.Connection, appointment_id: int) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT a.*,
               s.name AS service_name,
               s.duration_minutes,
               s.price AS service_price,
               t.name AS therapist_name
        FROM appointments a
        JOIN services s ON s.id = a.service_id
        LEFT JOIN therapists t ON t.id = a.therapist_id
        WHERE a.id = ?
        """,
        (appointment_id,),
    ).fetchone()
    if not row:
        raise APIError("未找到该预约单", 404)
    return dict(row)


def update_appointment_status(conn: sqlite3.Connection, appointment_id: int, status: str) -> dict[str, Any]:
    if status not in ("pending", "confirmed", "checked_in", "cancelled"):
        raise APIError("预约状态无效")
    _get_appointment_by_id(conn, appointment_id)
    conn.execute("UPDATE appointments SET status = ? WHERE id = ?", (status, appointment_id))
    conn.commit()
    return _get_appointment_by_id(conn, appointment_id)


def checkin_appointment(conn: sqlite3.Connection, appointment_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    appt = _get_appointment_by_id(conn, appointment_id)
    if appt["status"] in ("checked_in", "cancelled"):
        raise APIError(f"当前预约状态为 {appt['status']}，无法办理到店开单")

    therapist_id = payload.get("therapist_id") or appt["therapist_id"]
    if not therapist_id:
        free = conn.execute(
            "SELECT id FROM therapists WHERE status = 'available' ORDER BY queue_order ASC, id ASC LIMIT 1"
        ).fetchone()
        if not free:
            raise APIError("当前没有空闲技师，请手动指定技师", 409)
        therapist_id = free["id"]

    room_id = payload.get("room_id")
    if not room_id:
        free_room = conn.execute(
            "SELECT id FROM rooms WHERE status = 'available' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if not free_room:
            raise APIError("当前没有空闲床位", 409)
        room_id = free_room["id"]

    order = create_order(
        conn,
        {
            "appointment_id": appointment_id,
            "customer_name": appt["customer_name"],
            "service_id": appt["service_id"],
            "therapist_id": therapist_id,
            "room_id": room_id,
            "notes": appt["notes"],
        },
    )
    conn.execute("UPDATE appointments SET status = 'checked_in', therapist_id = ? WHERE id = ?", (therapist_id, appointment_id))
    conn.commit()
    return order


# ---------- Orders (开单 / 上钟 / 下钟 / 收银) ----------

def list_orders(conn: sqlite3.Connection, status: str | None = None, date_prefix: str | None = None) -> list[dict[str, Any]]:
    sql = """
        SELECT o.*,
               s.name AS service_name,
               s.duration_minutes,
               t.name AS therapist_name,
               r.name AS room_name
        FROM orders o
        JOIN services s ON s.id = o.service_id
        JOIN therapists t ON t.id = o.therapist_id
        JOIN rooms r ON r.id = o.room_id
        WHERE 1=1
    """
    params: list[Any] = []
    if status:
        sql += " AND o.status = ?"
        params.append(status)
    if date_prefix:
        sql += " AND o.started_at LIKE ?"
        params.append(f"{date_prefix}%")
    sql += " ORDER BY o.id DESC"
    return _rows_to_dicts(conn.execute(sql, params).fetchall())


def _get_order_by_id(conn: sqlite3.Connection, order_id: int) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT o.*,
               s.name AS service_name,
               s.duration_minutes,
               s.price AS base_price,
               s.commission_rate,
               t.name AS therapist_name,
               r.name AS room_name
        FROM orders o
        JOIN services s ON s.id = o.service_id
        JOIN therapists t ON t.id = o.therapist_id
        JOIN rooms r ON r.id = o.room_id
        WHERE o.id = ?
        """,
        (order_id,),
    ).fetchone()
    if not row:
        raise APIError("未找到该服务订单", 404)
    return dict(row)


def create_order(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        service_id = int(payload["service_id"])
        therapist_id = int(payload["therapist_id"])
        room_id = int(payload["room_id"])
    except (KeyError, TypeError, ValueError):
        raise APIError("开单必须指定有效的服务项目、技师和床位")

    service = conn.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
    if not service:
        raise APIError("服务项目不存在", 404)
    therapist = conn.execute("SELECT * FROM therapists WHERE id = ?", (therapist_id,)).fetchone()
    if not therapist:
        raise APIError("技师不存在", 404)
    if therapist["status"] != "available":
        raise APIError(f"技师「{therapist['name']}」当前不可用（状态：{therapist['status']}）", 409)
    room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if not room:
        raise APIError("床位不存在", 404)
    if room["status"] != "available":
        raise APIError(f"床位「{room['name']}」当前不可用（状态：{room['status']}）", 409)

    customer_name = str(payload.get("customer_name", "散客")).strip() or "散客"
    appointment_id = payload.get("appointment_id")
    notes = str(payload.get("notes", "")).strip()
    total_amount = round(float(service["price"]), 2)
    commission_amount = round(total_amount * float(service["commission_rate"]), 2)

    cur = conn.execute(
        """
        INSERT INTO orders (
            appointment_id, customer_name, service_id, therapist_id, room_id,
            status, extra_minutes, total_amount, commission_amount, notes, started_at
        )
        VALUES (?, ?, ?, ?, ?, 'in_progress', 0, ?, ?, ?, ?)
        """,
        (
            appointment_id,
            customer_name,
            service_id,
            therapist_id,
            room_id,
            total_amount,
            commission_amount,
            notes,
            _now_str(),
        ),
    )
    conn.execute("UPDATE therapists SET status = 'busy' WHERE id = ?", (therapist_id,))
    conn.execute("UPDATE rooms SET status = 'occupied' WHERE id = ?", (room_id,))
    conn.commit()
    order = _get_order_by_id(conn, cur.lastrowid)
    order["speech_text"] = f"{order['therapist_name']}您好，已在{order['room_name']}为您开单，项目为{order['service_name']}，现在开始计时上钟。"
    return order


def clock_out_order(conn: sqlite3.Connection, order_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    order = _get_order_by_id(conn, order_id)
    if order["status"] != "in_progress":
        raise APIError(f"订单当前状态为 {order['status']}，不能重复下钟")

    try:
        extra_minutes = int(payload.get("extra_minutes", 0))
    except (TypeError, ValueError):
        raise APIError("加钟分钟数必须为整数")
    if extra_minutes < 0:
        raise APIError("加钟分钟数不能为负")

    base_price = float(order["base_price"])
    base_duration = int(order["duration_minutes"])
    extra_fee = round((base_price / base_duration) * extra_minutes, 2) if extra_minutes > 0 else 0.0
    total_amount = round(base_price + extra_fee, 2)
    commission_amount = round(total_amount * float(order["commission_rate"]), 2)

    conn.execute(
        """
        UPDATE orders
        SET status = 'completed',
            extra_minutes = ?,
            total_amount = ?,
            commission_amount = ?,
            ended_at = ?
        WHERE id = ?
        """,
        (extra_minutes, total_amount, commission_amount, _now_str(), order_id),
    )
    # 技师下钟后回到空闲，并排到轮钟队列末尾
    max_order = conn.execute("SELECT COALESCE(MAX(queue_order), 0) FROM therapists").fetchone()[0]
    conn.execute(
        "UPDATE therapists SET status = 'available', queue_order = ? WHERE id = ?",
        (max_order + 1, order["therapist_id"]),
    )
    conn.execute("UPDATE rooms SET status = 'cleaning' WHERE id = ?", (order["room_id"],))
    conn.commit()

    updated = _get_order_by_id(conn, order_id)
    updated["speech_text"] = (
        f"{updated['therapist_name']}已下钟，本单金额{updated['total_amount']:.2f}元，"
        f"预计提成{updated['commission_amount']:.2f}元，已等待前台结账。"
    )
    return updated


def pay_order(conn: sqlite3.Connection, order_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    order = _get_order_by_id(conn, order_id)
    if order["status"] == "paid":
        raise APIError("该订单已结账")
    if order["status"] == "cancelled":
        raise APIError("已取消订单不能结账")

    payment_method = str(payload.get("payment_method", "wechat")).strip()
    if payment_method not in ("wechat", "alipay", "cash", "member_card"):
        raise APIError("支付方式必须为 wechat、alipay、cash 或 member_card")

    # 如果前台直接结账而尚未下钟，先自动释放技师和床位
    now = _now_str()
    if order["status"] == "in_progress":
        conn.execute("UPDATE therapists SET status = 'available' WHERE id = ?", (order["therapist_id"],))
        conn.execute("UPDATE rooms SET status = 'cleaning' WHERE id = ?", (order["room_id"],))

    final_amount = payload.get("total_amount")
    if final_amount is not None:
        try:
            total_amount = round(float(final_amount), 2)
        except (TypeError, ValueError):
            raise APIError("实收金额格式无效")
        if total_amount < 0:
            raise APIError("实收金额不能为负")
        commission_amount = round(total_amount * float(order["commission_rate"]), 2)
    else:
        total_amount = float(order["total_amount"])
        commission_amount = float(order["commission_amount"])

    conn.execute(
        """
        UPDATE orders
        SET status = 'paid',
            total_amount = ?,
            commission_amount = ?,
            payment_method = ?,
            ended_at = COALESCE(ended_at, ?),
            paid_at = ?
        WHERE id = ?
        """,
        (total_amount, commission_amount, payment_method, now, now, order_id),
    )
    conn.execute(
        """
        INSERT INTO ledger_entries (entry_type, category, amount, payment_method, order_id, note, recorded_at)
        VALUES ('income', '按摩服务收银', ?, ?, ?, ?, ?)
        """,
        (
            total_amount,
            payment_method,
            order_id,
            f"{order['service_name']} - {order['therapist_name']} ({order['customer_name']})",
            now,
        ),
    )
    conn.commit()
    return _get_order_by_id(conn, order_id)


# ---------- Therapist Dashboard (个人技师端 + 无障碍语音播报) ----------

def get_therapist_dashboard(conn: sqlite3.Connection, therapist_id: int, date_str: str | None = None) -> dict[str, Any]:
    target_date = date_str or _today_str()
    therapist = conn.execute("SELECT * FROM therapists WHERE id = ?", (therapist_id,)).fetchone()
    if not therapist:
        raise APIError("未找到该技师", 404)
    t_dict = dict(therapist)

    active_order_row = conn.execute(
        """
        SELECT o.*, s.name AS service_name, r.name AS room_name
        FROM orders o
        JOIN services s ON s.id = o.service_id
        JOIN rooms r ON r.id = o.room_id
        WHERE o.therapist_id = ? AND o.status = 'in_progress'
        ORDER BY o.id DESC LIMIT 1
        """,
        (therapist_id,),
    ).fetchone()
    active_order = dict(active_order_row) if active_order_row else None

    upcoming_appts = list_appointments(conn, therapist_id=therapist_id, date_prefix=target_date)
    upcoming_appts = [a for a in upcoming_appts if a["status"] in ("pending", "confirmed")]

    stats = conn.execute(
        """
        SELECT COUNT(*) AS order_count,
               COALESCE(SUM(total_amount), 0) AS total_sales,
               COALESCE(SUM(commission_amount), 0) AS total_commission
        FROM orders
        WHERE therapist_id = ? AND status IN ('completed', 'paid') AND started_at LIKE ?
        """,
        (therapist_id, f"{target_date}%"),
    ).fetchone()

    status_map = {"available": "空闲待钟", "busy": "正在上钟", "off_duty": "休息中"}
    speech_parts = [
        f"{t_dict['name']}您好，当前状态为{status_map.get(t_dict['status'], t_dict['status'])}。",
        f"今日已完成{stats['order_count']}单，累计提成{stats['total_commission']:.2f}元。",
    ]
    if active_order:
        speech_parts.append(f"当前正在{active_order['room_name']}进行{active_order['service_name']}。")
    elif upcoming_appts:
        nxt = upcoming_appts[0]
        speech_parts.append(f"下一位预约在{nxt['scheduled_at']}，项目为{nxt['service_name']}。")
    else:
        speech_parts.append("今日暂无待服务预约。")

    return {
        "date": target_date,
        "therapist": t_dict,
        "active_order": active_order,
        "upcoming_appointments": upcoming_appts,
        "today_stats": {
            "order_count": stats["order_count"],
            "total_sales": round(float(stats["total_sales"]), 2),
            "total_commission": round(float(stats["total_commission"]), 2),
        },
        "speech_text": "".join(speech_parts),
    }


# ---------- Ledger & Daily Report (店里电脑记账端) ----------

def list_ledger(conn: sqlite3.Connection, date_prefix: str | None = None, entry_type: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM ledger_entries WHERE 1=1"
    params: list[Any] = []
    if date_prefix:
        sql += " AND recorded_at LIKE ?"
        params.append(f"{date_prefix}%")
    if entry_type:
        sql += " AND entry_type = ?"
        params.append(entry_type)
    sql += " ORDER BY id DESC"
    return _rows_to_dicts(conn.execute(sql, params).fetchall())


def create_ledger_entry(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    entry_type = str(payload.get("entry_type", "")).strip()
    if entry_type not in ("income", "expense"):
        raise APIError("账目类型必须为 income（收入）或 expense（支出）")
    category = str(payload.get("category", "")).strip()
    if not category:
        raise APIError("账目分类不能为空（如：房租、水电、耗材、会员充值）")
    try:
        amount = round(float(payload["amount"]), 2)
    except (KeyError, TypeError, ValueError):
        raise APIError("金额必须为有效数字")
    if amount < 0:
        raise APIError("金额不能为负")

    payment_method = str(payload.get("payment_method", "cash")).strip() or "cash"
    note = str(payload.get("note", "")).strip()
    recorded_at = str(payload.get("recorded_at", "")).strip() or _now_str()

    cur = conn.execute(
        """
        INSERT INTO ledger_entries (entry_type, category, amount, payment_method, note, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (entry_type, category, amount, payment_method, note, recorded_at),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM ledger_entries WHERE id = ?", (cur.lastrowid,)).fetchone())


def get_daily_report(conn: sqlite3.Connection, date_str: str | None = None) -> dict[str, Any]:
    target_date = date_str or _today_str()
    like_arg = f"{target_date}%"

    income = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM ledger_entries WHERE entry_type = 'income' AND recorded_at LIKE ?",
        (like_arg,),
    ).fetchone()[0]
    expense = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM ledger_entries WHERE entry_type = 'expense' AND recorded_at LIKE ?",
        (like_arg,),
    ).fetchone()[0]

    by_payment = _rows_to_dicts(
        conn.execute(
            """
            SELECT payment_method, COUNT(*) AS count, ROUND(SUM(amount), 2) AS total
            FROM ledger_entries
            WHERE entry_type = 'income' AND recorded_at LIKE ?
            GROUP BY payment_method
            """,
            (like_arg,),
        ).fetchall()
    )

    therapist_commissions = _rows_to_dicts(
        conn.execute(
            """
            SELECT t.id AS therapist_id,
                   t.name AS therapist_name,
                   COUNT(o.id) AS order_count,
                   ROUND(COALESCE(SUM(o.total_amount), 0), 2) AS total_sales,
                   ROUND(COALESCE(SUM(o.commission_amount), 0), 2) AS total_commission
            FROM therapists t
            LEFT JOIN orders o
              ON o.therapist_id = t.id
             AND o.status = 'paid'
             AND o.paid_at LIKE ?
            GROUP BY t.id, t.name
            ORDER BY t.id ASC
            """,
            (like_arg,),
        ).fetchall()
    )

    total_commission = round(sum(item["total_commission"] for item in therapist_commissions), 2)
    return {
        "date": target_date,
        "total_income": round(float(income), 2),
        "total_expense": round(float(expense), 2),
        "total_commission": total_commission,
        "net_profit": round(float(income) - float(expense) - total_commission, 2),
        "income_by_payment_method": by_payment,
        "therapist_commissions": therapist_commissions,
    }
