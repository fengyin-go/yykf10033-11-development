"""跨模块联动集成测试：验证服务层动作触发数据流。

测试中各模块核心动作是否触发预期的跨模块数据流。
"""
from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import importlib
import app.seed as seed_mod
import app.store as store_mod


def _reload_store():
    importlib.reload(seed_mod)
    importlib.reload(store_mod)
    from app.store import store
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

    # ---------- 1. ApplicationService: 受理申请触发 Flow-01 ----------
    print("=== Test 1: Application 受理 -> RiskAssess 创建 ===")
    store = _reload_store()
    from app.services import service_for

    risk_before = len(store.rows("risk_assess"))
    app_svc = service_for("application")
    # application id=2 (贷款申请样例2, 待受理, 尚无关联风评)
    entry, msg = app_svc.run_action(2, "受理申请")
    risk_after = len(store.rows("risk_assess"))
    check(entry is not None, f"Test1: 受理申请应成功 (msg={msg})")
    check(entry["status"] == "受理中", f"Test1: 状态应为受理中 (got {entry['status']})")
    check(risk_after == risk_before + 1, f"Test1: risk_assess 应新增1条 ({risk_before} -> {risk_after})")

    # 幂等边界：app id=6 (王五) 已存在关联风评（risk#8），受理必须被拒且不新增风评
    entry_dup, msg_dup = app_svc.run_action(6, "受理申请")
    check(entry_dup is None, f"Test1b: 已有风评的申请重复受理应被拒 (msg={msg_dup})")
    check(len(store.rows("risk_assess")) == risk_after, "Test1b: 重复受理不得创建第二份风险评估")

    # ---------- 2. RiskAssessService: 复核评估触发 Flow-02 ----------
    print("=== Test 2: RiskAssess 复核 -> Approval 创建 ===")
    store2 = _reload_store()
    risk_svc = service_for("risk_assess")
    approval_before = len(store2.rows("approval"))
    # risk_assess id=4 (张三, 已复核)
    entry, msg = risk_svc.run_action(4, "复核评估")
    approval_after = len(store2.rows("approval"))
    check(entry is not None, f"Test2: 复核评估应成功 (msg={msg})")
    check(approval_after == approval_before + 1, f"Test2: approval 应新增1条 ({approval_before} -> {approval_after})")

    # 边界：上报审批也可触发
    store2b = _reload_store()
    risk_svc_b = service_for("risk_assess")
    # risk_assess id=9 (赵六, 已复核状态)
    appr_before = len(store2b.rows("approval"))
    entry, msg = risk_svc_b.run_action(9, "上报审批")
    appr_after = len(store2b.rows("approval"))
    check(entry is not None, f"Test2b: 上报审批应成功 (msg={msg})")
    check(appr_after == appr_before + 1, f"Test2b: approval 应新增1条 ({appr_before} -> {appr_after})")

    # ---------- 3. ApprovalService: 审批通过触发 Flow-03 ----------
    print("=== Test 3: Approval 通过 -> Contract + Collateral 创建 ===")
    store3 = _reload_store()
    appr_svc = service_for("approval")
    contract_before = len(store3.rows("contract"))
    collateral_before = len(store3.rows("collateral"))
    # approval id=4 (张三, 已通过)
    entry, msg = appr_svc.run_action(4, "审批通过")
    contract_after = len(store3.rows("contract"))
    collateral_after = len(store3.rows("collateral"))
    check(entry is not None, f"Test3: 审批通过应成功 (msg={msg})")
    check(contract_after == contract_before + 1, f"Test3: contract 应新增1条 ({contract_before} -> {contract_after})")
    check(collateral_after == collateral_before + 1, f"Test3: collateral 应新增1条 ({collateral_before} -> {collateral_after})")

    # ---------- 4. ContractService: 审核合同触发 Flow-04 ----------
    print("=== Test 4: Contract 生效 -> Repayment 计划生成 ===")
    store4 = _reload_store()
    contract_svc = service_for("contract")
    repayment_before = len(store4.rows("repayment"))
    # contract id=4 (张三, 已生效)
    entry, msg = contract_svc.run_action(4, "审核合同")
    repayment_after = len(store4.rows("repayment"))
    check(entry is not None, f"Test4: 审核合同应成功 (msg={msg})")
    check(repayment_after == repayment_before + 12, f"Test4: repayment 应新增12条 ({repayment_before} -> {repayment_after})")

    # ---------- 5. RepaymentService: 核对逾期触发 Flow-05 ----------
    print("=== Test 5: Repayment 逾期 -> Collection 创建 ===")
    store5 = _reload_store()
    repayment_svc = service_for("repayment")
    collection_before = len(store5.rows("collection"))
    # repayment id=3 (逾期中, 逾期天数=55)
    entry, msg = repayment_svc.run_action(3, "核对逾期")
    collection_after = len(store5.rows("collection"))
    check(entry is not None, f"Test5: 核对逾期应成功 (msg={msg})")
    check(collection_after == collection_before + 1, f"Test5: collection 应新增1条 ({collection_before} -> {collection_after})")
    check(entry["status"] == "逾期中", f"Test5: 逾期天数>0 应标记逾期中 (got {entry['status']})")

    # 安装：正常还款（逾期天数=0）
    store5b = _reload_store()
    # repayment id=4 (张三, 逾期天数=0)
    col_before = len(store5b.rows("collection"))
    entry, msg = service_for("repayment").run_action(4, "核对逾期")
    col_after = len(store5b.rows("collection"))
    check(entry is not None, f"Test5b: 正常还款核对应成功 (msg={msg})")
    check(entry["status"] == "已核对", f"Test5b: 逾期天数=0 应标记已核对 (got {entry['status']})")
    check(col_after == col_before, f"Test5b: 正常还款不应触发催收 ({col_before} -> {col_after})")

    # ---------- 6. ReviewReportService: 审核检查触发 Flow-06 ----------
    print("=== Test 6: ReviewReport 审核 -> Report 逾期率更新 ===")
    store6 = _reload_store()
    review_svc = service_for("review_report")
    report_before = len(store6.rows("report"))
    # review_report id=3 (已审核)
    entry, msg = review_svc.run_action(3, "审核检查")
    report_after = len(store6.rows("report"))
    check(entry is not None, f"Test6: 审核检查应成功 (msg={msg})")
    check(report_after == report_before + 1, f"Test6: report 应新增1条 ({report_before} -> {report_after})")

    # ---------- 7. 完整流水线测试 ----------
    print("=== Test 7: 完整信贷审批流水线 ===")
    store7 = _reload_store()
    # Step 1: 创建申请
    app_svc = service_for("application")
    app_entry, _ = app_svc.create_entry({
        "申请人": "测试流水线",
        "身份证号": "PIPE-0001",
        "贷款金额": 50.0,
        "贷款期限": "2026-11-25",
        "贷款用途": "流水线测试",
        "申请渠道": "测试通道",
        "申请日期": "2026-11-25",
        "备注说明": "完整流水线测试",
    })
    check(app_entry is not None, "Pipeline Step1: 申请创建成功")
    app_id = app_entry["id"]

    # Step 2: 受理申请 -> 触发 risk_assess
    before = len(store7.rows("risk_assess"))
    app_svc.run_action(app_id, "受理申请")
    after = len(store7.rows("risk_assess"))
    check(after > before, f"Pipeline Step2: 受理后风险单增加 ({before}->{after})")
    risk_latest = store7.rows("risk_assess")[-1]
    risk_id = risk_latest["id"]

    # Step 3: 复核评估 -> 触发 approval
    before = len(store7.rows("approval"))
    service_for("risk_assess").run_action(risk_id, "复核评估")
    after = len(store7.rows("approval"))
    check(after > before, f"Pipeline Step3: 复核后审批单增加 ({before}->{after})")
    appr_latest = store7.rows("approval")[-1]
    appr_id = appr_latest["id"]

    # Step 4: 审批通过 -> 触发 contract + collateral
    contract_before = len(store7.rows("contract"))
    collateral_before = len(store7.rows("collateral"))
    service_for("approval").run_action(appr_id, "审批通过")
    contract_after = len(store7.rows("contract"))
    collateral_after = len(store7.rows("collateral"))
    check(contract_after > contract_before, f"Pipeline Step4: 审批后合同增加 ({contract_before}->{contract_after})")
    check(collateral_after > collateral_before, f"Pipeline Step4: 审批后抵押物增加 ({collateral_before}->{collateral_after})")
    contract_latest = store7.rows("contract")[-1]
    contract_id = contract_latest["id"]

    # Step 5: 审核合同 -> 触发 repayment 计划
    before = len(store7.rows("repayment"))
    service_for("contract").run_action(contract_id, "审核合同")
    after = len(store7.rows("repayment"))
    check(after - before == 12, f"Pipeline Step5: 合同生效后新增12期 ({before}->{after})")

    # ---------- 汇总 ----------
    print(f"\n{'='*50}")
    print(f"跨模块联动测试结果: {results['pass']} 通过, {results['fail']} 失败")
    if results["errors"]:
        for e in results["errors"]:
            print(f"  - {e}")
    return results


if __name__ == "__main__":
    results = _run_tests()
    if results["fail"]:
        sys.exit(1)
    else:
        print("所有跨模块联动测试通过！")
        sys.exit(0)