#!/usr/bin/env python3
"""
Glass Compost · chat-log importer

Turns your own chat exports into the log database the bench reads (yard.db).

  python prod/import-logs.py conversations.json          # a ChatGPT export file
  python prod/import-logs.py ~/Downloads/chatgpt-export.zip
  python prod/import-logs.py path/to/folder              # folder of .json / .zip exports
  python prod/import-logs.py samples/demo-conversations.json --testament DEMO

Options:
  --testament TAG   log-code prefix for the imported logs (default OT, so logs
                    are OT-001, OT-002, ... in lived order)
  --db PATH         write a different yard.db (default: GLASS_COMPOST_YARD_DB,
                    normally data/yard.db inside this folder)
  --replace         re-import logs that are already in the database
                    (their messages are refreshed; your cuts stay in bench.db)

Accepted formats:
  * ChatGPT data export: conversations.json, or the split
    conversations-000.json, conversations-001.json, ... files, or the .zip
    you downloaded (the conversations files inside it are read).
  * One conversation per .json file, in the same ChatGPT shape
    ({"title": ..., "mapping": {...}}).
  * A "sealed" shape: {"title": ..., "messages": [{"role": "user", "text": ...}]}.

Only user and assistant turns with text are kept, in time order. Logs are
numbered in lived order (oldest first) within each testament tag.
Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

PROD = Path(__file__).resolve().parent
sys.path.insert(0, str(PROD / "bench_sys"))
import data_root  # noqa: E402


def now() -> int:
    return int(time.time())


def init_yard(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS faces (
            face_id TEXT PRIMARY KEY,
            title TEXT,
            create_time REAL,
            update_time REAL,
            msg_count INTEGER DEFAULT 0,
            source_path TEXT,
            conversation_id TEXT,
            tags_json TEXT DEFAULT '[]',
            energy_json TEXT DEFAULT '[]',
            ingested_at INTEGER,
            testament TEXT,
            face_serial INTEGER,
            bag_code TEXT,
            working_title TEXT,
            create_date_utc TEXT,
            glass_id TEXT,
            display_line TEXT,
            import_order INTEGER
        );
        CREATE TABLE IF NOT EXISTS messages (
            chip_id TEXT PRIMARY KEY,
            face_id TEXT NOT NULL,
            seq INTEGER,
            role TEXT,
            create_time REAL,
            text TEXT,
            tags_json TEXT DEFAULT '[]',
            energy_json TEXT DEFAULT '[]',
            summary TEXT,
            bag_chip TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_msg_face ON messages(face_id, seq);
        CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
            chip_id UNINDEXED, face_id UNINDEXED, text
        );
        """
    )
    cols = {str(r[1]) for r in con.execute("PRAGMA table_info(faces)")}
    for col, decl in (
        ("testament", "TEXT"),
        ("face_serial", "INTEGER"),
        ("bag_code", "TEXT"),
        ("working_title", "TEXT"),
        ("create_date_utc", "TEXT"),
        ("glass_id", "TEXT"),
        ("display_line", "TEXT"),
        ("import_order", "INTEGER"),
    ):
        if col not in cols:
            con.execute(f"ALTER TABLE faces ADD COLUMN {col} {decl}")
    mcols = {str(r[1]) for r in con.execute("PRAGMA table_info(messages)")}
    if "bag_chip" not in mcols:
        con.execute("ALTER TABLE messages ADD COLUMN bag_chip TEXT")
    con.commit()


