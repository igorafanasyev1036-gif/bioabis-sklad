# -*- coding: utf-8 -*-
"""База данных склада: партии, приход, расход, остатки."""
import sqlite3
import os
from datetime import date

DB_PATH = os.path.join(os.path.dirname(__file__), "sklad.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = 1")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    # Учётная запись администратора (видит приходы со всех складов)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS admin_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_roles (
            code TEXT PRIMARY KEY,
            title TEXT NOT NULL
        )
    """)
    for code, title in (
        ("manager_networks", "менеджер по торговым сетям"),
        ("logist", "логист"),
        ("warehouse", "склад"),
        ("sury", "сюры"),
        ("insurance", "страховки"),
        ("ks", "кс"),
        ("administrator", "администратора"),
    ):
        cur.execute(
            "INSERT OR IGNORE INTO user_roles (code, title) VALUES (?, ?)",
            (code, title),
        )
    cur.execute("""
        CREATE TABLE IF NOT EXISTS app_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            login TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role_code TEXT NOT NULL REFERENCES user_roles(code),
            retail_chain_name TEXT,
            approved_by_admin INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cur.execute("ALTER TABLE app_users ADD COLUMN approved_by_admin INTEGER NOT NULL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute("ALTER TABLE app_users ADD COLUMN retail_chain_name TEXT")
    except sqlite3.OperationalError:
        pass
    # Склады (учётные записи): название, адрес, ИНН и юр. данные по закону РФ
    cur.execute("""
        CREATE TABLE IF NOT EXISTS warehouses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            address TEXT,
            inn TEXT,
            kpp TEXT,
            ogrn TEXT,
            legal_name TEXT,
            legal_address TEXT,
            bank_details TEXT,
            login TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Партия прихода (одна машина = одна партия)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS parties (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warehouse_id INTEGER REFERENCES warehouses(id),
            date TEXT NOT NULL,
            driver_name TEXT,
            car_brand TEXT,
            car_number TEXT,
            trailer_number TEXT,
            driver_phone TEXT,
            supplier_name TEXT,
            logistics_name TEXT,
            logistics_price REAL,
            pallet_kg REAL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cur.execute("ALTER TABLE parties ADD COLUMN warehouse_id INTEGER REFERENCES warehouses(id)")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute("ALTER TABLE parties ADD COLUMN pallet_kg REAL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute("ALTER TABLE parties ADD COLUMN party_number INTEGER")
    except sqlite3.OperationalError:
        pass

    # Счётчик номеров партий по складу (нумерация В1, В2, ... не сбивается при удалении)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS warehouse_counters (
            warehouse_id INTEGER PRIMARY KEY REFERENCES warehouses(id),
            next_party_seq INTEGER NOT NULL DEFAULT 1
        )
    """)
    # Миграция: один раз проставить party_number существующим партиям и инициализировать счётчики
    cur.execute("SELECT COUNT(*) FROM parties WHERE party_number IS NULL")
    if cur.fetchone()[0] > 0:
        cur.execute("SELECT id, warehouse_id FROM parties ORDER BY id")
        rows = cur.fetchall()
        next_per_wh = {}
        for r in rows:
            wid = r[1] if r[1] is not None else 0
            next_per_wh[wid] = next_per_wh.get(wid, 0) + 1
            cur.execute("UPDATE parties SET party_number = ? WHERE id = ?", (next_per_wh[wid], r[0]))
        for wid in next_per_wh:
            cur.execute(
                "INSERT OR REPLACE INTO warehouse_counters (warehouse_id, next_party_seq) VALUES (?, ?)",
                (wid, next_per_wh[wid] + 1)
            )
    cur.execute("SELECT id FROM warehouses")
    for row in cur.fetchall():
        cur.execute(
            "INSERT OR IGNORE INTO warehouse_counters (warehouse_id, next_party_seq) VALUES (?, 1)",
            (row[0],)
        )

    # Позиции в партии (товары в этой машине)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS party_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            party_id INTEGER NOT NULL REFERENCES parties(id) ON DELETE CASCADE,
            product_name TEXT NOT NULL,
            gross_kg REAL NOT NULL,
            tare_kg REAL NOT NULL,
            net_kg REAL NOT NULL,
            price REAL,
            paid_weight_kg REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Расход (отгрузка в торговые сети)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS outgoings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warehouse_id INTEGER REFERENCES warehouses(id),
            date TEXT NOT NULL,
            order_name TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cur.execute("ALTER TABLE outgoings ADD COLUMN warehouse_id INTEGER REFERENCES warehouses(id)")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute(
            "ALTER TABLE outgoings ADD COLUMN retail_network_order_id INTEGER REFERENCES retail_network_orders(id)"
        )
    except sqlite3.OperationalError:
        pass

    # Позиции расхода (что и из какой партии списали)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS outgoing_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            outgoing_id INTEGER NOT NULL REFERENCES outgoings(id) ON DELETE CASCADE,
            party_id INTEGER NOT NULL REFERENCES parties(id),
            product_name TEXT NOT NULL,
            weight_kg REAL NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Заказы на торговые сети (общий список: одна строка = одна позиция заказа)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS retail_network_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
            order_date TEXT NOT NULL,
            order_number TEXT NOT NULL,
            shipment_date TEXT,
            arrival_date TEXT,
            product_name TEXT NOT NULL,
            weight_kg REAL NOT NULL DEFAULT 0,
            position_price REAL NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cur.execute("ALTER TABLE retail_network_orders ADD COLUMN outgoing_logistics_name TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute("ALTER TABLE retail_network_orders ADD COLUMN outgoing_logistics_price REAL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    for col_sql in (
        "ALTER TABLE retail_network_orders ADD COLUMN retail_chain TEXT",
        "ALTER TABLE retail_network_orders ADD COLUMN dc_name TEXT",
        "ALTER TABLE retail_network_orders ADD COLUMN shipment_warehouse TEXT",
        "ALTER TABLE retail_network_orders ADD COLUMN logistics_type TEXT",
        "ALTER TABLE retail_network_orders ADD COLUMN purchase_price_per_kg REAL DEFAULT 0",
        "ALTER TABLE retail_network_orders ADD COLUMN other_costs_total REAL DEFAULT 0",
    ):
        try:
            cur.execute(col_sql)
        except sqlite3.OperationalError:
            pass

    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK(kind IN ('global', 'direct')),
            title TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_room_members (
            room_id INTEGER NOT NULL REFERENCES chat_rooms(id) ON DELETE CASCADE,
            participant_key TEXT NOT NULL,
            PRIMARY KEY (room_id, participant_key)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL REFERENCES chat_rooms(id) ON DELETE CASCADE,
            sender_key TEXT NOT NULL,
            body TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_message_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id INTEGER NOT NULL REFERENCES chat_messages(id) ON DELETE CASCADE,
            stored_name TEXT NOT NULL,
            original_name TEXT NOT NULL,
            mime TEXT,
            size_bytes INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_room_reads (
            room_id INTEGER NOT NULL REFERENCES chat_rooms(id) ON DELETE CASCADE,
            participant_key TEXT NOT NULL,
            last_read_message_id INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (room_id, participant_key)
        )
    """)
    cur.execute("SELECT COUNT(*) FROM chat_rooms WHERE kind = 'global'")
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO chat_rooms (kind, title) VALUES ('global', 'Общий чат')")

    conn.commit()
    conn.close()


def retail_order_update_outgoing_logistics(row_id, warehouse_id, field, value):
    """Исходящая логистика по строке заказа: только outgoing_logistics_name / outgoing_logistics_price."""
    if field not in ("outgoing_logistics_name", "outgoing_logistics_price"):
        return False
    conn = get_db()
    cur = conn.cursor()
    if warehouse_id is not None:
        cur.execute(
            "UPDATE retail_network_orders SET {} = ? WHERE id = ? AND warehouse_id = ?".format(field),
            (value, row_id, warehouse_id),
        )
    else:
        cur.execute(
            "UPDATE retail_network_orders SET {} = ? WHERE id = ?".format(field),
            (value, row_id),
        )
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def retail_order_update_profit_fields(row_id, warehouse_id, field, value):
    """Обновить поля затрат для расчёта прибыли по строке заказа."""
    if field not in ("purchase_price_per_kg", "other_costs_total"):
        return False
    conn = get_db()
    cur = conn.cursor()
    if warehouse_id is not None:
        cur.execute(
            "UPDATE retail_network_orders SET {} = ? WHERE id = ? AND warehouse_id = ?".format(field),
            (value, row_id, warehouse_id),
        )
    else:
        cur.execute(
            "UPDATE retail_network_orders SET {} = ? WHERE id = ?".format(field),
            (value, row_id),
        )
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def retail_network_orders_list(warehouse_id=None):
    """Список заказов на торговые сети. warehouse_id None — все склады (для админа).
    Порядок: по дате прихода (растущая); без даты прихода — в конце, по дате заказа и id."""
    conn = get_db()
    cur = conn.cursor()
    if warehouse_id is not None:
        cur.execute("""
            SELECT r.*, w.name AS warehouse_name
            FROM retail_network_orders r
            JOIN warehouses w ON w.id = r.warehouse_id
            WHERE r.warehouse_id = ?
            ORDER BY
                CASE WHEN r.arrival_date IS NULL OR trim(r.arrival_date) = '' THEN 1 ELSE 0 END,
                r.arrival_date ASC,
                r.order_date ASC,
                r.id ASC
        """, (warehouse_id,))
    else:
        cur.execute("""
            SELECT r.*, w.name AS warehouse_name
            FROM retail_network_orders r
            JOIN warehouses w ON w.id = r.warehouse_id
            ORDER BY
                CASE WHEN r.arrival_date IS NULL OR trim(r.arrival_date) = '' THEN 1 ELSE 0 END,
                r.arrival_date ASC,
                r.order_date ASC,
                r.id ASC
        """)
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def retail_network_order_create(data):
    """Добавить строку заказа. data: warehouse_id, order_date, order_number, shipment_date, arrival_date, product_name, weight_kg, position_price;
    опционально: retail_chain, dc_name, shipment_warehouse, logistics_type."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO retail_network_orders (
            warehouse_id, order_date, order_number, shipment_date, arrival_date,
            product_name, weight_kg, position_price,
            retail_chain, dc_name, shipment_warehouse, logistics_type
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        int(data["warehouse_id"]),
        data["order_date"] or "",
        (data.get("order_number") or "").strip(),
        (data.get("shipment_date") or "").strip() or None,
        (data.get("arrival_date") or "").strip() or None,
        data["product_name"] or "",
        float(data.get("weight_kg") or 0),
        float(data.get("position_price") or 0),
        (data.get("retail_chain") or "").strip() or None,
        (data.get("dc_name") or "").strip() or None,
        (data.get("shipment_warehouse") or "").strip() or None,
        (data.get("logistics_type") or "").strip() or None,
    ))
    rid = cur.lastrowid
    conn.commit()
    conn.close()
    return rid


def retail_network_order_delete(row_id, warehouse_id=None):
    """Удалить строку. warehouse_id задан — только если заказ этого склада."""
    conn = get_db()
    cur = conn.cursor()
    if warehouse_id is not None:
        cur.execute(
            "DELETE FROM retail_network_orders WHERE id = ? AND warehouse_id = ?",
            (row_id, warehouse_id),
        )
    else:
        cur.execute("DELETE FROM retail_network_orders WHERE id = ?", (row_id,))
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def retail_network_order_get(row_id):
    """Одна строка заказа на торговую сеть или None."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT r.*, w.name AS warehouse_name
        FROM retail_network_orders r
        JOIN warehouses w ON w.id = r.warehouse_id
        WHERE r.id = ?
        """,
        (int(row_id),),
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def retail_order_shipped_kg(order_row_id):
    """Уже отгружено по строке заказа (сумма списаний, привязанных к заказу)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT COALESCE(SUM(oi.weight_kg), 0)
        FROM outgoing_items oi
        JOIN outgoings o ON o.id = oi.outgoing_id
        WHERE o.retail_network_order_id = ?
        """,
        (int(order_row_id),),
    )
    row = cur.fetchone()
    conn.close()
    return float(row[0] if row else 0)


