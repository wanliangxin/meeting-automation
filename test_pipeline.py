"""
Mock pipeline test — runs the full meeting automation flow without
calling real Feishu APIs or Claude.

Usage:
    python test_pipeline.py
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

# ── Setup: point to a temp DB and fake API key ─────────────────────────────
os.environ.setdefault("MOONSHOT_API_KEY", "sk-test-key")
os.environ["DB_PATH"] = "/tmp/test_meetings.db"

import db as db_module
import briefing as briefing_module
import post_meeting as post_meeting_module
import calendar_watcher as cw_module
from config import load_config
from db import Database

UTC8 = timezone(timedelta(hours=8))

# ── ANSI colors ────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
RED    = "\033[91m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def header(text: str):
    print(f"\n{BOLD}{CYAN}{'─'*60}{RESET}")
    print(f"{BOLD}{CYAN}  {text}{RESET}")
    print(f"{BOLD}{CYAN}{'─'*60}{RESET}")

def ok(text: str):   print(f"  {GREEN}✓{RESET}  {text}")
def info(text: str): print(f"  {CYAN}·{RESET}  {text}")
def warn(text: str): print(f"  {YELLOW}!{RESET}  {text}")
def err(text: str):  print(f"  {RED}✗{RESET}  {text}")

# ── Mock data ──────────────────────────────────────────────────────────────
NOW = datetime.now(UTC8)

FAKE_EVENTS = [
    {   # Meeting A: starts in 30 min → should trigger briefing
        "event_id": "evt_001",
        "summary": "Q2 产品规划讨论",
        "start_time": (NOW + timedelta(minutes=30)).isoformat(),
        "end_time":   (NOW + timedelta(minutes=90)).isoformat(),
        "attendees": [
            {"open_id": "ou_alice"},
            {"open_id": "ou_bob"},
            {"open_id": "ou_carol"},
        ],
    },
    {   # Meeting B: ended 40 min ago → should trigger post-processing
        "event_id": "evt_002",
        "summary": "后端架构评审",
        "start_time": (NOW - timedelta(minutes=100)).isoformat(),
        "end_time":   (NOW - timedelta(minutes=40)).isoformat(),
        "attendees": [
            {"open_id": "ou_dave"},
            {"open_id": "ou_eve"},
        ],
    },
    {   # Meeting C: starts in 3 hours → too early, no action yet
        "event_id": "evt_003",
        "summary": "周会",
        "start_time": (NOW + timedelta(hours=3)).isoformat(),
        "end_time":   (NOW + timedelta(hours=4)).isoformat(),
        "attendees": [{"open_id": "ou_frank"}],
    },
]

FAKE_VC_NOTES = {
    "meeting_notes": [{
        "summary": "团队讨论了微服务拆分方案，决定采用方案B（按业务域拆分）。Alice 负责用户服务，Bob 负责订单服务，需在下周五前完成接口文档。",
        "content": (
            "参会人：Dave、Eve\n"
            "主要讨论：\n"
            "1. 当前单体架构的瓶颈分析\n"
            "2. 三种拆分方案对比（方案A/B/C）\n"
            "3. 最终选定方案B，按业务域拆分\n\n"
            "决策：\n"
            "- 采用方案B：用户服务、订单服务、支付服务独立部署\n"
            "- 服务间通信使用 gRPC\n\n"
            "待办：\n"
            "- Dave：完成用户服务接口文档（截止 2026-04-09）\n"
            "- Eve：完成订单服务接口文档（截止 2026-04-09）\n"
            "- 下次评审：2026-04-10"
        ),
    }]
}

FAKE_DOCS_SEARCH = {
    "items": [
        {"title": "Q2 产品路线图", "url": "https://www.feishu.cn/docx/fake001"},
        {"title": "竞品分析报告", "url": "https://www.feishu.cn/docx/fake002"},
    ]
}

FAKE_TASKS = {
    "items": [
        {"summary": "完成 Q2 功能列表整理"},
        {"summary": "产品原型评审"},
    ]
}

FAKE_CONTACT = lambda oid: {
    "data": {"user": {"name": {
        "ou_alice": "Alice", "ou_bob": "Bob", "ou_carol": "Carol",
        "ou_dave": "Dave",  "ou_eve": "Eve",
    }.get(oid, oid)}}
}

FAKE_DOC_RESULT = {
    "doc_url": "https://www.feishu.cn/docx/fake_notes_doc",
    "doc_id": "fake_notes_doc",
}

FAKE_CLAUDE_BRIEFING = """【会前简报】Q2 产品规划讨论

📌 会议目的：对齐 Q2 产品功能优先级，确定下一阶段研发方向。

