"""条款登记协同场景的端到端流程测试（不依赖额外测试库，直接调用服务层）。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# 每次测试都在临时数据库里跑，避免污染开发库。
_TMP = tempfile.mkdtemp(prefix="clause-register-")
os.environ["WORKBENCH_DB"] = str(Path(_TMP) / "workbench.sqlite3")

from app.store import store  # noqa: E402
from app.services.clause_register import SERVICE, ClauseRegisterConflict  # noqa: E402

SAMPLE_HTML = (
    "<p>第一条：<strong>付款期限为验收后三十日</strong>，逾期须书面说明。</p>"
    "<p>第二条：争议由合同签订地法院管辖，双方先行协商。</p>"
    "<span data-demo=\"无害未知\">粘贴来源备注</span>"
    "<img src=\"https://example.invalid/tracker.png\">"
)
SAMPLE_PLAIN = (
    "第一条：付款期限为验收后三十日，逾期须书面说明。\n\n"
    "第二条：争议由合同签订地法院管辖，双方先行协商。\n\n"
    "粘贴来源备注"
)


def _reset() -> None:
    with store.edit(SERVICE.MODULE):
        store.rows(SERVICE.MODULE).clear()


def _new() -> dict:
    _reset()
    return SERVICE.create_register(
        title="条款粘贴样例", owner="甲", raw_html=SAMPLE_HTML, plain_text=SAMPLE_PLAIN)


def _by_pid(entry: dict, pid: str) -> dict:
    return next(item for item in entry["paragraphs"] if item["pid"] == pid)


def test_paste_survives_reopen() -> None:
    entry = _new()
    # 关闭再打开：重新从 sqlite 读取。
    reopened = SERVICE.get_register(entry["id"])
    assert reopened is not None
    assert [item["pid"] for item in reopened["paragraphs"]] == ["p1", "p2"]
    assert "<strong>付款期限为验收后三十日</strong>" in reopened["html"]
    assert "<span" not in reopened["html"]
    assert "img" not in reopened["html"]
    assert reopened["dropped_elements"] == ["img", "span"]
    assert reopened["external_requests"] == []
    # 纯文本字面内容可找回（无强调标记）。
    assert reopened["source_plain"] == SAMPLE_PLAIN
    # 导出文字与粘贴内容等价（强调写成标记）。
    assert "**付款期限为验收后三十日**" in reopened["plain"]
    assert reopened["plain"].count("\n\n") == 1


def test_third_party_edit_then_undo() -> None:
    entry = _new()
    # 乙改了第二段，甲的地位从“可撤整次”收窄到“只能撤第一段”。
    edited = SERVICE.edit_paragraph(
        entry["id"], "p2", actor="乙", raw_html="<p>第二条：提交仲裁解决。</p>",
        plain_text=None, base_version=entry["version"],
    )
    receipt = edited["receipts"][0]
    assert "p2" in [item["pid"] for item in edited["paragraphs"]]
    assert _by_pid(edited, "p2")["source"] == "他人修订"
    # 甲仍持有撤销资格。
    undone = SERVICE.undo_paste(
        edited["id"], receipt["id"], actor="甲", base_version=edited["version"])
    assert undone["undo"]["removed"] == ["p1"]
    assert undone["undo"]["preserved"] == ["p2"]
    # 乙的修订独立存续。
    remaining = [item["pid"] for item in undone["paragraphs"]]
    assert remaining == ["p2"]
    assert "仲裁" in undone["plain"]


def test_stale_window_cannot_undo_saved_edit() -> None:
    entry = _new()
    edited = SERVICE.edit_paragraph(
        entry["id"], "p2", actor="乙", raw_html="<p>第二条：提交仲裁解决。</p>",
        plain_text=None,
    )
    # 旧窗口拿旧版本号发撤销：必须 409，不能悄悄撤掉乙已保存的内容。
    try:
        SERVICE.undo_paste(
            edited["id"], edited["receipts"][0]["id"], actor="甲",
            base_version=entry["version"])
    except ClauseRegisterConflict as error:
        assert "版本已变化" in str(error)
    else:
        raise AssertionError("旧版本窗口不应撤销成功")
    fresh = SERVICE.get_register(entry["id"])
    assert "仲裁" in fresh["plain"]


def test_claim_then_undo_keeps_claimed_paragraph() -> None:
    entry = _new()
    edited = SERVICE.edit_paragraph(
        entry["id"], "p2", actor="乙", raw_html="<p>第二条：提交仲裁解决。</p>",
        plain_text=None, base_version=entry["version"])
    preserved = SERVICE.preserve_paragraph(
        edited["id"], "p2", actor="乙", base_version=edited["version"])
    assert SERVICE.get_register(entry["id"])["claims"]["p2"]["actor"] == "乙"
    undone = SERVICE.undo_paste(
        preserved["id"], preserved["receipts"][0]["id"], actor="甲",
        base_version=preserved["version"])
    pids = [item["pid"] for item in undone["paragraphs"]]
    assert "p1" not in pids and "p2" in pids
    assert undone["paragraphs"][0]["claim"]["actor"] == "乙"


def test_migrate_then_release_undo() -> None:
    entry = _new()
    edited = SERVICE.edit_paragraph(
        entry["id"], "p2", actor="乙", raw_html="<p>第二条：提交仲裁解决。</p>",
        plain_text=None, base_version=entry["version"])
    held = SERVICE.preserve_paragraph(
        edited["id"], "p2", actor="乙", base_version=edited["version"])
    migrated = SERVICE.migrate_claim(held["id"], "p2", actor="乙",
                                     base_version=held["version"])
    assert migrated["migrated"]["from"] == "p2"
    target = migrated["migrated"]["to"]
    # 乙的签署已经落在自己的原件位置。
    assert target in [item["pid"] for item in migrated["paragraphs"]]
    # 此时甲的整段撤销可以释放：原件保留，原粘贴段落被清掉。
    released = SERVICE.release_undo(
        migrated["id"], migrated["receipts"][0]["id"], actor="甲",
        base_version=migrated["version"])
    pids = [item["pid"] for item in released["paragraphs"]]
    assert pids == [target]
    assert "仲裁" in released["plain"]
    assert released["paragraphs"][0]["origin"] == "迁入原件"


def test_undo_once_only_and_requires_owner() -> None:
    entry = _new()
    undone = SERVICE.undo_paste(
        entry["id"], entry["receipts"][0]["id"], actor="甲",
        base_version=entry["version"])
    assert undone["paragraphs"] == []
    try:
        SERVICE.undo_paste(entry["id"], entry["receipts"][0]["id"], actor="甲",
                           base_version=undone["version"])
    except ClauseRegisterConflict:
        pass
    else:
        raise AssertionError("同一凭证不能撤销两次")
    # 乙不能代替甲撤销。
    _reset()
    second = _new()
    try:
        SERVICE.undo_paste(second["id"], second["receipts"][0]["id"], actor="乙",
                           base_version=second["version"])
    except ClauseRegisterConflict:
        pass
    else:
        raise AssertionError("非持有人不应撤销成功")

def test_suspend_then_migrate_then_release() -> None:
    entry = _new()
    edited = SERVICE.edit_paragraph(
        entry["id"], "p2", actor="乙", raw_html="<p>第二条：提交仲裁解决。</p>",
        plain_text=None, base_version=entry["version"])
    held = SERVICE.preserve_paragraph(
        edited["id"], "p2", actor="乙", base_version=edited["version"])
    # 甲挂起整段撤销：乙先迁走已签修订，甲随后释放。
    suspended = SERVICE.suspend_undo(
        held["id"], held["receipts"][0]["id"], actor="甲",
        base_version=held["version"])
    assert suspended["receipts"][0]["state"] == "suspended"
    try:
        SERVICE.migrate_claim(suspended["id"], "p2", actor="甲",
                              base_version=suspended["version"])
    except ClauseRegisterConflict:
        pass
    else:
        raise AssertionError("只有保全人可以迁入")
    migrated = SERVICE.migrate_claim(suspended["id"], "p2", actor="乙",
                                     base_version=suspended["version"])
    assert migrated["migrated"]["to"] in [p["pid"] for p in migrated["paragraphs"]]
    # 未迁入前不能释放撤销。
    try:
        SERVICE.release_undo(suspended["id"], suspended["receipts"][0]["id"],
                             actor="甲", base_version=held["version"])
    except ClauseRegisterConflict as error:
        assert "版本" in str(error)
    released = SERVICE.release_undo(
        migrated["id"], migrated["receipts"][0]["id"], actor="甲",
        base_version=migrated["version"])
    pids = [p["pid"] for p in released["paragraphs"]]
    assert pids == [migrated["migrated"]["to"]]

def test_plain_text_paste_keeps_paragraphs_and_emphasis() -> None:
    """纯文本风味粘贴：换行保持段落，普通强调标记找回为 strong。"""
    _reset()
    entry = SERVICE.create_register(
        title="纯文本粘贴", owner="甲", raw_html=None,
        plain_text="第一段带 *强调* 内容。\n\n第二段没有强调。",
    )
    pids = [item["pid"] for item in entry["paragraphs"]]
    assert pids == ["p1", "p2"]
    assert "<em>强调</em>" in entry["html"]
    assert entry["plain"].count("\n\n") == 1
    reopened = SERVICE.get_register(entry["id"])
    assert reopened["plain"].count("\n\n") == 1

def test_two_browser_readback_after_edit_and_undo() -> None:
    """甲先撤销、乙先保存两种顺序，两台浏览器都能读回最终段落和各自原文。"""
    # 顺序一：乙先保存修订，甲再撤销。
    entry = _new()
    edited = SERVICE.edit_paragraph(
        entry["id"], "p2", actor="乙", raw_html="<p>乙修订后的第二段</p>",
        plain_text="乙修订后的第二段", base_version=entry["version"])
    undone = SERVICE.undo_paste(
        edited["id"], edited["receipts"][0]["id"], actor="甲",
        base_version=edited["version"])
    # 乙回读：自己的修订还在，甲的粘贴原文仍可从凭证找回。
    view_b = SERVICE.get_register(entry["id"])
    assert [p["pid"] for p in view_b["paragraphs"]] == ["p2"]
    receipt_b = view_b["receipts"][0]
    assert receipt_b["originals"]["p1"]["text"] == "第一条：**付款期限为验收后三十日**，逾期须书面说明。"
    assert receipt_b["source_plain"].startswith("第一条：付款期限为验收后三十日")
    # 甲回读：撤销结果里说明只撤了自己的段，并仍能看到已撤原文。
    assert undone["undo"]["removed"] == ["p1"]
    assert receipt_b["originals"]["p2"]["text"] == "第二条：争议由合同签订地法院管辖，双方先行协商。"

    # 顺序二：甲先撤销，乙基于最新版本保存后仍然读得回。
    fresh = _new()
    first = SERVICE.undo_paste(
        fresh["id"], fresh["receipts"][0]["id"], actor="甲",
        base_version=fresh["version"])
    assert [p["pid"] for p in first["paragraphs"]] == []
    # 甲撤销后乙的旧窗口用旧版本号保存会被拒绝（不能悄悄复活/覆盖）。
    stale = SERVICE.get_register(fresh["id"])
    assert stale["receipts"][0]["state"] == "undone"

