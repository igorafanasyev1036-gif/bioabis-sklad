# -*- coding: utf-8 -*-
"""
Складская программа: приход, партийный учёт, остатки.
Мультисклад: каждый склад — своя учётная запись (название, адрес, ИНН, юр. данные РФ).
"""
import os
import re
import uuid
from datetime import date, datetime, timedelta
from flask import Flask, request, redirect, url_for, render_template, jsonify, session, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from database import (
    init_db, get_db,
    warehouse_count, warehouse_create, warehouse_get, warehouse_get_by_login,
    warehouses_list,
    admin_count, admin_get_by_login, admin_create,
    app_user_roles_list, app_user_get_by_login, app_user_get, app_user_create,
    app_users_pending_list, app_user_approve,
    party_create, party_add_item, party_update, party_clear_items,
    party_delete, party_has_outgoings,
    get_last_party_by_car, get_last_party_by_driver,
    parties_list, parties_list_all, party_get, party_balance,
    stock_by_product, stock_total_by_product,
    admin_table_rows,
    party_accounting_grid_rows,
    party_eligible_receipt_keys_for_order_line,
    party_update_field, party_item_update_field,
    party_update_supplier_for_warehouse, party_item_belongs_to_warehouse,
    party_update_logistics_fields,
    retail_network_orders_list, retail_network_order_create, retail_network_order_delete,
    retail_network_order_get, retail_network_order_update,
    retail_orders_open_lines, retail_orders_open_lines_by_order_number,
    party_get_by_warehouse_party_number,
    outgoing_create_for_retail_order,
    retail_writeoff_history_rows,
    retail_order_update_outgoing_logistics,
    retail_order_update_profit_fields,
    chat_global_room_id, chat_participant_label, chat_all_participant_keys,
    chat_can_access_room, chat_direct_room_get_or_create, chat_rooms_sidebar,
    chat_messages_list, chat_message_create, chat_message_add_file, chat_file_get,
    chat_room_kind, chat_room_max_message_id, chat_read_mark, chat_peer_last_read_direct,
)

app = Flask(__name__, template_folder=os.path.join(os.path.dirname(__file__), "templates"))
app.secret_key = os.environ.get("SECRET_KEY", "bioabis-systems-secret-key-change-in-production")
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

CHAT_UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "chat_uploads")

SHIPMENT_FORM_ROWS = 5


def _parse_party_number_token(token):
    """Порядковый номер партии из строки вида «В12», «12»."""
    if not token or not str(token).strip():
        return None
    s = "".join(str(token).split())
    m = re.search(r"(\d+)\s*$", s)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def _shipment_form_prefill(form=None):
    """Значения строк таблицы списания для повторного показа формы."""
    rows = []
    for i in range(SHIPMENT_FORM_ROWS):
        if form is None:
            rows.append({"order": "", "line_id": "", "party": "", "weight": ""})
        else:
            rows.append({
                "order": (form.get(f"row_order_{i}") or "").strip(),
                "line_id": (form.get(f"row_line_id_{i}") or "").strip(),
                "party": (form.get(f"row_party_{i}") or "").strip(),
                "weight": (form.get(f"row_weight_{i}") or "").strip(),
            })
    return rows


ROLE_ALLOWED_ENDPOINTS = {
    "manager_networks": {
        "static",
        "logout",
        "index",
        "retail_orders",
        "retail_orders_list",
        "retail_orders_new",
        "retail_orders_edit",
        "chat",
        "api_chat_rooms",
        "api_chat_messages",
        "api_chat_send",
        "api_chat_direct_open",
        "chat_download_file",
    },
}

CHAT_ENDPOINTS = frozenset({
    "chat",
    "api_chat_rooms",
    "api_chat_messages",
    "api_chat_send",
    "api_chat_direct_open",
    "chat_download_file",
})


# Русское название -> английское (только иностранные марки; российские не трогаем)
CAR_BRAND_RU_TO_EN = {
    "вольво": "VOLVO",
    "volvo": "VOLVO",
    "скания": "SCANIA",
    "сканиа": "SCANIA",
    "scania": "SCANIA",
    "ман": "MAN",
    "man": "MAN",
    "даф": "DAF",
    "daf": "DAF",
    "мерседес": "MERCEDES",
    "мерседес-бенц": "MERCEDES-BENZ",
    "mercedes": "MERCEDES",
    "ивеко": "IVECO",
    "iveco": "IVECO",
    "рено": "RENAULT",
    "ренол": "RENAULT",
    "renault": "RENAULT",
    "форд": "FORD",
    "ford": "FORD",
    "тойота": "TOYOTA",
    "toyota": "TOYOTA",
    "ниссан": "NISSAN",
    "нисан": "NISSAN",
    "nissan": "NISSAN",
    "хендай": "HYUNDAI",
    "хёндай": "HYUNDAI",
    "hyundai": "HYUNDAI",
    "киа": "KIA",
    "kia": "KIA",
    "фольксваген": "VOLKSWAGEN",
    "volkswagen": "VOLKSWAGEN",
    "vw": "VOLKSWAGEN",
    "шкода": "SKODA",
    "skoda": "SKODA",
    "фусо": "FUSO",
    "fuso": "FUSO",
    "исузу": "ISUZU",
    "isuzu": "ISUZU",
    "хино": "HINO",
    "hino": "HINO",
    "мицубиси": "MITSUBISHI",
    "мицубиши": "MITSUBISHI",
    "mitsubishi": "MITSUBISHI",
    "мазда": "MAZDA",
    "mazda": "MAZDA",
    "фиат": "FIAT",
    "fiat": "FIAT",
    "ситроен": "CITROEN",
    "citroen": "CITROEN",
    "пежо": "PEUGEOT",
    "peugeot": "PEUGEOT",
    "кенворт": "KENWORTH",
    "kenworth": "KENWORTH",
    "питербилт": "PETERBILT",
    "peterbilt": "PETERBILT",
    "фрейтлайнер": "FREIGHTLINER",
    "freightliner": "FREIGHTLINER",
    "интернейшнл": "INTERNATIONAL",
    "international": "INTERNATIONAL",
    "катерпиллар": "CATERPILLAR",
    "caterpillar": "CATERPILLAR",
    "кат": "CATERPILLAR",
    "комацу": "KOMATSU",
    "komatsu": "KOMATSU",
    "татра": "TATRA",
    "tatra": "TATRA",
    "сшания": "SCANIA",  # опечатка
}


def normalize_car_brand(s):
    """Иностранные марки: русское название -> английское. Российские (КАМАЗ, МАЗ, ГАЗ и т.д.) — без изменений."""
    if not s or not isinstance(s, str):
        return ""
    raw = s.strip()
    if not raw:
        return ""
    key = raw.lower().replace(" ", "-")
    if key in CAR_BRAND_RU_TO_EN:
        return CAR_BRAND_RU_TO_EN[key]
    # убираем дефисы для вариантов типа "мерседес-бенц"
    key_plain = key.replace("-", "")
    for ru, en in CAR_BRAND_RU_TO_EN.items():
        if ru.replace("-", "") == key_plain:
            return en
    # российские и неизвестные — как введено, в верхнем регистре
    return raw.upper()


def format_plate(s):
    """Номер машины: большие буквы и пробелы между группами. е585ее99 -> Е 585 ЕЕ 99"""
    if not s:
        return ""
    s = "".join(s.split()).upper()
    if not s:
        return ""
    result = [s[0]]
    for i in range(1, len(s)):
        prev_letter = s[i - 1].isalpha()
        curr_letter = s[i].isalpha()
        if prev_letter != curr_letter:
            result.append(" ")
        result.append(s[i])
    return "".join(result)


def format_trailer(s):
    """Номер прицепа в вид АК 7788 99 (2 буквы, пробел, 4 цифры, пробел, 2 цифры)."""
    if not s:
        return ""
    s = "".join(s.split()).upper()
    letters = "".join(c for c in s if c.isalpha())[:2]
    digits = "".join(c for c in s if c.isdigit())[:6]
    if not letters:
        return digits  # только цифры — вернуть как есть или с пробелами
    if len(digits) <= 4:
        return letters + (" " + digits if digits else "")
    return letters + " " + digits[:4] + " " + digits[4:6]


def format_product_name(s):
    """Название товара: большими буквами и ровно один суффикс « 1 КГ» в конце.
    Убирает уже введённые «1 КГ», «1КГ» и повторы, чтобы не получалось «… 1КГ 1 КГ»."""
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


