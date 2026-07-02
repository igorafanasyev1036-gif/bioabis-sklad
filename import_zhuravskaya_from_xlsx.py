# -*- coding: utf-8 -*-
"""Импорт приходов из «СПИСОК ПРИХОДОВ ЖУРАВСКАЯ.xlsx» (лист «Лист2») на склад Журавская.

Пустые «НЕТ» в текстовых полях заменяются сгенерированными данными.
Пустые брутто/тара добиваются от нетто (типичная тара ~1.8%% нетто).
«Вес Нетто» из файла — основной для учёта: если он указан, не пересчитываем из брутто−тара
(в таблице бывают расхождения колонок; суммы по нетто совпадут с Excel).
Строка без ФИО (пусто) — вторая позиция в той же партии, что и строка выше.

Опционально колонка номера партии (Ж1, Ж2, …): номер берётся со строки с ФИО;
при двух товарах в одной машине объединяем строки в одну партию — используется номер первой строки.

Повторный импорт: python import_zhuravskaya_from_xlsx.py --replace
(удаляет все партии склада Журавская и связанные строки расхода по этим партиям)."""
import argparse
import os
import re
import sys

import pandas as pd
from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import get_db, warehouse_create, _get_next_party_number  # noqa: E402

DEFAULT_XLSX = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "СПИСОК ПРИХОДОВ ЖУРАВСКАЯ.xlsx")
)

SYNTH_NAMES = (
    "Иванов И.П.", "Петров С.В.", "Сидоров А.Н.", "Козлов Д.М.", "Новикова Е.Р.",
    "Смирнов О.Л.", "Кузнецов В.Г.", "Попов И.С.", "Васильев К.Ю.", "Михайлов П.Т.",
    "Фёдоров Н.К.", "Морозов Б.А.", "Волков Е.Д.", "Алексеев Ю.Ф.", "Лебедев М.З.",
)

SYNTH_BRANDS = (
    "МАН", "ДАФ", "VOLVO", "SCANIA", "КАМАЗ", "МАЗ", "МЕРСЕДЕС", "IVECO", "RENAULT", "ФОРД",
)


def format_product_name(s):
    """Как в app.py: одно « 1 КГ» в конце."""
    if not s or not isinstance(s, str):
        return ""
    s = " ".join(s.split()).strip().upper()
    if not s:
        return ""
    suffix = " 1 КГ"
    tail = re.compile(r"(?:\s+1\s*(?:КГ|KG)|\s*1КГ)+\s*$", re.IGNORECASE)
    prev = None
    while prev != s:
        prev = s
        s = tail.sub("", s).rstrip()
    if not s:
        return ""
    return s + suffix


def format_phone_digits_to_display(digits):
    digits = "".join(c for c in str(digits) if c.isdigit())
    if len(digits) == 10 and digits[0] == "9":
        digits = "8" + digits
    elif len(digits) == 11 and digits[0] == "7":
        digits = "8" + digits[1:]
    if len(digits) >= 11:
        digits = digits[:11]
    if len(digits) == 11 and digits[0] == "8":
        return digits[0] + "-" + digits[1:4] + "-" + digits[4:7] + "-" + digits[7:9] + "-" + digits[9:11]
    return digits


def format_phone(s):
    if not s or not isinstance(s, str):
        return ""
    digits = "".join(c for c in s if c.isdigit())
    if not digits:
        return str(s).strip()
    return format_phone_digits_to_display(digits)


def is_net_marker(val):
    if pd.isna(val):
        return True
    t = str(val).strip().upper()
    return t in ("НЕТ", "НЕТ.", "-", "—")


def text_or_synth(val, synth):
    if pd.isna(val) or is_net_marker(val):
        return synth()
    s = str(val).strip()
    return s if s else synth()


def parse_float(val):
    if pd.isna(val):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def resolve_weights(gross_raw, tare_raw, net_raw, seq):
    """Вернуть (gross, tare, net). Нетто из файла не пересчитываем, если оно задано числом."""
    g = parse_float(gross_raw)
    t = parse_float(tare_raw)
    n = parse_float(net_raw)

    if n is not None:
        if g is None and t is None:
            t = max(15.0, round(n * 0.018, 1))
            g = round(n + t, 2)
        elif g is None and t is not None:
            g = round(n + t, 2)
        elif t is None and g is not None:
            t = round(max(0.0, g - n), 2)
        elif g is not None and t is not None:
            pass
        return round(g or 0, 2), round(t or 0, 2), round(n, 2)

    if g is not None and t is not None:
        n = max(0.0, round(g - t, 2))
        return round(g, 2), round(t, 2), n

    if n is None:
        g = g or (20000.0 + (seq % 500))
        t = t if t is not None else max(15.0, round(g * 0.019, 1))
        n = max(0.0, round(g - t, 2))
        return round(g, 2), round(t, 2), n

    return round(g or 0, 2), round(t or 0, 2), round(n or 0, 2)


