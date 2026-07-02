# -*- coding: utf-8 -*-
"""Разово: 30 разных приходов — разный товар, вес, дата, водитель, машина, телефон, прицеп."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import date, timedelta

from database import get_db, _get_next_party_number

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
    "РЕДИС 1 КГ",
    "ЧЕСНОК 1 КГ",
    "РЕПА 1 КГ",
    "РЕДЬКА 1 КГ",
    "ТЫКВА 1 КГ",
    "КЛУБНИКА 1 КГ",
    "ЧЕРНИКА 1 КГ",
    "ЧЕРЕШНЯ 1 КГ",
    "АРБУЗ 1 КГ",
    "ДЫНЯ 1 КГ",
    "АНАНАС 1 КГ",
    "КИВИ 1 КГ",
    "ГРЕЙПФРУТ 1 КГ",
    "ЛИМОН 1 КГ",
    "ГРАНАТ 1 КГ",
]

BRANDS = [
    "КАМАЗ", "МАЗ", "SCANIA", "VOLVO", "MAN", "DAF",
    "IVECO", "МЕРСЕДЕС", "RENAULT", "КАМАЗ", "МАЗ", "SCANIA",
    "VOLVO", "MAN", "DAF", "IVECO", "КАМАЗ", "МАЗ", "SCANIA",
    "VOLVO", "MAN", "DAF", "IVECO", "МЕРСЕДЕС", "RENAULT",
    "КАМАЗ", "МАЗ", "SCANIA", "VOLVO", "MAN",
]


def _plate(i: int) -> str:
    a = ("Е", "А", "В", "К", "М", "О", "Р", "С", "Т", "У", "Х")
    r = 77 + (i * 3) % 123
    return "{} {:03d} {}{} {}".format(a[i % 11], 100 + (i * 17) % 800, a[(i + 2) % 11], a[(i + 5) % 11], r)


def _trailer(i: int) -> str:
    ser = ("АК", "УК", "ЕА", "ТТ", "УМ", "АМ")
    return "{} {:04d} {}".format(ser[i % 6], 5000 + i * 131 + (i % 7) * 17, 77 + (i * 5) % 199)


def _phone(i: int) -> str:
    return "8-9{:02d}{:03d}-{:03d}-{:02d}-{:02d}".format(
        10 + (i * 3) % 80,
        (i * 47) % 1000,
        (200 + i * 13) % 1000,
        10 + (i * 7) % 90,
        10 + (i * 11) % 90,
    )


def _driver_name(i: int) -> str:
    fam = (
        "Иванов", "Петров", "Сидоров", "Козлов", "Новикова", "Смирнов", "Кузнецов",
        "Попов", "Васильев", "Соколов", "Михайлов", "Фёдоров", "Морозов", "Волков",
        "Алексеев", "Лебедев", "Семёнов", "Егоров", "Павлов", "Козлов", "Степанов",
        "Николаев", "Орлов", "Андреев", "Макаров", "Никитин", "Захаров", "Зайцев",
        "Соловьёв", "Борисов",
    )
    given = (
        "Иван", "Пётр", "Алексей", "Мария", "Андрей", "Дмитрий", "Елена", "Сергей",
        "Ольга", "Николай", "Татьяна", "Виктор", "Анна", "Павел", "Ирина", "Михаил",
        "Светлана", "Роман", "Юрий", "Наталья", "Константин", "Валентина", "Григорий",
        "Людмила", "Борис", "Ксения", "Владимир", "Екатерина", "Станислав", "Вера",
    )
    pat = (
        "Иванович", "Петрович", "Сергеевич", "Александровна", "Андреевич", "Павлович",
        "Николаевич", "Владимирович", "Игоревич", "Олегович", "Викторович", "Денисович",
        "Романович", "Михайлович", "Тимофеевич", "Григорьевич", "Фёдорович", "Васильевич",
        "Алексеевич", "Евгеньевич", "Дмитриевич", "Семёнович", "Константинович", "Юрьевич",
        "Анатольевич", "Борисович", "Валерьевич", "Платонович", "Степанович", "Львович",
    )
    return "{} {} {}".format(fam[i % len(fam)], given[i % len(given)], pat[i % len(pat)])


def main():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM warehouses ORDER BY id")
    warehouses = cur.fetchall()
    if not warehouses:
        conn.close()
        print("Нет складов в БД.")
        return

    wid, wname = warehouses[0]
    today = date.today()
    created = []

    try:
        for i in range(30):
            product = PRODUCTS[i]
            pallet_kg = 18.0 + (i % 11) * 1.0
            gross_kg = 320.0 + i * 41.7 + (i % 13) * 23.0 + (i % 5) * 9.0
            gross_kg = round(gross_kg, 1)
            d = today - timedelta(days=i * 5 + (i % 17) + (i % 3))
            tare_kg = 0.0
            net_kg = max(0.0, round(gross_kg - pallet_kg - tare_kg, 2))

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
                    d.isoformat(),
                    _driver_name(i),
                    BRANDS[i],
                    _plate(i),
                    _trailer(i),
                    _phone(i),
                    "",
                    "",
                    0,
                    pallet_kg,
                ),
            )
            pid = cur.lastrowid
            cur.execute(
                """
                INSERT INTO party_items (party_id, product_name, gross_kg, tare_kg, net_kg, price, paid_weight_kg)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (pid, product, gross_kg, tare_kg, net_kg, 0, net_kg),
            )
            created.append((party_number, pid, d.isoformat(), product, net_kg))

        conn.commit()
    finally:
        conn.close()

    print("Склад: {} (id={})".format(wname, wid))
    print("Создано приходов: {}.".format(len(created)))
    for pn, pid, ds, prod, net in created[:5]:
        print("  №{} id={} {} {} {:.2f} кг".format(pn, pid, ds, prod, net))
    print("  ...")
    for pn, pid, ds, prod, net in created[-3:]:
        print("  №{} id={} {} {} {:.2f} кг".format(pn, pid, ds, prod, net))


if __name__ == "__main__":
    main()