def retail_orders_open_lines(warehouse_id):
    """Строки заказов торговых сетей с остатком веса к отгрузке."""
    rows = retail_network_orders_list(warehouse_id)
    out = []
    for r in rows:
        oid = r["id"]
        target = float(r.get("weight_kg") or 0)
        shipped = retail_order_shipped_kg(oid)
        rem = round(target - shipped, 4)
        if rem > 0.001:
            d = dict(r)
            d["shipped_kg"] = round(shipped, 4)
            d["remaining_kg"] = rem
            out.append(d)
    return out


def retail_orders_open_lines_by_order_number(warehouse_id, order_number_raw):
    """Открытые строки заказов с данным номером заказа (несколько позиций по одному номеру)."""
    needle = (order_number_raw or "").strip()
    if not needle:
        return []
    open_lines = retail_orders_open_lines(warehouse_id)
    return [r for r in open_lines if (r.get("order_number") or "").strip() == needle]


def retail_order_resolve_open_by_order_number(warehouse_id, order_number_raw):
    """
    Найти ровно одну открытую строку заказа по номеру заказа (текст как в журнале).
    Возвращает (dict строки заказа, None) или (None, сообщение об ошибке).
    """
    needle = (order_number_raw or "").strip()
    if not needle:
        return None, "Пустой номер заказа."
    open_lines = retail_orders_open_lines(warehouse_id)
    matches = [r for r in open_lines if (r.get("order_number") or "").strip() == needle]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) == 0:
        return None, (
            "Заказ №{} не найден среди неотгруженных или уже полностью отгружен."
        ).format(needle)
    return None, (
        "Несколько открытых позиций с номером «{}». Уточните заказ в разделе «Заказы на сети» "
        "или задайте уникальные номера заказов по строкам."
    ).format(needle)


def party_get_by_warehouse_party_number(warehouse_id, party_number):
    """Партия склада по порядковому номеру партии (как «В1» → 1)."""
    try:
        pn = int(party_number)
    except (TypeError, ValueError):
        return None
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM parties WHERE warehouse_id = ? AND party_number = ?",
        (int(warehouse_id), pn),
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def party_label_short(party_row, warehouse_id):
    """Обозначение партии для пользователя: первая буква названия склада + номер партии (как В1)."""
    wh = warehouse_get(warehouse_id)
    wname = ""
    if wh:
        wname = (wh.get("name") or "").strip()
    letter = "С"
    if wname:
        letter = wname[0].upper()
    pn = party_row.get("party_number")
    if pn is None:
        return "#{}".format(party_row.get("id"))
    return "{}{}".format(letter, int(pn))


def _strip_common_retail_product_prefix(name):
    """Снять типовые префиксы сетей (ТСЧ, ДСК) для сравнения с сырьём на складе."""
    s = (name or "").strip()
    if not s:
        return s
    u = s.upper().replace("Ё", "Е")
    for prefix in ("ТСЧ ", "ДСК ", "ТСЧ-", "ДСК-", "ТСЧ:", "ДСК:"):
        pu = prefix.upper().replace("Ё", "Е")
        if u.startswith(pu):
            s = s[len(prefix) :].strip()
            u = s.upper().replace("Ё", "Е")
    return s


def _product_name_norm_key(name):
    return " ".join(_strip_common_retail_product_prefix(name or "").upper().replace("Ё", "Е").split())


# Классы продукта: подстроки ищутся в названии без пробелов (после снятия ТСЧ/ДСК).
# Порядок важен: более специфичные шаблоны выше.
_PRODUCT_BASE_CLASSES = (
    ("КАПУСТА", ("КАПУСТ", "ПЕКИНСК")),
    ("КАРТОФЕЛЬ", ("КАРТОФЕЛЬ", "КАРТОШК")),
    ("МОРКОВЬ", ("МОРКОВ",)),
    ("СВЕКЛА", ("СВЕКЛ",)),
    ("ЧЕСНОК", ("ЧЕСНОК",)),
    ("ЛУК", ("ЛУК", "РЕПЧАТ", "ПОРЕЙ")),
    ("ПОМИДОР", ("ПОМИД", "ТОМАТ")),
    ("ОГУРЕЦ", ("ОГУРЦ",)),
    ("ЯБЛОКО", ("ЯБЛОК",)),
    ("ГРУША", ("ГРУШ",)),
    ("БАНАН", ("БАНАН",)),
    ("АПЕЛЬСИН", ("АПЕЛЬСИН", "АПЕЛЬС")),
    ("МАНДАРИН", ("МАНДАРИН",)),
    ("РИС", ("РИС",)),
    ("АНАНАС", ("АНАНАС",)),
)


