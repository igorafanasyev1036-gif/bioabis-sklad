# -*- coding: utf-8 -*-
"""Скрипт заполнения демо-данных: 3 склада и приходы (Витамин 10, Журавская 7, Рояль 5)."""
import os
import sys
from datetime import date, timedelta
from werkzeug.security import generate_password_hash

# добавляем путь к модулю database
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from database import init_db, warehouse_create, party_create, party_add_item
from database import get_db


def get_or_create_warehouse(name, login, address=None):
    """Вернуть id склада по логину; если нет — создать."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM warehouses WHERE login = ?", (login,))
    row = cur.fetchone()
    conn.close()
    if row:
        return row[0]
    pw = generate_password_hash("1")
    wid = warehouse_create({
        "name": name,
        "address": address or "",
        "login": login,
        "password_hash": pw,
    })
    return wid


# Товары (названия как в программе — с « 1 КГ»)
PRODUCTS = [
    "МОРКОВЬ 1 КГ",
    "КАРТОФЕЛЬ 1 КГ",
    "КАПУСТА 1 КГ",
    "ЛУК 1 КГ",
    "СВЕКЛА 1 КГ",
    "ЯБЛОКИ 1 КГ",
    "БАНАНЫ 1 КГ",
    "АПЕЛЬСИНЫ 1 КГ",
    "ПОМИДОРЫ 1 КГ",
    "ОГУРЦЫ 1 КГ",
    "МАНДАРИНЫ 1 КГ",
    "ГРУШИ 1 КГ",
    "КАБАЧКИ 1 КГ",
    "ПЕРЦЫ 1 КГ",
    "ВИНОГРАД 1 КГ",
]

# Водители и машины для разнообразия
DRIVERS = [
    ("Иванов Иван Иванович", "КАМАЗ", "Е 585 ЕЕ 99", "АК 7788 99", "8-985-315-13-18"),
    ("Петров Пётр Петрович", "МАЗ", "А 123 АА 77", "УК 1234 77", "8-916-111-22-33"),
    ("Сидоров Сидор Сидорович", "SCANIA", "В 456 ВВ 50", "АК 5566 50", "8-903-444-55-66"),
    ("Козлов Андрей Сергеевич", "VOLVO", "М 789 ММ 99", "УК 7890 99", "8-926-777-88-99"),
    ("Новикова Мария Ивановна", "MAN", "Р 111 РР 77", "АК 1111 77", "8-495-222-33-44"),
    ("Федоров Алексей", "DAF", "О 222 ОО 199", "УК 2222 99", "8-916-555-66-77"),
]


def add_party(warehouse_id, party_index, base_date, driver_index, products_with_weights, pallet_kg=25):
    """Создать один приход: партия + позиции."""
    d = base_date - timedelta(days=party_index * 2)
    driver_name, car_brand, car_number, trailer_number, driver_phone = DRIVERS[driver_index % len(DRIVERS)]
    data = {
        "date": d.isoformat(),
        "driver_name": driver_name,
        "car_brand": car_brand,
        "car_number": car_number,
        "trailer_number": trailer_number,
        "driver_phone": driver_phone,
        "supplier_name": "",
        "logistics_name": "",
        "logistics_price": 0,
        "pallet_kg": pallet_kg,
    }
    party_id = party_create(warehouse_id, data)
    for product_name, gross_kg in products_with_weights:
        tare_kg = 0
        net_kg = max(0, gross_kg - pallet_kg - tare_kg)
        party_add_item(party_id, {
            "product_name": product_name,
            "gross_kg": gross_kg,
            "tare_kg": tare_kg,
            "net_kg": net_kg,
        })
    return party_id


def main():
    init_db()
    today = date.today()

    # 1. Склад Витамин — 10 приходов
    w1 = get_or_create_warehouse("Витамин", "vitamin", "г. Москва, ул. Витаминная, д. 1")
    for i in range(10):
        # Разные товары в каждом приходе
        n_products = 1 + (i % 3)
        prods = [(PRODUCTS[i % len(PRODUCTS)], 500 + (i * 50) + (j * 30)) for j in range(n_products)]
        add_party(w1, i, today, i, prods, pallet_kg=25)
    print("Витамин: 10 приходов создано.")

    # 2. Склад Журавская — 7 приходов
    w2 = get_or_create_warehouse("Журавская", "zhuravskaya", "г. Москва, Журавская ул., д. 5")
    for i in range(7):
        n_products = 1 + (i % 2)
        prods = [(PRODUCTS[(i + 3) % len(PRODUCTS)], 400 + (i * 60) + (j * 40)) for j in range(n_products)]
        add_party(w2, i, today - timedelta(days=30), i + 1, prods, pallet_kg=20)
    print("Журавская: 7 приходов создано.")

    # 3. Склад Рояль — 5 приходов
    w3 = get_or_create_warehouse("Рояль", "royal", "г. Москва, ул. Рояль, д. 12")
    for i in range(5):
        n_products = 1 + (i % 3)
        prods = [(PRODUCTS[(i + 5) % len(PRODUCTS)], 350 + (i * 70) + (j * 25)) for j in range(n_products)]
        add_party(w3, i, today - timedelta(days=60), i + 2, prods, pallet_kg=22)
    print("Рояль: 5 приходов создано.")

    print("Готово. Всего: 22 прихода (Витамин 10, Журавская 7, Рояль 5).")


if __name__ == "__main__":
    main()
