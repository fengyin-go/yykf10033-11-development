"""渠道管理领域服务：渠道登记、合作状态维护，以及渠道案件在片区间的转交。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ChannelMgmtService(BaseModuleService):
    MODULE = "channel_mgmt"
    ENTITY = "渠道单"
    OPERATION_TERM = "审核渠道"
    LIST_FIELDS = [
        "渠道名称", "渠道编号", "合作类型", "引流数量", "转化率", "佣金比例",
        "签约日期", "合作状态", "所属片区", "备注说明",
    ]
    REQUIRED_FIELDS = ["渠道名称", "渠道编号", "合作类型", "引流数量", "所属片区"]
    STATUS_ORDER = ["草稿", "待审核", "合作中", "已终止"]
    ACTION_RULES = {
        "审核渠道": "合作中",
        "调整佣金": "待审核",
        "终止合作": "已终止",
        # 案件转交不改渠道合作状态，状态由 ChannelCaseService 维护
        "案件转交": "合作中",
    }
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "案件转交":
            from app.services.channel_case import ChannelCaseService
            channel = self.get_entry(entry_id)
            if channel is None:
                return None, f"渠道单 {entry_id} 不存在或已归档"
            context = context or {}
            target_region = str(context.get("target_region", "")).strip()
            operator = str(context.get("operator", "审批主管")).strip()
            remark = str(context.get("remark", "")).strip()
            summary, message = ChannelCaseService().transfer(
                str(channel.get("渠道编号", "")), target_region, operator, remark,
            )
            if summary is None:
                return None, message
            # 转交后回读最新渠道行作为动作结果
            return self.get_entry(entry_id), message
        return super().run_action(entry_id, action, context)
