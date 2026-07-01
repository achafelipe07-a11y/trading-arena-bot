"""
Camada de dados (SQLite). Guarda participantes, snapshot inicial e métricas.
Não guarda NENHUMA credencial de participante — apenas o UID público da MEXC.
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = "arena.db"


@contextmanager
def _conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_db():
    with _conn() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS participants (
                tg_id        INTEGER PRIMARY KEY,
                tg_username  TEXT,
                mexc_uid     TEXT UNIQUE,
                status       TEXT DEFAULT 'pending',   -- pending | approved | rejected | disqualified
                created_at   TEXT,
                approved_at  TEXT,
                -- snapshot inicial (tirado na aprovação / no D0 da competição)
                start_equity REAL,
                start_volume REAL,
                -- métricas atuais (atualizadas pela sync ou manualmente)
                cur_equity   REAL,
                cur_volume   REAL,
                pnl_pct      REAL,
                updated_at   TEXT
            )
            """
        )


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def add_pending(tg_id, tg_username, mexc_uid):
    with _conn() as con:
        con.execute(
            """INSERT OR REPLACE INTO participants
               (tg_id, tg_username, mexc_uid, status, created_at)
               VALUES (?, ?, ?, 'pending', ?)""",
            (tg_id, tg_username, str(mexc_uid), _now()),
        )


def get(tg_id):
    with _conn() as con:
        row = con.execute("SELECT * FROM participants WHERE tg_id=?", (tg_id,)).fetchone()
        return dict(row) if row else None


def get_by_uid(uid):
    with _conn() as con:
        row = con.execute("SELECT * FROM participants WHERE mexc_uid=?", (str(uid),)).fetchone()
        return dict(row) if row else None


def list_pending():
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM participants WHERE status='pending' ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]


def approve(tg_id, start_equity=None, start_volume=None):
    with _conn() as con:
        con.execute(
            """UPDATE participants
               SET status='approved', approved_at=?, start_equity=?, start_volume=?
               WHERE tg_id=?""",
            (_now(), start_equity, start_volume, tg_id),
        )


def set_status(tg_id, status):
    with _conn() as con:
        con.execute("UPDATE participants SET status=? WHERE tg_id=?", (status, tg_id))


def update_metrics(tg_id, cur_equity, cur_volume, pnl_pct):
    with _conn() as con:
        con.execute(
            """UPDATE participants
               SET cur_equity=?, cur_volume=?, pnl_pct=?, updated_at=?
               WHERE tg_id=?""",
            (cur_equity, cur_volume, pnl_pct, _now(), tg_id),
        )


def approved_participants():
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM participants WHERE status='approved'"
        ).fetchall()
        return [dict(r) for r in rows]


def ranking(metric="pnl_pct", min_volume=0.0):
    """Retorna participantes aprovados, ordenados, aplicando volume mínimo de elegibilidade."""
    people = approved_participants()
    key = {
        "pnl_pct": lambda p: p.get("pnl_pct") or -9e9,
        "volume": lambda p: p.get("cur_volume") or -9e9,
        "pnl_abs": lambda p: ((p.get("cur_equity") or 0) - (p.get("start_equity") or 0)),
    }.get(metric, lambda p: p.get("pnl_pct") or -9e9)

    def eligible(p):
        return (p.get("cur_volume") or 0) >= min_volume

    elig = [p for p in people if eligible(p)]
    nonelig = [p for p in people if not eligible(p)]
    elig.sort(key=key, reverse=True)
    nonelig.sort(key=key, reverse=True)
    return elig, nonelig
