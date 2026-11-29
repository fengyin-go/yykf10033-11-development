"""渠道案件转交场景测试。

覆盖需求主线：
1. 东区经办先领取渠道 Q 的首件待受理申请；
2. 并行提交「受理」与「移交」，两种到达顺序都要保证同一申请只有一个可受理归属、
   只产生一份风险评估；
3. 移交后 Q 的新件归西区领取，东区不能再从旧清单领取；
4. 跨区域受理被拒时，提示仍能受理该申请的渠道经办；
5. 移交前已受理/已办结的申请保留当时的渠道与经办，历史归属不被改写；
6. 转交结果落到贷款申请待办，可查一笔已办结的东区历史申请。
"""
from __future__ import annotations

import importlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app.seed as seed_mod
import app.store as store_mod


def _reload_store():
    importlib.reload(seed_mod)
    importlib.reload(store_mod)
    from app.store import store
    # 服务注册表持有旧 store 引用，一并重建
    import app.services as services_mod
    importlib.reload(services_mod)
    return store


def _run_tests():
    results = {"pass": 0, "fail": 0, "errors": []}

    def check(condition, msg):
        if condition:
            results["pass"] += 1
        else:
            results["fail"] += 1
            results["errors"].append(msg)
            print(f"  FAIL: {msg}")

    from app.services import service_for
    from app.services.channel_case import ChannelCaseService

    # ---------- 场景一：领取 + 区级归属校验 ----------
    print("=== 场景一：东区领取 Q 渠道首件，跨区领取/受理被拒 ===")
    store = _reload_store()
    app_svc = service_for("application")
    case_svc = ChannelCaseService()

    # 种子数据：申请 11 为 Q 渠道、东区、待领取
    app11 = store.find("application", 11)
    check(app11 is not None, "种子: 申请11存在")
    check(app11["渠道编号"] == "Q", "种子: 申请11属于Q渠道")
    check(app11["区级归属"] == "东区", "种子: 申请11初始归属东区")
    check(app11["领取状态"] == "待领取", "种子: 申请11待领取")

    # 西区经办不能跨区领取东区队列里的件
    bad, msg = app_svc.claim(11, "西区经办", "西区")
    check(bad is None, f"跨区领取应被拒 (msg={msg})")
    check("无权跨区领取" in msg and "东区" in msg, f"跨区领取提示应含归属与东区 (got {msg})")

    # 东区经办正常领取
    claimed, msg = app_svc.claim(11, "东区经办", "东区")
    check(claimed is not None, f"东区领取应成功 (msg={msg})")
    check(claimed["领取状态"] == "已领取", "领取后状态为已领取")
    check(claimed["领取经办"] == "东区经办", "领取经办快照为东区经办")
    check(claimed["历史归属片区"] == "东区" and claimed["历史经办"] == "东区经办",
          "领取时写入历史归属快照")

    # 重复领取：同一张申请只能有一个可受理归属
    again, msg = app_svc.claim(11, "东区经办", "东区")
    check(again is not None and "请勿重复领取" in msg, f"本人重复领取给出提示 (msg={msg})")
    other, msg = app_svc.claim(11, "西区经办", "东区")
    check(other is None and "只能有一个可受理归属" in msg,
          f"他人领取应被拒并提示唯一归属 (msg={msg})")

    # 无上下文受理渠道案件被拒
    no_ctx, msg = app_svc.run_action(11, "受理申请")
    check(no_ctx is None and "必须提交经办与所属片区" in msg,
          f"渠道案件无上下文受理应被拒 (msg={msg})")

    # 跨区受理被拒：领取人在错误片区提交，应提示仍由东区经办受理
    cross, msg = app_svc.run_action(11, "受理申请", {"handler": "东区经办", "region": "西区"})
    check(cross is None, "跨区域受理应被拒")
    check("跨区域提交被拒" in msg and "东区经办" in msg,
          f"跨区拒绝应显示仍能受理的渠道经办 (got {msg})")

    # 非领取人受理被拒
    stranger, msg = app_svc.run_action(11, "受理申请", {"handler": "陌生人", "region": "东区"})
    check(stranger is None and "无权受理" in msg and "东区经办" in msg,
          f"非领取人受理应被拒并提示真正经办 (got {msg})")

    # ---------- 场景二：并行受理与移交——顺序 A：先受理成功，后移交 ----------
    print("=== 场景二A：先受理返回、再移交（历史归属冻结，风评唯一） ===")
    store_a = _reload_store()
    app_svc_a = service_for("application")
    case_svc_a = ChannelCaseService()
    risk_before_a = len(store_a.rows("risk_assess"))

    app_svc_a.claim(11, "东区经办", "东区")
    accepted, msg = app_svc_a.run_action(11, "受理申请", {"handler": "东区经办", "region": "东区"})
    check(accepted is not None and accepted["status"] == "受理中",
          f"东区经办受理应成功 (msg={msg})")
    risk_created = [r for r in store_a.rows("risk_assess")
                    if str(r.get("关联申请", "")).startswith("申请#11-")]
    check(len(risk_created) == 1, f"受理只创建一份风险评估 (got {len(risk_created)})")

    # 受理完成后移交 Q 到西区
    summary, msg = case_svc_a.transfer("Q", "西区", operator="审批主管", remark="片区调整")
    check(summary is not None, f"移交应成功 (msg={msg})")
    check(summary["目标片区"] == "西区" and summary["渠道当前片区"] == "西区", "渠道当前片区改为西区")
    check(11 in summary["冻结历史申请"], "已受理的申请11列入冻结历史，不随转")
    app11a = store_a.find("application", 11)
    check(app11a["区级归属"] == "东区", "已受理申请的区级归属保留东区")
    check(app11a["领取经办"] == "东区经办", "已受理申请的经办保留东区经办")
    check(app11a["申请渠道"] == "Q渠道", "受理时的渠道保留，不随改区重写")

    # 移交后重复受理不产生第二份风评
    dup, msg = app_svc_a.run_action(11, "受理申请", {"handler": "东区经办", "region": "东区"})
    check(dup is None and "不得重复受理" in msg, f"重复受理应被拒 (msg={msg})")
    check(len(store_a.rows("risk_assess")) == risk_before_a + 1,
          "移交前后全流程风险评估始终只有一份")

    # 渠道表片区已切到西区
    channel_q = next(c for c in store_a.rows("channel_mgmt") if c["渠道编号"] == "Q")
    check(channel_q["所属片区"] == "西区", "渠道Q登记片区更新为西区")

    # ---------- 场景二：顺序 B：先移交返回、受理后到（已领取件不随转，原经办在原片区仍可办结） ----------
    print("=== 场景二B：先移交、后受理（已领取件历史冻结，原经办可继续受理） ===")
    store_b = _reload_store()
    app_svc_b = service_for("application")
    case_svc_b = ChannelCaseService()
    app_svc_b.claim(11, "东区经办", "东区")

    summary_b, msg = case_svc_b.transfer("Q", "西区")
    check(summary_b is not None, f"先移交应成功 (msg={msg})")
    check(11 in summary_b["冻结历史申请"], "已领取未受理的申请11同样冻结，不随转")
    app11b = store_b.find("application", 11)
    check(app11b["区级归属"] == "东区" and app11b["领取经办"] == "东区经办",
          "移交不重写已领取申请的归属与经办")

    # 原东区经办在东区仍可把自己领取的件受理完
    accepted_b, msg = app_svc_b.run_action(11, "受理申请", {"handler": "东区经办", "region": "东区"})
    check(accepted_b is not None and accepted_b["status"] == "受理中",
          f"原经办在原片区受理历史领取件应成功 (msg={msg})")
    risk_b = [r for r in store_b.rows("risk_assess")
              if str(r.get("关联申请", "")).startswith("申请#11-")]
    check(len(risk_b) == 1, "顺序B同样只产生一份风险评估")

    # 原经办在错误片区提交不能受理这件历史归属东区的申请
    cross_b, msg = app_svc_b.run_action(11, "受理申请", {"handler": "东区经办", "region": "西区"})
    check(cross_b is None and "跨区域提交被拒" in msg and "东区经办" in msg,
          f"西区受理历史件被拒并提示东区经办 (got {msg})")

    # ---------- 场景三：移交后新件归西区，东区旧清单领不到 ----------
    print("=== 场景三：Q 渠道新申请进入西区待办，东区无法领取 ===")
    store_c = _reload_store()
    app_svc_c = service_for("application")
    case_svc_c = ChannelCaseService()
    app_svc_c.claim(11, "东区经办", "东区")
    case_svc_c.transfer("Q", "西区")

    # Q 随后又进来一笔新申请（id=12）
    new_app, missing = app_svc_c.create_entry({
        "申请人": "陈十二",
        "身份证号": "APPL-0012",
        "贷款金额": 40.0,
        "贷款期限": "2026-11-29",
        "贷款用途": "设备采购",
        "申请渠道": "Q渠道",
        "申请日期": "2026-11-29",
        "备注说明": "Q转交西区后的新件",
        "渠道编号": "Q",
    })
    check(new_app is not None and not missing, f"Q渠道新申请登记成功 (missing={missing})")
    check(new_app["区级归属"] == "西区", "新件按渠道当前片区归属西区")
    check(new_app["领取状态"] == "待领取" and new_app["status"] == "待受理",
          "新件进入待领取待受理状态")
    new_id = new_app["id"]

    # 渠道案件表自动建案
    case_row = next((c for c in store_c.rows("channel_case") if c["关联申请"] == new_id), None)
    check(case_row is not None and case_row["当前片区"] == "西区",
          "转交结果落到渠道案件表，新件当前片区为西区")

    # 东区经办不能从旧清单再领
    east_claim, msg = app_svc_c.claim(new_id, "东区经办", "东区")
    check(east_claim is None and "无权跨区领取" in msg and "西区" in msg,
          f"东区领取西区新件应被拒 (got {msg})")

    # 西区经办领取并受理新件
    west_claim, msg = app_svc_c.claim(new_id, "西区经办", "西区")
    check(west_claim is not None and west_claim["领取经办"] == "西区经办",
          f"西区领取新件应成功 (msg={msg})")
    west_accept, msg = app_svc_c.run_action(
        new_id, "受理申请", {"handler": "西区经办", "region": "西区"})
    check(west_accept is not None and west_accept["status"] == "受理中",
          f"西区受理新件应成功 (msg={msg})")

    # 两个经办各办各的：东区持有11、西区受理12，风评各归各案不串案
    check(store_c.find("application", 11)["领取经办"] == "东区经办", "申请11仍归东区经办")
    check(store_c.find("application", new_id)["领取经办"] == "西区经办", "申请12归西区经办")
    risk_11 = [r for r in store_c.rows("risk_assess") if str(r.get("关联申请", "")).startswith("申请#11-")]
    risk_12 = [r for r in store_c.rows("risk_assess") if str(r.get("关联申请", "")).startswith(f"申请#{new_id}-")]
    check(len(risk_11) == 0, "申请11在本场景尚未受理，不应有风评")
    check(len(risk_12) == 1, "申请12受理后仅产生一份风险评估")

    # 东区经办随后在东区把自己领取的申请11受理完，仍只生成一份风评
    accept_11, msg = app_svc_c.run_action(11, "受理申请", {"handler": "东区经办", "region": "东区"})
    check(accept_11 is not None and accept_11["status"] == "受理中",
          f"东区经办受理历史领取件应成功 (msg={msg})")
    risk_11_after = [r for r in store_c.rows("risk_assess") if str(r.get("关联申请", "")).startswith("申请#11-")]
    check(len(risk_11_after) == 1, "申请11受理后仅一份风险评估，与申请12互不重复")

    # 未领取在途件随转：再造一件不领取直接移交
    pending_app, _ = app_svc_c.create_entry({
        "申请人": "临时在途", "身份证号": "APPL-T1", "贷款金额": 10.0,
        "申请渠道": "Q渠道", "申请日期": "2026-11-29", "渠道编号": "Q",
    })
    check(pending_app["区级归属"] == "西区", "再登记的Q件默认在西区队列")

    # ---------- 场景四：贷款申请待办 ----------
    print("=== 场景四：待办按片区/经办分流，历史已办结申请可查且不可改写 ===")
    store_d = _reload_store()
    app_svc_d = service_for("application")
    case_svc_d = ChannelCaseService()
    app_svc_d.claim(11, "东区经办", "东区")
    case_svc_d.transfer("Q", "西区")
    new_app_d, _ = app_svc_d.create_entry({
        "申请人": "陈十二", "身份证号": "APPL-0012", "贷款金额": 40.0,
        "申请渠道": "Q渠道", "申请日期": "2026-11-29", "渠道编号": "Q",
    })
    new_id_d = new_app_d["id"]

    east_board = app_svc_d.todo_board(handler="东区经办", region="东区")
    east_ids = {row["id"] for row in east_board}
    check(11 in east_ids, "东区待办仍包含本人已领取的申请11")
    check(new_id_d not in east_ids, "东区待办不再出现西区新件")
    row11 = next(row for row in east_board if row["id"] == 11)
    check(row11["可受理"] is True, "申请11对东区经办仍可受理")

    west_board = app_svc_d.todo_board(handler="西区经办", region="西区")
    west_ids = {row["id"] for row in west_board}
    check(new_id_d in west_ids, "西区待办包含Q渠道新件")
    check(11 not in west_ids, "西区待办不含东区历史领取件")
    row_new = next(row for row in west_board if row["id"] == new_id_d)
    check(row_new["可领取"] is True and row_new["可受理"] is False,
          "未领取件先可领取、暂不可受理")

    # 已办结的东区历史申请（种子申请13，58同城）
    hist = store_d.find("application", 13)
    check(hist is not None and hist["status"] == "已结清", "种子: 存在已办结东区历史申请13")
    check(hist["区级归属"] == "东区" and hist["领取经办"] == "东区经办",
          "历史申请保留当时的渠道归属与经办")
    claim_hist, msg = app_svc_d.claim(13, "西区经办", "西区")
    check(claim_hist is None and "历史归属不可改写" in msg,
          f"已办结历史申请不能被重新领取 (got {msg})")

    # 模拟 58 同城也转交西区：历史申请13不受影响
    case_svc_d.transfer("CH-004", "西区")
    hist_after = store_d.find("application", 13)
    check(hist_after["区级归属"] == "东区" and hist_after["历史经办"] == "东区经办",
          "渠道改区后已办结申请历史归属不被重写")
    hist_case = next(c for c in store_d.rows("channel_case") if c["关联申请"] == 13)
    check(hist_case["status"] == "已办结" and "保留不变" in hist_case["转交记录"],
          "案件表记录转交轨迹并标注历史归属保留")

    # 历史申请出现在原经办待办（只读视角）
    east_hist_board = app_svc_d.todo_board(handler="东区经办", region="东区")
    check(any(row["id"] == 13 for row in east_hist_board), "东区经办可在待办查到已办结历史申请")

    # ---------- 场景五：转交边界校验 ----------
    print("=== 场景五：转交动作边界 ===")
    store_e = _reload_store()
    case_svc_e = ChannelCaseService()

    bad, msg = case_svc_e.transfer("Q", "东区")
    check(bad is None and "无需重复转交" in msg, f"同片区转交应被拒 (got {msg})")
    bad, msg = case_svc_e.transfer("NOT-EXIST", "西区")
    check(bad is None and "未登记" in msg, f"未知渠道转交应被拒 (got {msg})")
    bad, msg = case_svc_e.transfer("CH-003", "西区")
    check(bad is None and "非合作中" in msg, f"已终止渠道转交应被拒 (got {msg})")

    # 通过渠道管理动作入口走通同一条转交链路
    ch_svc = service_for("channel_mgmt")
    entry, msg = ch_svc.run_action(5, "案件转交", {"target_region": "西区", "operator": "审批主管"})
    check(entry is not None and entry["所属片区"] == "西区",
          f"渠道管理「案件转交」动作应改片区 (msg={msg})")
    unknown, msg = ch_svc.run_action(5, "不存在的动作", {})
    check(unknown is None, "渠道管理未知动作仍被基类拦截")

    # 案件表查询过滤
    cases = case_svc_e.list_cases(channel_code="Q")
    check(all(c["渠道编号"] == "Q" for c in cases), "案件查询支持按渠道过滤")
    cases_east = case_svc_e.list_cases(region="东区")
    check(all(c["当前片区"] == "东区" for c in cases_east), "案件查询支持按片区过滤")

    # ---------- 汇总 ----------
    print(f"\n{'='*50}")
    print(f"渠道案件转交测试结果: {results['pass']} 通过, {results['fail']} 失败")
    if results["errors"]:
        for err in results["errors"]:
            print(f"  - {err}")
    return results


if __name__ == "__main__":
    _results = _run_tests()
    sys.exit(1 if _results["fail"] else 0)
