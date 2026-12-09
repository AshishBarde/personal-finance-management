"""Expense Management System: multi-user daily expense tracker.

Install:
    pip install streamlit pandas numpy matplotlib seaborn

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
    add_tab, dashboard_tab, history_tab = st.tabs(
        ["➕ Add Daily Expense", "📈 Dashboard", "📋 My Expenses"]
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
            selected_range = st.date_input(
                "Filter date range", value=(first_day, last_day),
                min_value=first_day, max_value=last_day,
                format="YYYY-MM-DD", key="filter_range"
            )
            if isinstance(selected_range, tuple) and len(selected_range) == 2:
                start_day, end_day = selected_range
            else:
                start_day = end_day = selected_range
            df = records[records["Date"].dt.date.between(start_day, end_day)].copy()
            if df.empty:
                st.warning("No transactions in this date range.")
            else:
                total = df["Amount"].sum()
                needs = df.loc[df["Type"] == "Need", "Amount"].sum()
                wants = df.loc[df["Type"] == "Want", "Amount"].sum()
                avg = total / df["Day"].nunique()
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Total expenses", f"₹{total:,.2f}")
                m2.metric("Needs", f"₹{needs:,.2f}")
                m3.metric("Wants", f"₹{wants:,.2f}")
                m4.metric("Average / active day", f"₹{avg:,.2f}")

                daily = df.groupby("Day", as_index=False)["Amount"].sum().sort_values("Day")
                weekly = df.groupby("Week Start", as_index=False)["Amount"].sum().sort_values("Week Start")
                monthly = df.groupby("Month", as_index=False)["Amount"].sum().sort_values("Month")
                for title, data, label in [
                    ("Daily expenses", daily, "Day"),
                    ("Weekly expenses", weekly, "Week Start"),
                    ("Monthly expenses", monthly, "Month")
                ]:
                    st.markdown(f"### {title}")
                    fig, ax = plt.subplots(figsize=(10, 3.5))
                    sns.barplot(data=data, x=label, y="Amount", ax=ax)
                    ax.set_ylabel("Amount (₹)")
                    ax.tick_params(axis="x", rotation=45)
                    fig.tight_layout()
                    st.pyplot(fig, use_container_width=True)
                    plt.close(fig)
                    st.dataframe(data, use_container_width=True, hide_index=True)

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
    st.title("📈 Net Worth & Financial Health Dashboard")
    st.caption("Track what you own, what you owe, and how your financial position changes over time.")

    # A saved notification is retained across reruns so users do not miss confirmation.
    if st.session_state.pop("networth_saved_message", None):
        st.success(st.session_state.get("networth_saved_message_text", "Net-worth data saved successfully."), icon="✅")

    month_value = st.date_input(
        "Select reporting month", value=date.today().replace(day=1),
        format="YYYY-MM-DD", key="networth_month"
    )
    month_key = month_value.strftime("%Y-%m")
    existing = get_networth_month(account["id"], month_key)
    st.info("Enter the value of each asset and outstanding liability as at the selected month. Leave items at ₹0 if not applicable.")

    with st.form(f"networth_form_{month_key}"):
        asset_values, liability_values = {}, {}
        st.markdown("## 🟢 Assets — What you own")
        for group, items in ASSET_GROUPS.items():
            st.markdown(f"### {group}")
            cols = st.columns(2)
            for idx, item in enumerate(items):
                with cols[idx % 2]:
                    asset_values[item] = st.number_input(
                        item, min_value=0.0, value=float(existing.get(("Asset", item), 0.0)),
                        step=1000.0, format="%.2f", key=f"nw_asset_{month_key}_{item}"
                    )
        st.markdown("## 🔴 Liabilities — What you owe")
        for group, items in LIABILITY_GROUPS.items():
            st.markdown(f"### {group}")
            cols = st.columns(2)
            for idx, item in enumerate(items):
                with cols[idx % 2]:
                    liability_values[item] = st.number_input(
                        item, min_value=0.0, value=float(existing.get(("Liability", item), 0.0)),
                        step=1000.0, format="%.2f", key=f"nw_liability_{month_key}_{item}"
                    )
        save_networth = st.form_submit_button("💾 Save monthly net worth", type="primary", use_container_width=True)

    if save_networth:
        values = [("Asset", item, amount) for item, amount in asset_values.items()]
        values += [("Liability", item, amount) for item, amount in liability_values.items()]
        save_networth_month(account["id"], month_key, values)
        st.session_state["networth_saved_message"] = True
        st.session_state["networth_saved_message_text"] = f"Net-worth data for {month_key} has been saved successfully."
        st.toast(f"✅ Net-worth data saved for {month_key}", icon="💾")
        st.success(f"✅ Net-worth data for {month_key} saved successfully.")

    # Current month summary
    current_values = get_networth_month(account["id"], month_key)
    total_assets = sum(v for (section, _), v in current_values.items() if section == "Asset")
    total_liabilities = sum(v for (section, _), v in current_values.items() if section == "Liability")
    net_worth = total_assets - total_liabilities
    st.markdown("## 📌 Selected Month Snapshot")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Assets", f"₹{total_assets:,.0f}")
    c2.metric("Total Liabilities", f"₹{total_liabilities:,.0f}")
    c3.metric("Net Worth", f"₹{net_worth:,.0f}")
    c4.metric("Assets / Liabilities", f"{(total_assets / total_liabilities):.2f}x" if total_liabilities else "N/A")

    history = get_networth_history(account["id"])
    if history.empty:
        st.info("No net-worth history is available yet. Save your first monthly snapshot to unlock charts and trends.")
    else:
        history["amount"] = pd.to_numeric(history["amount"], errors="coerce").fillna(0)
        pivot = history.pivot_table(index="month", columns="section", values="amount", aggfunc="sum", fill_value=0).reset_index()
        for column in ["Asset", "Liability"]:
            if column not in pivot.columns:
                pivot[column] = 0.0
        pivot["Month Date"] = pd.to_datetime(pivot["month"] + "-01", errors="coerce")
        pivot = pivot.sort_values("Month Date").reset_index(drop=True)
        pivot["Net Worth"] = pivot["Asset"] - pivot["Liability"]
        pivot["Liability Reduction"] = pivot["Liability"].shift(1) - pivot["Liability"]
        pivot["Liability Reduction %"] = pivot["Liability Reduction"] / pivot["Liability"].shift(1).replace(0, np.nan) * 100
        pivot["Asset Change"] = pivot["Asset"].diff()
        pivot["Net Worth Change"] = pivot["Net Worth"].diff()

        st.markdown("## 🔎 Interactive Visualization Filters")
        min_date = pivot["Month Date"].min().date()
        max_date = pivot["Month Date"].max().date()
        f1, f2, f3 = st.columns([1, 1, 1])
        with f1:
            from_date = st.date_input("From date", value=min_date, min_value=min_date, max_value=max_date, key="nw_from_date")
        with f2:
            to_date = st.date_input("To date", value=max_date, min_value=min_date, max_value=max_date, key="nw_to_date")
        with f3:
            view_mode = st.selectbox("Chart grouping", ["Monthly", "Quarterly", "Yearly"], index=0, key="nw_view_mode")

        if from_date > to_date:
            st.error("From Date cannot be later than To Date. Please correct the date range.")
            filtered = pivot.iloc[0:0].copy()
        else:
            filtered = pivot[pivot["Month Date"].dt.date.between(from_date, to_date)].copy()

        if filtered.empty:
            st.warning("No saved net-worth snapshots are available in this date range. Select a wider date range.")
        else:
            if view_mode == "Monthly":
                chart_data = filtered.copy()
                chart_data["Period"] = chart_data["Month Date"].dt.strftime("%b %Y")
            elif view_mode == "Quarterly":
                temp = filtered.copy()
                temp["Period"] = temp["Month Date"].dt.to_period("Q").astype(str)
                chart_data = temp.groupby("Period", as_index=False).agg({"Asset":"last", "Liability":"last", "Net Worth":"last", "Liability Reduction":"sum", "Asset Change":"sum"})
            else:
                temp = filtered.copy()
                temp["Period"] = temp["Month Date"].dt.year.astype(str)
                chart_data = temp.groupby("Period", as_index=False).agg({"Asset":"last", "Liability":"last", "Net Worth":"last", "Liability Reduction":"sum", "Asset Change":"sum"})

            first, last = filtered.iloc[0], filtered.iloc[-1]
            liability_change = float(first["Liability"] - last["Liability"]) if len(filtered) > 1 else 0.0
            asset_change = float(last["Asset"] - first["Asset"]) if len(filtered) > 1 else 0.0
            debt_pct = (liability_change / first["Liability"] * 100) if first["Liability"] else 0.0
            growth_pct = (asset_change / first["Asset"] * 100) if first["Asset"] else 0.0
            st.markdown("## 📊 Financial Progress for Selected Period")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Asset value change", f"₹{asset_change:,.0f}", f"{growth_pct:+.1f}%")
            k2.metric("Liability reduction", f"₹{liability_change:,.0f}", f"{debt_pct:+.1f}%")
            k3.metric("Opening net worth", f"₹{float(first['Net Worth']):,.0f}")
            k4.metric("Latest net worth", f"₹{float(last['Net Worth']):,.0f}", f"₹{float(last['Net Worth']-first['Net Worth']):+,.0f}")

            # Coloured grouped bar chart: values are snapshots at each selected period.
            st.markdown("### 1. Assets vs Liabilities — Bar Chart")
            fig, ax = plt.subplots(figsize=(12, 4.5))
            x = np.arange(len(chart_data)); width = 0.36
            ax.bar(x - width/2, chart_data["Asset"], width, label="Assets", color="#16A34A")
            ax.bar(x + width/2, chart_data["Liability"], width, label="Liabilities", color="#DC2626")
            ax.set_xticks(x); ax.set_xticklabels(chart_data["Period"], rotation=35, ha="right")
            ax.set_ylabel("Value (₹)"); ax.set_title("Asset and liability comparison")
            ax.legend(); ax.grid(axis="y", alpha=.2); fig.tight_layout()
            st.pyplot(fig, use_container_width=True); plt.close(fig)

            # Line chart for net worth, assets and liabilities.
            st.markdown("### 2. Net Worth & Wealth Trend — Line Chart")
            fig, ax = plt.subplots(figsize=(12, 4.5))
            ax.plot(chart_data["Period"], chart_data["Asset"], marker="o", linewidth=2.3, label="Assets", color="#16A34A")
            ax.plot(chart_data["Period"], chart_data["Liability"], marker="o", linewidth=2.3, label="Liabilities", color="#DC2626")
            ax.plot(chart_data["Period"], chart_data["Net Worth"], marker="o", linewidth=2.5, label="Net Worth", color="#2563EB")
            ax.set_ylabel("Value (₹)"); ax.set_xlabel("Period"); ax.legend(); ax.grid(alpha=.2)
            ax.tick_params(axis="x", rotation=35); fig.tight_layout()
            st.pyplot(fig, use_container_width=True); plt.close(fig)

            # Liability reduction chart uses actual sequential saved snapshots.
            st.markdown("### 3. Liability Reduction — Month-on-Month")
            reduction_data = filtered.dropna(subset=["Liability Reduction"]).copy()
            if reduction_data.empty:
                st.info("Save at least two different monthly snapshots to calculate liability reduction.")
            else:
                reduction_data["Period"] = reduction_data["Month Date"].dt.strftime("%b %Y")
                colors = ["#16A34A" if v >= 0 else "#DC2626" for v in reduction_data["Liability Reduction"]]
                fig, ax = plt.subplots(figsize=(12, 3.8))
                ax.bar(reduction_data["Period"], reduction_data["Liability Reduction"], color=colors)
                ax.axhline(0, color="#475569", linewidth=1)
                ax.set_ylabel("Reduction (₹)"); ax.set_title("Green = debt reduced | Red = debt increased")
                ax.tick_params(axis="x", rotation=35); ax.grid(axis="y", alpha=.2); fig.tight_layout()
                st.pyplot(fig, use_container_width=True); plt.close(fig)

            # Latest snapshot composition pies use the selected end month values.
            st.markdown("### 4. Asset & Liability Composition — Pie Charts")
            latest_month = filtered.iloc[-1]["month"]
            composition = get_networth_month(account["id"], latest_month)
            asset_parts = [(name, value) for (section, name), value in composition.items() if section == "Asset" and value > 0]
            liability_parts = [(name, value) for (section, name), value in composition.items() if section == "Liability" and value > 0]
            p1, p2 = st.columns(2)
            with p1:
                st.caption(f"Asset allocation — {latest_month}")
                if asset_parts:
                    fig, ax = plt.subplots(figsize=(6, 4.5))
                    labels, vals = zip(*asset_parts)
                    ax.pie(vals, labels=labels, autopct="%1.1f%%", startangle=90, pctdistance=.75)
                    ax.axis("equal"); fig.tight_layout(); st.pyplot(fig, use_container_width=True); plt.close(fig)
                else: st.info("No positive asset values in this snapshot.")
            with p2:
                st.caption(f"Liability breakdown — {latest_month}")
                if liability_parts:
                    fig, ax = plt.subplots(figsize=(6, 4.5))
                    labels, vals = zip(*liability_parts)
                    ax.pie(vals, labels=labels, autopct="%1.1f%%", startangle=90, pctdistance=.75)
                    ax.axis("equal"); fig.tight_layout(); st.pyplot(fig, use_container_width=True); plt.close(fig)
                else: st.info("No positive liability values in this snapshot.")

            st.markdown("### 5. Detailed Period Data")
            detail = filtered[["month", "Asset", "Liability", "Net Worth", "Liability Reduction", "Liability Reduction %"]].copy()
            detail = detail.rename(columns={"month":"Month", "Asset":"Assets (₹)", "Liability":"Liabilities (₹)", "Net Worth":"Net Worth (₹)", "Liability Reduction":"Debt Reduced (₹)", "Liability Reduction %":"Debt Reduction (%)"})
            st.dataframe(detail, use_container_width=True, hide_index=True)

            # Annual summary remains available regardless of the selected chart grouping.
            annual_rows = []
            for year, year_data in pivot.groupby(pivot["Month Date"].dt.year, sort=True):
                year_data = year_data.sort_values("Month Date")
                opening, closing = year_data.iloc[0], year_data.iloc[-1]
                reduction = float(opening["Liability"] - closing["Liability"])
                annual_rows.append({"Year": int(year), "First Snapshot": opening["month"], "Last Snapshot": closing["month"], "Opening Assets (₹)": float(opening["Asset"]), "Closing Assets (₹)": float(closing["Asset"]), "Opening Liabilities (₹)": float(opening["Liability"]), "Closing Liabilities (₹)": float(closing["Liability"]), "Liability Reduction (₹)": reduction, "Liability Reduction (%)": reduction / float(opening["Liability"]) * 100 if opening["Liability"] else np.nan, "Closing Net Worth (₹)": float(closing["Net Worth"])})
            annual = pd.DataFrame(annual_rows)
            st.markdown("### 6. Yearly Financial Summary")
            st.dataframe(annual, use_container_width=True, hide_index=True)
            st.download_button("⬇️ Download filtered net-worth CSV", filtered.drop(columns=["Month Date"]).to_csv(index=False).encode("utf-8-sig"), "net_worth_filtered.csv", "text/csv")
            st.download_button("⬇️ Download yearly summary CSV", annual.to_csv(index=False).encode("utf-8-sig"), "yearly_net_worth_summary.csv", "text/csv")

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
