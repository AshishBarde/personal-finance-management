"""Expense Management System: multi-user daily expense tracker.

Install:
    pip install streamlit pandas numpy matplotlib seaborn openpyxl

Run:
    streamlit run expense_management_system.py

Mobile on same Wi-Fi:
    streamlit run expense_management_system.py --server.address 0.0.0.0
Open http://YOUR_COMPUTER_IP:8501 on your phone.
"""
import calendar
import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import date, datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import streamlit as st

APP_NAME = "Personal Finance Management System"
DB = Path(__file__).with_name("expense_management.db")
ITERATIONS = 310_000

ITEMS = [
    "Home Loan", "Personal Loan", "Car Loan", "Education Loan", "Credit Card Bill",
    "House Rent", "Grocery", "Vegetables", "Fruits", "Milk", "Bread", "Rice",
    "Wheat / Atta", "Cooking Gas", "Electricity Bill", "Water Bill", "Internet Bill",
    "Mobile Recharge", "Society Maintenance", "Home Repairs", "Household Supplies",
    "Petrol", "Diesel", "Public Transport", "Auto / Cab", "Vehicle Maintenance",
    "Car Insurance", "Health Insurance", "Life Insurance", "Medical / Medicines",
    "Doctor Consultation", "School Fees", "College Fees", "Books / Stationery",
    "Child Care", "Clothing", "Shoes", "Personal Care", "Salon", "Restaurant",
    "Food Delivery", "Tea / Coffee", "Chocolate", "Snacks", "Movie", "Entertainment",
    "Subscription", "Travel", "Vacation", "Gifts", "Charity / Donation",
    "Investment", "Mutual Fund SIP", "Other"
]


ASSET_GROUPS = {
    "Cash & Liquid Assets": [
        "Cash & bank accounts & piggy bank",
        "Bonds, term deposits and investment certificates",
        "Money owed to you",
        "Other cash / liquid assets",
    ],
    "Marketable Assets": [
        "Mutual Funds", "Stocks", "Real Estate Investments",
        "Business interests", "Other - PPF + SSA",
    ],
    "Long-Term Assets": [
        "Registered Retirement Savings Plan",
        "Cash value of life insurance",
        "Pension plans & profit sharing",
        "Other long-term assets",
    ],
    "Personal Assets": [
        "Personal residence", "Recreational property", "Vehicles",
        "Recreational equipment", "Household furnishings & equipment",
        "Collectibles (art, stamps, coins, jewelry, etc.)",
        "Other personal assets",
    ],
}
LIABILITY_GROUPS = {
    "Short-Term Debt": [
        "Charge accounts & credit cards",
        "Line of credit / overdraft / CC loan",
        "Loans (home, car loan, etc.)",
        "Unpaid bills",
        "Taxes (income tax or property tax owing)",
        "Other short-term liabilities",
    ],
    "Long-Term Debt": [
        "Home mortgage",
        "Other mortgage loans",
        "Other - from society",
        "Other long-term liabilities",
    ],
}

st.set_page_config(page_title=APP_NAME, page_icon="💰", layout="wide")
sns.set_theme(style="whitegrid")
st.markdown("""
<style>
.block-container{max-width:1150px;padding-top:1rem;padding-bottom:2rem}
div[data-testid="stMetric"]{padding:12px;border-radius:12px;background:rgba(120,120,120,.07)}
div.stButton>button,div.stDownloadButton>button{width:100%;border-radius:10px}
@media(max-width:640px){.block-container{padding-left:.75rem;padding-right:.75rem}h1{font-size:1.6rem!important}}
</style>
""", unsafe_allow_html=True)


# --------------------------- Database and security ---------------------------

def connect():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init_db():
    with connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            mobile TEXT NOT NULL UNIQUE,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS expenses(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            expense_date TEXT NOT NULL,
            item_name TEXT NOT NULL,
            expense_type TEXT NOT NULL CHECK(expense_type IN ('Need','Want')),
            amount REAL NOT NULL CHECK(amount>0),
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_expenses_user_date ON expenses(user_id,expense_date)")
        c.execute("""CREATE TABLE IF NOT EXISTS networth_entries(
            user_id INTEGER NOT NULL,
            month TEXT NOT NULL,
            section TEXT NOT NULL CHECK(section IN ('Asset','Liability')),
            item_name TEXT NOT NULL,
            amount REAL NOT NULL CHECK(amount >= 0),
            updated_at TEXT NOT NULL,
            PRIMARY KEY(user_id, month, section, item_name),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS chats(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS chat_messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user','assistant')),
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)""")


def three_months_ago(today=None):
    """Return the same calendar day three months earlier, clamped to month end."""
    today = today or date.today()
    month_index = today.month - 3
    year = today.year
    while month_index <= 0:
        month_index += 12
        year -= 1
    day = min(today.day, calendar.monthrange(year, month_index)[1])
    return date(year, month_index, day)


def password_digest(password, salt=None):
    salt_bytes = bytes.fromhex(salt) if salt else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt_bytes, ITERATIONS)
    return digest.hex(), salt_bytes.hex()


def clean_mobile(value):
    value = value.strip()
    return ("+" if value.startswith("+") else "") + re.sub(r"\D", "", value)


def register(name, email, mobile, password):
    name, email, mobile = name.strip(), email.strip().lower(), clean_mobile(mobile)
    if not name:
        return False, "Enter your full name."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return False, "Enter a valid email address."
    if not 10 <= len(re.sub(r"\D", "", mobile)) <= 15:
        return False, "Enter a valid mobile number (10–15 digits)."
    if len(password) < 8:
        return False, "Password must be at least 8 characters."
    digest, salt = password_digest(password)
    try:
        with connect() as c:
            c.execute("""INSERT INTO users(full_name,email,mobile,salt,password_hash,created_at)
                         VALUES(?,?,?,?,?,?)""",
                      (name, email, mobile, salt, digest, datetime.now().isoformat(timespec="seconds")))
        return True, "Account created. Please log in."
    except sqlite3.IntegrityError:
        return False, "That email address or mobile number is already registered."


def login(identifier, password):
    identifier = identifier.strip()
    with connect() as c:
        u = c.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE OR mobile=? LIMIT 1",
                      (identifier.lower(), clean_mobile(identifier))).fetchone()
    if not u:
        return None
    candidate, _ = password_digest(password, u["salt"])
    if not hmac.compare_digest(candidate, u["password_hash"]):
        return None
    return {"id": u["id"], "name": u["full_name"], "email": u["email"], "mobile": u["mobile"]}


