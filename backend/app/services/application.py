"""贷款申请领域服务。

在通用受理流转之上承载渠道案件规则：
- 带「渠道编号」的申请按渠道当前所属片区进入对应区待办，等待领取；
- 领取把渠道归属与经办快照到申请上，同一张申请只能有一个可受理的渠道归属；
- 受理动作校验本案区级归属：跨区提交被拒，并提示仍能受理该申请的渠道经办；
- 渠道转交后历史申请保留受理时的渠道与经办，历史归属不被改写；
- 受理只允许创建一份风险评估，重复/并发受理不会产生第二份。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService

# 渠道申请新增的归属字段，追加在通用字段之后
CHANNEL_FIELDS = [
    "渠道编号",
    "区级归属",
    "领取状态",
    "领取经办",
    "领取时间",
    "历史归属片区",
    "历史经办",
]


class ApplicationService(BaseModuleService):
    MODULE = "application"
    ENTITY = "申请单"
    OPERATION_TERM = "受理申请"
    LIST_FIELDS = [
        "申请人", "身份证号", "贷款金额", "贷款期限", "贷款用途", "申请渠道",
        "申请日期", "备注说明", *CHANNEL_FIELDS,
    ]
    REQUIRED_FIELDS = ["申请人", "身份证号", "贷款金额"]
    STATUS_ORDER = ["草稿", "待受理", "受理中", "已结清"]
    ACTION_RULES = {"受理申请": "受理中", "退回补充": "草稿", "标记结清": "已结清"}
    NEGATIVE_ACTIONS = []

    # ------------------------------------------------------------------
    # 渠道查询辅助
    # ------------------------------------------------------------------
    def _find_channel(self, channel_code: str) -> dict[str, Any] | None:
        for channel in self._rows("channel_mgmt"):
            if str(channel.get("渠道编号", "")) == str(channel_code):
                return channel
        return None

    def _rows(self, module: str) -> list[dict[str, Any]]:
        import app.store as _store_mod
        return _store_mod.store.rows(module)

    @staticmethod
    def _is_channel_case(entry: dict[str, Any]) -> bool:
        return bool(str(entry.get("渠道编号", "")).strip())

    @staticmethod
    def _is_terminal(entry: dict[str, Any]) -> bool:
        return entry.get("status") in ("受理中", "已结清")

    def _owner_label(self, entry: dict[str, Any]) -> str:
        """展示领取经办，避免片区名与经办名重复拼接。"""
        owner = str(entry.get("领取经办", "")).strip()
        region = str(entry.get("区级归属", "")).strip()
        if owner and region and not owner.startswith(region):
            return f"{region}{owner}"
        return owner

    def _eligible_handler_hint(self, entry: dict[str, Any]) -> str:
        """跨区/越权提交被拒时，说明该申请当前仍能由谁受理。"""
        owner = str(entry.get("领取经办", "")).strip()
        region = str(entry.get("区级归属", "")).strip()
        if owner:
            # 经办姓名若已含片区名则不再重复拼接
            shown_owner = owner if region and owner.startswith(region) else f"{region}{owner}"
            return f"该申请仍由{shown_owner}受理"
        return f"该申请当前归属{region}待领取，需由{region}渠道经办领取后受理"

    # ------------------------------------------------------------------
    # 登记：渠道申请按渠道当前片区入待办；非渠道申请保持草稿
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = self._rows(self.MODULE)
        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1
        }
        entry.update({field: values.get(field) for field in self.LIST_FIELDS if field in values})
        entry["abnormal"] = False

        channel_code = str(values.get("渠道编号", "")).strip()
        if channel_code:
            channel = self._find_channel(channel_code)
            if channel is None:
                return None, ["渠道编号"]
            if channel.get("status") != "合作中":
                return None, ["渠道编号"]
            entry["渠道编号"] = channel_code
            entry["申请渠道"] = values.get("申请渠道") or channel.get("渠道名称")
            entry["区级归属"] = channel.get("所属片区", "")
            entry["领取状态"] = "待领取"
            entry["领取经办"] = ""
            entry["领取时间"] = ""
            entry["历史归属片区"] = ""
            entry["历史经办"] = ""
            entry["status"] = "待受理"
            entry["pending"] = True
            self._sync_case_on_upsert(entry)
        else:
            entry["status"] = self.STATUS_ORDER[0]
            entry["pending"] = True
        rows.append(entry)
        return entry, []

    # ------------------------------------------------------------------
    # 领取：校验区级归属，领取后归属与经办被快照锁定
    # ------------------------------------------------------------------
    def claim(
        self,
        entry_id: int,
        handler: str,
        region: str,
    ) -> tuple[dict[str, Any] | None, str]:
        handler = str(handler or "").strip()
        region = str(region or "").strip()
        if not handler or not region:
            return None, "领取失败：缺少领取经办或所属片区"
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"申请单 {entry_id} 不存在或已归档"
        if not self._is_channel_case(entry):
            return None, "领取失败：该申请不是合作渠道案件，无需领取"
        if entry.get("领取状态") == "已领取":
            owner = entry.get("领取经办", "")
            if owner == handler:
                return entry, f"申请单已由{owner}领取，请勿重复领取"
            return None, f"领取失败：申请单已被{owner}领取，同一张申请只能有一个可受理归属"
        if entry.get("领取状态") == "已办结":
            return None, "领取失败：该申请已办结，历史归属不可改写"
        if str(entry.get("区级归属", "")) != region:
            return None, (
                f"领取失败：本案区级归属为{entry.get('区级归属')}，"
                f"{region}经办无权跨区领取；{self._eligible_handler_hint(entry)}"
            )
        entry["领取状态"] = "已领取"
        entry["领取经办"] = handler
        import datetime as _dt
        entry["领取时间"] = _dt.date.today().isoformat()
        # 领取即快照：后续渠道转交只改未领取件，已领取件归属冻结
        entry["历史归属片区"] = entry.get("区级归属", "")
        entry["历史经办"] = handler
        self._sync_case_on_upsert(entry)
        region_label = "" if handler.startswith(region) else f"{region}"
        return entry, f"申请单已由{region_label}{handler}领取，渠道归属已锁定"

    # ------------------------------------------------------------------
    # 动作：受理前做区级归属校验与风险评估幂等保护
    # ------------------------------------------------------------------
    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        context = context or {}
        if action == "受理申请":
            entry = self.get_entry(entry_id)
            if entry is None:
                return None, f"申请单 {entry_id} 不存在或已归档"

            if self._is_channel_case(entry):
                handler = str(context.get("handler", "")).strip()
                region = str(context.get("region", "")).strip()
                if not handler or not region:
                    return None, "受理失败：渠道案件受理必须提交经办与所属片区"
                # 归属与区级校验先于状态拦截：跨区提交即使件已受理，
                # 也要返回仍能受理该申请的渠道经办，而不是笼统的重复受理提示
                if entry.get("领取状态") != "已领取":
                    return None, (
                        f"受理失败：申请单尚处于「{entry.get('领取状态', '待领取')}」，"
                        f"请先领取；{self._eligible_handler_hint(entry)}"
                    )
                if entry.get("领取经办") != handler:
                    return None, (
                        f"受理失败：本案由{self._owner_label(entry)}领取，"
                        f"{handler}无权受理；{self._eligible_handler_hint(entry)}"
                    )
                # 区级归属校验：只允许本区经办，或持有历史归属的原经办在原片区受理
                if str(entry.get("区级归属", "")) != region:
                    return None, (
                        f"受理失败：跨区域提交被拒，本案区级归属为{entry.get('区级归属')}，"
                        f"{handler}无权受理；{self._eligible_handler_hint(entry)}"
                    )

            # 已受理/已办结的申请拒绝再次受理，保证一份风险评估
            if self._is_terminal(entry):
                return None, (
                    f"受理失败：申请单当前为「{entry.get('status')}」，"
                    "不得重复受理（同一申请仅允许一份风险评估）"
                )
            # 非渠道申请保持既有行为：草稿/待受理可直接受理，兼容历史数据与流水线

            # 受理前再查一次，杜绝并发下重复生成风险评估
            if self._risk_assess_exists(entry_id):
                return None, "受理失败：该申请已存在风险评估，不能重复创建"

            result = super().run_action(entry_id, action, context)
            accepted, msg = result
            if accepted is not None:
                from app.services.data_flow import run_flow_for_action
                run_flow_for_action(self.MODULE, entry_id, accepted.get("status", ""))
                if self._is_channel_case(accepted):
                    accepted["领取状态"] = "已领取"
                    self._sync_case_on_upsert(accepted)
            return result

        result = super().run_action(entry_id, action, context)
        entry, _ = result
        if entry is not None and self._is_channel_case(entry) and action == "标记结清":
            entry["领取状态"] = "已办结"
            self._sync_case_on_upsert(entry)
        return result

    # ------------------------------------------------------------------
    # 渠道案件视图同步与查询
    # ------------------------------------------------------------------
    def _risk_assess_exists(self, application_id: int) -> bool:
        marker = f"申请#{application_id}-"
        for risk in self._rows("risk_assess"):
            linked = str(risk.get("关联申请", ""))
            if linked == f"申请#{application_id}" or linked.startswith(marker):
                return True
        return False

    def _sync_case_on_upsert(self, entry: dict[str, Any]) -> None:
        """把申请的渠道归属状态落到渠道案件表（申请为主、案件为视图）。"""
        code = str(entry.get("渠道编号", "")).strip()
        if not code:
            return
        channel = self._find_channel(code)
        cases = self._rows("channel_case")
        case = next((row for row in cases if int(row.get("关联申请", 0)) == int(entry["id"])), None)
        claim_status = entry.get("领取状态", "待领取")
        status_map = {
            "待领取": "待领取",
            "已领取": "受理中" if entry.get("status") == "受理中" else "已领取",
            "已办结": "已办结",
        }
        payload = {
            "案件编号": f"CASE-{int(entry['id']):04d}",
            "关联申请": int(entry["id"]),
            "渠道编号": code,
            "渠道名称": channel.get("渠道名称") if channel else entry.get("申请渠道", ""),
            "当前片区": entry.get("区级归属", ""),
            "领取经办": entry.get("领取经办", ""),
            "领取状态": claim_status,
            "历史归属片区": entry.get("历史归属片区", ""),
            "历史经办": entry.get("历史经办", ""),
        }
        if case is None:
            case = {"id": max((int(row.get("id", 0)) for row in cases), default=0) + 1}
            case.update(payload)
            case["转交记录"] = ""
            case["登记日期"] = entry.get("申请日期", "")
            case["备注说明"] = "渠道申请登记自动建案"
            cases.append(case)
        else:
            case.update(payload)
        case["status"] = status_map.get(claim_status, "待领取")
        case["pending"] = case["status"] != "已办结"
        case["abnormal"] = False

    def todo_board(self, handler: str = "", region: str = "") -> list[dict[str, Any]]:
        """贷款申请待办：返回本区队列与本人已领取事项的并集。"""
        handler = str(handler or "").strip()
        region = str(region or "").strip()
        board: list[dict[str, Any]] = []
        for entry in self._rows(self.MODULE):
            if not self._is_channel_case(entry):
                continue
            in_region = bool(region) and str(entry.get("区级归属", "")) == region
            mine = bool(handler) and str(entry.get("领取经办", "")) == handler
            if not (in_region or mine):
                continue
            row = dict(entry)
            can_claim = in_region and entry.get("领取状态") == "待领取"
            can_accept = (
                mine
                and entry.get("领取状态") == "已领取"
                and entry.get("status") == "待受理"
                and (not region or str(entry.get("区级归属", "")) == region)
            )
            row["可领取"] = can_claim
            row["可受理"] = can_accept
            row["待办提示"] = self._todo_hint(entry, handler, region)
            board.append(row)
        return board

    def _todo_hint(self, entry: dict[str, Any], handler: str, region: str) -> str:
        if entry.get("领取状态") == "待领取":
            return f"{entry.get('区级归属')}待领取队列"
        if entry.get("领取状态") == "已办结":
            hist_region = str(entry.get("历史归属片区", ""))
            hist_owner = str(entry.get("历史经办", ""))
            if hist_region and not hist_owner.startswith(hist_region):
                hist_owner = f"{hist_region}{hist_owner}"
            return f"历史归属：{hist_owner}（已办结）"
        if entry.get("领取经办") == handler:
            if region and str(entry.get("区级归属", "")) != region:
                return f"本人历史领取件，现归属{entry.get('区级归属')}，仅可在{entry.get('区级归属')}受理"
            return "本人已领取，可继续受理"
        return f"由{self._owner_label(entry)}受理中"