def normalize_dc_name(raw):
    """Название РЦ в виде «РЦ Тула»: убираем «резервный», лишние пробелы и дефисы."""
    if raw is None:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    s = re.sub(r"(?i)[\s\-–—]*резервн(ый|ая|ое|ые|ого|ому|ой|ых)?[\s\-–—]*", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -–—")
    if not s:
        return ""
    loc = ""
    m_space = re.match(r"(?i)^рц\s+(.+)$", s)
    m_glued = re.match(r"(?i)^рц([а-яёА-ЯЁa-zA-Z].*)$", s)
    if m_space:
        loc = m_space.group(1).strip()
    elif m_glued:
        loc = m_glued.group(1).strip()
    else:
        loc = s
    if not loc:
        return "РЦ"
    if re.fullmatch(r"(?i)рц", loc.strip()):
        return "РЦ"

    def title_word(w):
        if not w:
            return ""
        return w[0].upper() + (w[1:].lower() if len(w) > 1 else "")

    parts = re.split(r"[\s\-–—]+", loc)
    parts = [title_word(p) for p in parts if p]
    return "РЦ " + " ".join(parts)


def format_phone(s):
    """Телефон в вид 8-985-315-13-18. Принимает +79853151318, 89853151318, 9853151318, с пробелами и т.д."""
    if not s or not isinstance(s, str):
        return ""
    digits = "".join(c for c in s if c.isdigit())
    if not digits:
        return s.strip()
    if len(digits) == 10 and digits[0] == "9":
        digits = "8" + digits
    elif len(digits) == 11 and digits[0] == "7":
        digits = "8" + digits[1:]
    elif len(digits) == 9 and digits[0] == "9":
        digits = "8" + digits
    if len(digits) >= 11:
        digits = digits[:11]
    if len(digits) == 11 and digits[0] == "8":
        return digits[0] + "-" + digits[1:4] + "-" + digits[4:7] + "-" + digits[7:9] + "-" + digits[9:11]
    return digits


_RE_DRIVER_PATRONYMIC_WORD = re.compile(
    r"^(?!ь)[а-яё]{2,}(?:инович|инична|ович|евич|оглы|кызы|овна|евна|ична)$",
    re.IGNORECASE | re.UNICODE,
)

_PATRONYMIC_SUFFIXES = ("инович", "инична", "ович", "евич", "оглы", "кызы", "овна", "евна", "ична")


def _patronymic_stem_len(suf):
    suf = suf.lower()
    for end in sorted(_PATRONYMIC_SUFFIXES, key=len, reverse=True):
        if suf.endswith(end):
            return len(suf) - len(end)
    return len(suf)


def _extract_patronymic_and_rest(s):
    """
    Отчество — суффикс, похожий на отчество. Среди подходящих суффиксов выбираем тот,
    после которого остаток лучше всего делится на фамилию + имя (не берём длинный «хвост» вроде
    «сьевигорьборисович»).
    """
    s = _letters_only_alpha(s).lower()
    if len(s) < 8:
        return None, s
    best = None
    best_key = None
    max_l = min(len(s) - 5, 15)
    for length in range(6, max_l + 1):
        suf = s[-length:]
        if not _RE_DRIVER_PATRONYMIC_WORD.match(suf):
            continue
        if _patronymic_stem_len(suf) < 4:
            continue
        rest = s[:-length]
        if len(rest) < 6:
            continue
        sc = _split_surname_and_firstname_scored(rest)
        if not sc:
            continue
        split_score, a, b = sc
        key = (
            split_score,
            -abs(length - 9),
            len(a),
        )
        if best_key is None or key > best_key:
            best_key = key
            best = (suf, rest)
    if best:
        return best[0], best[1]
    return None, s


def _title_russian_word(word):
    """Первая буква слова — заглавная, остальные строчные; через дефис: Иванов-Петров."""
    if not word or not str(word).strip():
        return ""
    parts = str(word).strip().split("-")
    out = []
    for p in parts:
        p = p.strip().lower()
        if not p:
            continue
        out.append(p[0].upper() + p[1:] if len(p) > 1 else p.upper())
    return "-".join(out)


def _letters_only_alpha(s):
    return "".join(c for c in s if c.isalpha())


def _split_surname_and_firstname_scored(rest):
    """Как _split_surname_and_firstname, но возвращает (score, фамилия, имя)."""
    rest = _letters_only_alpha(rest).lower()
    L = len(rest)
    if L < 6:
        return None
    surname_bonus_endings = (
        "ский",
        "цкая",
        "ов",
        "ев",
        "ин",
        "ёв",
        "ых",
        "ая",
        "ко",
        "ук",
        "ак",
        "ян",
        "ан",
        "ец",
        "ич",
    )
    candidates = []
    for i in range(3, L - 2):
        a, b = rest[:i], rest[i:]
        if len(b) < 3:
            continue
        if not a.isalpha() or not b.isalpha():
            continue
        score = 0
        if 4 <= len(b) <= 12:
            score += 100
        elif 3 <= len(b) <= 15:
            score += 40
        if len(a) >= 4:
            score += 10
        score -= abs(len(a) - len(b))
        if 4 <= len(b) <= 10:
            score += 15
        if len(a) >= 5:
            for end in surname_bonus_endings:
                if len(a) >= len(end) + 2 and a.endswith(end):
                    score += 85
                    break
        last_c = b[-1].lower()
        if last_c in "аеёиоуыэюяьй":
            score += 45
        candidates.append((score, a, b))
    if not candidates:
        return None
    best = max(candidates, key=lambda t: t[0])
    return best[0], best[1], best[2]


def _split_surname_and_firstname(rest):
    """Склеенные фамилия+имя без отчества: эвристика границы + типичные окончания фамилий (-ов/-ев/-ин…)."""
    sc = _split_surname_and_firstname_scored(rest)
    if not sc:
        return None
    return sc[1], sc[2]


def _parse_glued_fio_lower(s):
    """
    Разобрать слитную строку (нижний регистр, только буквы) на части ФИО.
    Возвращает список строк или None, если оставить одним куском.
    """
    s = _letters_only_alpha(s).lower()
    if not s:
        return None
    if len(s) < 3:
        return [s]
    # Одно короткое слово целиком похоже на отчество — не делим (длинные строки могут быть склеенным ФИО).
    if len(s) <= 13 and _RE_DRIVER_PATRONYMIC_WORD.match(s) and _patronymic_stem_len(s) >= 4:
        return None
    pat, rest = _extract_patronymic_and_rest(s)
    if pat and rest:
        sc_rest = _split_surname_and_firstname_scored(rest)
        if sc_rest and sc_rest[0] >= 130:
            return [sc_rest[1], sc_rest[2], pat]
        return [rest, pat]
    sp = _split_surname_and_firstname(s)
    if sp:
        return [sp[0], sp[1]]
    return None


def normalize_driver_name(val):
    """
    ФИО водителя: «Фамилия Имя Отчество» с заглавными буквами в каждом слове.
    Поддерживаются строчные вводы и слитная строка без пробелов.
    """
    if val is None:
        return ""
    raw = str(val).strip()
    if not raw:
        return ""
    single_space = " ".join(raw.split())
    words = single_space.split()
    if any(ch.isdigit() for ch in single_space):
        return " ".join(_title_russian_word(w) for w in words)

    if len(words) >= 3:
        return " ".join(_title_russian_word(w) for w in words)

    if len(words) == 2:
        joined = _letters_only_alpha("".join(words)).lower()
        parsed = _parse_glued_fio_lower(joined)
        if parsed:
            return " ".join(_title_russian_word(p) for p in parsed)
        return " ".join(_title_russian_word(w) for w in words)

    token = words[0] if words else ""
    compact = _letters_only_alpha(token).lower()
    parsed = _parse_glued_fio_lower(compact)
    if parsed:
        return " ".join(_title_russian_word(p) for p in parsed)
    return _title_russian_word(token)


def normalize_order_date(val):
    """Дата из формы/Excel: ISO, DD.MM.YYYY, число Excel (дни), пустая строка."""
    if val is None:
        return ""
    s = str(val).strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        return "{:04d}-{:02d}-{:02d}".format(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    s2 = s.replace("/", ".").replace("\\", ".")
    parts = [p for p in s2.split(".") if p]
    if len(parts) == 3 and all(parts):
        a, b, c = parts
        try:
            if len(c) == 4:
                d, mth, y = int(a), int(b), int(c)
                return "{:04d}-{:02d}-{:02d}".format(y, mth, d)
            if len(a) == 4:
                y, mth, d = int(a), int(b), int(c)
                return "{:04d}-{:02d}-{:02d}".format(y, mth, d)
        except ValueError:
            pass
    try:
        f = float(s.replace(",", "."))
        if 35000 <= f <= 60000:
            base = datetime(1899, 12, 30)
            dt = base + timedelta(days=int(f))
            return dt.strftime("%Y-%m-%d")
    except ValueError:
        pass
    return s


def format_date_ddmmyyyy(val):
    """Отображение даты только как ДД.ММ.ГГГГ (время отбрасывается)."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%d.%m.%Y")
    if isinstance(val, date):
        return val.strftime("%d.%m.%Y")
    s = str(val).strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T]\d|$)", s)
    if m:
        return "{}.{}.{}".format(m.group(3), m.group(2), m.group(1))
    norm = normalize_order_date(s)
    if re.match(r"^\d{4}-\d{2}-\d{2}$", norm):
        y, mo, d = norm.split("-")
        return "{}.{}.{}".format(d, mo, y)
    return s


def format_party_number(party_number, warehouse_name):
    """Номер партии для отображения: одна буква от названия склада (большая) + порядковый номер. Пример: В10."""
    letter = "С"
    if warehouse_name and str(warehouse_name).strip():
        letter = str(warehouse_name).strip()[0].upper()
    return f"{letter}{party_number or 0}"


app.jinja_env.filters["format_phone"] = format_phone
app.jinja_env.filters["format_product"] = format_product_name
app.jinja_env.filters["format_party_number"] = format_party_number
app.jinja_env.filters["format_date_ddmmyyyy"] = format_date_ddmmyyyy


def get_warehouse_id():
    """Текущий склад из сессии (или None)."""
    return session.get("warehouse_id")


def is_admin():
    """Вход под учётной записью администратора (видит все склады)."""
    return session.get("is_admin") is True


def get_app_user():
    """Текущий подтверждённый пользователь по роли (или None)."""
    uid = session.get("app_user_id")
    if uid is None:
        return None
    user = app_user_get(uid)
    if not user or not user.get("is_active") or not user.get("approved_by_admin"):
        return None
    return user


def get_chat_participant_key():
    """Уникальный ключ участника чата (админ / склад / пользователь по роли)."""
    if is_admin():
        aid = session.get("admin_user_id")
        return "admin:{}".format(aid) if aid else None
    user = get_app_user()
    if user:
        return "app_user:{}".format(user["id"])
    wid = get_warehouse_id()
    if wid is not None:
        return "warehouse:{}".format(wid)
    return None


@app.before_request
def require_warehouse():
    """Требуем вход: под складом или под администратором."""
    if request.endpoint in ("static", "login", "logout", "register", "register_admin", "register_user"):
        return
    if get_warehouse_id() is not None or is_admin() or get_app_user() is not None:
        return
    if warehouse_count() == 0:
        return redirect(url_for("register"))
    return redirect(url_for("login"))


@app.before_request
def enforce_app_user_access():
    """Ограничить доступ пользователя его рабочим разделом."""
    if is_admin() or get_warehouse_id() is not None:
        return
    user = get_app_user()
    if not user:
        return
    role_code = user.get("role_code") or ""
    allowed = set(ROLE_ALLOWED_ENDPOINTS.get(role_code, {"static", "logout", "index"})) | CHAT_ENDPOINTS
    endpoint = request.endpoint or ""
    if endpoint not in allowed:
        if role_code == "manager_networks":
            return redirect(url_for("retail_orders_list"))
        return redirect(url_for("retail_orders"))


# Разделы, недоступные учётной записи склада (пункты меню убраны — блокируем прямой заход по URL)
WAREHOUSE_BLOCKED_ENDPOINTS = frozenset({
    "logistics",
    "api_logistics_update",
    "outgoing_logistics",
    "api_outgoing_logistics_update",
    "profit",
    "api_profit_update",
})


@app.before_request
def warehouse_block_removed_sections():
    """Склад видит только согласованный набор разделов; остальные URL закрыты."""
    if is_admin() or get_app_user() is not None:
        return
    if get_warehouse_id() is None:
        return
    ep = request.endpoint or ""
    if ep not in WAREHOUSE_BLOCKED_ENDPOINTS:
        return
    if ep.startswith("api_"):
        return jsonify({"ok": False, "error": "forbidden"}), 403
    return redirect(url_for("incoming"))


@app.route("/register", methods=["GET", "POST"])
def register():
    """Регистрация склада: название, адрес, ИНН и юр. данные по закону РФ, логин и пароль. Доступна и при первом запуске, и для добавления нового склада."""
    if request.method == "GET":
        return render_template("register.html")
    name = request.form.get("name", "").strip()
    address = request.form.get("address", "").strip()
    inn = request.form.get("inn", "").strip()
    kpp = request.form.get("kpp", "").strip()
    ogrn = request.form.get("ogrn", "").strip()
    legal_name = request.form.get("legal_name", "").strip()
    legal_address = request.form.get("legal_address", "").strip()
    bank_details = request.form.get("bank_details", "").strip()
    login = request.form.get("login", "").strip()
    password = request.form.get("password", "")
    if not name or not login or not password:
        return render_template("register.html", error="Укажите название склада, логин и пароль.")
    if admin_get_by_login(login):
        return render_template(
            "register.html",
            error="Этот логин совпадает с учётной записью администратора. Задайте другой логин для склада.",
        )
    if warehouse_get_by_login(login):
        return render_template("register.html", error="Такой логин уже занят.")
    password_hash = generate_password_hash(password, method="pbkdf2:sha256")
    warehouse_create({
        "name": name, "address": address, "inn": inn, "kpp": kpp, "ogrn": ogrn,
        "legal_name": legal_name, "legal_address": legal_address, "bank_details": bank_details,
        "login": login, "password_hash": password_hash,
    })
    wh = warehouse_get_by_login(login)
    # Администратор добавляет склад — остаётся в сессии админом (не переключаем на склад)
    if is_admin():
        return redirect(url_for("parties"))
    session["warehouse_id"] = wh["id"]
    session["is_admin"] = False
    session.pop("admin_user_id", None)
    session.pop("app_user_id", None)
    return redirect(url_for("incoming"))


@app.route("/register-admin", methods=["GET", "POST"])
def register_admin():
    """Создать учётную запись администратора (видит приходы со всех складов). Доступно, пока нет ни одного админа."""
    if admin_count() > 0:
        return redirect(url_for("login"))
    if request.method == "GET":
        return render_template("register_admin.html")
    login_name = request.form.get("login", "").strip()
    password = request.form.get("password", "")
    if not login_name or not password:
        return render_template("register_admin.html", error="Укажите логин и пароль.")
    if warehouse_get_by_login(login_name):
        return render_template("register_admin.html", error="Такой логин уже занят (склад).")
    if admin_get_by_login(login_name):
        return render_template("register_admin.html", error="Такой логин уже занят.")
    if app_user_get_by_login(login_name):
        return render_template("register_admin.html", error="Такой логин уже занят (пользователь).")
    password_hash = generate_password_hash(password, method="pbkdf2:sha256")
    aid = admin_create(login_name, password_hash)
    session["warehouse_id"] = None
    session["is_admin"] = True
    session["admin_user_id"] = aid
    return redirect(url_for("parties"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """Вход: склад или администратор."""
    if warehouse_count() == 0 and admin_count() == 0:
        return redirect(url_for("register"))  # Сначала регистрируют склад, потом можно создать админа
    if request.method == "GET":
        return render_template(
            "login.html",
            admin_count=admin_count(),
            warehouse_count=warehouse_count(),
            already_logged_in=bool(is_admin() or get_warehouse_id() is not None),
            logged_in_as_admin=is_admin(),
        )
    login_name = request.form.get("login", "").strip()
    password = request.form.get("password", "")
    login_page_ctx = {
        "admin_count": admin_count(),
        "warehouse_count": warehouse_count(),
        "already_logged_in": bool(is_admin() or get_warehouse_id() is not None),
        "logged_in_as_admin": is_admin(),
    }
    admin = admin_get_by_login(login_name)
    if admin and check_password_hash(admin["password_hash"], password):
        session["warehouse_id"] = None
        session["is_admin"] = True
        session["admin_user_id"] = admin["id"]
        session.pop("app_user_id", None)
        return redirect(url_for("parties"))
    app_user = app_user_get_by_login(login_name)
    if app_user and check_password_hash(app_user["password_hash"], password):
        if not app_user.get("approved_by_admin"):
            return render_template(
                "login.html",
                error="Заявка на регистрацию пользователя отправлена. Ожидайте подтверждения администратора.",
                **login_page_ctx,
            )
        role_code = app_user.get("role_code") or ""
        if role_code in ROLE_ALLOWED_ENDPOINTS:
            session["warehouse_id"] = None
            session["is_admin"] = False
            session.pop("admin_user_id", None)
            session["app_user_id"] = app_user["id"]
            if role_code == "manager_networks":
                return redirect(url_for("retail_orders_list"))
            return redirect(url_for("retail_orders"))
        return render_template(
            "login.html",
            error="Для этой роли рабочий раздел еще не настроен.",
            **login_page_ctx,
        )
    wh = warehouse_get_by_login(login_name)
    if not wh or not check_password_hash(wh["password_hash"], password):
        return render_template(
            "login.html",
            error="Неверный логин или пароль.",
            **login_page_ctx,
        )
    session["warehouse_id"] = wh["id"]
    session["is_admin"] = False
    session.pop("admin_user_id", None)
    session.pop("app_user_id", None)
    return redirect(url_for("incoming"))


@app.route("/logout")
def logout():
    """Выход."""
    session.pop("warehouse_id", None)
    session.pop("is_admin", None)
    session.pop("app_user_id", None)
    session.pop("admin_user_id", None)
    return redirect(url_for("login"))


@app.route("/")
def index():
    """Админ → партии (все). Склад → приход."""
    if is_admin():
        return redirect(url_for("parties"))
    if get_app_user() is not None:
        u = get_app_user()
        if u and u.get("role_code") == "manager_networks":
            return redirect(url_for("retail_orders_list"))
        return redirect(url_for("retail_orders"))
    return redirect(url_for("incoming"))


@app.route("/register-user", methods=["GET", "POST"])
def register_user():
    """Публичная регистрация пользователя с выбором роли."""
    roles = app_user_roles_list()
    if request.method == "GET":
        return render_template("register_user.html", roles=roles)
    role_code = request.form.get("role_code", "").strip()
    retail_chain_name = request.form.get("retail_chain_name", "").strip()
    full_name = request.form.get("full_name", "").strip()
    login_name = request.form.get("login", "").strip()
    password = request.form.get("password", "")
    role_codes = {r["code"] for r in roles}
    if role_code not in role_codes or not full_name or not login_name or not password:
        return render_template("register_user.html", roles=roles, error="Заполните роль, ФИО, логин и пароль.")
    if role_code == "manager_networks" and not retail_chain_name:
        return render_template("register_user.html", roles=roles, error="Для менеджера по торговым сетям укажите торговую сеть.")
    if warehouse_get_by_login(login_name) or admin_get_by_login(login_name) or app_user_get_by_login(login_name):
        return render_template("register_user.html", roles=roles, error="Такой логин уже занят.")
    if role_code == "administrator":
        admin_create(login_name, generate_password_hash(password, method="pbkdf2:sha256"))
        return render_template("register_user.html", roles=roles, success="Администратор зарегистрирован.")
    app_user_create({
        "full_name": full_name,
        "login": login_name,
        "password_hash": generate_password_hash(password, method="pbkdf2:sha256"),
        "role_code": role_code,
        "retail_chain_name": retail_chain_name,
        "approved_by_admin": False,
    })
    return render_template(
        "register_user.html",
        roles=roles,
        success="Заявка отправлена администратору. После подтверждения вы получите доступ.",
    )


@app.context_processor
def inject_warehouse():
    """В шаблонах: current_warehouse, warehouse_id, is_admin."""
    if is_admin():
        return {
            "current_warehouse": None,
            "warehouse_id": None,
            "is_admin": True,
            "app_user_role_title": None,
            "app_user_role_code": None,
            "app_user_retail_chain_name": None,
        }
    app_user = get_app_user()
    if app_user:
        role_title_map = {r["code"]: r["title"] for r in app_user_roles_list()}
        return {
            "current_warehouse": None,
            "warehouse_id": None,
            "is_admin": False,
            "app_user_role_title": role_title_map.get(app_user.get("role_code"), app_user.get("role_code")),
            "app_user_role_code": app_user.get("role_code"),
            "app_user_retail_chain_name": app_user.get("retail_chain_name"),
        }
    wid = get_warehouse_id()
    if wid is None:
        return {
            "current_warehouse": None,
            "warehouse_id": None,
            "is_admin": False,
            "app_user_role_title": None,
            "app_user_role_code": None,
            "app_user_retail_chain_name": None,
        }
    wh = warehouse_get(wid)
    return {
        "current_warehouse": wh,
        "warehouse_id": wid,
        "is_admin": False,
        "app_user_role_title": None,
        "app_user_role_code": None,
        "app_user_retail_chain_name": None,
    }


@app.route("/stock")
def stock():
    """Остатки: для склада — своего; для админа — выбор склада по ?warehouse_id=."""
    if is_admin():
        wid = request.args.get("warehouse_id", type=int)
        if not wid:
            return render_template("stock.html", warehouses=warehouses_list(), by_product=[], by_party=[], admin_choose_warehouse=True)
        by_product = stock_total_by_product(wid)
        by_party = stock_by_product(wid)
        return render_template(
            "stock.html",
            by_product=by_product,
            by_party=by_party,
            warehouses=warehouses_list(),
            selected_warehouse_id=wid,
            admin_choose_warehouse=False,
            stock_warehouse=warehouse_get(wid),
        )
    wid = get_warehouse_id()
    by_product = stock_total_by_product(wid)
    by_party = stock_by_product(wid)
    return render_template("stock.html", by_product=by_product, by_party=by_party, stock_warehouse=warehouse_get(wid))


def _redirect_to_party_accounting():
    """Старые URL списания перенаправляются на «Партийный учёт»."""
    if is_admin():
        wid = request.args.get("warehouse_id", type=int) or request.form.get("warehouse_id", type=int)
    else:
        wid = get_warehouse_id()
    if wid is None and not is_admin():
        return redirect(url_for("login"))
    if wid:
        return redirect(url_for("party_accounting", warehouse_id=wid))
    return redirect(url_for("party_accounting"))


@app.route("/retail-order-shipment", methods=["GET", "POST"])
def retail_order_shipment():
    """Устаревший раздел: списание только через «Партийный учёт»."""
    return _redirect_to_party_accounting()


@app.route("/api/retail-order-lines-by-number")
def api_retail_order_lines_by_number():
    """Открытые строки заказов по номеру заказа — подстановка товара при списании."""
    order_number = (request.args.get("order_number") or "").strip()
    if is_admin():
        wid = request.args.get("warehouse_id", type=int)
        if not wid:
            return jsonify({"ok": False, "error": "warehouse_id"}), 400
    else:
        wid = get_warehouse_id()
        if wid is None:
            return jsonify({"ok": False, "error": "forbidden"}), 403
    rows = retail_orders_open_lines_by_order_number(wid, order_number)
    out = []
    for r in rows:
        pname = r.get("product_name") or ""
        out.append({
            "id": r["id"],
            "order_number": r.get("order_number"),
            "product_name": pname,
            "product_display": format_product_name(pname),
            "remaining_kg": round(float(r.get("remaining_kg") or 0), 2),
        })
    return jsonify({"ok": True, "rows": out})


@app.route("/api/party-accounting/eligible-parties")
def api_party_accounting_eligible_parties():
    """Партии со строкой прихода, подходящей под товар строки заказа, с остатком > 0 (экран «Партийный учёт»)."""
    if is_admin():
        return jsonify({"ok": False, "error": "Только для учётной записи склада."}), 403
    if get_app_user() is not None:
        return jsonify({"ok": False, "error": "forbidden"}), 403
    wid = get_warehouse_id()
    if wid is None:
        return jsonify({"ok": False, "error": "forbidden"}), 403
    order_line_id = request.args.get("order_line_id", type=int)
    if not order_line_id:
        return jsonify({"ok": False, "error": "order_line_id"}), 400
    keys, err = party_eligible_receipt_keys_for_order_line(wid, order_line_id)
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "keys": keys})


@app.route("/api/party-accounting/shipment", methods=["POST"])
def api_party_accounting_shipment():
    """Провести отгрузку с экрана «Партийный учёт»: заказ, партия, вес (номенклатура из строки заказа)."""
    if is_admin():
        return jsonify({"ok": False, "error": "Войдите под учётной записью склада."}), 403
    if get_app_user() is not None:
        return jsonify({"ok": False, "error": "Доступно только учётной записи склада."}), 403
    wid = get_warehouse_id()
    if wid is None:
        return jsonify({"ok": False, "error": "forbidden"}), 403

    data = request.get_json(silent=True) or {}
    order_number = (data.get("order_number") or "").strip()
    oli = data.get("order_line_id")
    try:
        oli = int(oli) if oli not in (None, "") else None
    except (TypeError, ValueError):
        oli = None

    open_lines = retail_orders_open_lines(wid)
    open_by_id = {int(r["id"]): r for r in open_lines}

    order_row = None
    if oli is not None:
        order_row = open_by_id.get(oli)
        if not order_row:
            return jsonify({"ok": False, "error": "Строка заказа не найдена среди открытых или уже отгружена полностью."}), 400
        if order_number and (order_row.get("order_number") or "").strip() != order_number:
            return jsonify({"ok": False, "error": "Номер заказа не совпадает с выбранной позицией."}), 400
    else:
        if not order_number:
            return jsonify({"ok": False, "error": "Введите номер заказа."}), 400
        matches = [r for r in open_lines if (r.get("order_number") or "").strip() == order_number]
        if not matches:
            return jsonify({"ok": False, "error": "Нет открытых строк с таким номером заказа."}), 400
        if len(matches) > 1:
            return jsonify({
                "ok": False,
                "need_line_id": True,
                "message": "Несколько открытых позиций с этим номером — выберите номенклатуру в списке.",
                "lines": [
                    {
                        "id": int(m["id"]),
                        "product_name": m.get("product_name") or "",
                        "product_display": format_product_name(m.get("product_name") or ""),
                        "remaining_kg": round(float(m.get("remaining_kg") or 0), 2),
                    }
                    for m in matches
                ],
            }), 400
        order_row = matches[0]

    party_tok = (data.get("party_number") or "").strip()
    pnum = _parse_party_number_token(party_tok)
    if pnum is None:
        return jsonify({"ok": False, "error": "Не удалось разобрать номер партии. Укажите как на складе, например Ж1 или 1."}), 400

    party_row = party_get_by_warehouse_party_number(wid, pnum)
    if not party_row:
        return jsonify({"ok": False, "error": "Партия не найдена на этом складе."}), 400

    try:
        w_val = float(str(data.get("weight_kg", "")).replace(",", "."))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Неверный формат веса."}), 400
    if w_val <= 0:
        return jsonify({"ok": False, "error": "Вес должен быть больше нуля."}), 400

    ship_date = (data.get("ship_date") or "").strip() or date.today().isoformat()

    ok, result = outgoing_create_for_retail_order(
        int(order_row["id"]),
        ship_date,
        [{"party_id": int(party_row["id"]), "weight_kg": w_val}],
        acting_warehouse_id=wid,
    )
    if not ok:
        return jsonify({"ok": False, "error": result}), 400
    return jsonify({"ok": True, "outgoing_id": result})


@app.route("/retail-order-writeoff-history", methods=["GET"])
def retail_order_writeoff_history():
    """Устаревший раздел: журнал отгрузок в «Партийном учёте»."""
    return _redirect_to_party_accounting()


@app.route("/api/normalize-car-brand")
def api_normalize_car_brand():
    """Вернуть марку машины в нормальном виде: иностранные — на английском (VOLVO, SCANIA…), российские — как введено."""
    q = (request.args.get("q") or request.args.get("value") or "").strip()
    return jsonify({"normalized": normalize_car_brand(q)})


@app.route("/api/normalize-driver-name")
def api_normalize_driver_name():
    """ФИО водителя: заглавные буквы, пробелы между частями (в т.ч. из слитного ввода)."""
    q = (request.args.get("q") or request.args.get("value") or "").strip()
    return jsonify({"normalized": normalize_driver_name(q)})


@app.route("/incoming", methods=["GET", "POST"])
def incoming():
    """Приход товара. Администратор не может оформлять приход — редирект на партии."""
    if is_admin():
        return redirect(url_for("parties"))
    wid = get_warehouse_id()
    if request.method == "GET":
        return render_template("incoming.html", today=date.today().isoformat())

    pallet_kg = request.form.get("pallet_kg", type=float) or 0
    data = {
        "date": request.form.get("date", "").strip() or date.today().isoformat(),
        "driver_name": normalize_driver_name(request.form.get("driver_name", "")),
        "car_brand": normalize_car_brand(request.form.get("car_brand", "")),
        "car_number": format_plate(request.form.get("car_number", "")),
        "trailer_number": format_trailer(request.form.get("trailer_number", "")),
        "driver_phone": format_phone(request.form.get("driver_phone", "")),
        "supplier_name": request.form.get("supplier_name", "").strip(),
        "logistics_name": request.form.get("logistics_name", "").strip(),
        "logistics_price": request.form.get("logistics_price", type=float) or 0,
        "pallet_kg": pallet_kg,
    }
    party_id = party_create(wid, data)

    # Нетто = брутто − вес паллета − тара
    i = 0
    while True:
        name = request.form.get(f"item_product_{i}", "").strip()
        if not name:
            i += 1
            if i > 50:
                break
            continue
        name = format_product_name(name)
        gross = request.form.get(f"item_gross_{i}", type=float) or 0
        tare = request.form.get(f"item_tare_{i}", type=float) or 0
        net = gross - pallet_kg - tare
        if net < 0:
            net = 0
        party_add_item(party_id, {
            "product_name": name,
            "gross_kg": gross,
            "tare_kg": tare,
            "net_kg": round(net, 2),
            "price": 0,
            "paid_weight_kg": net,
        })
        i += 1
        if i > 100:
            break

    return redirect(url_for("party_detail", party_id=party_id))


@app.route("/api/last-party")
def api_last_party():
    """Подстановка данных прихода: по номеру машины или по ФИО водителя. Для автозаполнения формы прихода."""
    wid = get_warehouse_id()
    if wid is None:
        return jsonify({})
    car = request.args.get("car_number", "").strip()
    driver = request.args.get("driver_name", "").strip()
    party = None
    if car:
        party = get_last_party_by_car(wid, car)
    if not party and driver:
        party = get_last_party_by_driver(wid, driver)
    if not party:
        return jsonify({})
    return jsonify({
        "driver_name": normalize_driver_name(party.get("driver_name") or ""),
        "driver_phone": party.get("driver_phone") or "",
        "car_brand": party.get("car_brand") or "",
        "car_number": party.get("car_number") or "",
        "trailer_number": party.get("trailer_number") or "",
    })


@app.route("/parties")
def parties():
    """Список партий: для склада — свои, для админа — со всех складов."""
    if is_admin():
        list_ = parties_list_all()
    else:
        list_ = parties_list(get_warehouse_id())
    return render_template("parties.html", parties=list_)


@app.route("/logistics")
def logistics():
    """Входящая логистика: список приходов (машин) с названием и стоимостью логистики по каждой."""
    if is_admin():
        list_ = parties_list_all()
    else:
        list_ = parties_list(get_warehouse_id())
    return render_template("logistics.html", parties=list_)


@app.route("/api/logistics/update", methods=["POST"])
def api_logistics_update():
    """Сохранение ячейки логистики: только название контрагента (логистика) и цена. Склад — только свои партии."""
    data = request.get_json() or {}
    pid = data.get("party_id")
    field = data.get("field")
    value = data.get("value")
    if pid is None or field not in ("logistics_name", "logistics_price"):
        return jsonify({"ok": False, "error": "missing params"}), 400
    if field == "logistics_price":
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0
    else:
        value = str(value).strip()
    wid = None if is_admin() else get_warehouse_id()
    if not is_admin() and wid is None:
        return jsonify({"ok": False, "error": "forbidden"}), 403
    ok = party_update_logistics_fields(int(pid), wid, field, value)
    if not ok:
        return jsonify({"ok": False, "error": "update failed"}), 400
    return jsonify({"ok": True})


@app.route("/outgoing-logistics")
def outgoing_logistics():
    """Исходящая логистика по строкам заказов на торговые сети (как входящая логистика по приходам)."""
    rows = retail_network_orders_list(None if is_admin() else get_warehouse_id())
    return render_template("outgoing_logistics.html", orders=rows)


@app.route("/api/outgoing-logistics/update", methods=["POST"])
def api_outgoing_logistics_update():
    """Сохранение контрагента и стоимости исходящей логистики. Склад — только свои строки."""
    data = request.get_json() or {}
    oid = data.get("order_row_id")
    field = data.get("field")
    value = data.get("value")
    if oid is None or field not in ("outgoing_logistics_name", "outgoing_logistics_price"):
        return jsonify({"ok": False, "error": "missing params"}), 400
    if field == "outgoing_logistics_price":
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0
    else:
        value = str(value).strip()
    wid = None if is_admin() else get_warehouse_id()
    if not is_admin() and wid is None:
        return jsonify({"ok": False, "error": "forbidden"}), 403
    ok = retail_order_update_outgoing_logistics(int(oid), wid, field, value)
    if not ok:
        return jsonify({"ok": False, "error": "update failed"}), 400
    return jsonify({"ok": True})


@app.route("/profit")
def profit():
    """Прибыль по строкам заказов на торговые сети."""
    rows = retail_network_orders_list(None if is_admin() else get_warehouse_id())
    total_revenue = 0.0
    total_costs = 0.0
    total_profit = 0.0
    for r in rows:
        weight = float(r.get("weight_kg") or 0)
        sell_price = float(r.get("position_price") or 0)
        purchase_per_kg = float(r.get("purchase_price_per_kg") or 0)
        outgoing_cost = float(r.get("outgoing_logistics_price") or 0)
        other_costs = float(r.get("other_costs_total") or 0)
        revenue = weight * sell_price
        purchase_cost = weight * purchase_per_kg
        costs_total = purchase_cost + outgoing_cost + other_costs
        row_profit = revenue - costs_total
        r["revenue_total"] = round(revenue, 2)
        r["purchase_cost_total"] = round(purchase_cost, 2)
        r["costs_total"] = round(costs_total, 2)
        r["profit_total"] = round(row_profit, 2)
        total_revenue += revenue
        total_costs += costs_total
        total_profit += row_profit
    return render_template(
        "profit.html",
        rows=rows,
        total_revenue=round(total_revenue, 2),
        total_costs=round(total_costs, 2),
        total_profit=round(total_profit, 2),
    )


@app.route("/api/profit/update", methods=["POST"])
def api_profit_update():
    """Сохранение затрат для расчета прибыли по заказу."""
    data = request.get_json() or {}
    oid = data.get("order_row_id")
    field = data.get("field")
    value = data.get("value")
    if oid is None or field not in ("purchase_price_per_kg", "other_costs_total"):
        return jsonify({"ok": False, "error": "missing params"}), 400
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0
    wid = None if is_admin() else get_warehouse_id()
    if not is_admin() and wid is None:
        return jsonify({"ok": False, "error": "forbidden"}), 403
    ok = retail_order_update_profit_fields(int(oid), wid, field, value)
    if not ok:
        return jsonify({"ok": False, "error": "update failed"}), 400
    return jsonify({"ok": True})


def _resolve_warehouse_id_from_shipment_text(shipment_wh, warehouses):
    """Сопоставить текст колонки «Склад отгр.» с учётным складом (как в импорте заказов)."""
    if not warehouses:
        return None
    raw = (shipment_wh or "").strip()
    if not raw:
        if len(warehouses) == 1:
            return warehouses[0]["id"]
        return None
    key = raw.casefold()
    for w in warehouses:
        name = (w.get("name") or "").strip()
        if not name:
            continue
        n = name.casefold()
        if key == n:
            return w["id"]
    for w in warehouses:
        name = (w.get("name") or "").strip()
        if not name:
            continue
        n = name.casefold()
        if key in n or n in key:
            return w["id"]
    if len(warehouses) == 1:
        return warehouses[0]["id"]
    return None


def _network_manager_retail_state():
    """Контекст для менеджера по торговым сетям: фильтр по сети и список видимых строк."""
    app_user = get_app_user()
    if not app_user or app_user.get("role_code") != "manager_networks":
        return None
    fixed_retail_chain = (app_user.get("retail_chain_name") or "").strip()

    def visible_rows():
        rows_local = retail_network_orders_list(None)
        if fixed_retail_chain:
            rows_local = [r for r in rows_local if (r.get("retail_chain") or "").strip() == fixed_retail_chain]
        return rows_local

    return {"app_user": app_user, "fixed_retail_chain": fixed_retail_chain, "visible_rows": visible_rows}


def _network_manager_delete_if_allowed(delete_id):
    """Удалить строку заказа менеджером сети только если она в его выборке."""
    ctx = _network_manager_retail_state()
    if not ctx or not delete_id:
        return False
    allowed_ids = {r["id"] for r in ctx["visible_rows"]()}
    if delete_id not in allowed_ids:
        return False
    retail_network_order_delete(delete_id, None)
    return True


@app.route("/retail-orders", methods=["GET", "POST"])
def retail_orders():
    """Общий список заказов на торговые сети (по позициям)."""
    app_user = get_app_user()
    is_network_manager = bool(app_user and app_user.get("role_code") == "manager_networks")
    fixed_retail_chain = (app_user.get("retail_chain_name") or "").strip() if is_network_manager else ""
    is_warehouse_readonly = get_warehouse_id() is not None and not is_admin()

    def visible_rows():
        rows_local = retail_network_orders_list(None if is_admin() else get_warehouse_id())
        if is_network_manager and fixed_retail_chain:
            rows_local = [r for r in rows_local if (r.get("retail_chain") or "").strip() == fixed_retail_chain]
        return rows_local

    nm_state = _network_manager_retail_state()
    if nm_state:
        if request.method == "GET":
            return redirect(url_for("retail_orders_list"))
        delete_id = request.form.get("delete_id", type=int)
        if delete_id:
            _network_manager_delete_if_allowed(delete_id)
            return redirect(url_for("retail_orders_list"))
        return redirect(url_for("retail_orders_new"))

    if request.method == "POST":
        # Учётная запись склада только просматривает список (без добавления и удаления строк)
        if get_warehouse_id() is not None and not is_admin():
            return redirect(url_for("retail_orders"))
        delete_id = request.form.get("delete_id", type=int)
        if delete_id:
            if is_admin():
                retail_network_order_delete(delete_id, None)
            return redirect(url_for("retail_orders"))
        order_date = request.form.get("order_date", "").strip()
        order_number = request.form.get("order_number", "").strip()
        pname = request.form.get("product_name", "").strip()
        product_name = format_product_name(pname) if pname else ""
        wid = None
        if is_admin():
            wid = request.form.get("warehouse_id", type=int)
        else:
            wid = get_warehouse_id()
        rows = visible_rows()
        wh_list = warehouses_list() if is_admin() else []
        if not order_date or not order_number or not product_name:
            return render_template(
                "retail_orders.html",
                orders=rows,
                warehouses=wh_list,
                today=date.today().isoformat(),
                is_network_manager=is_network_manager,
                fixed_retail_chain=fixed_retail_chain,
                is_warehouse_readonly=is_warehouse_readonly,
                error="Укажите дату заказа, номер заказа и название позиции.",
            )
        if wid is None:
            return render_template(
                "retail_orders.html",
                orders=rows,
                warehouses=wh_list,
                today=date.today().isoformat(),
                is_network_manager=is_network_manager,
                fixed_retail_chain=fixed_retail_chain,
                is_warehouse_readonly=is_warehouse_readonly,
                error="Выберите место отгрузки (склад).",
            )
        retail_network_order_create({
            "warehouse_id": wid,
            "order_date": order_date,
            "order_number": order_number,
            "shipment_date": request.form.get("shipment_date", "").strip(),
            "arrival_date": request.form.get("arrival_date", "").strip(),
            "product_name": product_name,
            "weight_kg": request.form.get("weight_kg", type=float) or 0,
            "position_price": request.form.get("position_price", type=float) or 0,
            "retail_chain": fixed_retail_chain if is_network_manager else request.form.get("retail_chain", "").strip(),
            "dc_name": normalize_dc_name(request.form.get("dc_name", "")),
            "shipment_warehouse": request.form.get("shipment_warehouse", "").strip(),
            "logistics_type": request.form.get("logistics_type", "").strip(),
        })
        return redirect(url_for("retail_orders"))
    rows = visible_rows()
    return render_template(
        "retail_orders.html",
        orders=rows,
        warehouses=warehouses_list() if is_admin() else [],
        today=date.today().isoformat(),
        is_network_manager=is_network_manager,
        fixed_retail_chain=fixed_retail_chain,
        is_warehouse_readonly=is_warehouse_readonly,
    )


@app.route("/retail-orders/list", methods=["GET"])
def retail_orders_list():
    """Менеджер по торговым сетям: просмотр всех заказов своей сети."""
    nm = _network_manager_retail_state()
    if not nm:
        return redirect(url_for("retail_orders"))
    rows = nm["visible_rows"]()
    return render_template(
        "retail_orders_list.html",
        orders=rows,
        today=date.today().isoformat(),
        fixed_retail_chain=nm["fixed_retail_chain"],
    )


def _network_manager_batch_row_is_empty(br):
    keys = (
        "order_date", "order_number", "shipment_warehouse", "dc_name",
        "shipment_date", "arrival_date", "product_name", "weight_kg",
        "position_price", "logistics_type",
    )
    return not any((br.get(k) or "").strip() for k in keys)


@app.route("/retail-orders/new", methods=["GET", "POST"])
def retail_orders_new():
    """Менеджер по торговым сетям: добавление нового заказа."""
    nm = _network_manager_retail_state()
    if not nm:
        return redirect(url_for("retail_orders"))
    fixed_retail_chain = nm["fixed_retail_chain"]
    wh_list = warehouses_list()

    def _fval(raw):
        try:
            return float(str(raw or "").replace(",", ".").strip() or 0)
        except ValueError:
            return 0.0

    def _pad(lst, idx):
        return lst[idx] if idx < len(lst) else ""

    if request.method == "POST":
        order_dates = request.form.getlist("order_date")
        order_numbers = request.form.getlist("order_number")
        shipment_warehouses = request.form.getlist("shipment_warehouse")
        dc_names = request.form.getlist("dc_name")
        shipment_dates = request.form.getlist("shipment_date")
        arrival_dates = request.form.getlist("arrival_date")
        product_names = request.form.getlist("product_name")
        weight_kgs = request.form.getlist("weight_kg")
        position_prices = request.form.getlist("position_price")
        logistics_types = request.form.getlist("logistics_type")

        n = max(
            len(order_dates),
            len(order_numbers),
            len(product_names),
            len(shipment_warehouses),
            len(dc_names),
            len(shipment_dates),
            len(arrival_dates),
            len(weight_kgs),
            len(position_prices),
            len(logistics_types),
            1,
        )
        batch_rows = []
        for i in range(n):
            batch_rows.append({
                "order_date": _pad(order_dates, i),
                "order_number": _pad(order_numbers, i),
                "shipment_warehouse": _pad(shipment_warehouses, i),
                "dc_name": _pad(dc_names, i),
                "shipment_date": _pad(shipment_dates, i),
                "arrival_date": _pad(arrival_dates, i),
                "product_name": _pad(product_names, i),
                "weight_kg": _pad(weight_kgs, i),
                "position_price": _pad(position_prices, i),
                "logistics_type": _pad(logistics_types, i),
            })

        filled_indices = [i for i, br in enumerate(batch_rows) if not _network_manager_batch_row_is_empty(br)]
        if not filled_indices:
            return render_template(
                "retail_orders_new.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                error="Нет строк для сохранения: заполните хотя бы одну строку таблицы.",
                batch_rows=batch_rows,
            )

        field_labels = (
            ("order_date", "дата заказа"),
            ("order_number", "номер заказа"),
            ("shipment_warehouse", "склад отгрузки"),
            ("dc_name", "РЦ"),
            ("shipment_date", "дата отгрузки"),
            ("arrival_date", "дата прихода"),
            ("product_name", "позиция (товар)"),
            ("weight_kg", "вес, кг"),
            ("position_price", "цена"),
            ("logistics_type", "логистика"),
        )

        for i in filled_indices:
            br = batch_rows[i]
            missing = []
            for key, label in field_labels:
                if not (br.get(key) or "").strip():
                    missing.append(label)
            if missing:
                return render_template(
                    "retail_orders_new.html",
                    today=date.today().isoformat(),
                    fixed_retail_chain=fixed_retail_chain,
                    error="Строка {}: заполните все ячейки. Не указано: {}.".format(i + 1, ", ".join(missing)),
                    batch_rows=batch_rows,
                )
            od = normalize_order_date(br["order_date"])
            if not od:
                return render_template(
                    "retail_orders_new.html",
                    today=date.today().isoformat(),
                    fixed_retail_chain=fixed_retail_chain,
                    error="Строка {}: укажите корректную дату заказа.".format(i + 1),
                    batch_rows=batch_rows,
                )
            pname = br["product_name"].strip()
            product_name = format_product_name(pname) if pname else ""
            if not product_name:
                return render_template(
                    "retail_orders_new.html",
                    today=date.today().isoformat(),
                    fixed_retail_chain=fixed_retail_chain,
                    error="Строка {}: укажите позицию (товар).".format(i + 1),
                    batch_rows=batch_rows,
                )
            ship_wh = br["shipment_warehouse"].strip()
            wid = _resolve_warehouse_id_from_shipment_text(ship_wh, wh_list)
            if wid is None:
                return render_template(
                    "retail_orders_new.html",
                    today=date.today().isoformat(),
                    fixed_retail_chain=fixed_retail_chain,
                    error="Строка {}: в «Склад отгр.» укажите название учётного склада (как в списке складов).".format(i + 1),
                    batch_rows=batch_rows,
                )
            sd_raw = br["shipment_date"].strip()
            ad_raw = br["arrival_date"].strip()
            if not normalize_order_date(sd_raw):
                return render_template(
                    "retail_orders_new.html",
                    today=date.today().isoformat(),
                    fixed_retail_chain=fixed_retail_chain,
                    error="Строка {}: укажите корректную дату отгрузки.".format(i + 1),
                    batch_rows=batch_rows,
                )
            if not normalize_order_date(ad_raw):
                return render_template(
                    "retail_orders_new.html",
                    today=date.today().isoformat(),
                    fixed_retail_chain=fixed_retail_chain,
                    error="Строка {}: укажите корректную дату прихода.".format(i + 1),
                    batch_rows=batch_rows,
                )

        to_create = []
        for i in filled_indices:
            br = batch_rows[i]
            od = normalize_order_date(br["order_date"])
            pname = br["product_name"].strip()
            product_name = format_product_name(pname)
            ship_wh = br["shipment_warehouse"].strip()
            wid = _resolve_warehouse_id_from_shipment_text(ship_wh, wh_list)
            sd_raw = br["shipment_date"].strip()
            ad_raw = br["arrival_date"].strip()
            to_create.append({
                "warehouse_id": wid,
                "order_date": od,
                "order_number": br["order_number"].strip(),
                "shipment_date": normalize_order_date(sd_raw),
                "arrival_date": normalize_order_date(ad_raw),
                "product_name": product_name,
                "weight_kg": _fval(br["weight_kg"]),
                "position_price": _fval(br["position_price"]),
                "retail_chain": fixed_retail_chain,
                "dc_name": normalize_dc_name(br["dc_name"]),
                "shipment_warehouse": ship_wh,
                "logistics_type": br["logistics_type"].strip(),
            })
        for row in to_create:
            retail_network_order_create(row)
        return redirect(url_for("retail_orders_list"))
    return render_template(
        "retail_orders_new.html",
        today=date.today().isoformat(),
        fixed_retail_chain=fixed_retail_chain,
    )


@app.route("/retail-orders/edit/<int:order_id>", methods=["GET", "POST"])
def retail_orders_edit(order_id):
    """Менеджер по торговым сетям: редактирование строки заказа."""
    nm = _network_manager_retail_state()
    if not nm:
        return redirect(url_for("retail_orders"))
    fixed_retail_chain = nm["fixed_retail_chain"]
    row = retail_network_order_get(order_id)
    if not row:
        return redirect(url_for("retail_orders_list"))
    if fixed_retail_chain and (row.get("retail_chain") or "").strip() != fixed_retail_chain:
        return redirect(url_for("retail_orders_list"))
    wh_list = warehouses_list()

    def _fval(raw):
        try:
            return float(str(raw or "").replace(",", ".").strip() or 0)
        except ValueError:
            return 0.0

    if request.method == "POST":
        order_date = request.form.get("order_date", "").strip()
        order_number = request.form.get("order_number", "").strip()
        shipment_warehouse = request.form.get("shipment_warehouse", "").strip()
        dc_name_raw = request.form.get("dc_name", "").strip()
        shipment_date = request.form.get("shipment_date", "").strip()
        arrival_date = request.form.get("arrival_date", "").strip()
        product_name_raw = request.form.get("product_name", "").strip()
        weight_kg = request.form.get("weight_kg", "")
        position_price = request.form.get("position_price", "")
        logistics_type = request.form.get("logistics_type", "").strip()

        br = {
            "order_date": order_date,
            "order_number": order_number,
            "shipment_warehouse": shipment_warehouse,
            "dc_name": dc_name_raw,
            "shipment_date": shipment_date,
            "arrival_date": arrival_date,
            "product_name": product_name_raw,
            "weight_kg": weight_kg,
            "position_price": position_price,
            "logistics_type": logistics_type,
        }
        field_labels = (
            ("order_date", "дата заказа"),
            ("order_number", "номер заказа"),
            ("shipment_warehouse", "склад отгрузки"),
            ("dc_name", "РЦ"),
            ("shipment_date", "дата отгрузки"),
            ("arrival_date", "дата прихода"),
            ("product_name", "позиция (товар)"),
            ("weight_kg", "вес, кг"),
            ("position_price", "цена"),
            ("logistics_type", "логистика"),
        )
        missing = []
        for key, label in field_labels:
            if not (br.get(key) or "").strip():
                missing.append(label)
        if missing:
            return render_template(
                "retail_orders_edit.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                order=row,
                display_row=br,
                error="Заполните все поля. Не указано: {}.".format(", ".join(missing)),
            )
        od = normalize_order_date(order_date)
        if not od:
            return render_template(
                "retail_orders_edit.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                order=row,
                display_row=br,
                error="Укажите корректную дату заказа.",
            )
        pname = product_name_raw.strip()
        product_name = format_product_name(pname) if pname else ""
        if not product_name:
            return render_template(
                "retail_orders_edit.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                order=row,
                display_row=br,
                error="Укажите позицию (товар).",
            )
        wid = _resolve_warehouse_id_from_shipment_text(shipment_warehouse, wh_list)
        if wid is None:
            return render_template(
                "retail_orders_edit.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                order=row,
                display_row=br,
                error="В «Склад отгр.» укажите название учётного склада (как в списке складов).",
            )
        if not normalize_order_date(shipment_date):
            return render_template(
                "retail_orders_edit.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                order=row,
                display_row=br,
                error="Укажите корректную дату отгрузки.",
            )
        if not normalize_order_date(arrival_date):
            return render_template(
                "retail_orders_edit.html",
                today=date.today().isoformat(),
                fixed_retail_chain=fixed_retail_chain,
                order=row,
                display_row=br,
                error="Укажите корректную дату прихода.",
            )
        ok = retail_network_order_update(order_id, {
            "warehouse_id": wid,
            "order_date": od,
            "order_number": order_number,
            "shipment_date": normalize_order_date(shipment_date),
            "arrival_date": normalize_order_date(arrival_date),
            "product_name": product_name,
            "weight_kg": _fval(weight_kg),
            "position_price": _fval(position_price),
            "retail_chain": fixed_retail_chain,
            "dc_name": normalize_dc_name(dc_name_raw),
            "shipment_warehouse": shipment_warehouse,
            "logistics_type": logistics_type,
        }, warehouse_id=None)
        if not ok:
            return redirect(url_for("retail_orders_list"))
        return redirect(url_for("retail_orders_list"))

    wk = row.get("weight_kg")
    pp = row.get("position_price")
    display_row = {
        "order_date": format_date_ddmmyyyy(row.get("order_date")),
        "order_number": row.get("order_number") or "",
        "shipment_warehouse": row.get("shipment_warehouse") or "",
        "dc_name": row.get("dc_name") or "",
        "shipment_date": format_date_ddmmyyyy(row.get("shipment_date")),
        "arrival_date": format_date_ddmmyyyy(row.get("arrival_date")),
        "product_name": row.get("product_name") or "",
        "weight_kg": "" if wk is None else "{:.2f}".format(float(wk)),
        "position_price": "" if pp is None else "{:.2f}".format(float(pp)),
        "logistics_type": row.get("logistics_type") or "",
    }
    return render_template(
        "retail_orders_edit.html",
        today=date.today().isoformat(),
        fixed_retail_chain=fixed_retail_chain,
        order=row,
        display_row=display_row,
    )


@app.route("/table")
def admin_table():
    """Таблица приходов (как в Excel): фильтры, поиск Ctrl+F, редактирование в ячейках. Только для администратора."""
    if not is_admin():
        return redirect(url_for("login"))
    rows = admin_table_rows()
    for r in rows:
        r["party_display"] = format_party_number(r.get("party_number") or 0, r.get("warehouse_name") or "")
        r["cost"] = (r.get("paid_weight_kg") or 0) * (r.get("price") or 0)
    return render_template("admin_table.html", rows=rows)


@app.route("/party-accounting")
def party_accounting():
    """Партийный учёт: для склада — свой склад; для администратора — выбор склада (?warehouse_id=)."""
    warehouses_ = warehouses_list() if is_admin() else []
    if is_admin():
        wid = request.args.get("warehouse_id", type=int)
        if not wid:
            return render_template(
                "party_accounting.html",
                rows=[],
                admin_choose_warehouse=True,
                warehouses=warehouses_,
                stock_warehouse=None,
                today_iso=date.today().isoformat(),
                selected_warehouse_id=None,
            )
        wh = warehouse_get(wid)
        if not wh:
            return redirect(url_for("party_accounting"))
        wname = (wh or {}).get("name") or ""
        rows = party_accounting_grid_rows(wid)
        for r in rows:
            r["party_display"] = format_party_number(r.get("party_number") or 0, wname)
            spn = r.get("ship_party_number")
            r["ship_party_display"] = format_party_number(spn or 0, wname) if spn is not None else ""
        return render_template(
            "party_accounting.html",
            rows=rows,
            stock_warehouse=wh,
            today_iso=date.today().isoformat(),
            admin_choose_warehouse=False,
            warehouses=warehouses_,
            selected_warehouse_id=wid,
        )
    wid = get_warehouse_id()
    if wid is None:
        return redirect(url_for("login"))
    wh = warehouse_get(wid)
    wname = (wh or {}).get("name") or ""
    rows = party_accounting_grid_rows(wid)
    for r in rows:
        r["party_display"] = format_party_number(r.get("party_number") or 0, wname)
        spn = r.get("ship_party_number")
        r["ship_party_display"] = format_party_number(spn or 0, wname) if spn is not None else ""
    return render_template(
        "party_accounting.html",
        rows=rows,
        stock_warehouse=wh,
        today_iso=date.today().isoformat(),
        admin_choose_warehouse=False,
        warehouses=[],
        selected_warehouse_id=None,
    )


@app.route("/user-approvals", methods=["GET", "POST"])
def user_approvals():
    """Подтверждение заявок пользователей администратором."""
    if not is_admin():
        return redirect(url_for("login"))
    if request.method == "POST":
        user_id = request.form.get("user_id", type=int)
        if user_id:
            app_user_approve(user_id)
        return redirect(url_for("user_approvals"))
    return render_template("user_approvals.html", pending_users=app_users_pending_list())


@app.route("/api/table/update", methods=["POST"])
def api_table_update():
    """Сохранение ячейки (редактирование в таблице). ids = список item_id — обновить все паллеты позиции."""
    wid = get_warehouse_id()
    if not is_admin() and wid is None:
        return jsonify({"ok": False, "error": "forbidden"}), 403
    data = request.get_json() or {}
    typ = data.get("type")
    id_ = data.get("id")
    ids = data.get("ids")
    field = data.get("field")
    value = data.get("value")
    if not typ or not field:
        return jsonify({"ok": False, "error": "missing params"}), 400
    if typ == "party":
        if id_ is None:
            return jsonify({"ok": False, "error": "missing id"}), 400
        if field != "supplier_name":
            return jsonify({"ok": False, "error": "only supplier_name editable"}), 400
        if is_admin():
            ok = party_update_field(int(id_), field, str(value).strip())
        else:
            ok = party_update_supplier_for_warehouse(int(id_), str(value).strip(), wid)
    elif typ == "item":
        item_ids = ids if isinstance(ids, list) else ([id_] if id_ is not None else [])
        if not item_ids:
            return jsonify({"ok": False, "error": "missing id or ids"}), 400
        if field not in ("price", "paid_weight_kg"):
            return jsonify({"ok": False, "error": "only price and paid_weight_kg editable"}), 400
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0
        ok = True
        for iid in item_ids:
            iid = int(iid)
            if not is_admin() and not party_item_belongs_to_warehouse(iid, wid):
                ok = False
                continue
            if not party_item_update_field(iid, field, value):
                ok = False
    else:
        return jsonify({"ok": False, "error": "invalid type"}), 400
    if not ok:
        return jsonify({"ok": False, "error": "update failed"}), 400
    return jsonify({"ok": True})


@app.route("/party/<int:party_id>")
def party_detail(party_id):
    """Карточка партии и остаток по ней."""
    party, items = party_get(party_id, None if is_admin() else get_warehouse_id())
    if not party:
        return "Партия не найдена", 404
    balance = party_balance(party_id)
    can_delete = not party_has_outgoings(party_id)
    party_warehouse = warehouse_get(party["warehouse_id"]) if party.get("warehouse_id") else None
    product_summary = []
    party_total_amount = 0
    seen = {}
    for i in items:
        name = i.get("product_name") or ""
        if name not in seen:
            seen[name] = {"product_name": name, "total_net": 0, "paid_weight_kg": i.get("paid_weight_kg") or 0, "price": i.get("price") or 0}
        seen[name]["total_net"] += i.get("net_kg") or 0
    for name, d in seen.items():
        amount = (d["paid_weight_kg"] or 0) * (d["price"] or 0)
        party_total_amount += amount
        product_summary.append({
            "product_name": name,
            "total_net": d["total_net"],
            "paid_weight_kg": d["paid_weight_kg"],
            "price": d["price"],
            "amount": amount,
        })
    return render_template(
        "party_detail.html",
        party=party,
        items=items,
        balance=balance,
        can_delete=can_delete,
        party_warehouse=party_warehouse,
        product_summary=product_summary,
        party_total_amount=party_total_amount,
    )


@app.route("/party/<int:party_id>/delete", methods=["POST"])
def party_delete_route(party_id):
    """Удалить приход (партию)."""
    party, _ = party_get(party_id, None if is_admin() else get_warehouse_id())
    if not party:
        return "Партия не найдена", 404
    if not party_delete(party_id):
        return redirect(url_for("party_detail", party_id=party_id) + "?error=has_outgoings")
    return redirect(url_for("parties"))


@app.route("/party/<int:party_id>/print")
def party_print(party_id):
    """Печать: акт приёма-передачи товара на складе (ПРИХОД)."""
    party, items = party_get(party_id, None if is_admin() else get_warehouse_id())
    if not party:
        return "Партия не найдена", 404
    print_warehouse = warehouse_get(party["warehouse_id"]) if party.get("warehouse_id") else None
    total_gross = sum(i["gross_kg"] for i in items)
    total_tare = sum(i["tare_kg"] for i in items)
    total_net = sum(i["net_kg"] for i in items)
    pallet_kg = party.get("pallet_kg") or 0
    total_pallet = round(len(items) * pallet_kg, 2)
    product_names = ", ".join(sorted({format_product_name(i.get("product_name") or "") for i in items if i.get("product_name")}))
    return render_template(
        "party_print.html",
        party=party,
        items=items,
        total_gross=total_gross,
        total_tare=total_tare,
        total_net=total_net,
        total_pallet=total_pallet,
        pallet_kg=pallet_kg,
        product_names=product_names,
        current_warehouse=print_warehouse,
    )


@app.route("/party/<int:party_id>/edit", methods=["GET", "POST"])
def party_edit(party_id):
    """Редактирование прихода (партии)."""
    party, items = party_get(party_id, None if is_admin() else get_warehouse_id())
    if not party:
        return "Партия не найдена", 404
    if request.method == "GET":
        unique_products = []
        seen = set()
        for i in items:
            name = i.get("product_name") or ""
            if name and name not in seen:
                seen.add(name)
                unique_products.append({
                    "product_name": name,
                    "price": i.get("price") or 0,
                    "paid_weight_kg": i.get("paid_weight_kg") or 0,
                })
        return render_template("party_edit.html", party=party, items=items, unique_products=unique_products)

    pallet_kg = request.form.get("pallet_kg", type=float) or 0
    data = {
        "date": request.form.get("date", "").strip(),
        "driver_name": normalize_driver_name(request.form.get("driver_name", "")),
        "car_brand": normalize_car_brand(request.form.get("car_brand", "")),
        "car_number": format_plate(request.form.get("car_number", "")),
        "trailer_number": format_trailer(request.form.get("trailer_number", "")),
        "driver_phone": format_phone(request.form.get("driver_phone", "")),
        "supplier_name": request.form.get("supplier_name", "").strip() if is_admin() else (party.get("supplier_name") or ""),
        "logistics_name": request.form.get("logistics_name", "").strip(),
        "logistics_price": request.form.get("logistics_price", type=float) or 0,
        "pallet_kg": pallet_kg,
    }
    if not data["date"]:
        unique_products = []
        seen = set()
        for i in items:
            name = i.get("product_name") or ""
            if name and name not in seen:
                seen.add(name)
                unique_products.append({"product_name": name, "price": i.get("price") or 0, "paid_weight_kg": i.get("paid_weight_kg") or 0})
        return render_template("party_edit.html", party=party, items=items, unique_products=unique_products, error="Укажите дату прихода.")

    party_update(party_id, data)
    party_clear_items(party_id)

    product_pricing = {}
    if is_admin():
        idx = 0
        while True:
            pname = request.form.get(f"product_name_{idx}", "").strip()
            if not pname:
                break
            product_pricing[pname] = {
                "price": request.form.get(f"product_price_{idx}", type=float) or 0,
                "paid_weight_kg": request.form.get(f"product_paid_weight_{idx}", type=float) or 0,
            }
            idx += 1
            if idx > 200:
                break

    i = 0
    while True:
        name = request.form.get(f"item_product_{i}", "").strip()
        if not name:
            i += 1
            if i > 50:
                break
            continue
        name = format_product_name(name)
        gross = request.form.get(f"item_gross_{i}", type=float) or 0
        tare = request.form.get(f"item_tare_{i}", type=float) or 0
        net = gross - pallet_kg - tare
        if net < 0:
            net = 0
        if is_admin() and name in product_pricing:
            price = product_pricing[name]["price"]
            paid_weight = product_pricing[name]["paid_weight_kg"]
        else:
            price = 0
            paid_weight = net
        party_add_item(party_id, {
            "product_name": name,
            "gross_kg": gross,
            "tare_kg": tare,
            "net_kg": round(net, 2),
            "price": price,
            "paid_weight_kg": paid_weight,
        })
        i += 1
        if i > 100:
            break

    return redirect(url_for("party_detail", party_id=party_id))


def _chat_json_message(m, my_key):
    return {
        "id": m["id"],
        "sender_key": m["sender_key"],
        "sender_label": chat_participant_label(m["sender_key"]),
        "body": m["body"] or "",
        "created_at": format_date_ddmmyyyy(m.get("created_at")),
        "is_mine": m["sender_key"] == my_key,
        "files": [
            {
                "id": f["id"],
                "name": f["original_name"],
                "url": url_for("chat_download_file", file_id=f["id"]),
            }
            for f in (m.get("files") or [])
        ],
    }


@app.route("/chat")
def chat():
    """Внутренний чат: общий и личные переписки."""
    my_key = get_chat_participant_key()
    if not my_key:
        return render_template(
            "chat.html",
            chat_error="Войдите в систему заново, чтобы пользоваться чатом (обновилась сессия администратора).",
            rooms=[],
            contacts=[],
            my_key="",
            default_room_id=None,
        )
    gid = chat_global_room_id()
    rooms = chat_rooms_sidebar(my_key)
    contacts = [
        {"key": k, "label": chat_participant_label(k)}
        for k in chat_all_participant_keys()
        if k != my_key
    ]
    return render_template(
        "chat.html",
        chat_error=None,
        rooms=rooms,
        contacts=contacts,
        my_key=my_key,
        default_room_id=gid,
    )


@app.route("/api/chat/rooms")
def api_chat_rooms():
    my_key = get_chat_participant_key()
    if not my_key:
        return jsonify({"error": "auth"}), 401
    rooms = chat_rooms_sidebar(my_key)
    contacts = [
        {"key": k, "label": chat_participant_label(k)}
        for k in chat_all_participant_keys()
        if k != my_key
    ]
    return jsonify({"rooms": rooms, "contacts": contacts})


@app.route("/api/chat/messages")
def api_chat_messages():
    my_key = get_chat_participant_key()
    if not my_key:
        return jsonify({"error": "auth"}), 401
    room_id = request.args.get("room_id", type=int)
    after_id = request.args.get("after_id", type=int)
    if not room_id:
        return jsonify({"error": "room_id"}), 400
    if not chat_can_access_room(my_key, room_id):
        return jsonify({"error": "forbidden"}), 403
    rows = chat_messages_list(room_id, after_id=after_id, limit=100)
    mx = chat_room_max_message_id(room_id)
    if mx:
        chat_read_mark(room_id, my_key, mx)
    rk = chat_room_kind(room_id)
    peer_lr = chat_peer_last_read_direct(room_id, my_key) if rk == "direct" else None
    return jsonify({
        "messages": [_chat_json_message(m, my_key) for m in rows],
        "room_kind": rk,
        "peer_last_read": peer_lr,
    })


@app.route("/api/chat/direct", methods=["POST"])
def api_chat_direct_open():
    """Создать или открыть личную переписку без отправки сообщения."""
    my_key = get_chat_participant_key()
    if not my_key:
        return jsonify({"error": "auth"}), 401
    peer_key = (request.form.get("peer_key") or "").strip()
    if not peer_key:
        return jsonify({"error": "peer"}), 400
    rid = chat_direct_room_get_or_create(my_key, peer_key)
    if not rid:
        return jsonify({"error": "self"}), 400
    return jsonify({"room_id": rid})


@app.route("/api/chat/send", methods=["POST"])
def api_chat_send():
    my_key = get_chat_participant_key()
    if not my_key:
        return jsonify({"error": "auth"}), 401
    room_id = request.form.get("room_id", type=int)
    peer_key = (request.form.get("peer_key") or "").strip()
    body = request.form.get("body") or ""
    if peer_key and not room_id:
        room_id = chat_direct_room_get_or_create(my_key, peer_key)
    if not room_id:
        return jsonify({"error": "room"}), 400
    if not chat_can_access_room(my_key, room_id):
        return jsonify({"error": "forbidden"}), 403
    files = request.files.getlist("files")
    has_file = any(f and f.filename for f in files)
    if not (body.strip() or has_file):
        return jsonify({"error": "empty"}), 400
    mid = chat_message_create(room_id, my_key, body)
    os.makedirs(CHAT_UPLOAD_DIR, exist_ok=True)
    for f in files:
        if not f or not f.filename:
            continue
        orig = f.filename
        safe = secure_filename(orig) or "file"
        stored = "{}_{}".format(uuid.uuid4().hex, safe)
        path = os.path.join(CHAT_UPLOAD_DIR, stored)
        f.save(path)
        size = os.path.getsize(path)
        chat_message_add_file(
            mid, stored, orig, f.mimetype or "application/octet-stream", size
        )
    mx = chat_room_max_message_id(room_id)
    if mx:
        chat_read_mark(room_id, my_key, mx)
    return jsonify({"ok": True, "message_id": mid})


@app.route("/chat/file/<int:file_id>")
def chat_download_file(file_id):
    my_key = get_chat_participant_key()
    if not my_key:
        return redirect(url_for("login"))
    meta = chat_file_get(file_id)
    if not meta or not chat_can_access_room(my_key, meta["room_id"]):
        return "Нет доступа", 403
    path = os.path.join(CHAT_UPLOAD_DIR, meta["stored_name"])
    if not os.path.isfile(path):
        return "Файл не найден", 404
    return send_file(
        path,
        as_attachment=True,
        download_name=meta["original_name"],
    )


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=True)
