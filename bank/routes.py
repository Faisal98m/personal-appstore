import csv
import hashlib
import io
import math
import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    stream_with_context,
    url_for,
)


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "bank_audit.db"

bank_bp = Blueprint(
    "bank",
    __name__,
    static_folder="static",
    static_url_path="/static",
    template_folder="templates",
)


CATEGORY_KEYWORDS = {
    "income": ["SALARY", "MIRACL", "BEST CONNECT", "UMBRELLA", "WAGES"],
    "savings": ["ROUND UP"],
    "fuel": ["PETROL", "ESSO", "BP ", "SHELL", "MOTO ", "SERVICE ST"],
    "parking & fines": ["RINGGO", "PARKING", "PCN"],
    "groceries": [
        "TESCO",
        "LIDL",
        "ASDA",
        "ALDI",
        "SAINSBURY",
        "CO-OP",
        "SUPERMARKET",
        "FISH KING",
        "KURDISTAN",
        "DUNYA",
        "AKASH",
        "CAPE BAKERY",
    ],
    "takeaway": ["PIZZA", "PIRI", "BAGUETTE", "CASPIAN", "PEPES", "KFC", "MCDONALDS", "NANDO"],
    "cafes": ["LAVAZZA", "COFFEE", "COSTA", "STARBUCK", "NYX*", "CAFE", "BAKERY", "GREGGS"],
    "sport & gym": ["GYM", "HADLEY STADIUM", "TIPTON SPORTS", "PLAYTOMIC", "GOALS"],
    "entertainment": ["ODEON", "VUE", "CINEMA", "BOWLING", "TENPIN"],
    "subscriptions": [
        "APPLE.COM",
        "GOOGLE ONE",
        "OBSIDIAN",
        "ADOBE",
        "NETFLIX",
        "SPOTIFY",
        "MICROSOFT",
        "CODEIUM",
        "WINDSURF",
    ],
    "car & insurance": ["DVLA", "RAC", "ADMIRAL"],
    "council tax & bills": ["SANDWELL", "MBCCTAX", "MBC", "COUNCIL"],
    "utilities": ["OVO", "HYPEROPTIC", "ENERGY", "BROADBAND"],
}

CATEGORY_OPTIONS = [
    "income",
    "savings",
    "fuel",
    "parking & fines",
    "groceries",
    "takeaway",
    "cafes",
    "sport & gym",
    "entertainment",
    "subscriptions",
    "car & insurance",
    "council tax & bills",
    "utilities",
    "direct debits",
    "transfers",
    "other",
]

NATIONWIDE_HEADERS = {
    "Date",
    "Type",
    "Description",
    "Value",
    "Balance",
    "Account Name",
    "Account Number",
}
STARLING_HEADERS = {
    "Date",
    "Counter Party",
    "Reference",
    "Type",
    "Amount (GBP)",
    "Balance (GBP)",
    "Spending Category",
    "Notes",
}


def get_db():
    if "bank_db" not in g:
        g.bank_db = sqlite3.connect(DATABASE_PATH)
        g.bank_db.row_factory = sqlite3.Row
    return g.bank_db


@bank_bp.teardown_app_request
def close_db(_error):
    db = g.pop("bank_db", None)
    if db is not None:
        db.close()