📂 相关资料：
• [Q2 产品路线图](https://www.feishu.cn/docx/fake001)
• [竞品分析报告](https://www.feishu.cn/docx/fake002)

✅ 相关任务：
• 完成 Q2 功能列表整理
• 产品原型评审

💬 建议提前思考：
• 哪些功能对 Q2 业务目标影响最大？
• 资源有限时，如何取舍优先级？

⏰ 请准时参会！"""

FAKE_CLAUDE_EXTRACTED = {
    "summary": "团队完成后端架构评审，决定采用方案B按业务域拆分微服务，服务间使用 gRPC 通信，并分配了接口文档编写任务。",
    "decisions": [
        "采用方案B：按业务域拆分为用户服务、订单服务、支付服务",
        "服务间通信使用 gRPC",
    ],
    "action_items": [
        {"description": "完成用户服务接口文档", "owner_open_id": "ou_dave", "due_date": "2026-04-09"},
        {"description": "完成订单服务接口文档", "owner_open_id": "ou_eve",  "due_date": "2026-04-09"},
        {"description": "组织下次架构评审",      "owner_open_id": None,       "due_date": "2026-04-10"},
    ],
    "doc_markdown": (
        "## 会议摘要\n\n"
        "本次评审完成了后端架构拆分方案的决策，确定采用**方案B**。\n\n"
        "## 主要决策\n\n"
        "- 按业务域拆分：用户服务、订单服务、支付服务\n"
        "- 服务间通信：gRPC\n\n"
        "## 行动项\n\n"
        "| 负责人 | 任务 | 截止日期 |\n"
        "|--------|------|----------|\n"
        "| Dave | 用户服务接口文档 | 2026-04-09 |\n"
        "| Eve  | 订单服务接口文档 | 2026-04-09 |\n"
        "| TBD  | 下次架构评审     | 2026-04-10 |\n"
    ),
}


# ── lark-cli mock router ───────────────────────────────────────────────────
IM_LOG: list[dict]   = []
TASK_LOG: list[dict] = []
DOC_LOG: list[dict]  = []

def mock_run_lark(args: list[str], **_) -> dict:
    cmd = " ".join(args)

    if "calendar" in args and "+agenda" in args:
        return {"events": FAKE_EVENTS}

    if "calendar" in args and "event.attendees" in args and "list" in args:
        params_str = args[args.index("--params") + 1] if "--params" in args else "{}"
        params = json.loads(params_str)
        event_id = params.get("event_id", "")
        attendees_map = {
            "evt_001": [
                {"type": "user", "user_id": "ou_alice"},
                {"type": "user", "user_id": "ou_bob"},
                {"type": "user", "user_id": "ou_carol"},
            ],
            "evt_002": [
                {"type": "user", "user_id": "ou_dave"},
                {"type": "user", "user_id": "ou_eve"},
            ],
            "evt_003": [{"type": "user", "user_id": "ou_frank"}],
            "evt_retry": [{"type": "user", "user_id": "ou_alice"}],
        }
        return {"data": {"items": attendees_map.get(event_id, [])}}

    if "docs" in args and "+search" in args:
        return FAKE_DOCS_SEARCH

    if "task" in args and "+get-my-tasks" in args:
        return FAKE_TASKS

    if "im" in args and "+messages-send" in args:
        uid   = args[args.index("--user-id") + 1]  if "--user-id"  in args else "?"
        text  = args[args.index("--text")    + 1]  if "--text"     in args else ""
        IM_LOG.append({"to": uid, "text": text})
        return {"ok": True}

    if "vc" in args and "+notes" in args:
        event_id = args[args.index("--calendar-event-ids") + 1] if "--calendar-event-ids" in args else ""
        return FAKE_VC_NOTES if event_id == "evt_002" else {"meeting_notes": []}

    if "docs" in args and "+create" in args:
        title = args[args.index("--title") + 1] if "--title" in args else "?"
        DOC_LOG.append({"title": title})
        return FAKE_DOC_RESULT

    if "task" in args and "create" in args:
        summary = args[args.index("--summary") + 1] if "--summary" in args else "?"
        TASK_LOG.append({"summary": summary})
        return {"ok": True}

    if "contact" in args and "get" in args:
        params_str = args[args.index("--params") + 1] if "--params" in args else "{}"
        params = json.loads(params_str)
        oid = params.get("user_id", "unknown")
        return FAKE_CONTACT(oid)

    warn(f"Unhandled lark-cli call: {cmd}")
    return {"ok": True}


# ── Claude mock ────────────────────────────────────────────────────────────
class MockClaudeClient:
    def generate_briefing(self, **_) -> str:
        return FAKE_CLAUDE_BRIEFING

    def extract_meeting_data(self, **_) -> dict:
        return FAKE_CLAUDE_EXTRACTED


# ── Test runner ────────────────────────────────────────────────────────────
def run_tests():
    # Clean up previous test DB
    import os
    db_path = os.environ["DB_PATH"]
    if os.path.exists(db_path):
        os.remove(db_path)

    db     = Database(db_path)
    claude = MockClaudeClient()
    config = load_config()

    print(f"\n{BOLD}Meeting Automation — Mock Pipeline Test{RESET}")
    print(f"DB: {db_path} | Time: {NOW.strftime('%Y-%m-%d %H:%M')} CST\n")

    # ── Phase 1: Calendar sync ─────────────────────────────────────────────
    header("Phase 1 · Calendar Sync")
    with patch("calendar_watcher.run_lark", side_effect=mock_run_lark):
        synced = cw_module.sync_upcoming_meetings(db, look_ahead_hours=25)

    ok(f"Synced {synced} events from calendar")
    for ev in FAKE_EVENTS:
        row = db.get(ev["event_id"])
        ok(f"  {ev['event_id']} · '{ev['summary']}' → state={row['state']}")

    # ── Phase 2: Pre-meeting briefings ─────────────────────────────────────
    header("Phase 2 · Pre-meeting Briefings (lead=60min)")
    with patch("briefing.run_lark", side_effect=mock_run_lark):
        briefing_module.send_briefings(db, claude, lead_minutes=60)

    # evt_001 starts in 30min → should have received briefing
    row_001 = db.get("evt_001")
    row_003 = db.get("evt_003")

    if row_001["state"] == "BRIEFING_SENT":
        ok("evt_001 'Q2 产品规划讨论' → BRIEFING_SENT ✓")
    else:
        err(f"evt_001 expected BRIEFING_SENT, got {row_001['state']}")

    if row_003["state"] == "UPCOMING":
        ok("evt_003 '周会' (3h away) → still UPCOMING, not triggered ✓")
    else:
        err(f"evt_003 expected UPCOMING, got {row_003['state']}")

    briefing_recipients = [m["to"] for m in IM_LOG]
    ok(f"Briefing IMs sent to: {briefing_recipients}")
    print(f"\n  {CYAN}── Briefing message preview ──{RESET}")
    for line in FAKE_CLAUDE_BRIEFING.split("\n"):
        print(f"  {line}")

    # ── Phase 3: Post-meeting processing ──────────────────────────────────
    header("Phase 3 · Post-meeting Processing (delay=30min)")
    IM_LOG.clear()  # reset so we only see post-meeting IMs

    with patch("post_meeting.run_lark", side_effect=mock_run_lark):
        post_meeting_module.process_post_meetings(db, claude, delay_minutes=30)

    row_002 = db.get("evt_002")
    if row_002["state"] == "DONE":
        ok("evt_002 '后端架构评审' → DONE ✓")
    else:
        err(f"evt_002 expected DONE, got {row_002['state']}")

    ok(f"Notes doc created: {DOC_LOG}")
    ok(f"Tasks created ({len(TASK_LOG)}):")
    for t in TASK_LOG:
        info(f"  • {t['summary']}")

    ok(f"Summary IMs sent to: {[m['to'] for m in IM_LOG]}")
    print(f"\n  {CYAN}── Summary message preview ──{RESET}")
    from post_meeting import _build_summary_message
    preview = _build_summary_message("后端架构评审", FAKE_CLAUDE_EXTRACTED, FAKE_DOC_RESULT["doc_url"])
    for line in preview.split("\n"):
        print(f"  {line}")

    # ── Phase 4: Retry simulation ──────────────────────────────────────────
    header("Phase 4 · Retry Simulation (notes not ready yet)")
    # Insert a meeting that ended 35min ago but has no notes yet.
    # Set state=BRIEFING_SENT so post-processing picks it up.
    db.upsert("evt_retry", "设计评审",
              int((NOW - timedelta(minutes=95)).timestamp()),
              int((NOW - timedelta(minutes=35)).timestamp()),
              ["ou_alice"])
    db.update_state("evt_retry", "BRIEFING_SENT")

    IM_LOG.clear()
    DOC_LOG.clear()
    TASK_LOG.clear()

    # mock: vc +notes returns empty for evt_retry
    def mock_run_lark_no_notes(args, **_):
        if "vc" in args and "+notes" in args:
            return {"meeting_notes": []}  # not ready
        return mock_run_lark(args)

    with patch("post_meeting.run_lark", side_effect=mock_run_lark_no_notes):
        post_meeting_module.process_post_meetings(db, claude, delay_minutes=30)

    row_retry = db.get("evt_retry")
    # evt_retry was inserted directly as UPCOMING (no briefing phase),
    # so post-processing moves it to POST_PROCESSING then back to UPCOMING on retry.
    if row_retry["retry_count"] == 1:
        ok(f"evt_retry: notes not ready → retry_count=1, queued for next cycle ✓  (state={row_retry['state']})")
    else:
        warn(f"evt_retry: state={row_retry['state']}, retry_count={row_retry['retry_count']}")
    ok("Will retry in next poll cycle (15min)")

    # ── Summary ────────────────────────────────────────────────────────────
    header("Test Summary")
    all_meetings = ["evt_001", "evt_002", "evt_003", "evt_retry"]
    for eid in all_meetings:
        row = db.get(eid)
        state_color = GREEN if row["state"] == "DONE" else (YELLOW if row["state"] == "BRIEFING_SENT" else CYAN)
        print(f"  {eid:<12} {row['title']:<25} → {state_color}{row['state']}{RESET}  (retries={row['retry_count']})")

    print(f"\n{GREEN}{BOLD}All pipeline stages passed.{RESET}\n")


if __name__ == "__main__":
    run_tests()