def reset_password(email, mobile, new_password):
    email = email.strip().lower()
    mobile = clean_mobile(mobile)
    if len(new_password) < 8:
        return False, "New password must be at least 8 characters."
    with connect() as c:
        user = c.execute(
            "SELECT id FROM users WHERE email=? COLLATE NOCASE AND mobile=?",
            (email, mobile)
        ).fetchone()
        if not user:
            return False, "The email address and mobile number do not match an account."
        digest, salt = password_digest(new_password)
        c.execute("UPDATE users SET salt=?, password_hash=? WHERE id=?",
                  (salt, digest, user["id"]))
    return True, "Password updated successfully. Please log in."


def save_expense(uid, when, item, kind, amount, note):
    with connect() as c:
        c.execute("""INSERT INTO expenses(user_id,expense_date,item_name,expense_type,amount,note,created_at)
                     VALUES(?,?,?,?,?,?,?)""",
                  (uid, when.isoformat(), item, kind, float(amount), note.strip(),
                   datetime.now().isoformat(timespec="seconds")))


def get_expenses(uid):
    with connect() as c:
        rows = c.execute("""SELECT id,expense_date,item_name,expense_type,amount,note
                            FROM expenses WHERE user_id=? ORDER BY expense_date ASC,id ASC""",
                         (uid,)).fetchall()
    df = pd.DataFrame([tuple(r) for r in rows],
                      columns=["ID", "Date", "Item", "Type", "Amount", "Note"])
    if not df.empty:
        df["Date"] = pd.to_datetime(df["Date"], format="%Y-%m-%d")
        df["Amount"] = pd.to_numeric(df["Amount"])
        df["Day"] = df["Date"].dt.date
        df["Week Start"] = df["Date"].dt.to_period("W-SUN").apply(lambda x: x.start_time.date())
        df["Month"] = df["Date"].dt.to_period("M").astype(str)
    return df


def remove_expense(uid, expense_id):
    with connect() as c:
        c.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (int(expense_id), uid))



def save_networth_month(uid, month_key, values):
    with connect() as c:
        for section, item, amount in values:
            c.execute("""INSERT INTO networth_entries
                (user_id,month,section,item_name,amount,updated_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(user_id,month,section,item_name)
                DO UPDATE SET amount=excluded.amount,updated_at=excluded.updated_at""",
                (uid, month_key, section, item, float(amount),
                 datetime.now().isoformat(timespec="seconds")))


def get_networth_month(uid, month_key):
    with connect() as c:
        rows = c.execute("""SELECT section,item_name,amount FROM networth_entries
            WHERE user_id=? AND month=? ORDER BY section,item_name""",
            (uid, month_key)).fetchall()
    return {(r["section"], r["item_name"]): float(r["amount"]) for r in rows}


def get_networth_history(uid):
    with connect() as c:
        rows = c.execute("""SELECT month,section,item_name,amount FROM networth_entries
            WHERE user_id=? ORDER BY month ASC""", (uid,)).fetchall()
    return pd.DataFrame([dict(r) for r in rows])


def create_chat(uid, title="New Chat"):
    with connect() as c:
        cur = c.execute("INSERT INTO chats(user_id,title,created_at) VALUES(?,?,?)",
                        (uid, title, datetime.now().isoformat(timespec="seconds")))
        return cur.lastrowid


def get_chats(uid):
    with connect() as c:
        rows = c.execute("SELECT id,title FROM chats WHERE user_id=? ORDER BY id DESC",
                         (uid,)).fetchall()
    return [dict(r) for r in rows]


def get_chat_messages(uid, chat_id):
    with connect() as c:
        rows = c.execute("""SELECT m.role,m.message FROM chat_messages m
            JOIN chats ch ON ch.id=m.chat_id
            WHERE ch.user_id=? AND m.chat_id=? ORDER BY m.id""",
            (uid, chat_id)).fetchall()
    return [dict(r) for r in rows]


def add_chat_message(uid, chat_id, role, message):
    with connect() as c:
        c.execute("""INSERT INTO chat_messages(chat_id,user_id,role,message,created_at)
            SELECT ?,?,?,?,? WHERE EXISTS(
                SELECT 1 FROM chats WHERE id=? AND user_id=?)""",
            (chat_id, uid, role, message, datetime.now().isoformat(timespec="seconds"),
             chat_id, uid))


def rename_chat(chat_id, uid, title):
    with connect() as c:
        c.execute("UPDATE chats SET title=? WHERE id=? AND user_id=?",
                  (title[:60], chat_id, uid))



# ---------------------------- Excel import helpers ----------------------------

def _clean_header(value):
    return re.sub(r"\s+", " ", str(value).strip().lower())


def normalize_expense_workbook(uploaded_file):
    """Read monthly expense tabs and normalize them to the app's expense schema."""
    xls = pd.ExcelFile(uploaded_file)
    frames, issues = [], []
    for sheet in xls.sheet_names:
        raw = pd.read_excel(uploaded_file, sheet_name=sheet, header=None)
        header_row = None
        col_map = {}
        for ridx, row in raw.iterrows():
            labels = [_clean_header(v) for v in row.tolist()]
            candidates = {
                "date": next((i for i, v in enumerate(labels) if v == "date"), None),
                "item": next((i for i, v in enumerate(labels) if v in ("expenses", "expense", "item", "item name")), None),
                "amount": next((i for i, v in enumerate(labels) if v in ("amount", "expense amount")), None),
                "type": next((i for i, v in enumerate(labels) if v in ("want/need", "need/want", "type", "expense category")), None),
            }
            if candidates["date"] is not None and candidates["item"] is not None and candidates["amount"] is not None:
                header_row, col_map = ridx, candidates
                break
        if header_row is None:
            continue

        for _, row in raw.iloc[header_row + 1:].iterrows():
            raw_date = row.iloc[col_map["date"]] if col_map["date"] < len(row) else None
            raw_item = row.iloc[col_map["item"]] if col_map["item"] < len(row) else None
            raw_amount = row.iloc[col_map["amount"]] if col_map["amount"] < len(row) else None
            raw_type = row.iloc[col_map["type"]] if col_map["type"] is not None and col_map["type"] < len(row) else None

            if pd.isna(raw_date) or pd.isna(raw_item) or pd.isna(raw_amount):
                continue
            dt = pd.to_datetime(raw_date, errors="coerce", dayfirst=True)
            amount = pd.to_numeric(raw_amount, errors="coerce")
            item = str(raw_item).strip()
            if pd.isna(dt) or not item or pd.isna(amount) or float(amount) <= 0:
                issues.append({"Sheet": sheet, "Date": str(raw_date), "Item": item,
                               "Amount": str(raw_amount), "Issue": "Invalid date, item or positive amount"})
                continue

            kind_text = "" if pd.isna(raw_type) else str(raw_type).strip().lower()
            if kind_text == "want":
                kind = "Want"
            elif kind_text == "need":
                kind = "Need"
            elif kind_text in ("need/want", "want/need", ""):
                kind = "Need"
                issues.append({"Sheet": sheet, "Date": dt.date(), "Item": item,
                               "Amount": float(amount), "Issue": "Ambiguous/blank Need-Want; defaulted to Need"})
            else:
                kind = "Need"
                issues.append({"Sheet": sheet, "Date": dt.date(), "Item": item,
                               "Amount": float(amount), "Issue": f"Unknown type '{raw_type}'; defaulted to Need"})
            frames.append({
                "Date": dt.date(), "Item": item, "Type": kind,
                "Amount": float(amount), "Note": "", "Source Sheet": sheet
            })

    normalized = pd.DataFrame(frames, columns=["Date", "Item", "Type", "Amount", "Note", "Source Sheet"])
    if not normalized.empty:
        normalized = normalized.sort_values(["Date", "Item"]).reset_index(drop=True)
    return normalized, pd.DataFrame(issues)


