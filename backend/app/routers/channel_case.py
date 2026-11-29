"""渠道案件路由：领取、贷款申请待办、渠道转交等渠道归属专属接口。

通用列表/登记/动作仍走 resource 路由；这里只承载需要显式片区与经办上下文的操作。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.schemas import ActionResult, ClaimPayload, TransferPayload
from app.services import service_for
from app.services.application import ApplicationService
from app.services.channel_case import ChannelCaseService

router = APIRouter(prefix="/api", tags=["渠道案件"])


@router.get("/application/todo/board", response_model=dict)
def application_todo_board(
    handler: str = Query(default="", description="当前经办姓名"),
    region: str = Query(default="", description="当前经办所属片区"),
) -> dict[str, Any]:
    """贷款申请待办：本区待领取队列 + 本人已领取事项。"""
    service: ApplicationService = service_for("application")  # type: ignore[assignment]
    items = service.todo_board(handler=handler, region=region)
    return {"items": items, "total": len(items), "handler": handler, "region": region}


@router.post("/application/{entry_id}/claim", response_model=ActionResult)
def claim_application(entry_id: int, payload: ClaimPayload) -> ActionResult:
    """渠道经办领取待受理申请，领取时锁定渠道归属与经办快照。"""
    service: ApplicationService = service_for("application")  # type: ignore[assignment]
    entry, message = service.claim(entry_id, payload.handler, payload.region)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/channel_mgmt/{entry_id}/transfer", response_model=ActionResult)
def transfer_channel(entry_id: int, payload: TransferPayload) -> ActionResult:
    """主管把合作渠道在新旧片区间转交，未领取件随转、已领取件历史冻结。"""
    channel_service = service_for("channel_mgmt")
    assert channel_service is not None
    channel = channel_service.get_entry(entry_id)
    if channel is None:
        return ActionResult(ok=False, message=f"渠道单 {entry_id} 不存在或已归档")
    case_service = ChannelCaseService()
    summary, message = case_service.transfer(
        str(channel.get("渠道编号", "")),
        payload.target_region,
        payload.operator or "审批主管",
        payload.remark or "",
    )
    return ActionResult(ok=summary is not None, message=message, entry=summary)


@router.get("/channel_case/overview", response_model=dict)
def channel_case_overview(
    channel_code: str = Query(default=""),
    region: str = Query(default=""),
    handler: str = Query(default=""),
    status: str = Query(default=""),
) -> dict[str, Any]:
    """渠道案件查询：按渠道、片区、经办、状态过滤，呈现新旧片区受理接续关系。"""
    service = ChannelCaseService()
    items = service.list_cases(
        channel_code=channel_code, region=region, handler=handler, status=status,
    )
    return {"items": items, "total": len(items)}
