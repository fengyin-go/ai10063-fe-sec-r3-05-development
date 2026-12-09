"""条款登记接口：受限粘贴预览、段落编辑、撤销凭证、签署保全与迁入。

与通用资源路由分开：这里的正文只接受受限富文本（段落 + 普通强调），
并且撤销/保全需要携带读到的版本号，避免旧窗口悄悄覆盖他人已保存的意见。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.rich_text import sanitize_clipboard
from app.services.clause_register import (
    SERVICE,
    ClauseRegisterConflict,
)

router = APIRouter(prefix="/api/clause-register", tags=["条款登记"])


class PreviewPayload(BaseModel):
    html: str | None = None
    plain: str | None = None


class CreatePayload(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    owner: str = Field(default="", max_length=60)
    html: str | None = None
    plain: str | None = None


class ParagraphPayload(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    html: str | None = None
    plain: str | None = None
    base_version: int | None = None
    base_revision: int | None = None


class ActorPayload(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    base_version: int | None = None
    base_revision: int | None = None


def _conflict(error: ClauseRegisterConflict) -> HTTPException:
    return HTTPException(status_code=409, detail=str(error))


@router.post("/preview")
def preview(payload: PreviewPayload) -> dict[str, Any]:
    """受限粘贴预览：剥离未知元素，保留段落和普通强调，不发起外部请求。"""
    return sanitize_clipboard(payload.html, payload.plain)


@router.get("/registers")
def list_registers(offset: int = Query(default=0, ge=0),
                   limit: int = Query(default=200, ge=1, le=500)) -> dict[str, Any]:
    items, total = SERVICE.list_entries(offset=offset, limit=limit)
    return {"items": items, "total": total}


@router.post("/registers")
def create_register(payload: CreatePayload) -> dict[str, Any]:
    try:
        return SERVICE.create_register(
            title=payload.title, owner=payload.owner,
            raw_html=payload.html, plain_text=payload.plain,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{register_id}/receipts")
def list_receipts(register_id: int, actor: str | None = Query(default=None)) -> dict[str, Any]:
    return {"items": SERVICE.list_receipts(register_id, actor)}


@router.get("/{register_id}")
def get_register(register_id: int) -> dict[str, Any]:
    entry = SERVICE.get_register(register_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="条款登记不存在")
    return entry


@router.patch("/{register_id}/paragraphs/{pid}")
def edit_paragraph(register_id: int, pid: str, payload: ParagraphPayload) -> dict[str, Any]:
    try:
        return SERVICE.edit_paragraph(
            register_id, pid, actor=payload.actor,
            raw_html=payload.html, plain_text=payload.plain,
            base_version=payload.base_version, base_revision=payload.base_revision,
        )
    except ClauseRegisterConflict as error:
        raise _conflict(error) from error
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{register_id}/receipts/{receipt_id}/undo")
def undo_paste(register_id: int, receipt_id: str, payload: ActorPayload) -> dict[str, Any]:
    try:
        return SERVICE.undo_paste(
            register_id, receipt_id, actor=payload.actor,
            base_version=payload.base_version, base_revision=payload.base_revision,
        )
    except ClauseRegisterConflict as error:
        raise _conflict(error) from error
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{register_id}/receipts/{receipt_id}/suspend")
def suspend_undo(register_id: int, receipt_id: str, payload: ActorPayload) -> dict[str, Any]:
    try:
        return SERVICE.suspend_undo(
            register_id, receipt_id, actor=payload.actor,
            base_version=payload.base_version, base_revision=payload.base_revision,
        )
    except ClauseRegisterConflict as error:
        raise _conflict(error) from error
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{register_id}/paragraphs/{pid}/preserve")
def preserve_paragraph(register_id: int, pid: str, payload: ActorPayload) -> dict[str, Any]:
    try:
        return SERVICE.preserve_paragraph(
            register_id, pid, actor=payload.actor,
            base_version=payload.base_version, base_revision=payload.base_revision,
        )
    except ClauseRegisterConflict as error:
        raise _conflict(error) from error
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{register_id}/paragraphs/{pid}/migrate")
def migrate_claim(register_id: int, pid: str, payload: ActorPayload) -> dict[str, Any]:
    try:
        return SERVICE.migrate_claim(
            register_id, pid, actor=payload.actor,
            base_version=payload.base_version, base_revision=payload.base_revision,
        )
    except ClauseRegisterConflict as error:
        raise _conflict(error) from error
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{register_id}/receipts/{receipt_id}/release-undo")
def release_undo(register_id: int, receipt_id: str, payload: ActorPayload) -> dict[str, Any]:
    try:
        return SERVICE.release_undo(
            register_id, receipt_id, actor=payload.actor,
            base_version=payload.base_version, base_revision=payload.base_revision,
        )
    except ClauseRegisterConflict as error:
        raise _conflict(error) from error
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


__all__ = ["router"]