def product_base_class(name):
    """
    Грубый класс товара (овощ/фрукт и т.д.) для сопоставления заказа и прихода.
    None — класс не распознан; дальше используется точное/нормализованное сравнение строк.
    """
    s = (_strip_common_retail_product_prefix(name) or "").strip().upper().replace("Ё", "Е")
    if not s:
        return None
    compact = "".join(s.split())
    for class_id, needles in _PRODUCT_BASE_CLASSES:
        for nd in needles:
            if nd in compact:
                return class_id
    return None


def resolve_party_outgoing_product_name(party_id, order_product_name):
    """
    Подобрать имя товара из прихода (party_items) для строки outgoing_items.
    Разрешаем разные подписи сети (ТСЧ/ДСК, фасовка), если совпадает класс (например картофель с картофелём).
    Не разрешаем: в заказе один класс (картофель), в приходе по партии другой (морковь).
    """
    order_raw = (order_product_name or "").strip()
    if not order_raw:
        return None, 0.0, "В заказе пустое название товара."
    bal = party_balance(party_id)
    if not bal:
        return None, 0.0, "По этой партии нет остатка ни по одному наименованию (проверьте приход и ранее проведённые списания)."

    oc = product_base_class(order_raw)
    key_order = _product_name_norm_key(order_raw)

    for b in bal:
        pn = (b.get("product_name") or "").strip()
        if pn == order_raw:
            return pn, float(b.get("rest_kg") or 0), None

    for b in bal:
        pn = (b.get("product_name") or "").strip()
        if _product_name_norm_key(pn) == key_order:
            return pn, float(b.get("rest_kg") or 0), None

    if oc:
        class_hits = [b for b in bal if product_base_class(b.get("product_name")) == oc]
        if len(class_hits) == 1:
            b = class_hits[0]
            pn = (b.get("product_name") or "").strip()
            return pn, float(b.get("rest_kg") or 0), None
        if len(class_hits) > 1:
            best = None
            for b in class_hits:
                if _product_name_norm_key((b.get("product_name") or "").strip()) == key_order:
                    best = b
                    break
            if best is None:
                best = max(class_hits, key=lambda x: float(x.get("rest_kg") or 0))
            pn = (best.get("product_name") or "").strip()
            return pn, float(best.get("rest_kg") or 0), None

        all_classes = [product_base_class((b.get("product_name") or "").strip()) for b in bal]
        if all(c for c in all_classes) and all(c != oc for c in all_classes):
            hint = ", ".join("«{}»".format((x.get("product_name") or "").strip()) for x in bal[:10])
            return None, 0.0, (
                "По заказу товар класса «{}», а в приходе по этой партии другие позиции: {}. "
                "Списать с этой партии нельзя — выберите партию с нужным товаром."
            ).format(oc, hint)

    if len(bal) == 1:
        b0 = bal[0]
        pn0 = (b0.get("product_name") or "").strip()
        pc = product_base_class(pn0)
        if oc and pc and oc != pc:
            return None, 0.0, (
                "В заказе «{}» (класс «{}»), в приходе по партии «{}» (класс «{}») — разные товары. "
                "Списание с этой партии запрещено."
            ).format(order_raw, oc, pn0, pc)
        return pn0, float(b0.get("rest_kg") or 0), None

    hint = ", ".join("«{}»".format((x.get("product_name") or "").strip()) for x in bal[:10])
    return None, 0.0, (
        "Название в заказе «{}» не удалось сопоставить с приходом по партии. "
        "На партии: {}. Уточните название в заказе или заведите отдельную строку прихода."
    ).format(order_raw, hint)


def party_eligible_receipt_keys_for_order_line(warehouse_id, order_line_id):
    """
    Пары (party_id, raw_product) — строки прихода на складе warehouse_id,
    с которых можно списать по строке заказа order_line_id: товар заказа
    сопоставим с приходом (resolve_party_outgoing_product_name), остаток
    по сопоставленной строке > 0. По одной записи на партию (какую строку
    прихода выбрал resolve).
    Возвращает (список словарей {party_id, raw_product, rest_kg}, None) или ([], сообщение об ошибке).
    """
    try:
        oid = int(order_line_id)
    except (TypeError, ValueError):
        return [], "Некорректный идентификатор строки заказа."
    order = retail_network_order_get(oid)
    if not order:
        return [], "Строка заказа не найдена."
    wid = int(warehouse_id)
    if int(order["warehouse_id"]) != wid:
        return [], "Заказ относится к другому складу."
    oname = (order.get("product_name") or "").strip()
    if not oname:
        return [], "В строке заказа нет названия товара."

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT DISTINCT id FROM parties WHERE warehouse_id = ?",
        (wid,),
    )
    party_ids = [int(r[0]) for r in cur.fetchall()]
    conn.close()

    out = []
    for pid in party_ids:
        stock_product, rest, err = resolve_party_outgoing_product_name(pid, oname)
        if err or not stock_product:
            continue
        if rest <= 0.001:
            continue
        out.append({
            "party_id": pid,
            "raw_product": (stock_product or "").strip(),
            "rest_kg": round(float(rest), 4),
        })
    return out, None


def outgoing_create_for_retail_order(retail_order_row_id, ship_date, lines, acting_warehouse_id=None):
    """
    Создать расход и строки списания по заказу торговой сети.
    lines: [{"party_id": int, "weight_kg": float}, ...]
    acting_warehouse_id: если задан (учётка склада), заказ должен быть этого склада.
    Возвращает (True, outgoing_id) или (False, текст ошибки).
    """
    order = retail_network_order_get(retail_order_row_id)
    if not order:
        return False, "Заказ не найден."
    wh_id = int(order["warehouse_id"])
    if acting_warehouse_id is not None and int(acting_warehouse_id) != wh_id:
        return False, "Этот заказ относится к другому складу."

    product_name = (order.get("product_name") or "").strip()
    if not product_name:
        return False, "В заказе не указано название товара."

    target_kg = float(order.get("weight_kg") or 0)
    shipped = retail_order_shipped_kg(retail_order_row_id)
    remaining = round(target_kg - shipped, 4)

    pos_lines = []
    for ln in lines:
        try:
            pid = int(ln.get("party_id"))
            w = float(ln.get("weight_kg") or 0)
        except (TypeError, ValueError):
            continue
        if w <= 0:
            continue
        pos_lines.append({"party_id": pid, "weight_kg": round(w, 4)})

    if not pos_lines:
        return False, "Укажите вес списания по хотя бы одной партии."

    total_line = sum(x["weight_kg"] for x in pos_lines)
    if total_line > remaining + 1e-4:
        return False, (
            "Сумма списания ({:.2f} кг) больше остатка по заказу ({:.2f} кг)."
        ).format(total_line, max(remaining, 0))

    for ln in pos_lines:
        p, _ = party_get(ln["party_id"], wh_id)
        if not p:
            return False, "Указанная партия не найдена на этом складе или не относится к заказу."
        party_tag = party_label_short(p, wh_id)
        stock_product, rest, rerr = resolve_party_outgoing_product_name(ln["party_id"], product_name)
        if stock_product is None:
            return False, rerr or "Не удалось сопоставить товар заказа с приходом по партии {}.".format(party_tag)
        if ln["weight_kg"] > rest + 1e-4:
            return False, (
                "По партии {} недостаточно остатка под списание (в приходе «{}», доступно {:.2f} кг; "
                "в заказе номенклатура «{}»)."
            ).format(party_tag, stock_product, rest, product_name)
        ln["stock_product_name"] = stock_product

    if not ship_date or not str(ship_date).strip():
        ship_date = date.today().isoformat()
    else:
        ship_date = str(ship_date).strip()

    order_label = (order.get("order_number") or "").strip() or "—"
    order_name = "Заказ №{} — {}".format(order_label, product_name[:120])

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO outgoings (warehouse_id, date, order_name, retail_network_order_id)
            VALUES (?, ?, ?, ?)
            """,
            (wh_id, ship_date, order_name, int(retail_order_row_id)),
        )
        outgoing_id = cur.lastrowid
        for ln in pos_lines:
            cur.execute(
                """
                INSERT INTO outgoing_items (outgoing_id, party_id, product_name, weight_kg)
                VALUES (?, ?, ?, ?)
                """,
                (outgoing_id, ln["party_id"], ln["stock_product_name"], ln["weight_kg"]),
            )
        conn.commit()
        return True, outgoing_id
    except Exception as exc:
        conn.rollback()
        return False, str(exc)
    finally:
        conn.close()


def retail_network_order_update(row_id, data, warehouse_id=None):
    """Обновить строку заказа. warehouse_id задан — только если заказ этого склада."""
    conn = get_db()
    cur = conn.cursor()
    fields = [
        "warehouse_id = ?",
        "order_date = ?",
        "order_number = ?",
        "shipment_date = ?",
        "arrival_date = ?",
        "product_name = ?",
        "weight_kg = ?",
        "position_price = ?",
        "retail_chain = ?",
        "dc_name = ?",
        "shipment_warehouse = ?",
        "logistics_type = ?",
    ]
    vals = [
        int(data["warehouse_id"]),
        data["order_date"] or "",
        (data.get("order_number") or "").strip(),
        (data.get("shipment_date") or "").strip() or None,
        (data.get("arrival_date") or "").strip() or None,
        data["product_name"] or "",
        float(data.get("weight_kg") or 0),
        float(data.get("position_price") or 0),
        (data.get("retail_chain") or "").strip() or None,
        (data.get("dc_name") or "").strip() or None,
        (data.get("shipment_warehouse") or "").strip() or None,
        (data.get("logistics_type") or "").strip() or None,
        int(row_id),
    ]
    sql = "UPDATE retail_network_orders SET {} WHERE id = ?".format(", ".join(fields))
    if warehouse_id is not None:
        sql += " AND warehouse_id = ?"
        vals.append(int(warehouse_id))
    cur.execute(sql, tuple(vals))
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def warehouse_count():
    """Количество зарегистрированных складов."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM warehouses")
    n = cur.fetchone()[0]
    conn.close()
    return n