def import_expense_rows(uid, frame):
    """Insert normalized expenses, skipping exact rows already in the user's account."""
    inserted, skipped = 0, 0
    with connect() as c:
        for row in frame.itertuples(index=False):
            when = pd.Timestamp(row.Date).date().isoformat()
            item = str(row.Item).strip()
            kind = str(row.Type)
            amount = round(float(row.Amount), 2)
            note = str(row.Note or "")
            exists = c.execute("""SELECT 1 FROM expenses
                WHERE user_id=? AND expense_date=? AND item_name=? AND expense_type=?
                AND ABS(amount-?) < 0.005 AND COALESCE(note,'')=? LIMIT 1""",
                (uid, when, item, kind, amount, note)).fetchone()
            if exists:
                skipped += 1
                continue
            c.execute("""INSERT INTO expenses
                (user_id,expense_date,item_name,expense_type,amount,note,created_at)
                VALUES(?,?,?,?,?,?,?)""",
                (uid, when, item, kind, amount, note,
                 datetime.now().isoformat(timespec="seconds")))
            inserted += 1
    return inserted, skipped


def _networth_item_mapping():
    return {
        ("asset", "cash & liquid assets", "cash & bank accounts & piggy bank"): ("Asset", "Cash & bank accounts & piggy bank"),
        ("asset", "cash & liquid assets", "bonds, term deposits and investment certificates"): ("Asset", "Bonds, term deposits and investment certificates"),
        ("asset", "cash & liquid assets", "money owed to you"): ("Asset", "Money owed to you"),
        ("asset", "cash & liquid assets", "other"): ("Asset", "Other cash / liquid assets"),
        ("asset", "marketable assets", "mutual funds"): ("Asset", "Mutual Funds"),
        ("asset", "marketable assets", "stocks"): ("Asset", "Stocks"),
        ("asset", "marketable assets", "real estate investments"): ("Asset", "Real Estate Investments"),
        ("asset", "marketable assets", "business interests"): ("Asset", "Business interests"),
        ("asset", "marketable assets", "other - ppf + ssa"): ("Asset", "Other - PPF + SSA"),
        ("asset", "long-term assets", "registered retirement savings plan"): ("Asset", "Registered Retirement Savings Plan"),
        ("asset", "long-term assets", "cash value of life insurance"): ("Asset", "Cash value of life insurance"),
        ("asset", "long-term assets", "pension plans & profit sharing"): ("Asset", "Pension plans & profit sharing"),
        ("asset", "long-term assets", "other (offshore, etc.)/ etc."): ("Asset", "Other long-term assets"),
        ("asset", "personal assets", "personal residence"): ("Asset", "Personal residence"),
        ("asset", "personal assets", "recreational property"): ("Asset", "Recreational property"),
        ("asset", "personal assets", "vehicles"): ("Asset", "Vehicles"),
        ("asset", "personal assets", "recreational equipment"): ("Asset", "Recreational equipment"),
        ("asset", "personal assets", "household furnishings & equipment"): ("Asset", "Household furnishings & equipment"),
        ("asset", "personal assets", "collectibles (art, stamps, coins, jewelry, etc.)"): ("Asset", "Collectibles (art, stamps, coins, jewelry, etc.)"),
        ("asset", "personal assets", "other"): ("Asset", "Other personal assets"),
        ("liability", "short-term debt", "charge accounts & credit cards"): ("Liability", "Charge accounts & credit cards"),
        ("liability", "short-term debt", "line of credit/overdraft / cc loan"): ("Liability", "Line of credit / overdraft / CC loan"),
        ("liability", "short-term debt", "loans (home, car loan, etc.)"): ("Liability", "Loans (home, car loan, etc.)"),
        ("liability", "short-term debt", "unpaid bills"): ("Liability", "Unpaid bills"),
        ("liability", "short-term debt", "taxes (income tax or property tax owing)"): ("Liability", "Taxes (income tax or property tax owing)"),
        ("liability", "short-term debt", "other (charitable pledges, family obligations etc.)"): ("Liability", "Other short-term liabilities"),
        ("liability", "long-term debt", "home mortgage"): ("Liability", "Home mortgage"),
        ("liability", "long-term debt", "other mortgage loans"): ("Liability", "Other mortgage loans"),
        ("liability", "long-term debt", "other - from society"): ("Liability", "Other - from society"),
    }


