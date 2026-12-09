"""条款登记服务：受限粘贴、段落原文、协同撤销与签署保全。

粘贴进来的正文只保留段落和普通强调（见 app.rich_text），原始纯文本单独保存，
用于导出与查看。段落是可寻址的（pid），每次粘贴生成一份 receipt / 撤销凭证，
撤销只回退该凭证生效时仍在原位的段落；被别人改过或签成有效条款的段落会被保留。
"""
from __future__ import annotations

from typing import Any

from app.rich_text import (
    canonical_text,
    sanitize_clipboard,
    sanitize_paragraph,
)
from app.store import store


class ClauseRegisterConflict(Exception):
    """并发冲突：版本号或段落状态已变化，调用方应重新读取后再试。"""


class ClauseRegisterService:
    MODULE = "clause_register"
    ENTITY = "条款登记"
    LIST_FIELDS = [
        "条款标题", "登记人", "登记编号", "条款状态", "生效版本", "来源说明",
    ]
    PENDING_STATUS = "待确认"
    CONFIRMED_STATUS = "已确认"

    # ------------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------------
    def list_entries(self, offset: int = 0, limit: int = 200) -> tuple[list[dict[str, Any]], int]:
        rows = sorted(store.rows(self.MODULE), key=lambda row: int(row.get("id", 0)))
        visible = [
            {
                "id": row["id"],
                "条款标题": row.get("title", ""),
                "登记人": row.get("owner", ""),
                "登记编号": row.get("code", ""),
                "条款状态": row.get("status", ""),
                "生效版本": f"V{row.get('revision', 1)}",
                "来源说明": row.get("source_note", ""),
                "段落数": len(row.get("paragraphs", [])),
                "version": row.get("version", 1),
            }
            for row in rows
        ]
        return visible[offset:offset + limit], len(visible)

    def get_register(self, register_id: int) -> dict[str, Any] | None:
        row = self._find(register_id)
        if row is None:
            return None
        return self._render(row)

    def list_receipts(self, register_id: int, actor: str | None = None) -> list[dict[str, Any]]:
        row = self._find(register_id)
        if row is None:
            return []
        return [self._render_receipt(item) for item in row.get("receipts", [])
                if not actor or item.get("actor") == actor]

    # ------------------------------------------------------------------
    # 写入
    # ------------------------------------------------------------------
    def create_register(self, *, title: str, owner: str, raw_html: str | None,
                        plain_text: str | None) -> dict[str, Any]:
        clean = sanitize_clipboard(raw_html, plain_text)
        paragraphs = clean["paragraphs"]
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry = self._next_row(rows)
            entry.update({
                "title": title.strip(),
                "owner": owner.strip() or "未署名",
                "code": f"CLRG-{entry['id']:04d}",
                "status": self.PENDING_STATUS,
                "status_source": None,
                "revision": 1,
                "version": 1,
                "source_note": "",
                "paragraphs": paragraphs,
                "statuses": {},
                "claims": {},
                "receipts": [],
                "events": [],
                "source_plain": clean["source_plain"],
                "clean_plain": clean["plain"],
                "dropped_elements": clean["dropped_elements"],
            })
            receipt = self._new_receipt(
                entry, actor=entry["owner"], paragraphs=paragraphs,
                kind="粘贴", status_before=self.PENDING_STATUS,
                source_plain=clean["source_plain"], raw_html=raw_html or "",
                plain=plain_text or "", dropped=clean["dropped_elements"],
            )
            entry["receipts"].append(receipt)
            self._event(entry, "粘贴", entry["owner"],
                        [p["pid"] for p in paragraphs])
            rows.append(entry)
            return self._render(entry)

    def edit_paragraph(self, register_id: int, pid: str, *, actor: str,
                       raw_html: str | None, plain_text: str | None,
                       base_version: int | None = None,
                       base_revision: int | None = None) -> dict[str, Any]:
        with store.edit(self.MODULE):
            entry = self._find(register_id)
            if entry is None:
                raise KeyError(f"条款登记 {register_id} 不存在")
            self._require_current(entry, base_version, base_revision)
            paragraph = self._paragraph(entry, pid)
            if paragraph is None:
                raise KeyError(f"段落 {pid} 不存在")
            if self._claim(entry, pid):
                raise ClauseRegisterConflict(
                    "该段落处于签署保全，请先迁入原件或由保全人释放")

            clean = sanitize_paragraph(raw_html, plain_text)
            changed = clean["text"] != paragraph["text"] or clean["html"] != paragraph["html"]
            if not changed:
                return self._render(entry)

            # 先留旧值，再写入新值；撤销凭证按 origin_html 判断段落是否仍原样。
            self._snapshot(paragraph, actor, entry["revision"])
            paragraph.setdefault("original_html", paragraph.get("html", ""))
            paragraph["html"] = clean["html"]
            paragraph["text"] = clean["text"]
            paragraph["last_editor"] = actor
            if actor != entry["owner"]:
                paragraph["source"] = "他人修订"

            entry["revision"] += 1
            entry["version"] += 1
            # 由甲首次粘贴的段落被乙改动：只收窄该段，其余段落甲的撤销资格不变。
            # 乙的修订独立存续（保留了 last_editor / source），不随撤销消失。
            for receipt in entry.get("receipts", []):
                touched = receipt["segments"].get(pid)
                if touched and touched.get("state") == "pending":
                    touched["state"] = "modified"
                    touched["modified_by"] = actor
                    touched["modified_revision"] = entry["revision"]
                elif touched and touched.get("state") == "held":
                    # 签署保全中的段落不接受新编辑，正常不会走到这里。
                    touched["state"] = "held"

            self._event(entry, "修改段落", actor, [pid])
            return self._render(entry)

    def undo_paste(self, register_id: int, receipt_id: str, *, actor: str,
                   base_version: int | None = None,
                   base_revision: int | None = None) -> dict[str, Any]:
        """撤销整次粘贴。已被他人改动、签署保全或迁入的段落不会回退。"""
        with store.edit(self.MODULE):
            entry = self._find(register_id)
            if entry is None:
                raise KeyError(f"条款登记 {register_id} 不存在")
            self._require_current(entry, base_version, base_revision)
            receipt = self._receipt(entry, receipt_id)
            if receipt is None:
                raise KeyError("撤销凭证不存在")
            if receipt.get("state") == "suspended":
                raise ClauseRegisterConflict("整段撤销已挂起，请先由对方迁入后释放")
            if receipt.get("state") != "pending":
                raise ClauseRegisterConflict(
                    f"该撤销凭证已{receipt.get('state_label', receipt.get('state'))}，"
                    "一次粘贴只能撤销一次")
            if actor != receipt["actor"]:
                raise ClauseRegisterConflict(
                    f"撤销资格属于{receipt['actor']}，{actor}不能代替撤销")
            if receipt.get("policy") != "standard":
                raise ClauseRegisterConflict("该凭证已转入分段撤销流程")

            removed: list[str] = []
            preserved: list[str] = []
            for pid, segment in receipt["segments"].items():
                state = segment.get("state")
                if state != "pending":
                    preserved.append(pid)
                    continue
                paragraph = self._paragraph(entry, pid)
                if paragraph is None:
                    continue
                # 即便是 pending，也再核一次现行状态：别的窗口刚保存的意见不能被旧窗口撤掉。
                if paragraph.get("claim") or paragraph.get("last_editor") not in (
                        None, receipt["actor"]):
                    segment["state"] = "preserved"
                    segment["preserved_reason"] = "他人已保存或签署"
                    preserved.append(pid)
                    continue
                content_history = segment.get("origin_html")
                if paragraph.get("html") != content_history:
                    segment["state"] = "preserved"
                    segment["preserved_reason"] = "内容已被他人修改"
                    preserved.append(pid)
                    continue
                entry["paragraphs"] = [
                    item for item in entry["paragraphs"] if item["pid"] != pid
                ]
                segment["state"] = "undone"
                removed.append(pid)

            for pid in preserved:
                segment = receipt["segments"][pid]
                if segment.get("state") not in ("held", "migrated"):
                    segment["state"] = "preserved"
                paragraph = self._paragraph(entry, pid)
                if paragraph is not None:
                    paragraph.setdefault("source", "他人修订或保全")

            entry["revision"] += 1
            entry["version"] += 1
            receipt["state"] = "undone"
            receipt["state_label"] = "已撤销"
            receipt["undo_result"] = {"removed": removed, "preserved": preserved}
            self._event(entry, "撤销粘贴", actor, removed + preserved)
            return self._render(entry, extra={"undo": {
                "receipt": receipt_id, "removed": removed, "preserved": preserved,
            }})

    def suspend_undo(self, register_id: int, receipt_id: str, *, actor: str,
                     base_version: int | None = None,
                     base_revision: int | None = None) -> dict[str, Any]:
        """挂起整段撤销：把释放权交给持有签署保全的人先迁走修订。"""
        with store.edit(self.MODULE):
            entry = self._find(register_id)
            if entry is None:
                raise KeyError(f"条款登记 {register_id} 不存在")
            self._require_current(entry, base_version, base_revision)
            receipt = self._receipt(entry, receipt_id)
            if receipt is None:
                raise KeyError("撤销凭证不存在")
            if receipt.get("state") != "pending":
                raise ClauseRegisterConflict("只有可撤销的粘贴凭证可以挂起")
            if actor != receipt["actor"]:
                raise ClauseRegisterConflict(
                    f"撤销资格属于{receipt['actor']}，{actor}不能挂起")
            receipt["state"] = "suspended"
            receipt["state_label"] = "已挂起，待对方迁入"
            receipt["policy"] = "segmented"
            entry["revision"] += 1
            entry["version"] += 1
            self._event(entry, "挂起整段撤销", actor,
                        list(receipt["segments"]))
            return self._render(entry)

    def preserve_paragraph(self, register_id: int, pid: str, *, actor: str,
                           base_version: int | None = None,
                           base_revision: int | None = None) -> dict[str, Any]:
        """签署保全：把段落签成有效条款，独立于粘贴凭证存续。"""
        with store.edit(self.MODULE):
            entry = self._find(register_id)
            if entry is None:
                raise KeyError(f"条款登记 {register_id} 不存在")
            self._require_current(entry, base_version, base_revision)
            paragraph = self._paragraph(entry, pid)
            if paragraph is None:
                raise KeyError(f"段落 {pid} 不存在")
            if self._claim(entry, pid):
                raise ClauseRegisterConflict(
                    f"该段落已由{entry['claims'][pid]['actor']}签署保全")

            snapshot = self._paragraph_snapshot(paragraph, actor, entry["revision"])
            entry.setdefault("claims", {})[pid] = {
                "actor": actor,
                "version": entry["version"],
                "revision": entry["revision"],
                "snapshot": snapshot,
            }
            paragraph["claim"] = {"actor": actor, "version": entry["version"]}
            paragraph["source"] = "签署保全"
            for receipt in entry.get("receipts", []):
                segment = receipt["segments"].get(pid)
                # 被他人改过的段落在凭证里是 modified；签署保全覆盖它，避免被撤销带走。
                if segment and segment.get("state") in ("pending", "modified"):
                    segment["state"] = "held"
                    segment["held_by"] = actor
            entry["revision"] += 1
            entry["version"] += 1
            self._event(entry, "签署保全", actor, [pid])
            return self._render(entry)

    def release_undo(self, register_id: int, receipt_id: str, *, actor: str,
                     base_version: int | None = None,
                     base_revision: int | None = None) -> dict[str, Any]:
        """乙把已签修订迁到自己的原件后，释放甲的整段撤销。"""
        with store.edit(self.MODULE):
            entry = self._find(register_id)
            if entry is None:
                raise KeyError(f"条款登记 {register_id} 不存在")
            self._require_current(entry, base_version, base_revision)
            receipt = self._receipt(entry, receipt_id)
            if receipt is None:
                raise KeyError("撤销凭证不存在")
            if actor != receipt["actor"]:
                raise ClauseRegisterConflict("只有撤销凭证持有人可以释放撤销")
            if receipt.get("state") not in ("pending", "suspended"):
                raise ClauseRegisterConflict("该撤销凭证已经处理完毕，不能释放")
            held = [pid for pid, seg in receipt["segments"].items() if seg.get("state") == "held"]
            if held:
                raise ClauseRegisterConflict("仍有段落处于保全状态，不能释放整段撤销")
            not_migrated = [
                pid for pid, seg in receipt["segments"].items()
                if seg.get("state") == "held" or (seg.get("state") != "pending" and not seg.get("migrated_to"))
            ]
            if not_migrated:
                raise ClauseRegisterConflict("已签修订尚未迁入对方的原件，不能释放整段撤销")

            removed: list[str] = []
            preserved: list[str] = []
            for pid, segment in receipt["segments"].items():
                state = segment.get("state")
                migrated = bool(segment.get("migrated_to"))
                # 已被他人改过但未迁出的段落，撤销只会清掉甲自己的原件，保留乙的修改。
                if state not in ("pending", "migrated") and not migrated:
                    preserved.append(pid)
                    continue
                entry["paragraphs"] = [
                    item for item in entry["paragraphs"] if item["pid"] != pid
                ]
                segment["state"] = "undone"
                removed.append(pid)
            receipt["state"] = "undone"
            receipt["state_label"] = "已撤销"
            entry["revision"] += 1
            entry["version"] += 1
            self._event(entry, "释放并撤销", actor, removed + preserved)
            return self._render(entry, extra={"undo": {
                "receipt": receipt_id, "removed": removed, "preserved": preserved,
            }})

    def migrate_claim(self, register_id: int, pid: str, *, actor: str,
                      base_version: int | None = None,
                      base_revision: int | None = None) -> dict[str, Any]:
        """把已签署保全的段落迁入乙自己的原件，之后甲的整段撤销可以释放。"""
        with store.edit(self.MODULE):
            entry = self._find(register_id)
            if entry is None:
                raise KeyError(f"条款登记 {register_id} 不存在")
            self._require_current(entry, base_version, base_revision)
            claim = entry.get("claims", {}).get(pid)
            if not claim or claim.get("actor") != actor:
                raise ClauseRegisterConflict("该段落没有属于你的签署保全")
            if claim.get("migrated"):
                raise ClauseRegisterConflict("该段落已经迁入你的原件")
            paragraph = self._paragraph(entry, pid)
            if paragraph is None:
                raise KeyError(f"段落 {pid} 不存在")

            # 迁入前必须先把当前签署内容带到一个独立的原件位置；
            # 否则释放撤销后，乙的原件就会指向即将被删掉的段落。
            claims = entry.setdefault("claims", {})
            target_pid = self._new_pid(entry)
            cloned = {
                "pid": target_pid,
                "html": claim["snapshot"]["html"],
                "text": claim["snapshot"]["text"],
                "source": f"迁入自{entry.get('owner', '')}的粘贴",
                "origin": "迁入原件",
                "migrated_from": pid,
                "migrated_by": actor,
                "last_editor": actor,
                "claim": {"actor": actor, "version": entry["version"],
                          "standalone": True},
                "history": [dict(claim["snapshot"])],
            }
            entry["paragraphs"].append(cloned)
            claims[target_pid] = {
                "actor": actor,
                "version": entry["version"],
                "revision": entry["revision"],
                "snapshot": dict(claim["snapshot"]),
                "standalone": True,
                "migrated_from": pid,
            }

            claim["migrated"] = True
            claim["migrated_revision"] = entry["revision"]
            claim["migrated_to"] = target_pid
            paragraph["origin"] = "待撤销（已迁出）"
            paragraph["source"] = f"已由{actor}迁入原件"
            for receipt in entry.get("receipts", []):
                segment = receipt["segments"].get(pid)
                if segment and segment.get("state") == "held":
                    segment["state"] = "migrated"
                    segment["migrated_by"] = actor
                    segment["migrated_to"] = target_pid
            entry["revision"] += 1
            entry["version"] += 1
            self._event(entry, "迁入原件", actor, [pid, target_pid])
            return self._render(entry, extra={"migrated": {
                "from": pid, "to": target_pid,
            }})

    @staticmethod
    def _new_pid(entry: dict[str, Any]) -> str:
        existing = {item.get("pid") for item in entry.get("paragraphs", [])}
        index = len(existing) + 1
        while f"p{index}" in existing:
            index += 1
        return f"p{index}"

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    def _find(self, register_id: int) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if int(row.get("id", 0)) == register_id:
                return row
        return None

    @staticmethod
    def _next_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
        return {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}

    @staticmethod
    def _paragraph(entry: dict[str, Any], pid: str) -> dict[str, Any] | None:
        return next((item for item in entry.get("paragraphs", [])
                     if item.get("pid") == pid), None)

    @staticmethod
    def _claim(entry: dict[str, Any], pid: str) -> dict[str, Any] | None:
        return (entry.get("claims") or {}).get(pid)

    @staticmethod
    def _require_current(entry: dict[str, Any], base_version: int | None,
                         base_revision: int | None) -> None:
        if base_revision is not None and int(base_revision) != entry.get("revision"):
            raise ClauseRegisterConflict(
                f"版本已变化（当前 V{entry.get('version')}），请刷新后再操作")
        if base_version is not None and int(base_version) != entry.get("version"):
            raise ClauseRegisterConflict(
                f"版本已变化（当前 V{entry.get('version')}），请刷新后再操作")

    @staticmethod
    def _event(entry: dict[str, Any], action: str, actor: str, pids: list[str]) -> None:
        entry.setdefault("events", []).append({
            "action": action, "actor": actor, "pids": pids,
            "revision": entry.get("revision", 1), "version": entry.get("version", 1),
        })

    @staticmethod
    def _snapshot(paragraph: dict[str, Any], actor: str, revision: int) -> None:
        paragraph.setdefault("history", []).append({
            "html": paragraph.get("html", ""), "text": paragraph.get("text", ""),
            "actor": actor, "revision": revision,
        })

    @staticmethod
    def _paragraph_snapshot(paragraph: dict[str, Any], actor: str, revision: int) -> dict[str, Any]:
        return {
            "html": paragraph.get("html", ""),
            "text": paragraph.get("text", ""),
            "actor": actor,
            "revision": revision,
        }

    def _new_receipt(self, entry: dict[str, Any], *, actor: str,
                     paragraphs: list[dict[str, Any]], kind: str,
                     status_before: str | None, source_plain: str,
                     raw_html: str, plain: str, dropped: list[str]) -> dict[str, Any]:
        receipt_id = f"undo-{entry['id']}-{len(entry.get('receipts', [])) + 1}"
        segments = {
            paragraph["pid"]: {
                "state": "pending",
                "origin_html": paragraph["html"],
                "origin_text": paragraph["text"],
            }
            for paragraph in paragraphs
        }
        return {
            "id": receipt_id,
            "actor": actor,
            "kind": kind,
            "policy": "standard",
            "state": "pending",
            "state_label": "可撤销",
            "status_before": status_before,
            "source_plain": source_plain,
            "raw_html": raw_html,
            "plain": plain,
            "dropped_elements": dropped,
            "segments": segments,
            "version": entry["version"],
            "revision": entry["revision"],
        }

    @staticmethod
    def _receipt(entry: dict[str, Any], receipt_id: str) -> dict[str, Any] | None:
        return next((item for item in entry.get("receipts", [])
                     if item.get("id") == receipt_id), None)

    def _render_receipt(self, receipt: dict[str, Any]) -> dict[str, Any]:
        segments = receipt.get("segments", {})
        return {
            "id": receipt["id"],
            "actor": receipt["actor"],
            "kind": receipt["kind"],
            "state": receipt.get("state"),
            "state_label": receipt.get("state_label"),
            "policy": receipt.get("policy"),
            "held_pids": [pid for pid, seg in segments.items() if seg.get("state") == "held"],
            "modified_pids": [pid for pid, seg in segments.items() if seg.get("state") == "modified"],
            "migrated_pids": [pid for pid, seg in segments.items() if seg.get("state") == "migrated"],
            "pending_pids": [pid for pid, seg in segments.items() if seg.get("state") == "pending"],
            "preserved_pids": [pid for pid, seg in segments.items() if seg.get("state") == "preserved"],
            "version": receipt.get("version"),
            "revision": receipt.get("revision"),
            # 每个凭证都带回自己的原文，任一窗口关闭再打开都能取回自己那次的字面内容。
            "source_plain": receipt.get("source_plain", ""),
            "originals": {
                pid: {"text": segment.get("origin_text", ""),
                      "html": segment.get("origin_html", "")}
                for pid, segment in segments.items()
            },
            "dropped_elements": receipt.get("dropped_elements", []),
        }

    def _render(self, entry: dict[str, Any],
                extra: dict[str, Any] | None = None) -> dict[str, Any]:
        paragraphs = entry.get("paragraphs", [])
        payload = {
            "id": entry["id"],
            "title": entry.get("title", ""),
            "owner": entry.get("owner", ""),
            "code": entry.get("code", ""),
            "status": entry.get("status", ""),
            "revision": entry.get("revision", 1),
            "version": entry.get("version", 1),
            "source_note": entry.get("source_note", ""),
            "paragraphs": [
                {
                    "pid": item["pid"],
                    "html": item.get("html", ""),
                    "text": item.get("text", ""),
                    "source": item.get("source", "首次粘贴"),
                    "last_editor": item.get("last_editor", entry.get("owner", "")),
                    "claim": item.get("claim"),
                    "origin": item.get("origin", "粘贴"),
                    "text_plain": canonical_text([item]),
                }
                for item in paragraphs
            ],
            "html": "".join(str(item.get("html", "")) for item in paragraphs),
            "plain": canonical_text(paragraphs),
            "receipts": [self._render_receipt(item) for item in entry.get("receipts", [])],
            "events": list(entry.get("events", [])),
            "claims": {
                pid: {
                    "actor": claim.get("actor"),
                    "standalone": bool(claim.get("standalone")),
                    "migrated_from": claim.get("migrated_from"),
                }
                for pid, claim in (entry.get("claims") or {}).items()
            },
            "allowed_tags": ["p", "br", "strong", "em"],
            "external_requests": [],
            "source_plain": entry.get("source_plain", ""),
            "dropped_elements": entry.get("dropped_elements", []),
        }
        if extra:
            payload.update(extra)
        return payload


SERVICE = ClauseRegisterService()