def warehouse_create(data):
    """Регистрация склада. data: name, address, inn, kpp, ogrn, legal_name, legal_address, bank_details, login, password_hash.
    Если в БД уже есть партии/отгрузки без warehouse_id — привязываем их к этому складу (миграция)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO warehouses (name, address, inn, kpp, ogrn, legal_name, legal_address, bank_details, login, password_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data["name"], data.get("address") or "", data.get("inn") or "", data.get("kpp") or "",
        data.get("ogrn") or "", data.get("legal_name") or "", data.get("legal_address") or "",
        data.get("bank_details") or "", data["login"], data["password_hash"]
    ))
    wid = cur.lastrowid
    cur.execute("UPDATE parties SET warehouse_id = ? WHERE warehouse_id IS NULL", (wid,))
    cur.execute("UPDATE outgoings SET warehouse_id = ? WHERE warehouse_id IS NULL", (wid,))
    cur.execute("INSERT OR IGNORE INTO warehouse_counters (warehouse_id, next_party_seq) VALUES (?, 1)", (wid,))
    conn.commit()
    conn.close()
    return wid


def warehouse_get(warehouse_id):
    """Склад по id."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM warehouses WHERE id = ?", (warehouse_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def warehouse_get_by_login(login):
    """Склад по логину (для входа). Сравнение без учёта регистра латиницы."""
    raw = (login or "").strip()
    if not raw:
        return None
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM warehouses WHERE lower(login) = lower(?)",
        (raw,),
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def warehouses_list():
    """Список всех складов (для админа)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM warehouses ORDER BY name")
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def admin_count():
    """Количество учётных записей администратора."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM admin_users")
    n = cur.fetchone()[0]
    conn.close()
    return n


def admin_get_by_login(login):
    """Администратор по логину (без учёта регистра латиницы)."""
    raw = (login or "").strip()
    if not raw:
        return None
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM admin_users WHERE lower(login) = lower(?)", (raw,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def admin_create(login, password_hash):
    """Создать учётную запись администратора."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("INSERT INTO admin_users (login, password_hash) VALUES (?, ?)", (login.strip(), password_hash))
    aid = cur.lastrowid
    conn.commit()
    conn.close()
    return aid


def app_user_roles_list():
    """Список ролей для регистрации пользователей."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT code, title FROM user_roles WHERE code != 'manager' ORDER BY rowid")
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def app_user_get_by_login(login):
    """Пользователь приложения по логину (без учёта регистра латиницы)."""
    raw = (login or "").strip()
    if not raw:
        return None
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM app_users WHERE lower(login) = lower(?)", (raw,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def app_user_get(user_id):
    """Пользователь приложения по id."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM app_users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def app_user_create(data):
    """Создать пользователя приложения."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO app_users (full_name, login, password_hash, role_code, retail_chain_name, approved_by_admin, is_active)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        (data.get("full_name") or "").strip(),
        (data.get("login") or "").strip(),
        data["password_hash"],
        data["role_code"],
        (data.get("retail_chain_name") or "").strip() or None,
        1 if data.get("approved_by_admin") else 0,
        1 if data.get("is_active", True) else 0,
    ))
    uid = cur.lastrowid
    conn.commit()
    conn.close()
    return uid


def app_users_pending_list():
    """Заявки пользователей, ожидающие подтверждения администратора."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT u.id, u.full_name, u.login, u.created_at, r.title AS role_title, u.role_code, u.retail_chain_name
        FROM app_users u
        JOIN user_roles r ON r.code = u.role_code
        WHERE u.approved_by_admin = 0 AND u.role_code != 'administrator'
        ORDER BY u.id ASC
    """)
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def app_user_approve(user_id):
    """Подтвердить пользователя администратором."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE app_users SET approved_by_admin = 1 WHERE id = ? AND role_code != 'administrator'",
        (user_id,),
    )
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def _get_next_party_number(conn, warehouse_id):
    """Следующий номер партии = минимальный свободный (1, 2, 3…). После удаления В2 новый приход получит В2."""
    cur = conn.cursor()
    cur.execute("SELECT party_number FROM parties WHERE warehouse_id = ? AND party_number IS NOT NULL", (warehouse_id,))
    used = {row[0] for row in cur.fetchall()}
    n = 1
    while n in used:
        n += 1
    return n


def party_create(warehouse_id, data):
    """Создать партию прихода и вернуть id. Номер партии — минимальный свободный (при удалении В2 следующий будет В2)."""
    conn = get_db()
    cur = conn.cursor()
    party_number = _get_next_party_number(conn, warehouse_id)
    cur.execute("""
        INSERT INTO parties (warehouse_id, party_number, date, driver_name, car_brand, car_number, trailer_number,
                             driver_phone, supplier_name, logistics_name, logistics_price, pallet_kg)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        warehouse_id, party_number, data["date"], data["driver_name"], data["car_brand"], data["car_number"],
        data["trailer_number"], data["driver_phone"], data["supplier_name"],
        data["logistics_name"], data.get("logistics_price") or 0, data.get("pallet_kg") or 0
    ))
    pid = cur.lastrowid
    conn.commit()
    conn.close()
    return pid


def party_add_item(party_id, item):
    """Добавить товар в партию."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO party_items (party_id, product_name, gross_kg, tare_kg, net_kg, price, paid_weight_kg)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        party_id, item["product_name"], item["gross_kg"], item["tare_kg"], item["net_kg"],
        item.get("price") or 0, item.get("paid_weight_kg") or item.get("net_kg")
    ))
    conn.commit()
    conn.close()


def party_update(party_id, data):
    """Обновить данные партии (машина, водитель, поставщик и т.д.)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        UPDATE parties SET
            date = ?, driver_name = ?, car_brand = ?, car_number = ?,
            trailer_number = ?, driver_phone = ?, supplier_name = ?,
            logistics_name = ?, logistics_price = ?, pallet_kg = ?
        WHERE id = ?
    """, (
        data["date"], data["driver_name"], data["car_brand"], data["car_number"],
        data["trailer_number"], data["driver_phone"], data["supplier_name"],
        data["logistics_name"], data.get("logistics_price") or 0, data.get("pallet_kg") or 0, party_id
    ))
    conn.commit()
    conn.close()


def party_clear_items(party_id):
    """Удалить все позиции партии (перед перезаписью при редактировании)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM party_items WHERE party_id = ?", (party_id,))
    conn.commit()
    conn.close()


