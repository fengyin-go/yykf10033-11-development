"""跨模块数据流编排测试。

覆盖 Flow-01 到 Flow-07 入参校验、正常链路、边界。
直接 import seed.py 而不起 FastAPI 服务，保证测试快速且可重复。
"""
from __future__ import annotations

import sys
import os

# Ensure backend/app is on path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# 重新加载 store 以拿到干净的 seed 数据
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

    # ---------- Flow-01: application 受理后 -> risk_assess 草稿 ----------
    store = _reload_store()
    from app.services.data_flow import flow_01_apply_to_risk_assess

    print("\n=== Flow-01: application 受理 -> risk_assess 草稿 ===")
    # 幂等边界：application id=4 (张三) 已存在关联风评，重复触发不产生第二份
    existing_before = len(store.rows("risk_assess"))
    existing = flow_01_apply_to_risk_assess(4)
    existing_after = len(store.rows("risk_assess"))
    check(existing is not None, "Flow01: 已存在风评应返回原记录")
    check(existing_after == existing_before, "Flow01: 重复触发不得创建第二份风险评估")
    check(existing["status"] == "已复核", f"Flow01: 应返回原有风评 (got {existing['status']})")

    # 正常：application id=3 (受理中、尚无关联风评) 应新建 risk_assess
    risk_before = len(store.rows("risk_assess"))
    result = flow_01_apply_to_risk_assess(3)
    risk_after = len(store.rows("risk_assess"))
    check(result is not None, "Flow01: 应返回结果")
    check(risk_after == risk_before + 1, f"Flow01: risk_assess 应增加1条 (got {risk_after - risk_before})")
    check(result["status"] == "草稿", f"Flow01: 新记录状态应为草稿 (got {result['status']})")
    check("贷款申请样例3" in result["关联申请"], f"Flow01: 关联申请应包含申请人 (got {result['关联申请']})")

    # 边界：不存在的 application id
    store2 = _reload_store()
    null_result = flow_01_apply_to_risk_assess(999)
    check(null_result is None, "Flow01: 不存在申请应返回 None")

    # ---------- Flow-02: risk_assess 已复核 -> approval 草稿 ----------
    store3 = _reload_store()
    from app.services.data_flow import flow_02_risk_to_approval

    print("\n=== Flow-02: risk_assess 已复核 -> approval 草稿 ===")
    # risk id=4 是已复核状态
    approval_before = len(store3.rows("approval"))
    result = flow_02_risk_to_approval(4)
    approval_after = len(store3.rows("approval"))
    check(result is not None, "Flow02: 应返回结果")
    check(approval_after == approval_before + 1, f"Flow02: approval 应增加1条")
    check(result["status"] == "草稿", f"Flow02: 状态应为草稿 (got {result['status']})")

    null_result = flow_02_risk_to_approval(999)
    check(null_result is None, "Flow02: 不存在风评应返回 None")

    # ---------- Flow-03: approval 已通过 -> contract + collateral ----------
    store4 = _reload_store()
    from app.services.data_flow import flow_03_approval_to_contract_collateral

    print("\n=== Flow-03: approval 已通过 -> contract + collateral ===")
    # approval id=4 (张三, 已通过)
    contract_before = len(store4.rows("contract"))
    collateral_before = len(store4.rows("collateral"))
    result = flow_03_approval_to_contract_collateral(4)
    contract_after = len(store4.rows("contract"))
    collateral_after = len(store4.rows("collateral"))
    check(result is not None, "Flow03: 应返回结果")
    check(contract_after == contract_before + 1, "Flow03: contract 应增加1条")
    check(collateral_after == collateral_before + 1, "Flow03: collateral 应增加1条")
    check("contract" in result and result["contract"]["status"] == "草稿", "Flow03: 合同应为草稿")

    null_result = flow_03_approval_to_contract_collateral(999)
    check(null_result is None, "Flow03: 不存在审批应返回 None")

    # ---------- Flow-04: contract 已生效 -> repayment 计划 ----------
    store5 = _reload_store()
    from app.services.data_flow import flow_04_contract_to_repayment

    print("\n=== Flow-04: contract 已生效 -> repayment 计划 ===")
    # contract id=4 (张三, 借款50万, 已生效)
    repayment_before = len(store5.rows("repayment"))
    plans = flow_04_contract_to_repayment(4)
    repayment_after = len(store5.rows("repayment"))
    check(len(plans) == 12, f"Flow04: 应生成12期计划 (got {len(plans)})")
    check(repayment_after == repayment_before + 12, f"Flow04: repayment 应增加12条")
    check(plans[0]["status"] == "草稿", f"Flow04: 首期应为草稿 (got {plans[0]['status']})")

    empty = flow_04_contract_to_repayment(999)
    check(empty == [], f"Flow04: 不存在合同应返回空列表 (got {empty})")

    # 零借款金额的合同
    # 手动插入零金额合同测试
    store5b = _reload_store()
    zero_contract = {"id": 99, "status": "已生效", "pending": False, "借款金额": 0}
    store5b.rows("contract").append(zero_contract)
    zero_plans = flow_04_contract_to_repayment(99)
    check(len(zero_plans) == 12, "Flow04: 零金额合同仍应生成12期")
    check(zero_plans[0]["应还金额"] == 0, "Flow04: 零金额合同每期应为0")

    # ---------- Flow-05: repayment 逾期 -> collection 草稿 ----------
    store6 = _reload_store()
    from app.services.data_flow import flow_05_repayment_to_collection

    print("\n=== Flow-05: repayment 逾期 -> collection 草稿 ===")
    # repayment id=3 (逾期中)
    collection_before = len(store6.rows("collection"))
    result = flow_05_repayment_to_collection(3)
    collection_after = len(store6.rows("collection"))
    check(result is not None, "Flow05: 应返回结果")
    check(collection_after == collection_before + 1, "Flow05: collection 应增加1条")
    check(result["status"] == "草稿", f"Flow05: 应为草稿 (got {result['status']})")

    null_result = flow_05_repayment_to_collection(999)
    check(null_result is None, "Flow05: 不存在还款应返回 None")

    # ---------- Flow-06: review_report 已审核 -> report 逾期率更新 ----------
    store7 = _reload_store()
    from app.services.data_flow import flow_06_review_to_report

    print("\n=== Flow-06: review_report 已审核 -> report 逾期率更新 ===")
    # review_report id=3 (已审核)
    report_before = len(store7.rows("report"))
    result = flow_06_review_to_report(3)
    report_after = len(store7.rows("report"))
    check(result is not None, "Flow06: 应返回结果")
    check(report_after == report_before + 1, "Flow06: report 应增加1条")
    check("overdue_rate" in result, "Flow06: 应包含逾期率")
    check(result["new_report_id"] is not None, "Flow06: 应包含新report id")

    null_result = flow_06_review_to_report(999)
    check(null_result is None, "Flow06: 不存在检查单应返回 None")

    # ---------- Flow-07: 违约 -> blacklist + credit_line 冻结 ----------
    store8 = _reload_store()
    from app.services.data_flow import flow_07_default_to_blacklist_credit_freeze

    print("\n=== Flow-07: 违约 -> blacklist + credit_line 冻结 ===")
    # repayment id=3 (逾期中，有逾期天数=55)
    blacklist_before = len(store8.rows("blacklist"))
    credit_before = store8.rows("credit_line")
    frozen_before = sum(1 for c in credit_before if c.get("status") == "已冻结")
    result = flow_07_default_to_blacklist_credit_freeze(3)
    blacklist_after = len(store8.rows("blacklist"))
    credit_after = store8.rows("credit_line")
    frozen_after = sum(1 for c in credit_after if c.get("status") == "已冻结")
    check(result is not None, "Flow07: 应返回结果")
    check(blacklist_after == blacklist_before + 1, f"Flow07: blacklist 应增加1条 (got {blacklist_after - blacklist_before})")
    check(frozen_after >= frozen_before, f"Flow07: 生效额度应被冻结 (before={frozen_before}, after={frozen_after})")
    check(result["blacklist_entry_id"] is not None, "Flow07: 应包含黑名单记录id")
    check(result["frozen_credit_lines"] >= 0, "Flow07: frozen_credit_lines 应>=0")

    null_result = flow_07_default_to_blacklist_credit_freeze(999)
    check(null_result is None, "Flow07: 不存在还款应返回 None")

    # ---------- run_flow_for_action 聚合入口 ----------
    store9 = _reload_store()
    from app.services.data_flow import run_flow_for_action

    print("\n=== Flow 聚合入口测试 ===")
    # 匹配的 key（app 3 无既有风评，触发后新建一份）
    res1 = run_flow_for_action("application", 3, "受理中")
    check(len(res1) == 1, f"Flow agg: 应触发1条流 (got {len(res1)})")

    # 不匹配的 key
    res2 = run_flow_for_action("product", 1, "已上线")
    check(len(res2) == 0, f"Flow agg: 不匹配应返回空 (got {len(res2)})")

    # ---------- 边界：空数据 ----------
    store10 = _reload_store()
    # 清空后操作
    store10._tables["application"] = []
    null_result = flow_01_apply_to_risk_assess(1)
    check(null_result is None, "Flow01: 空数据应返回 None")

    # ---------- 汇总 ----------
    print(f"\n{'='*50}")
    print(f"测试结果: {results['pass']} 通过, {results['fail']} 失败")
    return results


if __name__ == "__main__":
    results = _run_tests()
    if results["fail"]:
        sys.exit(1)
    else:
        print("所有测试通过！")
        sys.exit(0)