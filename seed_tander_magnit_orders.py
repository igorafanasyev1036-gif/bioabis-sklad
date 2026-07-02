# -*- coding: utf-8 -*-
"""
Импорт заказов торговой сети Тандер (Магнит) в retail_network_orders.
Запуск:  python seed_tander_magnit_orders.py
Перезапись только этой сети:  python seed_tander_magnit_orders.py --replace

Склад учёта подбирается по подстроке «склад отгрузки» в названии склада в БД; иначе — первый склад.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import init_db, retail_network_order_create, get_db  # noqa: E402
from app import format_product_name  # noqa: E402

RETAIL_CHAIN = "Тандер (Магнит)"


def ddmmyyyy_to_iso(s):
    if not s or not isinstance(s, str):
        return ""
    parts = s.replace("/", ".").strip().split(".")
    if len(parts) != 3:
        return ""
    d, m, y = parts[0].zfill(2), parts[1].zfill(2), parts[2]
    if len(y) == 2:
        y = "20" + y
    return "{}-{}-{}".format(y, m, d)


def normalize_product_raw(name):
    if not name or not isinstance(name, str):
        return ""
    s = name.strip()
    s = re.sub(r"1\s*кг\b", "1 кг", s, flags=re.IGNORECASE)
    return s


def to_price(v):
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(",", ".")
    return float(s) if s else 0.0


def list_warehouses():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM warehouses ORDER BY id")
    rows = cur.fetchall()
    conn.close()
    return [(r[0], r[1] or "") for r in rows]


def resolve_warehouse_id(shipment_wh, warehouses):
    if not shipment_wh:
        return None
    key = shipment_wh.strip().casefold()
    for wid, name in warehouses:
        if key and key in (name or "").casefold():
            return wid
    for wid, name in warehouses:
        n = (name or "").casefold()
        if key in n or n in key:
            return wid
    return None


def R(order_date, order_num, shipment_wh, dc, ship_d, arr_d, product, weight_kg, price, logistics="Наша доставка"):
    return {
        "order_date": order_date,
        "order_number": str(order_num),
        "shipment_warehouse": shipment_wh,
        "dc_name": dc,
        "shipment_date": ship_d,
        "arrival_date": arr_d,
        "product_name": normalize_product_raw(product),
        "weight_kg": float(weight_kg),
        "position_price": to_price(price),
        "logistics_type": logistics,
    }


# 31 строка — выгрузка Магнит / Тандер
TANDER_MAGNIT_ORDERS = [
    R("27.02.2026", "VOL23000Y8554579", "капитал", "РЦ Пенза", "28.02.2026", "02.03.2026", "МАНДАРИНЫ 1 КГ", 15000, 97),
    R("27.02.2026", "VOL23000Y8554579", "капитал", "РЦ Пенза", "28.02.2026", "02.03.2026", "АПЕЛЬСИНЫ 1 КГ", 3000, 99),
    R("27.02.2026", "VOL23000Y8553100", "капитал", "РЦ Киров", "28.02.2026", "03.03.2026", "МАНДАРИНЫ 1 КГ", 18000, 97),
    R("03.03.2026", "CNT23000Y8559353", "капитал", "РЦ Тула", "03.03.2026", "06.03.2026", "МАНДАРИНЫ 1 КГ", 18000, 87),
    R("03.03.2026", "CNT23000Y8559352", "капитал", "РЦ Орел", "03.03.2026", "06.03.2026", "МАНДАРИНЫ 1 КГ", 18000, "90,5"),
    R("04.03.2026", "URL23000Y8562275", "фреш", "РЦ Стерлитамак", "04.03.2026", "08.03.2026", "МАНДАРИНЫ 1 КГ", 6000, 103),
    R("04.03.2026", "URL23000Y8562275", "фреш", "РЦ Стерлитамак", "04.03.2026", "08.03.2026", "АПЕЛЬСИНЫ 1 КГ", 12000, 107),
    R("04.03.2026", "VOL23000Y8563618", "репост капитал", "РЦ Пенза", "04.03.2026", "08.03.2026", "МАНДАРИНЫ 1 КГ", 15000, 97),
    R("04.03.2026", "VOL23000Y8561367", "фреш", "РЦ Тольятти", "04.03.2026", "08.03.2026", "МАНДАРИНЫ 1 КГ", 16002, 94),
    R("04.03.2026", "VOL23000Y8561367", "фреш", "РЦ Тольятти", "04.03.2026", "08.03.2026", "АПЕЛЬСИНЫ 1 КГ", 2010, 96),
    R("05.03.2026", "VOL23000Y8564986", "фреш", "РЦ Тольятти", "05.03.2026", "09.03.2026", "АПЕЛЬСИНЫ 1 КГ", 18000, 99),
    R("05.03.2026", "CNT23000Y8565138", "рояль фреш", "РЦ Воронеж", "05.03.2026", "09.03.2026", "МАНДАРИНЫ 1 КГ", 18000, 93),
    R("05.03.2026", "VOL23000Y8565468", "фреш", "РЦ Киров", "05.03.2026", "09.03.2026", "АПЕЛЬСИНЫ 1 КГ", 7005, 109),
    R("05.03.2026", "VOL23000Y8565468", "фреш", "РЦ Киров", "05.03.2026", "09.03.2026", "МАНДАРИНЫ 1 КГ", 11000, 110),
    R("05.03.2026", "URL23000Y8565695", "фреш", "РЦ Челябинск", "05.03.2026", "09.03.2026", "МАНДАРИНЫ 1 КГ", 18000, 111),
    R("05.03.2026", "CNT23000Y8566314", "фреш", "РЦ Орел", "06.03.2026", "09.03.2026", "МАНДАРИНЫ 1 КГ", 18000, 96),
    R("05.03.2026", "MSK23000Y8566360", "рояль фреш", "РЦ Ярославль", "07.03.2026", "09.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 99),
    R("05.03.2026", "MSK23000Y8566511", "рояль фреш", "РЦ Иваново", "07.03.2026", "09.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 98),
    R("06.03.2026", "YUG23000Y8569376", "капитал", "РЦ Краснодар", "09.03.2026", "10.03.2026", "МАНДАРИНЫ 1 КГ", 18000, 82),
    R("06.03.2026", "URL23000Y8568317", "фреш", "РЦ Челябинск", "06.03.2026", "10.03.2026", "АПЕЛЬСИНЫ 1кг", 2010, 110),
    R("06.03.2026", "URL23000Y8568317", "фреш", "РЦ Челябинск", "06.03.2026", "10.03.2026", "МАНДАРИНЫ 1 КГ", 16000, 109),
    R("06.03.2026", "VOL23000Y8568371", "капитал", "РЦ Киров", "06.03.2026", "10.03.2026", "МАНДАРИНЫ 1 КГ", 16000, 104),
    R("06.03.2026", "VOL23000Y8568371", "рояль фреш", "РЦ Киров", "06.03.2026", "10.03.2026", "АПЕЛЬСИНЫ 1кг", 2010, 105),
    R("06.03.2026", "23000Y8570194", "фреш", "РЦ Тамбов", "09.03.2026", "10.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 113),
    R("06.03.2026", "23000Y8570192", "урал трейд", "РЦ Славянск-на-Кубани", "09.03.2026", "10.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 94),
    R("06.03.2026", "23000Y8570196", "фреш+урал трейд", "РЦ Тамбов", "09.03.2026", "11.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 113),
    R("06.03.2026", "23000Y8570191", "урал трейд", "РЦ Лермонтов", "09.03.2026", "10.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 108),
    R("06.03.2026", "23000Y8570195", "фреш", "РЦ Ярославль", "08.03.2026", "11.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 114),
    R("06.03.2026", "23000Y8570193", "фреш", "РЦ Сургут", "07.03.2026", "12.03.2026", "АПЕЛЬСИНЫ 1кг", 18000, 185),
    R("09.03.2026", "URL23000Y8571039", "капитал", "РЦ Стерлитамак", "11.03.2026", "13.03.2026", "АПЕЛЬСИНЫ 1кг", 8505, 120),
    R("09.03.2026", "URL23000Y8571039", "капитал", "РЦ Стерлитамак", "11.03.2026", "13.03.2026", "МАНДАРИНЫ 1 КГ", 9500, 115),
]


def main():
    init_db()
    if "--replace" in sys.argv:
        conn = get_db()
        conn.execute("DELETE FROM retail_network_orders WHERE retail_chain = ?", (RETAIL_CHAIN,))
        conn.commit()
        conn.close()
        print("Удалены строки с retail_chain={!r}.".format(RETAIL_CHAIN))

    warehouses = list_warehouses()
    if not warehouses:
        print("В БД нет складов. Создайте склады и запустите снова.")
        return 1

    default_wid = warehouses[0][0]
    inserted = 0
    for row in TANDER_MAGNIT_ORDERS:
        wid = resolve_warehouse_id(row["shipment_warehouse"], warehouses)
        if wid is None:
            print(
                "Предупреждение: склад для отгрузки «{}» не найден — id={} ({})".format(
                    row["shipment_warehouse"], default_wid, warehouses[0][1]
                )
            )
            wid = default_wid

        retail_network_order_create(
            {
                "warehouse_id": wid,
                "order_date": ddmmyyyy_to_iso(row["order_date"]),
                "order_number": row["order_number"],
                "shipment_date": ddmmyyyy_to_iso(row["shipment_date"]) or None,
                "arrival_date": ddmmyyyy_to_iso(row["arrival_date"]) or None,
                "product_name": format_product_name(row["product_name"]),
                "weight_kg": float(row["weight_kg"]),
                "position_price": float(row["position_price"]),
                "retail_chain": RETAIL_CHAIN,
                "dc_name": row["dc_name"],
                "shipment_warehouse": row["shipment_warehouse"],
                "logistics_type": row["logistics_type"],
            }
        )
        inserted += 1

    print("Готово, добавлено строк:", inserted, "(ожидается 31)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