def party_has_outgoings(party_id):
    """Есть ли отгрузки по этой партии (нельзя удалить)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM outgoing_items WHERE party_id = ?", (party_id,))
    n = cur.fetchone()[0]
    conn.close()
    return n > 0


def _renumber_party_numbers(cur, warehouse_id):
    """Перенумеровать партии склада по порядку: В1, В2, В3… без пропусков (по дате и id)."""
    cur.execute(
        "SELECT id FROM parties WHERE warehouse_id = ? ORDER BY date, id",
        (warehouse_id,)
    )
    rows = cur.fetchall()
    for num, (pid,) in enumerate(rows, start=1):
        cur.execute("UPDATE parties SET party_number = ? WHERE id = ?", (num, pid))


def party_delete(party_id):
    """Удалить партию (приход). После удаления оставшиеся партии перенумеровываются: В4→В2, В5→В3 и т.д."""
    if party_has_outgoings(party_id):
        return False
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT warehouse_id FROM parties WHERE id = ?", (party_id,))
    row = cur.fetchone()
    warehouse_id = row[0] if row else None
    cur.execute("DELETE FROM party_items WHERE party_id = ?", (party_id,))
    cur.execute("DELETE FROM parties WHERE id = ?", (party_id,))
    if warehouse_id is not None:
        _renumber_party_numbers(cur, warehouse_id)
    conn.commit()
    conn.close()
    return True


def _normalize_car(s):
    """Номер машины без пробелов, верхний регистр для поиска."""
    if not s:
        return ""
    return "".join(c for c in s if c.isalnum()).upper()


def get_last_party_by_car(warehouse_id, car_number):
    """Последняя партия с таким номером машины (поиск по началу номера). Возвращает dict или None."""
    if not car_number or not car_number.strip():
        return None
    key = _normalize_car(car_number)
    if not key:
        return None
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, driver_name, driver_phone, car_brand, car_number, trailer_number FROM parties WHERE warehouse_id = ? AND car_number IS NOT NULL AND car_number != '' ORDER BY id DESC LIMIT 100",
        (warehouse_id,),
    )
    for r in cur.fetchall():
        stored = _normalize_car(r["car_number"] or "")
        if stored.startswith(key) or key in stored:
            conn.close()
            return dict(r)
    conn.close()
    return None


def get_last_party_by_driver(warehouse_id, driver_name):
    """Последняя партия с таким водителем (поиск по ФИО). Возвращает dict или None."""
    if not driver_name or not driver_name.strip():
        return None
    key = driver_name.strip().upper()
    if len(key) < 2:
        return None
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, driver_name, driver_phone, car_brand, car_number, trailer_number FROM parties WHERE warehouse_id = ? AND UPPER(TRIM(driver_name)) LIKE ? ORDER BY id DESC LIMIT 1",
        (warehouse_id, "%" + key + "%"),
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def parties_list(warehouse_id):
    """Список всех партий с суммарным нетто по партии (для одного склада)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT p.*, COALESCE(SUM(i.net_kg), 0) AS total_net
        FROM parties p
        LEFT JOIN party_items i ON i.party_id = p.id
        WHERE p.warehouse_id = ?
        GROUP BY p.id
        ORDER BY p.date ASC, p.id ASC
    """, (warehouse_id,))
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def parties_list_all():
    """Список приходов со всех складов (для администратора). С названием склада."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT p.*, w.name AS warehouse_name, COALESCE(SUM(i.net_kg), 0) AS total_net
        FROM parties p
        LEFT JOIN warehouses w ON w.id = p.warehouse_id
        LEFT JOIN party_items i ON i.party_id = p.id
        GROUP BY p.id
        ORDER BY p.date ASC, p.id ASC
    """)
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def admin_table_rows():
    """Таблица приходов: одна строка на (партия + товар), общий вес брутто/тары/нетто по позиции, не по паллету."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT
            p.id AS party_id, p.party_number, p.warehouse_id, p.pallet_kg,
            p.date, p.driver_name, p.car_brand, p.car_number, p.trailer_number, p.driver_phone, p.supplier_name,
            w.name AS warehouse_name,
            pi.product_name,
            SUM(pi.gross_kg) AS gross_kg,
            SUM(pi.tare_kg) AS tare_kg,
            SUM(pi.net_kg) AS net_kg,
            MIN(pi.price) AS price,
            MIN(pi.paid_weight_kg) AS paid_weight_kg,
            GROUP_CONCAT(pi.id) AS item_ids
        FROM party_items pi
        JOIN parties p ON p.id = pi.party_id
        LEFT JOIN warehouses w ON w.id = p.warehouse_id
        GROUP BY p.id, pi.product_name
        ORDER BY p.date ASC, p.id ASC, pi.product_name
    """)
    rows = cur.fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        ids = d.get("item_ids") or ""
        d["item_ids"] = [int(x) for x in ids.split(",") if x.strip()]
        d["item_id"] = d["item_ids"][0] if d["item_ids"] else None
        result.append(d)
    return result


def admin_table_rows_for_warehouse(warehouse_id):
    """Та же сетка «таблицы приходов», только строки одного склада (для вкладки «Партийный учёт»)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT
            p.id AS party_id, p.party_number, p.warehouse_id, p.pallet_kg,
            p.date, p.driver_name, p.car_brand, p.car_number, p.trailer_number, p.driver_phone, p.supplier_name,
            w.name AS warehouse_name,
            pi.product_name,
            SUM(pi.gross_kg) AS gross_kg,
            SUM(pi.tare_kg) AS tare_kg,
            SUM(pi.net_kg) AS net_kg,
            MIN(pi.price) AS price,
            MIN(pi.paid_weight_kg) AS paid_weight_kg,
            GROUP_CONCAT(pi.id) AS item_ids
        FROM party_items pi
        JOIN parties p ON p.id = pi.party_id
        LEFT JOIN warehouses w ON w.id = p.warehouse_id
        WHERE p.warehouse_id = ?
        GROUP BY p.id, pi.product_name
        ORDER BY p.date ASC, p.id ASC, pi.product_name
    """, (int(warehouse_id),))
    rows = cur.fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        ids = d.get("item_ids") or ""
        d["item_ids"] = [int(x) for x in ids.split(",") if x.strip()]
        d["item_id"] = d["item_ids"][0] if d["item_ids"] else None
        result.append(d)
    return result


def party_accounting_grid_rows(warehouse_id):
    """
    Сетка как в файле «ПАРТИЙНЫЙ УЧЕТ.xlsx»: приёмка (дата, поставщик, авто, сырьё, склад, вес),
    блок партии (№ партии, остаток, доля остатка), отгрузка (заказ, № партии сырья, номенклатура,
    затраченное сырьё, доли от партии и от заказа).
    Одна строка = одна строка списания (outgoing_items) либо строка только прихода, если списаний нет.
    Для нескольких отгрузок с одной и той же строкой прихода (та же партия и сырьё) блок «Приёмка» и
    «Партия / остаток» показывается только в первой строке; в поле hide_receipt_dup отмечаются продолжения.
    """
    wid = int(warehouse_id)
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            pi.party_id,
            pi.product_name AS raw_product,
            SUM(pi.net_kg) AS in_kg,
            p.date AS op_date,
            p.supplier_name,
            p.car_number,
            p.party_number,
            w.name AS warehouse_name
        FROM party_items pi
        JOIN parties p ON p.id = pi.party_id
        JOIN warehouses w ON w.id = p.warehouse_id
        WHERE p.warehouse_id = ?
        GROUP BY pi.party_id, pi.product_name, p.date, p.supplier_name, p.car_number, p.party_number, w.name
        """,
        (wid,),
    )
    incoming = [dict(r) for r in cur.fetchall()]
    inc_map = {(r["party_id"], r["raw_product"]): r for r in incoming}

    def rest_kg(party_id, product_name):
        cur.execute(
            """
            SELECT
                (SELECT COALESCE(SUM(net_kg), 0) FROM party_items WHERE party_id = ? AND product_name = ?)
                - (SELECT COALESCE(SUM(oi.weight_kg), 0) FROM outgoing_items oi
                   JOIN outgoings o ON o.id = oi.outgoing_id
                   WHERE oi.party_id = ? AND oi.product_name = ? AND o.warehouse_id = ?)
            """,
            (party_id, product_name, party_id, product_name, wid),
        )
        return round(float(cur.fetchone()[0] or 0), 4)

    rest_map = {(r["party_id"], r["raw_product"]): rest_kg(r["party_id"], r["raw_product"]) for r in incoming}

    cur.execute(
        """
        SELECT
            oi.id AS oi_id,
            oi.party_id,
            oi.product_name AS ship_product,
            oi.weight_kg AS consumed_kg,
            o.date AS ship_date,
            o.order_name,
            o.retail_network_order_id,
            r.order_number,
            r.weight_kg AS order_line_weight_kg,
            r.product_name AS order_line_product
        FROM outgoing_items oi
        JOIN outgoings o ON o.id = oi.outgoing_id
        LEFT JOIN retail_network_orders r ON r.id = o.retail_network_order_id
        WHERE o.warehouse_id = ?
        ORDER BY o.date, o.id, oi.id
        """,
        (wid,),
    )
    out_rows = [dict(r) for r in cur.fetchall()]

    def party_meta(party_id):
        cur.execute(
            """
            SELECT p.date, p.supplier_name, p.car_number, p.party_number, w.name
            FROM parties p
            JOIN warehouses w ON w.id = p.warehouse_id
            WHERE p.id = ? AND p.warehouse_id = ?
            """,
            (party_id, wid),
        )
        row = cur.fetchone()
        if not row:
            return None
        return {
            "op_date": row[0],
            "supplier_name": row[1] or "",
            "car_number": row[2] or "",
            "party_number": row[3],
            "warehouse_name": row[4] or "",
        }

    keys_with_out = set()
    grid = []

    def frac(num, den):
        if den is None or den <= 0:
            return None
        return round(float(num) / float(den), 8)

    for o in out_rows:
        key = (o["party_id"], o["ship_product"])
        keys_with_out.add(key)
        inc = inc_map.get(key)
        if inc:
            op_date = inc["op_date"]
            supplier = inc["supplier_name"] or ""
            car_no = inc["car_number"] or ""
            raw_material = inc["raw_product"]
            wh_name = inc["warehouse_name"] or ""
            in_kg = float(inc["in_kg"] or 0)
            party_num = inc["party_number"]
        else:
            pm = party_meta(o["party_id"])
            if not pm:
                continue
            op_date = pm["op_date"]
            supplier = pm["supplier_name"]
            car_no = pm["car_number"]
            raw_material = o["ship_product"] or ""
            wh_name = pm["warehouse_name"]
            cur.execute(
                "SELECT COALESCE(SUM(net_kg), 0) FROM party_items WHERE party_id = ? AND product_name = ?",
                (o["party_id"], o["ship_product"]),
            )
            in_kg = float(cur.fetchone()[0] or 0)
            party_num = pm["party_number"]
            key2 = (o["party_id"], o["ship_product"])
            if key2 not in rest_map:
                rest_map[key2] = rest_kg(o["party_id"], o["ship_product"])

        rest = rest_map.get(key, rest_kg(o["party_id"], o["ship_product"]))
        consumed = float(o["consumed_kg"] or 0)
        order_ref = (o.get("order_number") or "").strip() or (o.get("order_name") or "").strip() or "—"
        order_w = o.get("order_line_weight_kg")
        if order_w is not None:
            try:
                order_w = float(order_w)
            except (TypeError, ValueError):
                order_w = None
        else:
            order_w = None

        grid.append({
            "party_id": o["party_id"],
            "oi_id": o["oi_id"],
            "op_date": op_date,
            "supplier": supplier,
            "car_no": car_no,
            "raw_material": raw_material,
            "warehouse_name": wh_name,
            "delivered_weight": in_kg,
            "party_number": party_num,
            "stock_party_kg": rest,
            "share_rest": frac(rest, in_kg) if in_kg > 0 else None,
            "order_ref": order_ref,
            "ship_party_number": party_num,
            "nomenclature": (
                (o.get("order_line_product") or "").strip() or (o.get("ship_product") or "")
            ),
            "consumed_kg": consumed,
            "share_from_party": frac(consumed, in_kg) if in_kg > 0 else None,
            "share_from_order": frac(consumed, order_w) if order_w is not None and order_w > 0 else None,
            "ship_date": o.get("ship_date"),
        })

    for inc in incoming:
        key = (inc["party_id"], inc["raw_product"])
        if key in keys_with_out:
            continue
        in_kg = float(inc["in_kg"] or 0)
        rest = rest_map.get(key, rest_kg(inc["party_id"], inc["raw_product"]))
        grid.append({
            "party_id": inc["party_id"],
            "oi_id": None,
            "op_date": inc["op_date"],
            "supplier": inc["supplier_name"] or "",
            "car_no": inc["car_number"] or "",
            "raw_material": inc["raw_product"],
            "warehouse_name": inc["warehouse_name"] or "",
            "delivered_weight": in_kg,
            "party_number": inc["party_number"],
            "stock_party_kg": rest,
            "share_rest": frac(rest, in_kg) if in_kg > 0 else None,
            "order_ref": "",
            "ship_party_number": None,
            "nomenclature": "",
            "consumed_kg": None,
            "share_from_party": None,
            "share_from_order": None,
            "ship_date": None,
        })

    conn.close()

    def sort_key(row):
        od = row.get("op_date") or ""
        if hasattr(od, "isoformat"):
            od = od.isoformat()
        sd = row.get("ship_date") or ""
        if hasattr(sd, "isoformat"):
            sd = sd.isoformat()
        pn = row.get("party_number")
        try:
            pn = int(pn) if pn is not None else 0
        except (TypeError, ValueError):
            pn = 0
        oid = row.get("oi_id") or 0
        return (str(od), pn, row.get("raw_material") or "", str(sd), oid)

    grid.sort(key=sort_key)

    # Не дублировать приёмку и блок партии: при нескольких отгрузках с одной строки прихода
    # (одинаковые party_id и наименование сырья) показываем левую часть только у первой строки отгрузки.
    seen_shipped_receipt = set()
    for r in grid:
        if r.get("oi_id") is None:
            r["hide_receipt_dup"] = False
            continue
        key = (int(r["party_id"]), (r.get("raw_material") or "").strip())
        if key in seen_shipped_receipt:
            r["hide_receipt_dup"] = True
        else:
            seen_shipped_receipt.add(key)
            r["hide_receipt_dup"] = False

    return grid