def normalize_networth_workbook(uploaded_file):
    """Convert dated net-worth columns into one app snapshot per valid month."""
    xls = pd.ExcelFile(uploaded_file)
    sheet = next((s for s in xls.sheet_names if "networth tracker" in s.lower()), None)
    if sheet is None:
        raise ValueError("Could not find the monthly net-worth tracker sheet.")
    raw = pd.read_excel(uploaded_file, sheet_name=sheet, header=None)
    if raw.shape[0] <= 6 or raw.shape[1] <= 3:
        raise ValueError("The net-worth tracker does not contain the expected dated columns.")

    mapping = _networth_item_mapping()
    date_columns = []
    date_corrections = []
    for col in range(3, raw.shape[1]):
        value = raw.iat[6, col]
        dt = pd.to_datetime(value, errors="coerce", dayfirst=True)
        correction_note = ""
        if pd.isna(dt) and isinstance(value, str):
            match = re.fullmatch(r"\s*(\d{1,2})[-/]([0-9]{1,2})[-/]([0-9]{4})\s*", value)
            if match:
                day_num, month_num, year_num = map(int, match.groups())
                if 1 <= month_num <= 12 and year_num >= 2000:
                    last_day = calendar.monthrange(year_num, month_num)[1]
                    corrected_day = min(day_num, last_day)
                    dt = pd.Timestamp(year=year_num, month=month_num, day=corrected_day)
                    correction_note = f"Invalid date '{value}' adjusted to {dt.date()} (month-end)."
                    date_corrections.append(correction_note)
        if pd.isna(dt) or dt.year < 2000 or dt.date() > date.today():
            continue
        date_columns.append((col, dt.date(), correction_note))

    snapshots = []
    unmapped = []
    for col, snapshot_date, correction_note in date_columns:
        values = {}
        current_section = "asset"
        current_group = ""
        for ridx in range(7, raw.shape[0]):
            group_value = raw.iat[ridx, 0] if raw.shape[1] > 0 else None
            item_value = raw.iat[ridx, 1] if raw.shape[1] > 1 else None
            if pd.notna(group_value):
                group_text = _clean_header(group_value)
                if "liabilit" in group_text:
                    current_section = "liability"
                    current_group = ""
                elif group_text in ("cash & liquid assets", "marketable assets", "long-term assets", "personal assets",
                                    "short-term debt", "long-term debt"):
                    current_group = group_text
                    current_section = "liability" if "debt" in group_text else "asset"
            if pd.isna(item_value):
                continue
            item_text = _clean_header(item_value)
            if item_text.startswith("total ") or item_text.startswith("net worth"):
                continue
            key = (current_section, current_group, item_text)
            target = mapping.get(key)
            if target is None:
                continue
            amount = pd.to_numeric(raw.iat[ridx, col], errors="coerce")
            if pd.isna(amount) or float(amount) < 0:
                amount = 0.0
            values[target] = float(amount)

        # Only retain date columns that contain at least one mapped non-zero amount.
        if any(v > 0 for v in values.values()):
            all_items = [(sec, item) for sec, groups in
                         (("Asset", ASSET_GROUPS), ("Liability", LIABILITY_GROUPS))
                         for items in groups.values() for item in items]
            snapshot_rows = [(sec, item, values.get((sec, item), 0.0)) for sec, item in all_items]
            snapshots.append({
                "Month": snapshot_date.strftime("%Y-%m"),
                "Snapshot Date": snapshot_date,
                "Values": snapshot_rows,
                "Assets": sum(v for (sec, _), v in values.items() if sec == "Asset"),
                "Liabilities": sum(v for (sec, _), v in values.items() if sec == "Liability"),
                "Date Note": correction_note,
            })
    if not snapshots:
        raise ValueError("No valid dated asset/liability snapshots with numeric values were found.")
    return snapshots


def import_networth_snapshots(uid, snapshots):
    for snapshot in snapshots:
        save_networth_month(uid, snapshot["Month"], snapshot["Values"])
    return len(snapshots)


init_db()


# -------------------------------- Login screen -------------------------------

if "account" not in st.session_state:
    st.session_state.account = None
if "auth_flash" not in st.session_state:
    st.session_state.auth_flash = ""
if "auth_view" not in st.session_state:
    st.session_state.auth_view = "Login"

if st.session_state.account is None:
    st.title("💰 Personal Finance Management System")
    st.write("Manage your expenses, track your net worth monthly, and review your personal finances in one place.")

    if st.session_state.auth_flash:
        st.success(st.session_state.auth_flash)
        st.session_state.auth_flash = ""

    auth_options = ["Login", "Create account", "Forgot password"]
    auth_view = st.radio(
        "Account options",
        auth_options,
        index=auth_options.index(st.session_state.get("auth_view", "Login")),
        horizontal=True,
        label_visibility="collapsed"
    )

    if auth_view == "Login":
        with st.form("login_form"):
            identifier = st.text_input("Email address or mobile number",
                                       placeholder="you@example.com or 9876543210")
            password = st.text_input("Password", type="password")
            do_login = st.form_submit_button("Login", type="primary")
        if do_login:
            if not identifier.strip() or not password:
                st.error("Email/mobile number and password are required.")
            else:
                account = login(identifier, password)
                if account:
                    st.session_state.account = account
                    st.rerun()
                st.error("Login failed. Check your email/mobile and password.")

    elif auth_view == "Create account":
        with st.form("signup_form"):
            name = st.text_input("Full name")
            email = st.text_input("Email address")
            mobile = st.text_input("Mobile number", placeholder="+91 9876543210")
            pw = st.text_input("Create password (minimum 8 characters)", type="password")
            pw2 = st.text_input("Confirm password", type="password")
            do_signup = st.form_submit_button("Create account", type="primary")
        if do_signup:
            if not all([name.strip(), email.strip(), mobile.strip(), pw, pw2]):
                st.error("All registration fields are required.")
            elif pw != pw2:
                st.error("Passwords do not match.")
            else:
                ok, msg = register(name, email, mobile, pw)
                if ok:
                    st.session_state.auth_flash = msg + " You can now log in."
                    st.session_state.auth_view = "Login"
                    st.rerun()
                st.error(msg)

    else:
        st.subheader("Reset your password")
        st.info(
            "Enter the email address and mobile number registered on your account. "
            "This starter version checks both details but does not send an OTP or email."
        )
        with st.form("forgot_password_form"):
            reset_email = st.text_input("Registered email address")
            reset_mobile = st.text_input("Registered mobile number")
            new_password = st.text_input("New password (minimum 8 characters)", type="password")
            confirm_new_password = st.text_input("Confirm new password", type="password")
            do_reset = st.form_submit_button("Reset password", type="primary")
        if do_reset:
            if not all([reset_email.strip(), reset_mobile.strip(), new_password, confirm_new_password]):
                st.error("All reset fields are required.")
            elif new_password != confirm_new_password:
                st.error("New passwords do not match.")
            else:
                ok, msg = reset_password(reset_email, reset_mobile, new_password)
                if ok:
                    st.session_state.auth_flash = msg
                    st.session_state.auth_view = "Login"
                    st.rerun()
                st.error(msg)

    st.caption(
        "Login accepts email or mobile number. Password reset currently verifies registered "
        "email + mobile; OTP/email verification is not configured."
    )
    st.stop()


# -------------------------------- Main screen --------------------------------

account = st.session_state.account
if "expense_flash" not in st.session_state:
    st.session_state.expense_flash = ""
if st.session_state.expense_flash:
    st.success(st.session_state.expense_flash)
    st.session_state.expense_flash = ""

st.sidebar.title("💰 Personal Finance")
st.sidebar.caption(f"{account['name']}\n{account['email']}")
if st.sidebar.button("＋ New Chat", use_container_width=True):
    new_id = create_chat(account["id"])
    st.session_state.active_chat_id = new_id
    st.session_state.selected_page = f"chat:{new_id}"
    st.session_state.sidebar_navigation = f"💬 New Chat · #{new_id}"
    st.rerun()

chats = get_chats(account["id"])
menu_options = ["Expenses", "Net Worth"] + [
    f"💬 {c['title']} · #{c['id']}" for c in chats
]
menu_keys = ["Expenses", "Net Worth"] + [f"chat:{c['id']}" for c in chats]

