"""
NEXUS BANK - Full Stack Banking Management System
Backend: Python Flask + SQLite (MySQL-compatible SQL)
Frontend: HTML + CSS + JavaScript
"""

from flask import Flask, request, jsonify, render_template
import sqlite3
import hashlib
import uuid
import os
from datetime import datetime

# Flask automatically looks inside the 'templates' folder for HTML files
app = Flask(__name__)

# Allow browser to call our API (fixes CORS errors)
@app.after_request
def add_cors(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    response.headers['Access-Control-Allow-Methods'] = 'GET,POST,PUT,DELETE,OPTIONS'
    return response

@app.route('/api/<path:path>', methods=['OPTIONS'])
def options(path):
    return '', 200

# ─────────────────────────────────────────────────────
# DATABASE SETUP (SQLite = MySQL-compatible SQL syntax)
# ─────────────────────────────────────────────────────
DB_PATH = 'nexus_bank.db'

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # return dict-like rows
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    """Create all tables — same SQL works in MySQL too"""
    conn = get_db()
    cur = conn.cursor()

    # USERS TABLE
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     TEXT UNIQUE NOT NULL,
            full_name   TEXT NOT NULL,
            username    TEXT UNIQUE NOT NULL,
            email       TEXT UNIQUE NOT NULL,
            password    TEXT NOT NULL,
            created_at  TEXT DEFAULT (datetime('now'))
        )
    ''')

    # ACCOUNTS TABLE
    cur.execute('''
        CREATE TABLE IF NOT EXISTS accounts (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id    TEXT UNIQUE NOT NULL,
            username      TEXT NOT NULL,
            account_type  TEXT NOT NULL,
            balance       REAL DEFAULT 0.0,
            interest_rate REAL DEFAULT 0.035,
            is_active     INTEGER DEFAULT 1,
            created_at    TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')

    # TRANSACTIONS TABLE
    cur.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            txn_id      TEXT UNIQUE NOT NULL,
            account_id  TEXT NOT NULL,
            txn_type    TEXT NOT NULL,
            amount      REAL NOT NULL,
            description TEXT,
            to_account  TEXT,
            timestamp   TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        )
    ''')

    # LOANS TABLE
    cur.execute('''
        CREATE TABLE IF NOT EXISTS loans (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            loan_id           TEXT UNIQUE NOT NULL,
            username          TEXT NOT NULL,
            account_id        TEXT NOT NULL,
            principal         REAL NOT NULL,
            interest_rate     REAL DEFAULT 0.08,
            term_months       INTEGER NOT NULL,
            monthly_payment   REAL NOT NULL,
            total_payable     REAL NOT NULL,
            remaining_balance REAL NOT NULL,
            status            TEXT DEFAULT 'active',
            disbursed_at      TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')

    conn.commit()
    conn.close()
    print("✅ Database initialized — all tables ready")

# ─────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────
def hash_pw(password):
    return hashlib.sha256(password.encode()).hexdigest()

def gen_id(prefix=''):
    return prefix + str(uuid.uuid4()).replace('-', '').upper()[:10]

def row_to_dict(row):
    if row is None:
        return None
    return dict(row)

def rows_to_list(rows):
    return [dict(r) for r in rows]

# ─────────────────────────────────────────────────────
# SERVE FRONTEND
# ─────────────────────────────────────────────────────
@app.route('/')
def index():
    # Flask automatically looks in the 'templates' folder for this file
    return render_template('bank.html')

# ─────────────────────────────────────────────────────
# AUTH ROUTES
# ─────────────────────────────────────────────────────
@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    name     = data.get('full_name', '').strip()
    username = data.get('username', '').strip().lower()
    email    = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not all([name, username, email, password]):
        return jsonify({'success': False, 'msg': 'All fields are required.'}), 400

    user_id = gen_id('USR')
    try:
        conn = get_db()
        conn.execute(
            'INSERT INTO users (user_id, full_name, username, email, password) VALUES (?,?,?,?,?)',
            (user_id, name, username, email, hash_pw(password))
        )
        conn.commit()
        conn.close()
        return jsonify({
            'success': True,
            'msg': f'User registered successfully!',
            'user_id': user_id,
            'full_name': name,
            'username': username
        })
    except sqlite3.IntegrityError as e:
        return jsonify({'success': False, 'msg': 'Username or email already exists.'}), 409

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    username = data.get('username', '').strip().lower()
    password = data.get('password', '')

    conn = get_db()
    user = row_to_dict(conn.execute(
        'SELECT * FROM users WHERE username=? AND password=?',
        (username, hash_pw(password))
    ).fetchone())
    conn.close()

    if not user:
        return jsonify({'success': False, 'msg': 'Invalid username or password.'}), 401

    user.pop('password', None)
    return jsonify({'success': True, 'msg': f"Welcome back, {user['full_name']}!", 'user': user})

@app.route('/api/users', methods=['GET'])
def get_all_users():
    conn = get_db()
    users = rows_to_list(conn.execute(
        'SELECT user_id, full_name, username, email, created_at FROM users ORDER BY created_at DESC'
    ).fetchall())
    # add account count for each user
    for u in users:
        count = conn.execute(
            'SELECT COUNT(*) as cnt FROM accounts WHERE username=?', (u['username'],)
        ).fetchone()['cnt']
        u['account_count'] = count
    conn.close()
    return jsonify({'success': True, 'users': users})

# ─────────────────────────────────────────────────────
# ACCOUNT ROUTES
# ─────────────────────────────────────────────────────
@app.route('/api/accounts', methods=['POST'])
def create_account():
    data = request.json
    username    = data.get('username', '').strip().lower()
    acc_type    = data.get('account_type', 'savings')
    initial_dep = float(data.get('initial_deposit', 0))

    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
    if not user:
        conn.close()
        return jsonify({'success': False, 'msg': 'User not found.'}), 404

    rates = {'savings': 0.035, 'checking': 0.001, 'business': 0.025}
    acc_id = 'ACC' + str(uuid.uuid4().int)[:6]
    rate   = rates.get(acc_type, 0.02)

    conn.execute(
        'INSERT INTO accounts (account_id, username, account_type, balance, interest_rate) VALUES (?,?,?,?,?)',
        (acc_id, username, acc_type, initial_dep, rate)
    )

    if initial_dep > 0:
        conn.execute(
            'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description) VALUES (?,?,?,?,?)',
            (gen_id('TXN'), acc_id, 'deposit', initial_dep, 'Initial deposit')
        )

    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': f'Account {acc_id} created!', 'account_id': acc_id})

@app.route('/api/accounts', methods=['GET'])
def get_accounts():
    username = request.args.get('username')
    conn = get_db()
    if username:
        accounts = rows_to_list(conn.execute(
            'SELECT * FROM accounts WHERE username=? ORDER BY created_at DESC', (username,)
        ).fetchall())
    else:
        accounts = rows_to_list(conn.execute(
            'SELECT * FROM accounts ORDER BY created_at DESC'
        ).fetchall())
    conn.close()
    return jsonify({'success': True, 'accounts': accounts})

@app.route('/api/accounts/<account_id>', methods=['GET'])
def get_account(account_id):
    conn = get_db()
    acc = row_to_dict(conn.execute(
        'SELECT * FROM accounts WHERE account_id=?', (account_id,)
    ).fetchone())
    conn.close()
    if not acc:
        return jsonify({'success': False, 'msg': 'Account not found.'}), 404
    return jsonify({'success': True, 'account': acc})

# ─────────────────────────────────────────────────────
# TRANSACTION ROUTES
# ─────────────────────────────────────────────────────
@app.route('/api/deposit', methods=['POST'])
def deposit():
    data    = request.json
    acc_id  = data.get('account_id', '').strip()
    amount  = float(data.get('amount', 0))
    desc    = data.get('description', 'Deposit')

    if amount <= 0:
        return jsonify({'success': False, 'msg': 'Amount must be positive.'}), 400

    conn = get_db()
    acc = row_to_dict(conn.execute('SELECT * FROM accounts WHERE account_id=?', (acc_id,)).fetchone())
    if not acc:
        conn.close()
        return jsonify({'success': False, 'msg': 'Account not found.'}), 404
    if not acc['is_active']:
        conn.close()
        return jsonify({'success': False, 'msg': 'Account is closed.'}), 400

    new_balance = round(acc['balance'] + amount, 2)
    conn.execute('UPDATE accounts SET balance=? WHERE account_id=?', (new_balance, acc_id))
    txn_id = gen_id('TXN')
    conn.execute(
        'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description) VALUES (?,?,?,?,?)',
        (txn_id, acc_id, 'deposit', amount, desc)
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': f'Deposited ${amount:.2f}', 'new_balance': new_balance, 'txn_id': txn_id})

@app.route('/api/withdraw', methods=['POST'])
def withdraw():
    data   = request.json
    acc_id = data.get('account_id', '').strip()
    amount = float(data.get('amount', 0))
    desc   = data.get('description', 'Withdrawal')

    if amount <= 0:
        return jsonify({'success': False, 'msg': 'Amount must be positive.'}), 400

    conn = get_db()
    acc = row_to_dict(conn.execute('SELECT * FROM accounts WHERE account_id=?', (acc_id,)).fetchone())
    if not acc:
        conn.close()
        return jsonify({'success': False, 'msg': 'Account not found.'}), 404
    if not acc['is_active']:
        conn.close()
        return jsonify({'success': False, 'msg': 'Account is closed.'}), 400
    if acc['balance'] < amount:
        conn.close()
        return jsonify({'success': False, 'msg': f"Insufficient funds. Balance: ${acc['balance']:.2f}"}), 400

    new_balance = round(acc['balance'] - amount, 2)
    conn.execute('UPDATE accounts SET balance=? WHERE account_id=?', (new_balance, acc_id))
    txn_id = gen_id('TXN')
    conn.execute(
        'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description) VALUES (?,?,?,?,?)',
        (txn_id, acc_id, 'withdrawal', amount, desc)
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': f'Withdrew ${amount:.2f}', 'new_balance': new_balance, 'txn_id': txn_id})

@app.route('/api/transfer', methods=['POST'])
def transfer():
    data    = request.json
    from_id = data.get('from_account', '').strip()
    to_id   = data.get('to_account', '').strip()
    amount  = float(data.get('amount', 0))
    desc    = data.get('description', 'Transfer')

    if amount <= 0:
        return jsonify({'success': False, 'msg': 'Amount must be positive.'}), 400
    if from_id == to_id:
        return jsonify({'success': False, 'msg': 'Cannot transfer to same account.'}), 400

    conn = get_db()
    from_acc = row_to_dict(conn.execute('SELECT * FROM accounts WHERE account_id=?', (from_id,)).fetchone())
    to_acc   = row_to_dict(conn.execute('SELECT * FROM accounts WHERE account_id=?', (to_id,)).fetchone())

    if not from_acc:
        conn.close()
        return jsonify({'success': False, 'msg': 'Source account not found.'}), 404
    if not to_acc:
        conn.close()
        return jsonify({'success': False, 'msg': 'Destination account not found.'}), 404
    if from_acc['balance'] < amount:
        conn.close()
        return jsonify({'success': False, 'msg': f"Insufficient funds. Balance: ${from_acc['balance']:.2f}"}), 400

    new_from = round(from_acc['balance'] - amount, 2)
    new_to   = round(to_acc['balance'] + amount, 2)

    conn.execute('UPDATE accounts SET balance=? WHERE account_id=?', (new_from, from_id))
    conn.execute('UPDATE accounts SET balance=? WHERE account_id=?', (new_to, to_id))

    txn_id = gen_id('TXN')
    conn.execute(
        'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description, to_account) VALUES (?,?,?,?,?,?)',
        (txn_id, from_id, 'transfer', amount, f'{desc} → {to_id}', to_id)
    )
    conn.execute(
        'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description, to_account) VALUES (?,?,?,?,?,?)',
        (gen_id('TXN'), to_id, 'transfer_in', amount, f'{desc} ← {from_id}', from_id)
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': f'Transferred ${amount:.2f} from {from_id} to {to_id}'})

@app.route('/api/transactions', methods=['GET'])
def get_transactions():
    account_id = request.args.get('account_id')
    username   = request.args.get('username')
    limit      = int(request.args.get('limit', 50))

    conn = get_db()
    if account_id:
        txns = rows_to_list(conn.execute(
            'SELECT * FROM transactions WHERE account_id=? ORDER BY timestamp DESC LIMIT ?',
            (account_id, limit)
        ).fetchall())
    elif username:
        txns = rows_to_list(conn.execute(
            '''SELECT t.* FROM transactions t
               JOIN accounts a ON t.account_id = a.account_id
               WHERE a.username=? ORDER BY t.timestamp DESC LIMIT ?''',
            (username, limit)
        ).fetchall())
    else:
        txns = rows_to_list(conn.execute(
            'SELECT * FROM transactions ORDER BY timestamp DESC LIMIT ?', (limit,)
        ).fetchall())
    conn.close()
    return jsonify({'success': True, 'transactions': txns})

# ─────────────────────────────────────────────────────
# LOAN ROUTES
# ─────────────────────────────────────────────────────
@app.route('/api/loans', methods=['POST'])
def apply_loan():
    data     = request.json
    username = data.get('username', '').strip().lower()
    acc_id   = data.get('account_id', '').strip()
    amount   = float(data.get('amount', 0))
    months   = int(data.get('term_months', 12))

    if amount <= 0 or months <= 0:
        return jsonify({'success': False, 'msg': 'Invalid loan parameters.'}), 400

    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
    acc  = conn.execute('SELECT * FROM accounts WHERE account_id=?', (acc_id,)).fetchone()

    if not user:
        conn.close()
        return jsonify({'success': False, 'msg': 'User not found.'}), 404
    if not acc:
        conn.close()
        return jsonify({'success': False, 'msg': 'Account not found.'}), 404

    rate    = 0.08 / 12
    monthly = round((amount * rate) / (1 - (1 + rate) ** -months), 2)
    total   = round(monthly * months, 2)
    loan_id = gen_id('LN')

    conn.execute(
        '''INSERT INTO loans (loan_id, username, account_id, principal, term_months,
           monthly_payment, total_payable, remaining_balance)
           VALUES (?,?,?,?,?,?,?,?)''',
        (loan_id, username, acc_id, amount, months, monthly, total, amount)
    )
    # Disburse to account
    new_bal = round(dict(acc)['balance'] + amount, 2)
    conn.execute('UPDATE accounts SET balance=? WHERE account_id=?', (new_bal, acc_id))
    conn.execute(
        'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description) VALUES (?,?,?,?,?)',
        (gen_id('TXN'), acc_id, 'loan_credit', amount, f'Loan disbursement: {loan_id}')
    )
    conn.commit()
    conn.close()
    return jsonify({
        'success': True,
        'msg': f'Loan {loan_id} approved!',
        'loan_id': loan_id,
        'monthly_payment': monthly,
        'total_payable': total
    })

@app.route('/api/loans', methods=['GET'])
def get_loans():
    username = request.args.get('username')
    conn = get_db()
    if username:
        loans = rows_to_list(conn.execute(
            'SELECT * FROM loans WHERE username=? ORDER BY disbursed_at DESC', (username,)
        ).fetchall())
    else:
        loans = rows_to_list(conn.execute(
            'SELECT * FROM loans ORDER BY disbursed_at DESC'
        ).fetchall())
    conn.close()
    return jsonify({'success': True, 'loans': loans})

@app.route('/api/loans/repay', methods=['POST'])
def repay_loan():
    data    = request.json
    loan_id = data.get('loan_id', '').strip()
    acc_id  = data.get('account_id', '').strip()
    amount  = float(data.get('amount', 0))

    conn = get_db()
    loan = row_to_dict(conn.execute('SELECT * FROM loans WHERE loan_id=?', (loan_id,)).fetchone())
    acc  = row_to_dict(conn.execute('SELECT * FROM accounts WHERE account_id=?', (acc_id,)).fetchone())

    if not loan:
        conn.close()
        return jsonify({'success': False, 'msg': 'Loan not found.'}), 404
    if loan['status'] != 'active':
        conn.close()
        return jsonify({'success': False, 'msg': 'Loan is already paid or inactive.'}), 400
    if not acc or acc['balance'] < amount:
        conn.close()
        return jsonify({'success': False, 'msg': 'Insufficient funds in account.'}), 400

    new_remaining = round(max(0, loan['remaining_balance'] - amount), 2)
    new_status    = 'paid' if new_remaining == 0 else 'active'
    new_bal       = round(acc['balance'] - amount, 2)

    conn.execute('UPDATE loans SET remaining_balance=?, status=? WHERE loan_id=?', (new_remaining, new_status, loan_id))
    conn.execute('UPDATE accounts SET balance=? WHERE account_id=?', (new_bal, acc_id))
    conn.execute(
        'INSERT INTO transactions (txn_id, account_id, txn_type, amount, description) VALUES (?,?,?,?,?)',
        (gen_id('TXN'), acc_id, 'loan_payment', amount, f'Loan repayment: {loan_id}')
    )
    conn.commit()
    conn.close()
    return jsonify({
        'success': True,
        'msg': f'Repaid ${amount:.2f}. Remaining: ${new_remaining:.2f}',
        'remaining': new_remaining,
        'status': new_status
    })

# ─────────────────────────────────────────────────────
# ANALYTICS ROUTE
# ─────────────────────────────────────────────────────
@app.route('/api/analytics', methods=['GET'])
def analytics():
    conn = get_db()
    total_users    = conn.execute('SELECT COUNT(*) as c FROM users').fetchone()['c']
    total_accounts = conn.execute('SELECT COUNT(*) as c FROM accounts').fetchone()['c']
    total_aum      = conn.execute('SELECT COALESCE(SUM(balance),0) as s FROM accounts').fetchone()['s']
    total_txns     = conn.execute('SELECT COUNT(*) as c FROM transactions').fetchone()['c']
    active_loans   = conn.execute("SELECT COUNT(*) as c FROM loans WHERE status='active'").fetchone()['c']
    loan_portfolio = conn.execute("SELECT COALESCE(SUM(remaining_balance),0) as s FROM loans WHERE status='active'").fetchone()['s']
    avg_balance    = conn.execute('SELECT COALESCE(AVG(balance),0) as a FROM accounts').fetchone()['a']
    type_breakdown = rows_to_list(conn.execute(
        'SELECT account_type, COUNT(*) as count, SUM(balance) as total FROM accounts GROUP BY account_type'
    ).fetchall())
    conn.close()
    return jsonify({
        'success': True,
        'analytics': {
            'total_users': total_users,
            'total_accounts': total_accounts,
            'total_aum': round(total_aum, 2),
            'total_transactions': total_txns,
            'active_loans': active_loans,
            'loan_portfolio': round(loan_portfolio, 2),
            'avg_balance': round(avg_balance, 2),
            'type_breakdown': type_breakdown
        }
    })


# ─────────────────────────────────────────────────────
# RUN
# ─────────────────────────────────────────────────────
if __name__ == '__main__':
    init_db()
    print("\n" + "=" * 55)
    print("  🏦  NEXUS BANK — Full Stack Banking System")
    print("  🌐  Open browser: http://127.0.0.1:5000")
    print("  💾  Database: nexus_bank.db (SQLite/MySQL-style)")
    print("=" * 55 + "\n")
    app.run(debug=True, port=5000)