def party_update_supplier_for_warehouse(party_id, value, warehouse_id):
    """Поставщик в ячейке таблицы — только если партия на этом складе."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE parties SET supplier_name = ? WHERE id = ? AND warehouse_id = ?",
        (str(value or "").strip(), int(party_id), int(warehouse_id)),
    )
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def party_item_belongs_to_warehouse(item_id, warehouse_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT 1 FROM party_items pi
        JOIN parties p ON p.id = pi.party_id
        WHERE pi.id = ? AND p.warehouse_id = ?
    """, (int(item_id), int(warehouse_id)))
    ok = cur.fetchone() is not None
    conn.close()
    return ok


def party_update_field(party_id, field, value):
    """Обновить одно поле партии (для редактирования в ячейке)."""
    allowed = {"date", "driver_name", "car_brand", "car_number", "trailer_number", "driver_phone", "supplier_name"}
    if field not in allowed:
        return False
    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"UPDATE parties SET {field} = ? WHERE id = ?", (value, party_id))
    conn.commit()
    conn.close()
    return True


def party_update_logistics_fields(party_id, warehouse_id, field, value):
    """Обновить logistics_name или logistics_price только если партия принадлежит складу (или warehouse_id None = админ)."""
    if field not in ("logistics_name", "logistics_price"):
        return False
    conn = get_db()
    cur = conn.cursor()
    if warehouse_id is not None:
        cur.execute(
            f"UPDATE parties SET {field} = ? WHERE id = ? AND warehouse_id = ?",
            (value, party_id, warehouse_id),
        )
    else:
        cur.execute(f"UPDATE parties SET {field} = ? WHERE id = ?", (value, party_id))
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def party_item_update_field(item_id, field, value):
    """Обновить одно поле позиции прихода. При изменении gross_kg или tare_kg пересчитывается net_kg."""
    allowed = {"product_name", "gross_kg", "tare_kg", "net_kg", "price", "paid_weight_kg"}
    if field not in allowed:
        return False
    conn = get_db()
    cur = conn.cursor()
    if field in ("gross_kg", "tare_kg"):
        cur.execute("SELECT party_id FROM party_items WHERE id = ?", (item_id,))
        r = cur.fetchone()
        if not r:
            conn.close()
            return False
        cur.execute("SELECT pallet_kg FROM parties WHERE id = ?", (r[0],))
        pl = cur.fetchone()
        pallet_kg = (pl[0] or 0) if pl else 0
        cur.execute("SELECT gross_kg, tare_kg FROM party_items WHERE id = ?", (item_id,))
        row = cur.fetchone()
        gross = float(value) if field == "gross_kg" else (row[0] or 0)
        tare = float(value) if field == "tare_kg" else (row[1] or 0)
        net = max(0, gross - pallet_kg - tare)
        cur.execute("UPDATE party_items SET gross_kg = ?, tare_kg = ?, net_kg = ? WHERE id = ?", (gross, tare, round(net, 2), item_id))
    else:
        if field == "product_name":
            cur.execute("UPDATE party_items SET product_name = ? WHERE id = ?", (str(value).strip(), item_id))
        else:
            try:
                val_float = float(value)
            except (TypeError, ValueError):
                val_float = 0
            cur.execute("UPDATE party_items SET {} = ? WHERE id = ?".format(field), (val_float, item_id))
    conn.commit()
    conn.close()
    return True