def extract_messages(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Linearize a conversation into user/assistant messages with text."""
    mapping = doc.get("mapping") or {}
    if not isinstance(mapping, dict) or not mapping:
        out = []
        for i, m in enumerate(doc.get("messages") or []):
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "unknown").lower()
            if role in ("system", "tool"):
                continue
            text = m.get("text") or ""
            if isinstance(text, list):
                text = "\n".join(str(x) for x in text)
            text = str(text).strip()
            if not text:
                continue
            out.append({"role": role, "text": text, "create_time": m.get("create_time"), "_i": i})
        out.sort(key=lambda m: (_ts(m.get("create_time")), m["_i"]))
        for i, m in enumerate(out):
            m.pop("_i", None)
            m["seq"] = i
        return out

    nodes: list[tuple[float, str, dict[str, Any]]] = []
    for nid, node in mapping.items():
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue
        author = msg.get("author") or {}
        role = str(author.get("role") or "").lower()
        if role in ("system", "tool"):
            continue
        content = msg.get("content") or {}
        parts = content.get("parts") if isinstance(content, dict) else None
        texts: list[str] = []
        if isinstance(parts, list):
            for p in parts:
                if isinstance(p, str) and p.strip():
                    texts.append(p)
                elif isinstance(p, dict) and p.get("text"):
                    texts.append(str(p["text"]))
        elif isinstance(content, dict) and isinstance(content.get("text"), str):
            texts.append(content["text"])
        text = "\n".join(texts).strip()
        if not text:
            continue
        ct = msg.get("create_time")
        nodes.append((_ts(ct), str(nid), {"role": role or "unknown", "text": text, "create_time": ct}))
    nodes.sort(key=lambda x: (x[0], x[1]))
    out = []
    for i, (_ct, _nid, m) in enumerate(nodes):
        m = dict(m)
        m["seq"] = i
        out.append(m)
    return out


def _ts(v: Any) -> float:
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _safe_member(name: str) -> bool:
    """Skip zip members with absolute paths, drive letters, or '..' parts.

    Members are only read into memory (never extracted to disk), and unsafe
    names are ignored anyway.
    """
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        return False
    return ".." not in [part for part in n.split("/")]


def load_docs(path: Path) -> list[tuple[str, dict[str, Any]]]:
    """Return (source label, conversation dict) pairs from a file, zip, or folder."""
    docs: list[tuple[str, dict[str, Any]]] = []
    if path.is_dir():
        for child in sorted(path.iterdir()):
            if child.name.startswith("."):
                continue
            if child.suffix.lower() in (".json", ".zip") or child.is_dir():
                docs.extend(load_docs(child))
        return docs
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as zf:
            members = [n for n in zf.namelist() if _safe_member(n)]
            names = [n for n in members if Path(n).name.lower().startswith("conversations") and n.lower().endswith(".json")]
            if not names:
                names = [n for n in members if n.lower().endswith(".json") and "/" not in n.strip("/")]
            for n in sorted(names):
                try:
                    data = json.loads(zf.read(n).decode("utf-8", errors="ignore"))
                except Exception as e:  # noqa: BLE001
                    print(f"  skip {path.name}:{n}: {e}", file=sys.stderr)
                    continue
                docs.extend(_split(f"{path.name}:{n}", data))
        return docs
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception as e:  # noqa: BLE001
            print(f"  skip {path.name}: {e}", file=sys.stderr)
            return docs
        docs.extend(_split(path.name, data))
    return docs


def _split(label: str, data: Any) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(data, list):
        return [(label, d) for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        if isinstance(data.get("conversations"), list):
            return [(label, d) for d in data["conversations"] if isinstance(d, dict)]
        return [(label, data)]
    return []


def face_key(doc: dict[str, Any], label: str, index: int) -> str:
    for k in ("conversation_id", "id"):
        v = doc.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    title = str(doc.get("title") or "").strip()
    return f"{Path(label).stem}-{index:04d}" + (f"-{title[:24]}" if title else "")


def utc_date(ts: Any) -> str:
    t = _ts(ts)
    if not t:
        return ""
    try:
        return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


def import_doc(con: sqlite3.Connection, fid: str, doc: dict[str, Any], label: str, testament: str, replace: bool) -> str:
    exists = con.execute("SELECT 1 FROM faces WHERE face_id=?", (fid,)).fetchone()
    if exists and not replace:
        return "skipped"
    messages = extract_messages(doc)
    if not messages:
        return "empty"
    title = str(doc.get("title") or doc.get("glass_title") or "").strip() or "untitled"
    create_time = doc.get("create_time")
    if create_time is None:
        create_time = messages[0].get("create_time")
    if exists:
        old = con.execute("SELECT chip_id FROM messages WHERE face_id=?", (fid,)).fetchall()
        for r in old:
            con.execute("DELETE FROM messages_fts WHERE chip_id=?", (r["chip_id"],))
        con.execute("DELETE FROM messages WHERE face_id=?", (fid,))
    con.execute(
        """
        INSERT INTO faces(face_id, title, create_time, update_time, msg_count, source_path,
                          conversation_id, tags_json, energy_json, ingested_at, testament, create_date_utc)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(face_id) DO UPDATE SET
          title=excluded.title, create_time=excluded.create_time, update_time=excluded.update_time,
          msg_count=excluded.msg_count, source_path=excluded.source_path,
          conversation_id=excluded.conversation_id, ingested_at=excluded.ingested_at,
          testament=excluded.testament, create_date_utc=excluded.create_date_utc
        """,
        (
            fid, title, _ts(create_time) or None, doc.get("update_time"), len(messages), label,
            str(doc.get("conversation_id") or doc.get("id") or fid), "[]", "[]", now(),
            testament, utc_date(create_time),
        ),
    )
    rows = []
    fts = []
    for m in messages:
        chip = f"{fid}.{m['seq']}"
        rows.append((chip, fid, m["seq"], m["role"], m.get("create_time"), m["text"]))
        fts.append((chip, fid, m["text"]))
    con.executemany(
        "INSERT INTO messages(chip_id, face_id, seq, role, create_time, text) VALUES (?,?,?,?,?,?)",
        rows,
    )
    con.executemany("INSERT INTO messages_fts(chip_id, face_id, text) VALUES (?,?,?)", fts)
    return "replaced" if exists else "added"


def renumber(con: sqlite3.Connection) -> None:
    """Lived order: oldest first, numbered per testament. Also stamps bag chips."""
    tests = [r[0] for r in con.execute("SELECT DISTINCT COALESCE(testament, 'OT') FROM faces")]
    for t in tests:
        rows = con.execute(
            """
            SELECT face_id FROM faces WHERE COALESCE(testament, 'OT')=?
            ORDER BY CASE WHEN create_time IS NULL THEN 1 ELSE 0 END, create_time ASC, face_id ASC
            """,
            (t,),
        ).fetchall()
        for n, r in enumerate(rows, 1):
            fid = r[0]
            code = f"{t}-{n:03d}"
            con.execute(
                "UPDATE faces SET face_serial=?, bag_code=?, testament=? WHERE face_id=?",
                (n, code, t, fid),
            )
            con.execute(
                "UPDATE messages SET bag_chip = ? || '.' || printf('%03d', seq) WHERE face_id=?",
                (code, fid),
            )
    con.commit()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Import chat exports into the Glass Compost log database.")
    ap.add_argument("sources", nargs="+", type=Path, help="conversations.json, export .zip, or a folder")
    ap.add_argument("--testament", default="OT", help="log-code prefix (default OT)")
    ap.add_argument("--db", type=Path, default=None, help="yard.db to write (default data/yard.db)")
    ap.add_argument("--replace", action="store_true", help="re-import logs already in the database")
    args = ap.parse_args(argv)

    testament = "".join(ch for ch in args.testament.upper() if ch.isalnum()) or "OT"
    db = args.db or data_root.get("GLASS_COMPOST_YARD_DB")
    db.parent.mkdir(parents=True, exist_ok=True)

    docs: list[tuple[str, dict[str, Any]]] = []
    for src in args.sources:
        if not src.exists():
            print("not found:", src, file=sys.stderr)
            return 1
        docs.extend(load_docs(src))
    if not docs:
        print("no conversations found in:", ", ".join(str(s) for s in args.sources), file=sys.stderr)
        return 1

    con = sqlite3.connect(str(db))
    init_yard(con)
    counts = {"added": 0, "replaced": 0, "skipped": 0, "empty": 0}
    seen: set[str] = set()
    for i, (label, doc) in enumerate(docs):
        fid = face_key(doc, label, i)
        if fid in seen:
            continue
        seen.add(fid)
        counts[import_doc(con, fid, doc, label, testament, args.replace)] += 1
    con.commit()
    renumber(con)
    total_logs = con.execute("SELECT COUNT(*) FROM faces").fetchone()[0]
    total_msgs = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    con.close()
    print(
        f"Glass Compost import · added {counts['added']} · replaced {counts['replaced']} · "
        f"already there {counts['skipped']} · empty {counts['empty']}"
    )
    print(f"  yard: {db} · logs {total_logs} · messages {total_msgs}")
    print("  start the bench: python run-standalone.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