def init_db():
    connection = sqlite3.connect(DATABASE_PATH)
    cursor = connection.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY,
            date TEXT NOT NULL,
            description TEXT NOT NULL,
            type TEXT,
            value REAL NOT NULL,
            account TEXT NOT NULL,
            auto_category TEXT,
            user_category TEXT,
            user_note TEXT,
            hash TEXT UNIQUE NOT NULL
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS monthly_summaries (
            month TEXT PRIMARY KEY,
            total_in REAL NOT NULL,
            total_out REAL NOT NULL,
            net REAL NOT NULL,
            transaction_count INTEGER NOT NULL
        )
        """
    )
    connection.commit()
    refresh_monthly_summaries(connection)
    connection.close()


def refresh_monthly_summaries(connection):
    cursor = connection.cursor()
    cursor.execute("DELETE FROM monthly_summaries")
    cursor.execute(
        """
        INSERT INTO monthly_summaries (month, total_in, total_out, net, transaction_count)
        SELECT
            substr(date, 1, 7) AS month,
            ROUND(COALESCE(SUM(CASE WHEN value > 0 THEN value ELSE 0 END), 0), 2) AS total_in,
            ROUND(COALESCE(SUM(CASE WHEN value < 0 THEN ABS(value) ELSE 0 END), 0), 2) AS total_out,
            ROUND(COALESCE(SUM(value), 0), 2) AS net,
            COUNT(*) AS transaction_count
        FROM transactions
        GROUP BY substr(date, 1, 7)
        ORDER BY month
        """
    )
    connection.commit()


def detect_bank_format(fieldnames):
    headers = {header.strip() for header in fieldnames if header and header.strip()}
    if NATIONWIDE_HEADERS.issubset(headers):
        return "Nationwide"
    if STARLING_HEADERS.issubset(headers):
        return "Starling"
    raise ValueError(
        "Unsupported CSV format. Expected Nationwide or Starling headers, "
        f"received: {', '.join(sorted(headers)) or 'none'}."
    )


def parse_transaction_date(raw_date, bank_name):
    try:
        if bank_name == "Nationwide":
            parsed = datetime.strptime(raw_date.strip(), "%d-%b-%y")
        elif bank_name == "Starling":
            parsed = datetime.strptime(raw_date.strip(), "%d/%m/%Y")
        else:
            raise ValueError(f"Unknown bank format: {bank_name}")
        return parsed.strftime("%Y-%m-%d")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Failed to parse date '{raw_date}' for {bank_name}: {exc}") from exc


def safe_float(raw_value):
    try:
        cleaned = str(raw_value).replace(",", "").strip()
        cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
        if not cleaned or cleaned in {"-", ".", "-."}:
            raise ValueError("blank amount")
        return round(float(cleaned), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value '{raw_value}'") from exc


def build_transaction_hash(date_value, description, amount, account):
    payload = f"{date_value}{description}{amount}{account}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def auto_categorize(description, transaction_type, initial_category=None):
    description_upper = (description or "").upper()
    transaction_type_upper = (transaction_type or "").upper().strip()
    fallback_category = (initial_category or "").strip().lower() or "other"

    for category, keywords in CATEGORY_KEYWORDS.items():
        for keyword in keywords:
            if keyword in description_upper:
                return category

    if transaction_type_upper in {"D/D", "DIRECT DEBIT"}:
        return "direct debits"
    if transaction_type_upper in {"DPC", "TFR", "S/O", "FASTER PAYMENT"}:
        return "transfers"
    if fallback_category in CATEGORY_OPTIONS:
        return fallback_category
    return "other"


def normalize_merchant(description):
    primary = re.split(r"\s+[-]\s+", description or "", maxsplit=1)[0]
    cleaned = re.sub(r"[^A-Z0-9 ]+", " ", primary.upper())
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_csv_file(file_storage):
    if not file_storage or not file_storage.filename:
        raise ValueError("Missing uploaded file.")

    try:
        raw_text = file_storage.stream.read().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Could not decode {file_storage.filename} as UTF-8 CSV.") from exc

    file_storage.stream.seek(0)
    csv_buffer = io.StringIO(raw_text)
    reader = csv.DictReader(csv_buffer)

    if not reader.fieldnames:
        raise ValueError(f"{file_storage.filename} does not contain a header row.")

    bank_name = detect_bank_format(reader.fieldnames)
    transactions = []

    for row_number, row in enumerate(reader, start=2):
        try:
            if bank_name == "Nationwide":
                date_value = parse_transaction_date(row.get("Date", ""), bank_name)
                description = (row.get("Description") or "").strip()
                transaction_type = (row.get("Type") or "").strip()
                amount = safe_float(row.get("Value"))
                account = (row.get("Account Name") or "Nationwide").strip() or "Nationwide"
                initial_category = None
            else:
                date_value = parse_transaction_date(row.get("Date", ""), bank_name)
                counter_party = (row.get("Counter Party") or "").strip()
                reference = (row.get("Reference") or "").strip()
                description = " - ".join(part for part in [counter_party, reference] if part) or "Starling transaction"
                transaction_type = (row.get("Type") or "").strip()
                amount = safe_float(row.get("Amount (GBP)"))
                account = "Starling"
                initial_category = (row.get("Spending Category") or "").strip().lower()

            if not description:
                raise ValueError("description is blank")

            auto_category = auto_categorize(description, transaction_type, initial_category)
            tx_hash = build_transaction_hash(date_value, description, amount, account)

            transactions.append(
                {
                    "date": date_value,
                    "description": description,
                    "type": transaction_type,
                    "value": amount,
                    "account": account,
                    "auto_category": auto_category,
                    "hash": tx_hash,
                }
            )
        except ValueError as exc:
            raise ValueError(f"{file_storage.filename}, row {row_number}: {exc}") from exc

    return bank_name, transactions


def insert_transactions(connection, transactions):
    before_changes = connection.total_changes
    connection.executemany(
        """
        INSERT OR IGNORE INTO transactions (
            date, description, type, value, account, auto_category, user_category, user_note, hash
        ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?)
        """,
        [
            (
                tx["date"],
                tx["description"],
                tx["type"],
                tx["value"],
                tx["account"],
                tx["auto_category"],
                tx["hash"],
            )
            for tx in transactions
        ],
    )
    connection.commit()
    return connection.total_changes - before_changes


def fetch_summary_payload(connection):
    cursor = connection.cursor()
    cursor.execute(
        """
        SELECT
            ROUND(COALESCE(SUM(CASE WHEN value > 0 THEN value ELSE 0 END), 0), 2) AS total_in,
            ROUND(COALESCE(SUM(CASE WHEN value < 0 THEN ABS(value) ELSE 0 END), 0), 2) AS total_out,
            ROUND(COALESCE(SUM(value), 0), 2) AS net,
            COUNT(*) AS transaction_count
        FROM transactions
        """
    )
    totals = cursor.fetchone()

    cursor.execute("SELECT DISTINCT account FROM transactions ORDER BY account")
    accounts = [row["account"] for row in cursor.fetchall()]

    cursor.execute("SELECT month, total_in, total_out, net FROM monthly_summaries ORDER BY month")
    monthly = [
        {"month": row["month"], "in": row["total_in"], "out": row["total_out"], "net": row["net"]}
        for row in cursor.fetchall()
    ]

    cursor.execute(
        """
        SELECT
            COALESCE(NULLIF(user_category, ''), auto_category, 'other') AS category,
            ROUND(SUM(CASE WHEN value < 0 THEN ABS(value) ELSE 0 END), 2) AS total
        FROM transactions
        GROUP BY category
        HAVING total > 0
        ORDER BY total DESC
        """
    )
    categories = [dict(row) for row in cursor.fetchall()]

    cursor.execute(
        """
        SELECT
            description,
            ROUND(ABS(value), 2) AS amount,
            COUNT(*) AS count,
            ROUND(SUM(ABS(value)), 2) AS total
        FROM transactions
        WHERE value < 0
        GROUP BY description, ROUND(ABS(value), 2)
        HAVING COUNT(*) >= 3
        ORDER BY count DESC, total DESC, description ASC
        LIMIT 20
        """
    )
    recurring = [dict(row) for row in cursor.fetchall()]

    cursor.execute(
        """
        SELECT date, ROUND(SUM(value), 2) AS daily_net
        FROM transactions
        GROUP BY date
        ORDER BY date
        """
    )
    running_total = 0.0
    cumulative = []
    for row in cursor.fetchall():
        running_total = round(running_total + row["daily_net"], 2)
        cumulative.append({"date": row["date"], "total": running_total})

    cursor.execute(
        """
        SELECT month, total_in
        FROM monthly_summaries
        WHERE total_in > 0
        ORDER BY total_in ASC, month ASC
        LIMIT 1
        """
    )
    lowest_income_row = cursor.fetchone()

    cursor.execute(
        """
        SELECT month, total_out
        FROM monthly_summaries
        ORDER BY total_out DESC, month ASC
        LIMIT 1
        """
    )
    highest_spend_row = cursor.fetchone()

    cursor.execute("SELECT description, account FROM transactions")
    merchant_accounts = defaultdict(set)
    for row in cursor.fetchall():
        merchant = normalize_merchant(row["description"])
        if merchant:
            merchant_accounts[merchant].add(row["account"])

    duplicate_flags = [
        {"merchant": merchant.title(), "accounts": sorted(accounts_for_merchant)}
        for merchant, accounts_for_merchant in merchant_accounts.items()
        if len(accounts_for_merchant) > 1
    ]
    duplicate_flags.sort(key=lambda item: item["merchant"])

    return {
        "total_in": totals["total_in"],
        "total_out": totals["total_out"],
        "net": totals["net"],
        "transaction_count": totals["transaction_count"],
        "accounts": accounts,
        "monthly": monthly,
        "categories": categories,
        "recurring": recurring,
        "cumulative": cumulative,
        "insights": {
            "lowest_income_month": (
                {"month": lowest_income_row["month"], "total_in": lowest_income_row["total_in"]}
                if lowest_income_row
                else None
            ),
            "highest_spend_month": (
                {"month": highest_spend_row["month"], "total_out": highest_spend_row["total_out"]}
                if highest_spend_row
                else None
            ),
            "cross_account_duplicates": duplicate_flags[:20],
        },
    }


@bank_bp.route("/")
def index():
    return render_template("bank/index.html")


@bank_bp.route("/upload", methods=["POST"])
def upload():
    uploaded_files = request.files.getlist("files")
    if not uploaded_files or all(not file.filename for file in uploaded_files):
        flash("Please choose at least one CSV file to upload.", "error")
        return redirect(url_for("bank.index"))

    connection = get_db()
    parsed_total = 0
    inserted_total = 0
    errors = []

    for file_storage in uploaded_files:
        if not file_storage.filename:
            continue
        try:
            _bank_name, transactions = parse_csv_file(file_storage)
            parsed_total += len(transactions)
            inserted_total += insert_transactions(connection, transactions)
        except ValueError as exc:
            errors.append(str(exc))

    refresh_monthly_summaries(connection)

    if errors and inserted_total == 0:
        flash("Upload failed: " + " | ".join(errors), "error")
        return redirect(url_for("bank.index"))

    duplicate_total = max(parsed_total - inserted_total, 0)
    if inserted_total:
        flash(f"Imported {inserted_total} transaction(s). Ignored {duplicate_total} duplicate(s).", "success")
    if errors:
        flash("Some files were skipped: " + " | ".join(errors), "warning")

    return redirect(url_for("bank.dashboard"))


@bank_bp.route("/dashboard")
def dashboard():
    return render_template("bank/dashboard.html", category_options=CATEGORY_OPTIONS)


@bank_bp.route("/api/summary")
def api_summary():
    return jsonify(fetch_summary_payload(get_db()))


@bank_bp.route("/api/transactions")
def api_transactions():
    connection = get_db()
    search = (request.args.get("search") or "").strip()
    account = (request.args.get("account") or "").strip()
    direction = (request.args.get("direction") or "").strip().lower()

    try:
        page = max(int(request.args.get("page", 1)), 1)
        limit = int(request.args.get("limit", 50))
        limit = min(max(limit, 1), 200)
    except ValueError:
        return jsonify({"error": "Invalid pagination parameters."}), 400

    filters = []
    params = []

    if search:
        filters.append("LOWER(description) LIKE ?")
        params.append(f"%{search.lower()}%")

    if account:
        filters.append("account = ?")
        params.append(account)

    if direction == "in":
        filters.append("value > 0")
    elif direction == "out":
        filters.append("value < 0")
    elif direction not in {"", "all"}:
        return jsonify({"error": "direction must be one of: all, in, out"}), 400

    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
    total_query = f"SELECT COUNT(*) AS total FROM transactions {where_clause}"
    total_count = connection.execute(total_query, params).fetchone()["total"]

    offset = (page - 1) * limit
    data_query = f"""
        SELECT
            id, date, description, type, value, account, auto_category, user_category, user_note
        FROM transactions
        {where_clause}
        ORDER BY date DESC, id DESC
        LIMIT ? OFFSET ?
    """
    rows = connection.execute(data_query, [*params, limit, offset]).fetchall()

    items = []
    for row in rows:
        items.append(
            {
                "id": row["id"],
                "date": row["date"],
                "description": row["description"],
                "type": row["type"],
                "value": row["value"],
                "account": row["account"],
                "auto_category": row["auto_category"],
                "user_category": row["user_category"],
                "user_note": row["user_note"] or "",
                "display_category": row["user_category"] or row["auto_category"] or "other",
            }
        )

    return jsonify(
        {
            "page": page,
            "limit": limit,
            "total": total_count,
            "pages": math.ceil(total_count / limit) if total_count else 0,
            "items": items,
        }
    )


@bank_bp.route("/api/label", methods=["POST"])
def api_label():
    payload = request.get_json(silent=True) or {}
    transaction_id = payload.get("id")
    user_category = (payload.get("user_category") or "").strip().lower()
    user_note = (payload.get("user_note") or "").strip()

    try:
        transaction_id = int(transaction_id)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "A valid transaction id is required."}), 400

    if user_category and user_category not in CATEGORY_OPTIONS:
        return jsonify({"ok": False, "error": "Invalid category supplied."}), 400

    connection = get_db()
    existing = connection.execute("SELECT id FROM transactions WHERE id = ?", (transaction_id,)).fetchone()
    if not existing:
        return jsonify({"ok": False, "error": "Transaction not found."}), 404

    connection.execute(
        """
        UPDATE transactions
        SET user_category = ?, user_note = ?
        WHERE id = ?
        """,
        (user_category or None, user_note or None, transaction_id),
    )
    connection.commit()
    return jsonify({"ok": True})


@bank_bp.route("/export/csv")
def export_csv():
    connection = get_db()

    def generate():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "id",
                "date",
                "description",
                "type",
                "value",
                "account",
                "auto_category",
                "user_category",
                "user_note",
            ]
        )
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)

        cursor = connection.execute(
            """
            SELECT id, date, description, type, value, account, auto_category, user_category, user_note
            FROM transactions
            ORDER BY date DESC, id DESC
            """
        )
        for row in cursor:
            writer.writerow(
                [
                    row["id"],
                    row["date"],
                    row["description"],
                    row["type"],
                    row["value"],
                    row["account"],
                    row["auto_category"],
                    row["user_category"],
                    row["user_note"],
                ]
            )
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

    headers = {"Content-Disposition": "attachment; filename=bank-audit-transactions.csv"}
    return Response(stream_with_context(generate()), mimetype="text/csv", headers=headers)


@bank_bp.errorhandler(413)
def file_too_large(_error):
    flash("Uploaded file is too large. Please keep files under 16MB.", "error")
    return redirect(url_for("bank.index"))


@bank_bp.errorhandler(500)
def internal_error(_error):
    if request.path.startswith("/bank/api/"):
        return jsonify({"error": "Something went wrong on the server."}), 500
    return render_template("bank/index.html"), 500