current_key = st.session_state.get("selected_page", "Expenses")
if current_key not in menu_keys:
    current_key = "Expenses"
try:
    default_index = menu_keys.index(current_key)
except ValueError:
    default_index = 0

selected_label = st.sidebar.radio(
    "Workspace",
    menu_options,
    index=default_index,
    key="sidebar_navigation"
)
selected_index = menu_options.index(selected_label)
selected_page = menu_keys[selected_index]
st.session_state.selected_page = selected_page

st.sidebar.divider()
if st.sidebar.button("Logout", use_container_width=True):
    st.session_state.account = None
    st.session_state.selected_page = "Expenses"
    st.rerun()

if selected_page == "Expenses":
    st.title("📊 Expense Management")
    st.caption("Record daily expenses and compare your spending.")
    add_tab, dashboard_tab, history_tab, import_tab = st.tabs(
        ["➕ Add Daily Expense", "📈 Dashboard", "📋 My Expenses", "📥 Import Excel"]
    )

    with add_tab:
        st.subheader("Add a daily expense")
        today = date.today()
        earliest_allowed_date = three_months_ago(today)

        with st.form("expense_form", clear_on_submit=True):
            expense_date = st.date_input(
                "Date (YYYY-MM-DD) *",
                value=None,
                min_value=earliest_allowed_date,
                max_value=today,
                format="YYYY-MM-DD",
                help=f"Select a date between {earliest_allowed_date:%Y-%m-%d} and {today:%Y-%m-%d}. Future dates are not allowed."
            )
            selected_item = st.selectbox(
                "Item name *", options=["Select an item"] + ITEMS + ["Custom item"],
                index=0
            )
            custom_item = ""
            if selected_item == "Custom item":
                custom_item = st.text_input("Enter custom item name *")
            expense_type = st.radio("Expense category *", ["Need", "Want"], horizontal=True)
            amount = st.number_input(
                "Amount (₹) *", min_value=0.0, value=0.0, step=10.0,
                format="%.2f"
            )
            note = st.text_input("Notes (optional)")
            save = st.form_submit_button("Save expense", type="primary")

        if save:
            errors = []
            if expense_date is None:
                errors.append("Please select an expense date.")
            elif expense_date < earliest_allowed_date or expense_date > today:
                errors.append("Date must be within the previous 3 months and cannot be in the future.")
            if selected_item == "Select an item":
                errors.append("Please select an item.")
            item = custom_item.strip() if selected_item == "Custom item" else (
                "" if selected_item == "Select an item" else selected_item.strip()
            )
            if selected_item == "Custom item" and not item:
                errors.append("Please enter the custom item name.")
            if amount <= 0:
                errors.append("Please enter an amount greater than ₹0.")
            if errors:
                for error in errors:
                    st.error(error)
            else:
                save_expense(account["id"], expense_date, item, expense_type, amount, note)
                st.session_state.expense_flash = (
                    f"Expense saved successfully: {item} · ₹{amount:,.2f} · {expense_date:%Y-%m-%d}"
                )
                st.rerun()

    records = get_expenses(account["id"])

    with dashboard_tab:
        st.subheader("Expense dashboard")
        if records.empty:
            st.info("No expenses yet. Add your first transaction.")
        else:
            first_day, last_day = records["Date"].min().date(), records["Date"].max().date()
            df = records.copy()

            # Overall summary uses all expense records.
            total = df["Amount"].sum()
            needs = df.loc[df["Type"] == "Need", "Amount"].sum()
            wants = df.loc[df["Type"] == "Want", "Amount"].sum()
            avg = total / max(df["Day"].nunique(), 1)

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Total expenses", f"₹{total:,.2f}")
            m2.metric("Needs", f"₹{needs:,.2f}")
            m3.metric("Wants", f"₹{wants:,.2f}")
            m4.metric("Average / active day", f"₹{avg:,.2f}")

            def chart_date_filter(section_title, key_prefix):
                st.markdown(f"### {section_title}")
                range_cols = st.columns(2)
                selected_from = range_cols[0].date_input(
                    "From date", value=first_day, min_value=first_day,
                    max_value=last_day, format="YYYY-MM-DD",
                    key=f"{key_prefix}_from"
                )
                selected_to = range_cols[1].date_input(
                    "To date", value=last_day, min_value=first_day,
                    max_value=last_day, format="YYYY-MM-DD",
                    key=f"{key_prefix}_to"
                )
                if selected_from > selected_to:
                    st.warning("From date must be earlier than or equal to To date.")
                    return df.iloc[0:0].copy()
                return df[df["Date"].dt.date.between(selected_from, selected_to)].copy()

            def show_labeled_bar_chart(data, x_col, title):
                if data.empty:
                    st.info(f"No expenses found for the selected {title.lower()} date range.")
                    return
                fig, ax = plt.subplots(figsize=(11, 4))
                bars = ax.bar(data[x_col].astype(str), data["Amount"])
                ax.set_title(title)
                ax.set_ylabel("Amount (₹)")
                ax.set_xlabel("Period")
                ax.tick_params(axis="x", rotation=45)
                ax.bar_label(
                    bars,
                    labels=[f"₹{value:,.0f}" for value in data["Amount"]],
                    padding=3,
                    fontsize=8
                )
                max_amount = float(data["Amount"].max())
                ax.set_ylim(0, max_amount * 1.18 if max_amount > 0 else 1)
                fig.tight_layout()
                st.pyplot(fig, use_container_width=True)
                plt.close(fig)
                st.dataframe(data, use_container_width=True, hide_index=True)

            # Weekly expenses: independent date range.
            weekly_df = chart_date_filter("Weekly Expenses", "weekly_expense_range")
            if not weekly_df.empty:
                weekly = (
                    weekly_df.groupby("Week Start", as_index=False)["Amount"]
                    .sum().sort_values("Week Start")
                )
                weekly["Week Start"] = pd.to_datetime(weekly["Week Start"]).dt.strftime("%d-%b-%Y")
            else:
                weekly = pd.DataFrame(columns=["Week Start", "Amount"])
            show_labeled_bar_chart(weekly, "Week Start", "Weekly Expenses")

            # Monthly expenses: independent date range.
            monthly_df = chart_date_filter("Monthly Expenses", "monthly_expense_range")
            if not monthly_df.empty:
                monthly = (
                    monthly_df.assign(Period=monthly_df["Date"].dt.to_period("M"))
                    .groupby("Period", as_index=False)["Amount"].sum()
                    .sort_values("Period")
                )
                monthly["Month"] = monthly["Period"].dt.strftime("%b-%Y")
                monthly = monthly[["Month", "Amount"]]
            else:
                monthly = pd.DataFrame(columns=["Month", "Amount"])
            show_labeled_bar_chart(monthly, "Month", "Monthly Expenses")

            # Yearly expenses: independent date range.
            yearly_df = chart_date_filter("Yearly Expenses", "yearly_expense_range")
            if not yearly_df.empty:
                yearly = (
                    yearly_df.assign(Year=yearly_df["Date"].dt.year)
                    .groupby("Year", as_index=False)["Amount"].sum()
                    .sort_values("Year")
                )
                yearly["Year"] = yearly["Year"].astype(str)
            else:
                yearly = pd.DataFrame(columns=["Year", "Amount"])
            show_labeled_bar_chart(yearly, "Year", "Yearly Expenses")

            st.markdown("### Need vs Want")
            summary = df.groupby("Type", as_index=False)["Amount"].sum()
            col1, col2 = st.columns(2)
            with col1:
                fig, ax = plt.subplots(figsize=(6, 4))
                sns.barplot(data=summary, x="Type", y="Amount", ax=ax)
                ax.set_ylabel("Amount (₹)")
                st.pyplot(fig, use_container_width=True)
                plt.close(fig)
            with col2:
                fig, ax = plt.subplots(figsize=(6, 4))
                ax.pie(summary["Amount"], labels=summary["Type"], autopct="%1.1f%%")
                ax.axis("equal")
                st.pyplot(fig, use_container_width=True)
                plt.close(fig)

            by_item = df.groupby(["Item", "Type"], as_index=False)["Amount"].sum()
            by_item = by_item.sort_values("Amount", ascending=False).head(15)
            fig, ax = plt.subplots(figsize=(10, max(4, len(by_item) * .35)))
            sns.barplot(data=by_item, y="Item", x="Amount", hue="Type", ax=ax)
            fig.tight_layout()
            st.pyplot(fig, use_container_width=True)
            plt.close(fig)
            csv_data = df[["Date", "Item", "Type", "Amount", "Note"]].to_csv(
                index=False, date_format="%Y-%m-%d").encode("utf-8-sig")
            st.download_button("Download expenses CSV", csv_data,
                               "my_expenses.csv", "text/csv")

    with import_tab:
        st.subheader("Import historical expenses from Excel")
        st.caption("Upload your Daily Expense Tracker workbook. Monthly sheets are combined and mapped to Date, Item, Amount, Need/Want and Note.")
        expense_upload = st.file_uploader(
            "Choose Daily Expense Tracker (.xlsx)", type=["xlsx"], key="expense_excel_upload"
        )
        if expense_upload is not None:
            try:
                preview_expenses, expense_issues = normalize_expense_workbook(expense_upload)
                if preview_expenses.empty:
                    st.warning("No valid expense rows were found in this workbook.")
                else:
                    st.metric("Valid expense rows found", len(preview_expenses))
                    st.write("Preview of normalized expense data")
                    st.dataframe(
                        preview_expenses[["Date", "Item", "Type", "Amount", "Note"]],
                        use_container_width=True, hide_index=True
                    )
                    if not expense_issues.empty:
                        st.warning(f"{len(expense_issues)} rows need attention. Ambiguous Need/Want rows are temporarily classified as Need.")
                        st.dataframe(expense_issues, use_container_width=True, hide_index=True)
                    if st.button("Import expenses into my account", type="primary", key="confirm_expense_import"):
                        inserted, skipped = import_expense_rows(account["id"], preview_expenses)
                        st.success(f"Import complete: {inserted} inserted, {skipped} exact duplicates skipped.")
                        st.rerun()
            except Exception as exc:
                st.error(f"Could not read this expense workbook: {exc}")

    with history_tab:
        st.subheader("My expense history")
        st.caption("Expenses are displayed oldest to newest (ascending date order).")
        if records.empty:
            st.info("No expenses recorded.")
        else:
            search = st.text_input("Search item or note")
            shown = records.sort_values(["Date", "ID"], ascending=[True, True]).copy()
            if search.strip():
                mask = shown["Item"].str.contains(search, case=False, na=False) | \
                       shown["Note"].str.contains(search, case=False, na=False)
                shown = shown[mask]
            table = shown[["ID", "Date", "Item", "Type", "Amount", "Note"]].copy()
            table["Date"] = table["Date"].dt.strftime("%Y-%m-%d")
            st.dataframe(table, use_container_width=True, hide_index=True)
            if not shown.empty:
                choice = st.selectbox(
                    "Choose an expense to delete", shown["ID"].tolist(),
                    format_func=lambda i: (
                        f"#{i} | {shown.loc[shown.ID == i, 'Date'].iloc[0].date()} | "
                        f"{shown.loc[shown.ID == i, 'Item'].iloc[0]} | "
                        f"₹{shown.loc[shown.ID == i, 'Amount'].iloc[0]:,.2f}"
                    )
                )
                confirm = st.checkbox("I confirm I want to delete this expense.")
                if st.button("Delete selected expense", disabled=not confirm):
                    remove_expense(account["id"], choice)
                    st.success("Expense deleted.")
                    st.rerun()