def party_get(party_id, warehouse_id):
    """Одна партия и её товары. Если warehouse_id None — любая партия (для админа)."""
    conn = get_db()
    cur = conn.cursor()
    if warehouse_id is not None:
        cur.execute("SELECT * FROM parties WHERE id = ? AND warehouse_id = ?", (party_id, warehouse_id))
    else:
        cur.execute("SELECT * FROM parties WHERE id = ?", (party_id,))
    p = cur.fetchone()
    if not p:
        conn.close()
        return None, []
    cur.execute("SELECT * FROM party_items WHERE party_id = ? ORDER BY id", (party_id,))
    items = cur.fetchall()
    conn.close()
    return dict(p), [dict(i) for i in items]


def stock_by_product(warehouse_id):
    """Остатки по названию товара (все партии склада)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        WITH inflow AS (
            SELECT pi.product_name, pi.party_id,
                   MAX(p.party_number) AS party_number,
                   SUM(pi.net_kg) AS net
            FROM party_items pi
            JOIN parties p ON p.id = pi.party_id
            WHERE p.warehouse_id = ?
            GROUP BY pi.party_id, pi.product_name
        ),
        outflow AS (
            SELECT oi.product_name, oi.party_id, SUM(oi.weight_kg) AS w
            FROM outgoing_items oi
            JOIN outgoings o ON o.id = oi.outgoing_id
            WHERE o.warehouse_id = ?
            GROUP BY oi.party_id, oi.product_name
        )
        SELECT i.product_name, i.party_id, i.party_number,
               i.net AS in_kg,
               COALESCE(o.w, 0) AS out_kg,
               (i.net - COALESCE(o.w, 0)) AS rest_kg
        FROM inflow i
        LEFT JOIN outflow o ON i.party_id = o.party_id AND i.product_name = o.product_name
        WHERE (i.net - COALESCE(o.w, 0)) > 0.001
        ORDER BY i.product_name, i.party_id
    """, (warehouse_id, warehouse_id))
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def stock_rows_for_product(warehouse_id, product_name):
    """Остатки по партиям только для указанного названия товара (как в БД)."""
    pn = (product_name or "").strip()
    return [r for r in stock_by_product(warehouse_id) if (r.get("product_name") or "").strip() == pn]


def retail_writeoff_history_rows(warehouse_id=None):
    """
    Журнал списаний по заказам торговых сетей (плоская таблица).
    Одна строка — одна позиция outgoing_items в документе расхода, привязанном к строке заказа.
    warehouse_id None — все склады (для администратора).
    """
    conn = get_db()
    cur = conn.cursor()
    sql = """
        SELECT
            o.id AS outgoing_id,
            o.date AS ship_date,
            o.order_name AS outgoing_title,
            o.retail_network_order_id AS order_row_id,
            o.warehouse_id,
            w.name AS warehouse_name,
            r.order_number,
            r.order_date,
            r.retail_chain,
            r.product_name AS order_product_name,
            oi.party_id,
            p.party_number,
            oi.weight_kg AS written_off_kg,
            oi.id AS outgoing_item_id
        FROM outgoings o
        JOIN warehouses w ON w.id = o.warehouse_id
        JOIN retail_network_orders r ON r.id = o.retail_network_order_id
        JOIN outgoing_items oi ON oi.outgoing_id = o.id
        JOIN parties p ON p.id = oi.party_id
        WHERE o.retail_network_order_id IS NOT NULL
    """
    if warehouse_id is not None:
        cur.execute(sql + " AND o.warehouse_id = ? ORDER BY o.date DESC, o.id DESC, oi.id", (int(warehouse_id),))
    else:
        cur.execute(sql + " ORDER BY o.date DESC, o.id DESC, oi.id")
    rows = cur.fetchall()
    conn.close()
    return [dict(x) for x in rows]


def stock_total_by_product(warehouse_id):
    """Остаток по товару (суммарно по всем партиям склада)."""
    rows = stock_by_product(warehouse_id)
    by_name = {}
    for r in rows:
        name = r["product_name"]
        by_name[name] = by_name.get(name, 0) + r["rest_kg"]
    return [{"product_name": k, "rest_kg": round(v, 2)} for k, v in sorted(by_name.items())]


def party_balance(party_id):
    """По партии: остаток по каждому товару (приход - расход)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT pi.product_name,
               SUM(pi.net_kg) AS in_kg,
               (SELECT COALESCE(SUM(oi.weight_kg), 0) FROM outgoing_items oi
                WHERE oi.party_id = ? AND oi.product_name = pi.product_name) AS out_kg
        FROM party_items pi
        WHERE pi.party_id = ?
        GROUP BY pi.product_name
    """, (party_id, party_id))
    rows = cur.fetchall()
    conn.close()
    return [
        {"product_name": r["product_name"], "rest_kg": round(r["in_kg"] - r["out_kg"], 2)}
        for r in rows if (r["in_kg"] - r["out_kg"]) > 0.001
    ]


def chat_global_room_id():
    """Id комнаты «Общий чат»."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM chat_rooms WHERE kind = 'global' LIMIT 1")
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def chat_participant_label(participant_key):
    """Подпись участника для UI: ФИО / склад / админ."""
    if not participant_key or ":" not in participant_key:
        return participant_key or "?"
    kind, _, rest = participant_key.partition(":")
    try:
        pid = int(rest)
    except ValueError:
        return participant_key
    if kind == "admin":
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT login FROM admin_users WHERE id = ?", (pid,))
        row = cur.fetchone()
        conn.close()
        return "Админ: {}".format(row[0]) if row else "Админ #{}".format(pid)
    if kind == "warehouse":
        w = warehouse_get(pid)
        if w:
            return "{} ({})".format(w.get("name") or "Склад", w.get("login") or "")
        return "Склад #{}".format(pid)
    if kind == "app_user":
        u = app_user_get(pid)
        if u:
            rtitles = {r["code"]: r["title"] for r in app_user_roles_list()}
            role = rtitles.get(u.get("role_code"), u.get("role_code"))
            return "{} — {}".format(u.get("full_name") or u.get("login"), role)
        return "Пользователь #{}".format(pid)
    return participant_key


def chat_all_participant_keys():
    """Все учётные записи, которые могут войти в систему (для списка личных чатов)."""
    keys = []
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM admin_users ORDER BY login")
    for r in cur.fetchall():
        keys.append("admin:{}".format(r[0]))
    cur.execute("SELECT id FROM warehouses ORDER BY name")
    for r in cur.fetchall():
        keys.append("warehouse:{}".format(r[0]))
    cur.execute(
        "SELECT id FROM app_users WHERE approved_by_admin = 1 AND is_active = 1 ORDER BY full_name"
    )
    for r in cur.fetchall():
        keys.append("app_user:{}".format(r[0]))
    conn.close()
    return keys


def chat_can_access_room(participant_key, room_id):
    """Проверка доступа к комнате."""
    if not participant_key:
        return False
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT kind FROM chat_rooms WHERE id = ?", (room_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return False
    if row[0] == "global":
        conn.close()
        return True
    cur.execute(
        "SELECT 1 FROM chat_room_members WHERE room_id = ? AND participant_key = ?",
        (room_id, participant_key),
    )
    ok = cur.fetchone() is not None
    conn.close()
    return ok


def chat_direct_room_get_or_create(key_a, key_b):
    """Личный чат между двумя участниками (ключи вида admin:1, warehouse:2, app_user:3)."""
    if not key_a or not key_b or key_a == key_b:
        return None
    k1, k2 = sorted([key_a, key_b])
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT m1.room_id FROM chat_room_members m1
        INNER JOIN chat_room_members m2 ON m1.room_id = m2.room_id
            AND m1.participant_key < m2.participant_key
        INNER JOIN chat_rooms r ON r.id = m1.room_id AND r.kind = 'direct'
        WHERE m1.participant_key = ? AND m2.participant_key = ?
    """, (k1, k2))
    row = cur.fetchone()
    if row:
        rid = row[0]
        conn.close()
        return rid
    cur.execute("INSERT INTO chat_rooms (kind, title) VALUES ('direct', NULL)")
    rid = cur.lastrowid
    cur.execute(
        "INSERT INTO chat_room_members (room_id, participant_key) VALUES (?, ?), (?, ?)",
        (rid, k1, rid, k2),
    )
    conn.commit()
    conn.close()
    return rid


