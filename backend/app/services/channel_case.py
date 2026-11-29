"""渠道案件领域服务：渠道在片区之间转交，申请待办按归属与历史快照分流。

转交规则（与贷款申请待办联动）：
- 仅「合作中」渠道可转交，目标片区不能与当前片区相同；
- 渠道表的所属片区更新为目标片区，转交后新申请进入目标片区待领取队列；
- 未领取的在途申请随渠道调整到目标片区；
- 已领取/受理中/已办结的申请保留受理时的渠道与经办，历史归属不被重写，
  原经办不能再从旧清单领取新件；
- 转交结果同步落到渠道案件表，可查每件在新旧片区之间由谁继续受理。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from app.services.base import BaseModuleService


class ChannelCaseService(BaseModuleService):
    MODULE = "channel_case"
    ENTITY = "渠道案件"
    OPERATION_TERM = "案件转交"
    LIST_FIELDS = [
        "案件编号", "关联申请", "渠道编号", "渠道名称", "当前片区", "领取经办",
        "领取状态", "历史归属片区", "历史经办", "转交记录", "登记日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["渠道编号", "渠道名称", "当前片区"]
    STATUS_ORDER = ["待领取", "已领取", "受理中", "已办结"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS = []

    def _rows(self, module: str) -> list[dict[str, Any]]:
        import app.store as _store_mod
        return _store_mod.store.rows(module)

    def _find_channel(self, channel_code: str) -> dict[str, Any] | None:
        for channel in self._rows("channel_mgmt"):
            if str(channel.get("渠道编号", "")) == str(channel_code):
                return channel
        return None

    # ------------------------------------------------------------------
    # 渠道案件转交
    # ------------------------------------------------------------------
    def transfer(
        self,
        channel_code: str,
        target_region: str,
        operator: str = "审批主管",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        channel_code = str(channel_code or "").strip()
        target_region = str(target_region or "").strip()
        operator = str(operator or "审批主管").strip()
        if not channel_code or not target_region:
            return None, "转交失败：缺少渠道编号或目标片区"
        channel = self._find_channel(channel_code)
        if channel is None:
            return None, f"转交失败：渠道「{channel_code}」未登记"
        if channel.get("status") != "合作中":
            return None, f"转交失败：渠道「{channel.get('渠道名称')}」非合作中状态，不能转交"
        current_region = str(channel.get("所属片区", "")).strip()
        if current_region == target_region:
            return None, f"转交失败：渠道已归属{target_region}，无需重复转交"

        today = _dt.date.today().isoformat()
        transfer_note = f"{today} {operator}：{current_region}→{target_region}"
        if remark:
            transfer_note = f"{transfer_note}（{remark}）"

        moved_pending: list[int] = []
        frozen_owned: list[int] = []
        for app in self._rows("application"):
            if str(app.get("渠道编号", "")) != channel_code:
                continue
            case = self._find_case(int(app["id"]))
            claim_status = app.get("领取状态", "待领取")
            if claim_status == "待领取" and app.get("status") == "待受理":
                # 未领取的新件/在途件随渠道改到目标片区
                app["区级归属"] = target_region
                if case is not None:
                    case["当前片区"] = target_region
                    case["转交记录"] = self._append_note(case.get("转交记录", ""), transfer_note)
                moved_pending.append(int(app["id"]))
            else:
                # 已领取/受理中/已办结：历史归属冻结，不改渠道与经办
                frozen_owned.append(int(app["id"]))
                if case is not None:
                    case["转交记录"] = self._append_note(
                        case.get("转交记录", ""),
                        f"{transfer_note}；历史归属{app.get('历史归属片区')}"
                        f"{app.get('历史经办')}保留不变",
                    )

        # 渠道本身改到目标片区：后续新申请归目标区领取
        channel["所属片区"] = target_region
        channel["合作状态"] = f"已转交{target_region}"
        channel["备注说明"] = self._append_note(channel.get("备注说明", ""), transfer_note)

        summary = {
            "id": channel.get("id"),
            "渠道编号": channel_code,
            "渠道名称": channel.get("渠道名称"),
            "原片区": current_region,
            "目标片区": target_region,
            "转交时间": today,
            "转交人": operator,
            "随转待领取申请": moved_pending,
            "冻结历史申请": frozen_owned,
            "渠道当前片区": target_region,
        }
        return summary, (
            f"渠道「{channel.get('渠道名称')}」已由{current_region}转交{target_region}："
            f"{len(moved_pending)}件待领取申请随转，{len(frozen_owned)}件已领取/历史申请归属冻结"
        )

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        # 渠道案件本身不做单条状态动作，转交统一走 transfer 入口
        return None, "渠道案件不支持单条动作，请在渠道管理执行「案件转交」"

    # ------------------------------------------------------------------
    # 查询辅助
    # ------------------------------------------------------------------
    def _find_case(self, application_id: int) -> dict[str, Any] | None:
        for case in self._rows(self.MODULE):
            if int(case.get("关联申请", 0)) == application_id:
                return case
        return None

    @staticmethod
    def _append_note(existing: Any, note: str) -> str:
        existing = str(existing or "").strip()
        return f"{existing}；{note}" if existing else note

    def list_cases(
        self,
        *,
        channel_code: str = "",
        region: str = "",
        handler: str = "",
        status: str = "",
    ) -> list[dict[str, Any]]:
        rows = list(self._rows(self.MODULE))
        if channel_code:
            rows = [row for row in rows if str(row.get("渠道编号", "")) == channel_code]
        if region:
            rows = [row for row in rows if str(row.get("当前片区", "")) == region]
        if handler:
            rows = [
                row for row in rows
                if str(row.get("领取经办", "")) == handler
                or str(row.get("历史经办", "")) == handler
            ]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        return rows
