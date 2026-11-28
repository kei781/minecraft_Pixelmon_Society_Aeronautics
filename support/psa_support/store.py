from __future__ import annotations
import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .config import Config
from .models import Decision


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS messages (
          id TEXT PRIMARY KEY, guild TEXT NOT NULL, channel TEXT NOT NULL, author TEXT NOT NULL,
          question TEXT NOT NULL, created REAL NOT NULL, day TEXT NOT NULL, status TEXT NOT NULL,
          decision TEXT, parts TEXT, sent_parts INTEGER NOT NULL DEFAULT 0, ticket INTEGER,
          origin_ticket INTEGER, retry_root TEXT);
        CREATE TABLE IF NOT EXISTS tickets (
          id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, title TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'suspected', snapshot TEXT NOT NULL,
          details TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS reports (
          ticket INTEGER NOT NULL, message TEXT NOT NULL UNIQUE, url TEXT NOT NULL,
          details TEXT NOT NULL, FOREIGN KEY(ticket) REFERENCES tickets(id));
        CREATE TABLE IF NOT EXISTS updates (
          id INTEGER PRIMARY KEY, ticket INTEGER NOT NULL, status TEXT NOT NULL,
          summary TEXT NOT NULL, evidence TEXT NOT NULL, created REAL NOT NULL,
          notified INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS reply_links (
          message TEXT PRIMARY KEY, ticket INTEGER NOT NULL, author TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS retry_links (
          message TEXT PRIMARY KEY, original TEXT NOT NULL, author TEXT NOT NULL,
          claimed_by TEXT, root TEXT);
        CREATE TABLE IF NOT EXISTS message_sources (
          message TEXT PRIMARY KEY, snapshot TEXT NOT NULL, labels TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS notification_deliveries (
          update_id INTEGER NOT NULL, author TEXT NOT NULL, PRIMARY KEY(update_id,author));
        CREATE INDEX IF NOT EXISTS messages_author_time ON messages(author, created);
        CREATE INDEX IF NOT EXISTS tickets_fingerprint ON tickets(fingerprint);
        """)
        if 'origin_ticket' not in {row['name'] for row in self.db.execute('PRAGMA table_info(messages)')}:
            self.db.execute('ALTER TABLE messages ADD COLUMN origin_ticket INTEGER')
        if 'retry_root' not in {row['name'] for row in self.db.execute('PRAGMA table_info(messages)')}:
            self.db.execute('ALTER TABLE messages ADD COLUMN retry_root TEXT')
        if 'claimed_by' not in {row['name'] for row in self.db.execute('PRAGMA table_info(retry_links)')}:
            self.db.execute('ALTER TABLE retry_links ADD COLUMN claimed_by TEXT')
        if 'root' not in {row['name'] for row in self.db.execute('PRAGMA table_info(retry_links)')}:
            self.db.execute('ALTER TABLE retry_links ADD COLUMN root TEXT')
        self.db.execute('UPDATE retry_links SET root=original WHERE root IS NULL')
        self.db.commit()
        path.chmod(0o600)

    def bind(self, cfg: Config):
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS scope (id INTEGER PRIMARY KEY CHECK(id=1), guild TEXT NOT NULL, channel TEXT NOT NULL)")
            self.db.execute("INSERT OR IGNORE INTO scope VALUES(1,?,?)", (str(cfg.guild_id),str(cfg.channel_id)))
            row = self.db.execute("SELECT guild,channel FROM scope WHERE id=1").fetchone()
            if (row['guild'],row['channel']) != (str(cfg.guild_id),str(cfg.channel_id)):
                raise ValueError("Database belongs to another guild/channel; choose a new database")

    def reserve(self, cfg: Config, message: str, author: str, question: str, now=None,
                origin_ticket=None, retry_root=None):
        now = time.time() if now is None else now
        day = datetime.fromtimestamp(now, ZoneInfo("Asia/Seoul")).date().isoformat()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._recover_processing(now-390)
            self.db.execute("DELETE FROM messages WHERE ticket IS NULL AND status IN ('sent','error') AND created<?", (now-7*86400,))
            self.db.execute("DELETE FROM retry_links WHERE NOT EXISTS (SELECT 1 FROM messages WHERE id=retry_links.original)")
            self.db.execute("DELETE FROM message_sources WHERE NOT EXISTS (SELECT 1 FROM messages WHERE id=message_sources.message)")
            if self.db.execute("SELECT 1 FROM messages WHERE id=?", (message,)).fetchone():
                return "duplicate"
            recent = self.db.execute("SELECT MAX(created) FROM messages WHERE author=?", (author,)).fetchone()[0]
            if recent is not None and now-recent < cfg.user_cooldown_seconds:
                return "cooldown"
            if self.db.execute("SELECT COUNT(*) FROM messages WHERE day=?", (day,)).fetchone()[0] >= cfg.daily_request_limit:
                return "daily_limit"
            if self.db.execute("SELECT COUNT(*) FROM messages WHERE status='processing'").fetchone()[0] >= cfg.max_parallel_requests:
                return "busy"
            self.db.execute("INSERT INTO messages(id,guild,channel,author,question,created,day,status,origin_ticket,retry_root) VALUES(?,?,?,?,?,?,?,'processing',?,?)",
                            (message,str(cfg.guild_id),str(cfg.channel_id),author,question,now,day,origin_ticket,retry_root))
        return "accepted"

    def history(self, author: str, before: float):
        rows = self.db.execute("SELECT question,decision FROM messages WHERE author=? AND created<? AND created>? AND status IN ('ready','sent') ORDER BY created DESC LIMIT 4",
                               (author,before,before-6*3600)).fetchall()
        return [{"question": r["question"], "answer": json.loads(r["decision"])["answer"]}
                for r in reversed(rows) if r["decision"]]

    def _recover_processing(self, before: float):
        notice = '문의 처리 중 봇이 재시작됐습니다. 질문은 보관했지만 답변과 티켓 접수는 완료되지 않았습니다. 이 답변에 `재시도`라고 답장하면 같은 질문을 다시 확인합니다.'
        self.db.execute("UPDATE messages SET status='ready',parts=?,sent_parts=0 WHERE status='processing' AND created<?",
                        (json.dumps([notice],ensure_ascii=False),before))

    def recover_processing(self):
        # A service instance owns all in-flight work; setup runs once before receiving messages.
        with self.db:
            self._recover_processing(float('inf'))
            self.db.execute('UPDATE retry_links SET claimed_by=NULL WHERE claimed_by IS NOT NULL')

    def ticket_for_reply(self, reference: str, author: str):
        row = self.db.execute("""SELECT t.id FROM tickets t JOIN (
          SELECT ticket,author FROM messages WHERE id=?
          UNION ALL SELECT ticket,author FROM reply_links WHERE message=?
        ) r ON r.ticket=t.id WHERE r.author=?
        AND t.status IN ('suspected','investigating','needs_information') LIMIT 1""",
                              (reference,reference,author)).fetchone()
        return row[0] if row else None

    def ticket_context(self, ticket: int, author: str):
        rows = self.db.execute("SELECT question,decision FROM messages WHERE ticket=? AND author=? ORDER BY created DESC LIMIT 4",
                               (ticket,author)).fetchall()
        history = [{"question":r['question'],"answer":json.loads(r['decision'])['answer']}
                   for r in reversed(rows) if r['decision']]
        update = self.db.execute("SELECT summary FROM updates WHERE ticket=? ORDER BY id DESC LIMIT 1",(ticket,)).fetchone()
        if update:
            history.append({"question":f"PSA-{ticket:04d} 운영자 확인 요청", "answer":update['summary']})
        return history

    def link_reply(self, message: str, ticket: int, author: str):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO reply_links VALUES(?,?,?)",(message,ticket,author))

    def link_retry(self, message: str, original: str, author: str):
        with self.db:
            row = self.db.execute('SELECT COALESCE(retry_root,id) AS root FROM messages WHERE id=? AND author=?',
                                  (original,author)).fetchone()
            if row:
                self.db.execute("INSERT OR IGNORE INTO retry_links(message,original,author,root) VALUES(?,?,?,?)",
                                (message,original,author,row['root']))

    def retry_question(self, reference: str, author: str):
        row = self.db.execute("""SELECT original.question, original.origin_ticket, r.root FROM retry_links r
          JOIN messages original ON original.id=r.original
          WHERE r.message=? AND r.author=? AND original.author=?
          AND r.claimed_by IS NULL
          AND NOT EXISTS (SELECT 1 FROM retry_links busy
            WHERE busy.root=r.root AND busy.claimed_by IS NOT NULL)
          AND original.decision IS NULL AND original.status IN ('ready','sent')
          AND (original.origin_ticket IS NULL OR EXISTS (
            SELECT 1 FROM tickets t JOIN messages m ON m.ticket=t.id
            WHERE t.id=original.origin_ticket AND m.author=original.author
            AND t.status IN ('suspected','investigating','needs_information')))""",
          (reference,author,author)).fetchone()
        return {'question':row['question'], 'ticket':row['origin_ticket'], 'root':row['root']} if row else None

    def claim_retry(self, reference: str, author: str, claim: str):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            retry = self.retry_question(reference,author)
            if retry is None:
                return None
            updated = self.db.execute('UPDATE retry_links SET claimed_by=? WHERE message=? AND author=? AND claimed_by IS NULL',
                                      (claim,reference,author))
            return retry if updated.rowcount == 1 else None

    def release_retry(self, reference: str, author: str, claim: str):
        with self.db:
            self.db.execute('UPDATE retry_links SET claimed_by=NULL WHERE message=? AND author=? AND claimed_by=?',
                            (reference,author,claim))

    def consume_retry(self, reference: str, author: str, claim: str):
        with self.db:
            row = self.db.execute('SELECT root FROM retry_links WHERE message=? AND author=? AND claimed_by=?',
                                  (reference,author,claim)).fetchone()
            if row:
                self.db.execute('DELETE FROM retry_links WHERE root=? AND author=?',(row['root'],author))

    def finish(self, message: str, decision: Decision, snapshot: str, source_labels: list[str], related_ticket=None):
        now = time.time()
        if decision.category in ('off_topic','benefit_request'):
            related_ticket = None
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT * FROM messages WHERE id=?", (message,)).fetchone()
            if row is None or row["status"] != "processing":
                raise ValueError("message is not being processed")
            ticket_id = related_ticket
            if ticket_id is not None:
                if not self.db.execute("SELECT 1 FROM tickets t JOIN messages m ON m.ticket=t.id WHERE t.id=? AND m.author=? AND t.status IN ('suspected','investigating','needs_information')",(ticket_id,row['author'])).fetchone():
                    raise ValueError('follow-up ticket is unavailable for this author')
                self.db.execute("UPDATE tickets SET updated=?,status=CASE WHEN status='needs_information' THEN 'suspected' ELSE status END WHERE id=?",(now,ticket_id))
            elif decision.category == "suspected_bug":
                title = decision.title.strip() or row["question"][:100]
                fingerprint = hashlib.sha256((snapshot+re.sub(r"\s+", "", title.lower())).encode()).hexdigest()
                existing = self.db.execute("SELECT id FROM tickets WHERE fingerprint=? AND status IN ('suspected','investigating','needs_information') ORDER BY id LIMIT 1", (fingerprint,)).fetchone()
                details = decision.model_dump_json()
                if existing:
                    ticket_id = existing[0]
                    self.db.execute("UPDATE tickets SET updated=? WHERE id=?", (now,ticket_id))
                else:
                    ticket_id = self.db.execute("INSERT INTO tickets(fingerprint,title,snapshot,details,created,updated) VALUES(?,?,?,?,?,?)",
                                               (fingerprint,title,snapshot,details,now,now)).lastrowid
            if ticket_id is not None:
                url = f"https://discord.com/channels/{row['guild']}/{row['channel']}/{message}"
                self.db.execute("INSERT INTO reports VALUES(?,?,?,?)", (ticket_id,message,url,decision.model_dump_json()))
            text = decision.answer
            if ticket_id is not None:
                label = '추가 정보 기록' if related_ticket is not None else '버그 의심 접수'
                text += f"\n\n🔎 {label} **PSA-{ticket_id:04d}**\n한국 시간 새벽 4시 작업 대상입니다. 해결 시점은 조사 결과에 따라 달라집니다. 추가 정보는 이 답변에 답장해 주세요."
            # Discord counts UTF-16 units; keep chunks below 2000 even with emoji.
            parts, current, units = [], [], 0
            for char in text:
                size = len(char.encode('utf-16-le'))//2
                if units + size > 1800:
                    parts.append(''.join(current)); current, units = [], 0
                current.append(char); units += size
            if current:
                parts.append(''.join(current))
            self.db.execute("UPDATE messages SET status='ready',decision=?,parts=?,ticket=? WHERE id=?",
                            (decision.model_dump_json(),json.dumps(parts,ensure_ascii=False),ticket_id,message))
            self.db.execute("INSERT OR REPLACE INTO message_sources VALUES(?,?,?)",
                            (message,snapshot,json.dumps(source_labels,ensure_ascii=False)))
        return ticket_id

    def fail(self, message: str, related_ticket=None):
        notice = ('자료 확인 시간이 초과되거나 오류가 발생했습니다. 질문은 보관했지만 답변과 티켓 접수는 '
                  '완료되지 않았습니다. 이 답변에 `재시도`라고 답장하면 같은 질문을 다시 확인합니다.')
        with self.db:
            self.db.execute("UPDATE messages SET status='ready',parts=?,sent_parts=0,origin_ticket=? WHERE id=? AND status='processing'",
                            (json.dumps([notice],ensure_ascii=False),related_ticket,message))

    def pending(self):
        return self.db.execute("SELECT * FROM messages WHERE status='ready' ORDER BY created LIMIT 20").fetchall()

    def sent_part(self, message: str):
        with self.db:
            row = self.db.execute("SELECT parts,sent_parts FROM messages WHERE id=?", (message,)).fetchone()
            count = row['sent_parts']+1
            status = 'sent' if count >= len(json.loads(row['parts'])) else 'ready'
            self.db.execute("UPDATE messages SET sent_parts=?,status=? WHERE id=?", (count,status,message))

    def tickets(self, include_closed=False):
        clause = "" if include_closed else "WHERE status NOT IN ('resolved','not_a_bug')"
        result = []
        for row in self.db.execute(f"SELECT * FROM tickets {clause} ORDER BY created"):
            ticket = dict(row); ticket['details'] = json.loads(ticket['details'])
            ticket['reports'] = [dict(r) | {'untrusted_user_report': True} for r in self.db.execute("""
              SELECT r.*,m.question AS original_text,m.created AS received_at,m.author AS reporter_id
              FROM reports r JOIN messages m ON m.id=r.message WHERE r.ticket=? ORDER BY m.created
              """, (row['id'],))]
            ticket['updates'] = [dict(r) for r in self.db.execute("SELECT * FROM updates WHERE ticket=? ORDER BY id", (row['id'],))]
            result.append(ticket)
        return result

    def update_ticket(self, ticket: int, status: str, summary: str, evidence: str):
        if status not in ('investigating','needs_information','resolved','not_a_bug'):
            raise ValueError("invalid ticket status")
        if not summary.strip() or not evidence.strip():
            raise ValueError("every status update requires a summary and evidence")
        if len(summary.encode('utf-16-le'))//2 > 1400:
            raise ValueError('summary must fit 1400 Discord UTF-16 units; put longer details in evidence')
        with self.db:
            if not self.db.execute("SELECT 1 FROM tickets WHERE id=?", (ticket,)).fetchone():
                raise ValueError("unknown ticket")
            self.db.execute("UPDATE tickets SET status=?,updated=? WHERE id=?", (status,time.time(),ticket))
            self.db.execute("INSERT INTO updates(ticket,status,summary,evidence,created) VALUES(?,?,?,?,?)",
                            (ticket,status,summary,evidence,time.time()))

    def notifications(self):
        return self.db.execute("""SELECT u.*,m.id AS report_message,m.author AS report_author
          FROM updates u JOIN messages m ON m.id=(SELECT m2.id FROM messages m2
          WHERE m2.ticket=u.ticket AND m2.author=m.author ORDER BY m2.created LIMIT 1)
          WHERE u.notified=0 AND NOT EXISTS (SELECT 1 FROM notification_deliveries d
          WHERE d.update_id=u.id AND d.author=m.author) ORDER BY u.id,m.created LIMIT 10""").fetchall()

    def notified(self, update: int, author: str):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO notification_deliveries VALUES(?,?)',(update,author))
            self.db.execute("""UPDATE updates SET notified=1 WHERE id=? AND NOT EXISTS (
              SELECT 1 FROM messages m WHERE m.ticket=updates.ticket AND NOT EXISTS (
              SELECT 1 FROM notification_deliveries d WHERE d.update_id=updates.id AND d.author=m.author))""",(update,))