def chat_rooms_sidebar(participant_key):
    """Комнаты для боковой панели: общая + личные, с последним сообщением."""
    gid = chat_global_room_id()
    if not gid:
        return []
    conn = get_db()
    cur = conn.cursor()

    def last_msg(room_id):
        cur.execute(
            """
            SELECT id, sender_key, body, created_at FROM chat_messages
            WHERE room_id = ? ORDER BY id DESC LIMIT 1
            """,
            (room_id,),
        )
        m = cur.fetchone()
        if not m:
            return None
        return {"id": m[0], "sender_key": m[1], "body": m[2], "created_at": m[3]}

    rooms_out = []
    cur.execute("SELECT id, kind, title FROM chat_rooms WHERE id = ?", (gid,))
    g = cur.fetchone()
    if g:
        lm = last_msg(g[0])
        preview = ""
        if lm:
            preview = (lm["body"] or "").strip() or "📎 файл"
            if lm["sender_key"] == participant_key:
                preview = "Вы: {}".format(preview[:80])
            else:
                preview = "{}: {}".format(
                    chat_participant_label(lm["sender_key"])[:20], preview[:60]
                )
        rooms_out.append({
            "id": g[0],
            "kind": "global",
            "title": g[2] or "Общий чат",
            "preview": preview,
            "last_at": lm["created_at"] if lm else None,
            "peer_key": None,
        })

    cur.execute(
        """
        SELECT r.id, r.kind, r.title, m.participant_key
        FROM chat_rooms r
        JOIN chat_room_members m ON m.room_id = r.id AND m.participant_key = ?
        JOIN chat_room_members m2 ON m2.room_id = r.id AND m2.participant_key != ?
        WHERE r.kind = 'direct'
        """,
        (participant_key, participant_key),
    )
    for r in cur.fetchall():
        rid, kind, title, peer = r[0], r[1], r[2], r[3]
        lm = last_msg(rid)
        peer_label = chat_participant_label(peer)
        preview = ""
        if lm:
            preview = (lm["body"] or "").strip() or "📎 файл"
            if lm["sender_key"] == participant_key:
                preview = "Вы: {}".format(preview[:80])
            else:
                preview = preview[:100]
        rooms_out.append({
            "id": rid,
            "kind": "direct",
            "title": peer_label,
            "preview": preview,
            "last_at": lm["created_at"] if lm else None,
            "peer_key": peer,
        })

    conn.close()
    gitem = next((i for i in rooms_out if i["kind"] == "global"), None)
    rest = [i for i in rooms_out if i["kind"] != "global"]
    rest.sort(key=lambda x: (x["last_at"] or "", x["id"]), reverse=True)
    out = []
    if gitem:
        out.append(gitem)
    out.extend(rest)
    return out


def chat_messages_list(room_id, after_id=None, limit=80):
    """Сообщения комнаты (по возрастанию id)."""
    conn = get_db()
    cur = conn.cursor()
    if after_id:
        cur.execute(
            """
            SELECT id, room_id, sender_key, body, created_at FROM chat_messages
            WHERE room_id = ? AND id > ?
            ORDER BY id ASC LIMIT ?
            """,
            (room_id, after_id, limit),
        )
    else:
        cur.execute(
            """
            SELECT id, room_id, sender_key, body, created_at FROM chat_messages
            WHERE room_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (room_id, limit),
        )
        rows = list(reversed(cur.fetchall()))
        conn.close()
        return chat_messages_attachments_batch([dict(r) for r in rows])
    rows = cur.fetchall()
    conn.close()
    return chat_messages_attachments_batch([dict(r) for r in rows])


def chat_messages_attachments_batch(messages):
    """Прикрепить к каждому сообщению список файлов."""
    if not messages:
        return []
    conn = get_db()
    cur = conn.cursor()
    ids = [m["id"] for m in messages]
    ph = ",".join("?" * len(ids))
    cur.execute(
        """
        SELECT id, message_id, stored_name, original_name, mime, size_bytes
        FROM chat_message_files WHERE message_id IN ({})
        ORDER BY id
        """.format(ph),
        ids,
    )
    by_mid = {}
    for r in cur.fetchall():
        d = dict(r)
        mid = d.pop("message_id")
        by_mid.setdefault(mid, []).append(d)
    conn.close()
    for m in messages:
        m["files"] = by_mid.get(m["id"], [])
    return messages


def chat_message_create(room_id, sender_key, body):
    """Создать сообщение; вернуть id."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO chat_messages (room_id, sender_key, body) VALUES (?, ?, ?)",
        (room_id, sender_key, (body or "").strip() or None),
    )
    mid = cur.lastrowid
    conn.commit()
    conn.close()
    return mid


def chat_message_add_file(message_id, stored_name, original_name, mime, size_bytes):
    """Привязать файл к сообщению."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO chat_message_files (message_id, stored_name, original_name, mime, size_bytes)
        VALUES (?, ?, ?, ?, ?)
        """,
        (message_id, stored_name, original_name, mime, size_bytes),
    )
    fid = cur.lastrowid
    conn.commit()
    conn.close()
    return fid


def chat_file_get(file_id):
    """Метаданные файла для выдачи."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT f.id, f.message_id, f.stored_name, f.original_name, f.mime, f.size_bytes, m.room_id
        FROM chat_message_files f
        JOIN chat_messages m ON m.id = f.message_id
        WHERE f.id = ?
        """,
        (file_id,),
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def chat_room_kind(room_id):
    """'global' | 'direct' | None."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT kind FROM chat_rooms WHERE id = ?", (room_id,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def chat_room_max_message_id(room_id):
    """Максимальный id сообщения в комнате (0, если пусто)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM chat_messages WHERE room_id = ?", (room_id,))
    n = int(cur.fetchone()[0] or 0)
    conn.close()
    return n


def chat_read_mark(room_id, participant_key, up_to_message_id):
    """Отметить прочитанным до указанного сообщения (курсор не уменьшается)."""
    target = int(up_to_message_id)
    if target <= 0 or not participant_key:
        return
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT last_read_message_id FROM chat_room_reads WHERE room_id = ? AND participant_key = ?",
        (room_id, participant_key),
    )
    row = cur.fetchone()
    prev = int(row[0]) if row else 0
    new_val = max(prev, target)
    if new_val == prev and row:
        conn.close()
        return
    if row:
        cur.execute(
            "UPDATE chat_room_reads SET last_read_message_id = ? WHERE room_id = ? AND participant_key = ?",
            (new_val, room_id, participant_key),
        )
    else:
        cur.execute(
            "INSERT INTO chat_room_reads (room_id, participant_key, last_read_message_id) VALUES (?, ?, ?)",
            (room_id, participant_key, new_val),
        )
    conn.commit()
    conn.close()


def chat_peer_last_read_direct(room_id, my_key):
    """Для личного чата: last_read_message_id собеседника (для «прочитано»). Иначе None."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT kind FROM chat_rooms WHERE id = ?", (room_id,))
    row = cur.fetchone()
    if not row or row[0] != "direct":
        conn.close()
        return None
    cur.execute(
        "SELECT participant_key FROM chat_room_members WHERE room_id = ? AND participant_key != ?",
        (room_id, my_key),
    )
    peer = cur.fetchone()
    if not peer:
        conn.close()
        return None
    cur.execute(
        "SELECT last_read_message_id FROM chat_room_reads WHERE room_id = ? AND participant_key = ?",
        (room_id, peer[0]),
    )
    r2 = cur.fetchone()
    conn.close()
    return int(r2[0]) if r2 else 0
