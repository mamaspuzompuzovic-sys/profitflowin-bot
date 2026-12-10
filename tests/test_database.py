import asyncio
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import aiosqlite
import pytest

import main


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "boostora-test.sqlite3"
    monkeypatch.setattr(main, "DB_PATH", str(path))
    run(main.init_db())
    return path


def test_init_db_preserves_existing_users_and_adds_new_tables(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance INTEGER NOT NULL DEFAULT 0,
                referrer INTEGER,
                warnings INTEGER NOT NULL DEFAULT 0,
                banned INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute(
            "INSERT INTO users (user_id, username, balance) VALUES (7, 'legacy', 12345)"
        )
    monkeypatch.setattr(main, "DB_PATH", str(path))

    run(main.init_db())

    with sqlite3.connect(path) as db:
        user = db.execute(
            "SELECT username, balance FROM users WHERE user_id=7"
        ).fetchone()
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert user == ("legacy", 12345)
    assert {"ledger", "daily_rewards", "promo_codes", "promo_uses", "referral_rewards"} <= tables


def test_daily_reward_can_only_be_claimed_once(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (1, 0)")
            await db.commit()
            await db.execute("BEGIN IMMEDIATE")
            await db.execute(
                "INSERT INTO daily_rewards (user_id, reward_date, amount) VALUES (1, '2026-12-10', 500)"
            )
            await db.execute("UPDATE users SET balance=balance+500 WHERE user_id=1")
            await db.commit()

            await db.execute("BEGIN IMMEDIATE")
            with pytest.raises(aiosqlite.IntegrityError):
                await db.execute(
                    "INSERT INTO daily_rewards (user_id, reward_date, amount) VALUES (1, '2026-12-10', 500)"
                )
            await db.rollback()

            row = await (await db.execute(
                "SELECT balance FROM users WHERE user_id=1"
            )).fetchone()
            return row["balance"]

    assert run(scenario()) == 500


def test_promo_code_max_uses_and_one_use_per_user(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id) VALUES (1), (2)")
            await db.execute(
                "INSERT INTO promo_codes (code, amount, max_uses) VALUES ('TEST10', 100, 1)"
            )
            await db.commit()

        async def redeem(user_id):
            async with main.db_connect() as db:
                await db.execute("BEGIN IMMEDIATE")
                promo = await (await db.execute(
                    "SELECT amount, max_uses, used_count FROM promo_codes WHERE code='TEST10'"
                )).fetchone()
                if promo["used_count"] >= promo["max_uses"]:
                    await db.rollback()
                    return False
                try:
                    await db.execute(
                        "INSERT INTO promo_uses (code, user_id) VALUES ('TEST10', ?)",
                        (user_id,),
                    )
                except aiosqlite.IntegrityError:
                    await db.rollback()
                    return False
                await db.execute(
                    "UPDATE promo_codes SET used_count=used_count+1 WHERE code='TEST10'"
                )
                await db.execute(
                    "UPDATE users SET balance=balance+? WHERE user_id=?",
                    (promo["amount"], user_id),
                )
                await db.commit()
                return True

        first = await redeem(1)
        repeat = await redeem(1)
        second_user = await redeem(2)
        async with main.db_connect() as db:
            promo = await (await db.execute(
                "SELECT used_count FROM promo_codes WHERE code='TEST10'"
            )).fetchone()
            balances = await (await db.execute(
                "SELECT user_id, balance FROM users ORDER BY user_id"
            )).fetchall()
        return first, repeat, second_user, promo["used_count"], [r["balance"] for r in balances]

    assert run(scenario()) == (True, False, False, 1, [100, 0])


def test_referral_reward_is_unique_per_invited_user(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id) VALUES (10), (20)")
            await db.commit()
            await db.execute("BEGIN IMMEDIATE")
            await db.execute(
                "INSERT OR IGNORE INTO referral_rewards (referred_user_id, referrer_id, amount) VALUES (20, 10, 5000)"
            )
            inserted_first = (await (await db.execute("SELECT changes()")).fetchone())[0]
            await db.execute(
                "INSERT OR IGNORE INTO referral_rewards (referred_user_id, referrer_id, amount) VALUES (20, 10, 5000)"
            )
            inserted_second = (await (await db.execute("SELECT changes()")).fetchone())[0]
            if inserted_first:
                await db.execute("UPDATE users SET balance=balance+5000 WHERE user_id=10")
            if inserted_second:
                await db.execute("UPDATE users SET balance=balance+5000 WHERE user_id=10")
            await db.commit()
            row = await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone()
            return inserted_first, inserted_second, row["balance"]

    assert run(scenario()) == (1, 0, 5000)


def test_claim_slot_is_reserved_once_under_concurrency(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("""
                INSERT INTO tasks (owner_id, kind, link, reward, quantity, remaining_budget)
                VALUES (99, 'reaction', 'https://t.me/example', 750, 1, 750)
            """)
            await db.commit()

        async def reserve(worker_id):
            async with main.db_connect() as db:
                await db.execute("BEGIN IMMEDIATE")
                count = (await (await db.execute(
                    "SELECT COUNT(*) FROM claims WHERE task_id=1 AND status IN ('claimed', 'submitted')"
                )).fetchone())[0]
                if count >= 1:
                    await db.rollback()
                    return False
                await db.execute(
                    "INSERT INTO claims (task_id, worker_id) VALUES (1, ?)",
                    (worker_id,),
                )
                await db.commit()
                return True

        results = await asyncio.gather(reserve(1), reserve(2))
        async with main.db_connect() as db:
            count = (await (await db.execute(
                "SELECT COUNT(*) FROM claims WHERE task_id=1"
            )).fetchone())[0]
        return results, count

    results, count = run(scenario())
    assert sum(results) == 1
    assert count == 1


def test_proof_submission_guard_blocks_duplicate_update(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("""
                INSERT INTO tasks (owner_id, kind, link, reward, quantity, remaining_budget)
                VALUES (99, 'reaction', 'https://t.me/example', 750, 1, 750)
            """)
            await db.execute(
                "INSERT INTO claims (task_id, worker_id, status) VALUES (1, 1, 'claimed')"
            )
            await db.commit()
            await db.execute("BEGIN IMMEDIATE")
            first = await db.execute(
                "UPDATE claims SET status='submitted', proof='proof' WHERE id=1 AND status='claimed'"
            )
            await db.commit()
            await db.execute("BEGIN IMMEDIATE")
            second = await db.execute(
                "UPDATE claims SET status='submitted', proof='duplicate' WHERE id=1 AND status='claimed'"
            )
            await db.rollback()
            return first.rowcount, second.rowcount

    assert run(scenario()) == (1, 0)


def test_payment_charge_id_is_unique(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id) VALUES (1)")
            await db.execute(
                "INSERT INTO payments (user_id, charge_id, stars, boost) VALUES (1, 'charge-1', 50, 90000)"
            )
            await db.commit()
            with pytest.raises(aiosqlite.IntegrityError):
                await db.execute(
                    "INSERT INTO payments (user_id, charge_id, stars, boost) VALUES (1, 'charge-1', 50, 90000)"
                )
            await db.rollback()
            count = (await (await db.execute(
                "SELECT COUNT(*) FROM payments WHERE charge_id='charge-1'"
            )).fetchone())[0]
            return count

    assert run(scenario()) == 1

def test_rejected_claim_releases_slot_and_cannot_be_approved(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("""
                INSERT INTO tasks (owner_id, kind, link, reward, quantity, remaining_budget)
                VALUES (99, 'reaction', 'https://t.me/example', 750, 1, 750)
            """)
            await db.execute("""
                INSERT INTO claims (task_id, worker_id, status, proof)
                VALUES (1, 1, 'submitted', 'proof')
            """)
            await db.commit()

            await db.execute("BEGIN IMMEDIATE")
            rejected = await db.execute("""
                UPDATE claims SET status='rejected'
                WHERE task_id=1 AND worker_id=1 AND status='submitted'
            """)
            await db.commit()

            active = (await (await db.execute("""
                SELECT COUNT(*) FROM claims
                WHERE task_id=1 AND status IN ('claimed', 'submitted')
            """)).fetchone())[0]

            await db.execute("BEGIN IMMEDIATE")
            approval = await db.execute("""
                UPDATE claims SET status='approved'
                WHERE task_id=1 AND worker_id=1 AND status='submitted'
            """)
            await db.rollback()
            return rejected.rowcount, active, approval.rowcount

    assert run(scenario()) == (1, 0, 0)

@pytest.mark.parametrize(
    "link, expected",
    [
        ("https://t.me/example_channel", True),
        ("https://telegram.me/example", True),
        ("http://t.me/example", False),
        ("https://example.com/channel", False),
        ("javascript:alert(1)", False),
        ("https://t.me.evil.example/channel", False),
        ("https://user:pass@t.me/channel", False),
        ("https://t.me", False),
    ],
)
def test_task_links_are_limited_to_trusted_telegram_https_hosts(link, expected):
    assert main.is_valid_task_link(link) is expected



def test_cancel_task_refunds_only_unspent_budget_and_records_ledger(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (10, 100)")
            await db.execute("""
                INSERT INTO tasks
                (owner_id, kind, link, reward, quantity, completed, remaining_budget, status)
                VALUES (10, 'reaction', 'https://t.me/example', 100, 3, 1, 200, 'active')
            """)
            await db.execute("""
                INSERT INTO claims (task_id, worker_id, status)
                VALUES (1, 20, 'claimed')
            """)
            await db.commit()

        result = await main.cancel_task(10, 1)
        async with main.db_connect() as db:
            user = await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone()
            task = await (await db.execute(
                "SELECT status, remaining_budget FROM tasks WHERE id=1"
            )).fetchone()
            claim = await (await db.execute(
                "SELECT status FROM claims WHERE task_id=1 AND worker_id=20"
            )).fetchone()
            ledger = await (await db.execute("""
                SELECT amount, reason, reference FROM ledger
                WHERE user_id=10 ORDER BY id DESC LIMIT 1
            """)).fetchone()
        return result, user["balance"], tuple(task), claim["status"], tuple(ledger)

    assert run(scenario()) == (
        ("cancelled", 200), 300, ("cancelled", 0), "cancelled",
        (200, "task_refund", "task:1")
    )


def test_cancel_task_is_blocked_while_proofs_are_pending(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (10, 100)")
            await db.execute("""
                INSERT INTO tasks
                (owner_id, kind, link, reward, quantity, remaining_budget)
                VALUES (10, 'reaction', 'https://t.me/example', 100, 1, 100)
            """)
            await db.execute("""
                INSERT INTO claims (task_id, worker_id, status)
                VALUES (1, 20, 'submitted')
            """)
            await db.commit()
        result = await main.cancel_task(10, 1)
        async with main.db_connect() as db:
            balance = (await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone())["balance"]
            status = (await (await db.execute(
                "SELECT status FROM tasks WHERE id=1"
            )).fetchone())["status"]
        return result, balance, status

    assert run(scenario()) == (("pending_reviews", 0), 100, "active")


def test_cancel_task_requires_owner_and_cannot_be_repeated(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (10, 0)")
            await db.execute("""
                INSERT INTO tasks
                (owner_id, kind, link, reward, quantity, remaining_budget)
                VALUES (10, 'reaction', 'https://t.me/example', 100, 1, 100)
            """)
            await db.commit()
        wrong_owner = await main.cancel_task(11, 1)
        first = await main.cancel_task(10, 1)
        second = await main.cancel_task(10, 1)
        async with main.db_connect() as db:
            balance = (await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone())["balance"]
            refunds = (await (await db.execute(
                "SELECT COUNT(*) FROM ledger WHERE reason='task_refund'"
            )).fetchone())[0]
        return wrong_owner, first, second, balance, refunds

    assert run(scenario()) == (
        ("not_owner", 0), ("cancelled", 100), ("not_active", 0), 100, 1
    )



def test_withdrawal_request_holds_balance_and_cancel_releases_once(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (10, 5000)")
            await db.commit()
        created, request_id = await main.create_withdrawal_request(10, 2000)
        async with main.db_connect() as db:
            after_hold = (await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone())["balance"]
            hold = await (await db.execute("""
                SELECT amount, reason, reference FROM ledger
                WHERE user_id=10 ORDER BY id DESC LIMIT 1
            """)).fetchone()
        cancelled, released = await main.cancel_withdrawal_request(10, request_id)
        repeated, repeated_amount = await main.cancel_withdrawal_request(10, request_id)
        async with main.db_connect() as db:
            final_balance = (await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone())["balance"]
            status = (await (await db.execute(
                "SELECT status FROM withdrawal_requests WHERE id=?", (request_id,)
            )).fetchone())["status"]
            ledger_count = (await (await db.execute("""
                SELECT COUNT(*) FROM ledger
                WHERE user_id=10 AND reference=?
            """, (f"withdrawal:{request_id}",))).fetchone())[0]
        return (created, after_hold, tuple(hold), cancelled, released,
                repeated, repeated_amount, final_balance, status, ledger_count)

    assert run(scenario()) == (
        "created", 3000, (-2000, "withdrawal_hold", "withdrawal:1"),
        "cancelled", 2000, "not_pending", 0, 5000, "cancelled", 2
    )


def test_withdrawal_request_checks_balance_and_user_status(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (10, 100)")
            await db.execute("INSERT INTO users (user_id, balance, banned) VALUES (11, 500, 1)")
            await db.commit()
        insufficient = await main.create_withdrawal_request(10, 101)
        banned = await main.create_withdrawal_request(11, 100)
        missing = await main.create_withdrawal_request(12, 100)
        async with main.db_connect() as db:
            balances = [
                (await (await db.execute(
                    "SELECT balance FROM users WHERE user_id=?", (uid,)
                )).fetchone())["balance"] for uid in (10, 11)
            ]
            count = (await (await db.execute(
                "SELECT COUNT(*) FROM withdrawal_requests"
            )).fetchone())[0]
        return insufficient, banned, missing, balances, count

    assert run(scenario()) == (
        ("insufficient", None), ("unavailable", None), ("unavailable", None),
        [100, 500], 0
    )


def test_withdrawal_request_cannot_be_cancelled_by_another_user(database):
    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (10, 1000)")
            await db.execute("INSERT INTO users (user_id, balance) VALUES (11, 1000)")
            await db.commit()
        _, request_id = await main.create_withdrawal_request(10, 400)
        wrong_user = await main.cancel_withdrawal_request(11, request_id)
        async with main.db_connect() as db:
            balance_owner = (await (await db.execute(
                "SELECT balance FROM users WHERE user_id=10"
            )).fetchone())["balance"]
            balance_other = (await (await db.execute(
                "SELECT balance FROM users WHERE user_id=11"
            )).fetchone())["balance"]
            status = (await (await db.execute(
                "SELECT status FROM withdrawal_requests WHERE id=?", (request_id,)
            )).fetchone())["status"]
        return wrong_user, balance_owner, balance_other, status

    assert run(scenario()) == (("not_pending", 0), 600, 1000, "pending")



def test_database_backup_is_restorable_and_contains_committed_wal_data(database, tmp_path):
    backup_path = tmp_path / "restored-copy.sqlite3"

    async def scenario():
        async with main.db_connect() as db:
            await db.execute("INSERT INTO users (user_id, username, balance) VALUES (77, 'snapshot', 98765)")
            await db.execute("""
                INSERT INTO ledger (user_id, amount, reason, reference)
                VALUES (77, 98765, 'test_snapshot', 'backup-test')
            """)
            await db.commit()
        await main.create_database_backup(str(backup_path))

    run(scenario())

    with sqlite3.connect(backup_path) as db:
        user = db.execute(
            "SELECT username, balance FROM users WHERE user_id=77"
        ).fetchone()
        ledger = db.execute(
            "SELECT amount, reason, reference FROM ledger WHERE user_id=77"
        ).fetchone()
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }

    assert user == ("snapshot", 98765)
    assert ledger == (98765, "test_snapshot", "backup-test")
    assert "withdrawal_requests" in tables


def test_legacy_pending_withdrawals_are_refunded_once_on_migration(tmp_path, monkeypatch):
    path = tmp_path / "legacy-withdrawals.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance INTEGER NOT NULL DEFAULT 0,
                referrer INTEGER,
                warnings INTEGER NOT NULL DEFAULT 0,
                banned INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute(
            "INSERT INTO users (user_id, balance) VALUES (42, 3000)"
        )
        db.execute("""
            CREATE TABLE withdrawal_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                provider_reference TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            INSERT INTO withdrawal_requests (user_id, amount, status)
            VALUES (42, 1200, 'pending')
        """)
        db.commit()

    monkeypatch.setattr(main, "DB_PATH", str(path))
    run(main.init_db())
    run(main.init_db())

    with sqlite3.connect(path) as db:
        balance = db.execute(
            "SELECT balance FROM users WHERE user_id=42"
        ).fetchone()[0]
        status = db.execute(
            "SELECT status FROM withdrawal_requests WHERE id=1"
        ).fetchone()[0]
        releases = db.execute("""
            SELECT COUNT(*) FROM ledger
            WHERE user_id=42 AND reason='withdrawal_release_legacy'
              AND reference='legacy_withdrawal:1'
        """).fetchone()[0]

    assert balance == 4200
    assert status == "cancelled"
    assert releases == 1