elif selected_page == "Net Worth":
    st.title("📈 Net Worth Tracker")
    st.caption("Record your assets and liabilities once per month, on the final calendar day.")

    with st.expander("📥 Import historical net worth from Excel", expanded=False):
        st.caption("Upload your Net Worth Tracker workbook. Dated columns are converted into monthly snapshots.")
        networth_upload = st.file_uploader(
            "Choose Net Worth Tracker (.xlsx)", type=["xlsx"], key="networth_excel_upload"
        )
        if networth_upload is not None:
            try:
                preview_snapshots = normalize_networth_workbook(networth_upload)
                preview_summary = pd.DataFrame([{
                    "Month": s["Month"], "Total Assets": s["Assets"],
                    "Total Liabilities": s["Liabilities"],
                    "Net Worth": s["Assets"] - s["Liabilities"],
                    "Date Note": s.get("Date Note", "")
                } for s in preview_snapshots])
                st.metric("Valid monthly snapshots found", len(preview_snapshots))
                st.dataframe(preview_summary, use_container_width=True, hide_index=True)
                if st.button("Import net worth history into my account", type="primary", key="confirm_networth_import"):
                    count = import_networth_snapshots(account["id"], preview_snapshots)
                    st.success(f"Imported/updated {count} monthly net-worth snapshots.")
                    st.rerun()
            except Exception as exc:
                st.error(f"Could not read this net-worth workbook: {exc}")

    # A selectbox, rather than a free date picker, guarantees that users can
    # choose only genuine month-end dates (28th/29th/30th/31st as applicable).
    today = date.today()
    first_month = (pd.Timestamp(today) - pd.DateOffset(years=15)).replace(day=1)
    month_ends = pd.date_range(start=first_month, end=pd.Timestamp(today), freq="ME")
    if not len(month_ends) or month_ends[-1].date() != today:
        # Include the current month only after its final calendar day arrives.
        pass
    month_end_options = [x.date() for x in month_ends if x.date() <= today]
    if not month_end_options:
        month_end_options = [pd.Timestamp(today).to_period("M").end_time.date()]
    default_month_end = month_end_options[-1]
    selected_month_end = st.selectbox(
        "Reporting date (last day of month only)",
        options=month_end_options,
        index=len(month_end_options) - 1,
        format_func=lambda value: value.strftime("%d-%m-%Y"),
        key="networth_month_end_select",
        help="Only the final calendar date of each month is available. Other dates cannot be selected."
    )
    month_key = selected_month_end.strftime("%Y-%m")
    existing = get_networth_month(account["id"], month_key)
    st.info(f"📅 Reporting snapshot: **{selected_month_end:%d-%m-%Y}**. Enter balances as at the close of this date. You can save one snapshot per month and edit it later.")

    with st.form(f"networth_form_{month_key}"):
        asset_values = {}
        liability_values = {}
        st.markdown("## 🟢 Assets — what you own")
        for group, items in ASSET_GROUPS.items():
            st.markdown(f"### {group}")
            cols = st.columns(2)
            for idx, item in enumerate(items):
                with cols[idx % 2]:
                    asset_values[item] = st.number_input(
                        item, min_value=0.0,
                        value=float(existing.get(("Asset", item), 0.0)),
                        step=1000.0, format="%.2f",
                        key=f"nw_asset_{month_key}_{item}"
                    )
        st.markdown("## 🔴 Liabilities — what you owe")
        for group, items in LIABILITY_GROUPS.items():
            st.markdown(f"### {group}")
            cols = st.columns(2)
            for idx, item in enumerate(items):
                with cols[idx % 2]:
                    liability_values[item] = st.number_input(
                        item, min_value=0.0,
                        value=float(existing.get(("Liability", item), 0.0)),
                        step=1000.0, format="%.2f",
                        key=f"nw_liability_{month_key}_{item}"
                    )
        save_networth = st.form_submit_button("💾 Save month-end net worth", type="primary")

    if save_networth:
        # Revalidate on the server before writing, even though the UI is restricted.
        if selected_month_end.day != calendar.monthrange(selected_month_end.year, selected_month_end.month)[1]:
            st.error("Invalid reporting date. Net worth can only be saved on the last day of a month.")
        else:
            values = [("Asset", item, amount) for item, amount in asset_values.items()]
            values += [("Liability", item, amount) for item, amount in liability_values.items()]
            save_networth_month(account["id"], month_key, values)
            st.success(f"Net worth saved for {selected_month_end:%d-%m-%Y}.")
            st.balloons()
            st.rerun()

    current_values = get_networth_month(account["id"], month_key)
    total_assets = sum(v for (section, _), v in current_values.items() if section == "Asset")
    total_liabilities = sum(v for (section, _), v in current_values.items() if section == "Liability")
    net_worth = total_assets - total_liabilities
    st.markdown("## ✨ Month-end Net Worth Summary")
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Assets", f"₹{total_assets:,.0f}")
    c2.metric("Total Liabilities", f"₹{total_liabilities:,.0f}")
    c3.metric("Net Worth", f"₹{net_worth:,.0f}")

    history = get_networth_history(account["id"])
    if not history.empty:
        history["amount"] = pd.to_numeric(history["amount"], errors="coerce").fillna(0)
        pivot = history.pivot_table(
            index="month", columns="section", values="amount", aggfunc="sum", fill_value=0
        ).reset_index()
        if "Asset" not in pivot:
            pivot["Asset"] = 0.0
        if "Liability" not in pivot:
            pivot["Liability"] = 0.0
        pivot["Net Worth"] = pivot["Asset"] - pivot["Liability"]
        pivot["Month Date"] = pd.to_datetime(pivot["month"] + "-01") + pd.offsets.MonthEnd(0)
        pivot = pivot.sort_values("Month Date").reset_index(drop=True)
        pivot["Reporting Date"] = pivot["Month Date"].dt.strftime("%d-%m-%Y")

        st.markdown("## 📊 Monthly Net Worth Analysis")
        analysis_cols = st.columns(2)
        month_dates = pivot["Month Date"].dt.date.tolist()
        from_date = analysis_cols[0].selectbox(
            "From month-end", options=month_dates, index=0,
            format_func=lambda value: value.strftime("%d-%m-%Y"), key="nw_analysis_from_month"
        )
        to_date = analysis_cols[1].selectbox(
            "To month-end", options=month_dates, index=len(month_dates)-1,
            format_func=lambda value: value.strftime("%d-%m-%Y"), key="nw_analysis_to_month"
        )
        if from_date > to_date:
            st.warning("From date must be earlier than or equal to To date.")
            filtered = pivot.iloc[0:0].copy()
        else:
            filtered = pivot[pivot["Month Date"].dt.date.between(from_date, to_date)].copy()

        if filtered.empty:
            st.info("No monthly snapshots are available in this date range.")
        else:
            latest_row = filtered.iloc[-1]
            previous_row = filtered.iloc[-2] if len(filtered) > 1 else None
            delta = (latest_row["Net Worth"] - previous_row["Net Worth"]) if previous_row is not None else None
            metric_cols = st.columns(3)
            metric_cols[0].metric("Latest Assets", f"₹{latest_row['Asset']:,.0f}")
            metric_cols[1].metric("Latest Liabilities", f"₹{latest_row['Liability']:,.0f}")
            metric_cols[2].metric(
                "Latest Net Worth", f"₹{latest_row['Net Worth']:,.0f}",
                delta=f"₹{delta:,.0f} vs previous recorded month" if delta is not None else None
            )

            try:
                import plotly.express as px
                import plotly.graph_objects as go

                monthly_fig = go.Figure()
                monthly_fig.add_trace(go.Scatter(
                    x=filtered["Month Date"], y=filtered["Net Worth"], mode="lines+markers",
                    name="Net Worth", line={"width": 3}, fill="tozeroy",
                    hovertemplate="%{x|%d-%m-%Y}<br>Net Worth: ₹%{y:,.0f}<extra></extra>"
                ))
                monthly_fig.update_layout(
                    title="Monthly Net Worth Growth", xaxis_title="Month-end date",
                    yaxis_title="Net Worth (₹)", hovermode="x unified",
                    transition={"duration": 700}, template="plotly_white"
                )
                st.plotly_chart(monthly_fig, use_container_width=True)

                components = filtered.melt(
                    id_vars=["Month Date"], value_vars=["Asset", "Liability", "Net Worth"],
                    var_name="Category", value_name="Amount"
                )
                component_fig = px.bar(
                    components, x="Month Date", y="Amount", color="Category", barmode="group",
                    title="Monthly Assets vs Liabilities vs Net Worth",
                    labels={"Month Date": "Month end", "Amount": "Amount (₹)"},
                    text_auto=".2s"
                )
                component_fig.update_layout(template="plotly_white", hovermode="x unified")
                st.plotly_chart(component_fig, use_container_width=True)

                st.markdown("## 🗓️ Yearly Net Worth Comparison")
                # Compare the last available monthly snapshot in each year (not averages).
                yearly = (pivot.assign(Year=pivot["Month Date"].dt.year)
                          .sort_values("Month Date")
                          .groupby("Year", as_index=False).tail(1)
                          .sort_values("Year")
                          .reset_index(drop=True))
                yearly["YoY Change"] = yearly["Net Worth"].diff()
                yearly["YoY Change %"] = yearly["Net Worth"].pct_change() * 100
                yearly_chart = px.bar(
                    yearly, x="Year", y="Net Worth", text_auto=".2s",
                    title="Year-end / Latest Available Net Worth by Year",
                    labels={"Net Worth": "Net Worth (₹)"},
                    hover_data={"Asset": ":,.0f", "Liability": ":,.0f", "YoY Change": ":,.0f", "YoY Change %": ":.2f"}
                )
                yearly_chart.update_layout(template="plotly_white", transition={"duration": 700})
                st.plotly_chart(yearly_chart, use_container_width=True)
                yearly_display = yearly[["Year", "Reporting Date", "Asset", "Liability", "Net Worth", "YoY Change", "YoY Change %"]].copy()
                yearly_display = yearly_display.rename(columns={
                    "Asset": "Total Assets (₹)", "Liability": "Total Liabilities (₹)",
                    "Net Worth": "Net Worth (₹)", "YoY Change": "Change vs Previous Year (₹)",
                    "YoY Change %": "Change vs Previous Year (%)"
                })
                st.dataframe(yearly_display, use_container_width=True, hide_index=True)

                st.markdown("### 🧩 Latest Asset Allocation")
                latest_month_key = latest_row["month"]
                latest_items = history[(history["month"] == latest_month_key) &
                                       (history["section"] == "Asset")].copy()
                latest_items = latest_items[latest_items["amount"] > 0]
                if not latest_items.empty:
                    item_totals = latest_items.groupby("item_name", as_index=False)["amount"].sum()
                    allocation_fig = px.pie(
                        item_totals, names="item_name", values="amount", hole=0.48,
                        title=f"Asset Allocation — {latest_row['Reporting Date']}",
                    )
                    allocation_fig.update_traces(textposition="inside", textinfo="percent+label")
                    allocation_fig.update_layout(template="plotly_white")
                    st.plotly_chart(allocation_fig, use_container_width=True)
                else:
                    st.info("No positive asset values were recorded for the latest month.")
            except ImportError:
                st.warning("Install Plotly to enable interactive charts: add `plotly` to requirements.txt.")

            display_pivot = filtered[["Reporting Date", "month", "Asset", "Liability", "Net Worth"]].copy()
            display_pivot = display_pivot.rename(columns={
                "month": "Month", "Asset": "Total Assets (₹)",
                "Liability": "Total Liabilities (₹)", "Net Worth": "Net Worth (₹)"
            })
            st.markdown("### 📋 Monthly Snapshot History")
            st.dataframe(display_pivot, use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Download net worth history CSV",
                display_pivot.to_csv(index=False).encode("utf-8-sig"),
                "net_worth_history.csv", "text/csv"
            )
    else:
        st.info("No net-worth history found yet. Save your first month-end snapshot to unlock monthly trends and yearly comparisons.")