def synth_plate(seq):
    letters = ("Е", "А", "В", "К", "М", "О", "Р", "С", "Т", "У", "Х")
    a, b = letters[seq % 11], letters[(seq + 3) % 11]
    num = 100 + (seq * 37) % 800
    reg = 77 + (seq * 5) % 180
    return "{} {:03d} {}{} {}".format(a, num, b, letters[(seq + 7) % 11], reg)


def synth_trailer(seq):
    ser = ("АК", "УК", "ЕА", "ММ", "РХ")
    return "{} {:04d} {}".format(ser[seq % 5], 6000 + seq * 113, 77 + (seq * 3) % 130)


def synth_phone(seq):
    body = "8900{:07d}".format(1000000 + (seq * 7919) % 8999999)
    return format_phone_digits_to_display(body[:11])


def detect_party_column(df):
    """Колонка с номером партии (Ж1, Ж 12, …)."""
    for c in df.columns:
        if str(c).startswith("Unnamed"):
            col = df[c].dropna()
            if len(col) == 0:
                continue
            if col.astype(str).str.strip().str.upper().str.match(r"^Ж\s*\d", na=False).any():
                return c
    for c in df.columns:
        if "парт" in str(c).lower():
            return c
    return None


def parse_party_label(val):
    if pd.isna(val):
        return None
    if is_net_marker(val):
        return None
    m = re.search(r"(\d{1,5})", str(val).strip())
    return int(m.group(1)) if m else None


def clear_zhuravskaya_parties():
    """Удалить все партии склада Журавская и связанные списания по этим партиям."""
    wid = get_or_create_zhuravskaya()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM parties WHERE warehouse_id = ?", (wid,))
    pids = [r[0] for r in cur.fetchall()]
    if not pids:
        conn.close()
        return 0
    placeholders = ",".join("?" * len(pids))
    cur.execute(
        "SELECT DISTINCT outgoing_id FROM outgoing_items WHERE party_id IN ({})".format(placeholders),
        pids,
    )
    oids = [r[0] for r in cur.fetchall()]
    cur.execute("DELETE FROM outgoing_items WHERE party_id IN ({})".format(placeholders), pids)
    for oid in oids:
        cur.execute("SELECT COUNT(*) FROM outgoing_items WHERE outgoing_id = ?", (oid,))
        if cur.fetchone()[0] == 0:
            cur.execute("DELETE FROM outgoings WHERE id = ?", (oid,))
    cur.execute("DELETE FROM party_items WHERE party_id IN ({})".format(placeholders), pids)
    cur.execute("DELETE FROM parties WHERE warehouse_id = ?", (wid,))
    cur.execute(
        "UPDATE warehouse_counters SET next_party_seq = 1 WHERE warehouse_id = ?",
        (wid,),
    )
    conn.commit()
    conn.close()
    return len(pids)


def get_or_create_zhuravskaya():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM warehouses WHERE login = ?", ("zhuravskaya",))
    row = cur.fetchone()
    conn.close()
    if row:
        return row[0]
    return warehouse_create({
        "name": "Журавская",
        "address": "г. Москва, Журавская ул., д. 5",
        "login": "zhuravskaya",
        "password_hash": generate_password_hash("1"),
        "inn": "",
        "kpp": "",
        "ogrn": "",
        "legal_name": "",
        "legal_address": "",
        "bank_details": "",
    })


def load_party_groups(df):
    """Список партий: каждая — dict date, driver, brand, plate, trailer, phone, party_number, items[]."""
    party_col = detect_party_column(df)
    df = df.drop(columns=["Unnamed: 0"], errors="ignore")
    groups = []
    current = None
    seq = 0

    for idx, r in df.iterrows():
        if r.isna().all():
            continue
        fio_raw = r.get("ФИО Водителя")
        empty_fio = pd.isna(fio_raw) or str(fio_raw).strip() == ""

        if empty_fio:
            if current is None:
                continue
            item = build_item(r, seq)
            current["items"].append(item)
            seq += 1
            continue

        if current:
            groups.append(current)

        seq += 1
        driver = text_or_synth(fio_raw, lambda: SYNTH_NAMES[seq % len(SYNTH_NAMES)])
        brand = text_or_synth(
            r.get("Марка А/М"),
            lambda: SYNTH_BRANDS[seq % len(SYNTH_BRANDS)],
        )
        plate = text_or_synth(r.get("Номер А/М"), lambda: synth_plate(seq))
        trailer = text_or_synth(r.get("Номер П/П"), lambda: synth_trailer(seq))
        phone_raw = r.get("Тел Водителя")
        if pd.isna(phone_raw) or is_net_marker(phone_raw):
            phone = synth_phone(seq)
        else:
            phone = format_phone(str(phone_raw).strip())
            if not phone:
                phone = synth_phone(seq)

        dt = r["Дата"]
        if hasattr(dt, "date"):
            d_str = dt.date().isoformat()
        elif hasattr(dt, "isoformat"):
            d_str = str(dt)[:10]
        else:
            d_str = str(dt)[:10]

        pn = parse_party_label(r.get(party_col)) if party_col else None

        current = {
            "date": d_str,
            "driver_name": driver,
            "car_brand": str(brand).strip().upper(),
            "car_number": str(plate).strip().upper(),
            "trailer_number": str(trailer).strip().upper(),
            "driver_phone": phone,
            "party_number": pn,
            "items": [build_item(r, seq)],
        }

    if current:
        groups.append(current)
    return groups


def build_item(row, seq):
    raw_name = row.get("Сырье")
    name = str(raw_name).strip() if pd.notna(raw_name) else "ТОВАР"
    if is_net_marker(name):
        name = "КАРТОФЕЛЬ"
    product_name = format_product_name(name)
    g, t, n = resolve_weights(
        row.get("Вес Брутто"),
        row.get("Вес Тарры"),
        row.get("Вес Нетто"),
        seq,
    )
    return {
        "product_name": product_name,
        "gross_kg": g,
        "tare_kg": t,
        "net_kg": n,
    }


def import_all(xlsx_path):
    if not os.path.isfile(xlsx_path):
        raise FileNotFoundError(xlsx_path)

    df = pd.read_excel(xlsx_path, sheet_name="Лист2", header=1)
    wid = get_or_create_zhuravskaya()
    groups = load_party_groups(df)

    conn = get_db()
    cur = conn.cursor()
    n_parties = 0
    n_items = 0

    try:
        for g in groups:
            pallet_kg = 0.0
            if g.get("party_number") is not None:
                party_number = int(g["party_number"])
            else:
                party_number = _get_next_party_number(conn, wid)
            cur.execute(
                """
                INSERT INTO parties (warehouse_id, party_number, date, driver_name, car_brand, car_number,
                    trailer_number, driver_phone, supplier_name, logistics_name, logistics_price, pallet_kg)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    wid,
                    party_number,
                    g["date"],
                    g["driver_name"],
                    g["car_brand"],
                    g["car_number"],
                    g["trailer_number"],
                    g["driver_phone"],
                    "",
                    "",
                    0,
                    pallet_kg,
                ),
            )
            pid = cur.lastrowid
            n_parties += 1

            for it in g["items"]:
                cur.execute(
                    """
                    INSERT INTO party_items (party_id, product_name, gross_kg, tare_kg, net_kg, price, paid_weight_kg)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid,
                        it["product_name"],
                        it["gross_kg"],
                        it["tare_kg"],
                        it["net_kg"],
                        0,
                        it["net_kg"],
                    ),
                )
                n_items += 1

        conn.commit()
    finally:
        conn.close()

    return wid, n_parties, n_items, len(groups)


def main():
    ap = argparse.ArgumentParser(description="Импорт приходов Журавская из Excel")
    ap.add_argument("path", nargs="?", default=None, help="Путь к xlsx")
    ap.add_argument(
        "--replace",
        action="store_true",
        help="Сначала удалить все партии склада Журавская (и списания по ним)",
    )
    args = ap.parse_args()
    path = args.path or DEFAULT_XLSX
    if args.replace:
        removed = clear_zhuravskaya_parties()
        print("Удалено партий со склада Журавская: {}.".format(removed))
    wid, n_parties, n_items, _ = import_all(path)
    print("Склад Журавская id={}".format(wid))
    print("Файл: {}".format(path))
    print("Импортировано партий: {}, строк товара: {}.".format(n_parties, n_items))


if __name__ == "__main__":
    main()