else:
    chat_id = int(selected_page.split(":", 1)[1])
    chat = next((c for c in chats if c["id"] == chat_id), None)
    if chat is None:
        st.error("This chat could not be found.")
    else:
        st.title(f"💬 {chat['title']}")
        st.caption("Your private finance workspace. Chat history is saved in your local database.")
        for msg in get_chat_messages(account["id"], chat_id):
            with st.chat_message(msg["role"]):
                st.markdown(msg["message"])

        prompt = st.chat_input("Ask about your expenses or net worth...")
        if prompt:
            add_chat_message(account["id"], chat_id, "user", prompt)
            lower_prompt = prompt.lower()
            expenses = get_expenses(account["id"])
            nw_hist = get_networth_history(account["id"])
            if any(word in lower_prompt for word in ["expense", "spend", "spent", "need", "want"]):
                if expenses.empty:
                    answer = "You have not recorded any expenses yet. Open Expenses → Add Daily Expense to get started."
                else:
                    total = expenses["Amount"].sum()
                    need_total = expenses.loc[expenses["Type"] == "Need", "Amount"].sum()
                    want_total = expenses.loc[expenses["Type"] == "Want", "Amount"].sum()
                    answer = (
                        f"Based on your saved expense entries, your recorded total is **₹{total:,.2f}**. "
                        f"Needs: **₹{need_total:,.2f}**; Wants: **₹{want_total:,.2f}**. "
                        "You can view daily, weekly and monthly charts in the Expenses dashboard."
                    )
            elif any(word in lower_prompt for word in ["net worth", "asset", "liabilit"]):
                if nw_hist.empty:
                    answer = "No monthly net-worth snapshot is saved yet. Open Net Worth and enter your assets and liabilities for a month."
                else:
                    latest_month = nw_hist["month"].max()
                    snap = nw_hist[nw_hist["month"] == latest_month]
                    assets = snap.loc[snap["section"] == "Asset", "amount"].sum()
                    liabilities = snap.loc[snap["section"] == "Liability", "amount"].sum()
                    answer = (
                        f"Your latest saved snapshot is **{latest_month}**. "
                        f"Assets: **₹{assets:,.2f}**; liabilities: **₹{liabilities:,.2f}**; "
                        f"net worth: **₹{assets-liabilities:,.2f}**."
                    )
            else:
                answer = (
                    "I can summarize information already recorded in this app. Try asking "
                    "about your total expenses, Needs vs Wants, assets, liabilities or latest net worth. "
                    "This chat currently uses built-in summaries; it is not connected to an external AI model."
                )
            add_chat_message(account["id"], chat_id, "assistant", answer)
            if len(get_chat_messages(account["id"], chat_id)) == 2:
                title = prompt.strip().replace("\n", " ")[:35] or "New Chat"
                rename_chat(chat_id, account["id"], title)
                st.session_state.sidebar_navigation = f"💬 {title} · #{chat_id}"
            st.rerun()

st.caption(
    "Data is stored in a local SQLite database on the server running this app. "
    "For public deployment, use HTTPS, secure backups and a managed database."
)
