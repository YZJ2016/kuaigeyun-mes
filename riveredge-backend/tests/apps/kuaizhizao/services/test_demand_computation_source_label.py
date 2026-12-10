"""需求计算来源名称快照：订单/预测取客户，需求计划取需求名称。"""

from types import SimpleNamespace

from apps.kuaizhizao.services.demand_computation_service import DemandComputationService


def test_source_label_uses_customer_for_order_and_forecast():
    demand = SimpleNamespace(customer_name="华北客户", demand_name="计划名", demand_type="sales_order")
    assert DemandComputationService._resolve_computation_source_label(demand, "sales_order") == "华北客户"
    assert DemandComputationService._resolve_computation_source_label(demand, "sales_forecast") == "华北客户"


def test_source_label_uses_demand_name_for_plan():
    demand = SimpleNamespace(customer_name="华北客户", demand_name="六月需求", demand_type="demand_plan")
    assert DemandComputationService._resolve_computation_source_label(demand, "demand_plan") == "六月需求"


def test_source_label_stays_empty_without_snapshot():
    demand = SimpleNamespace(customer_name="  ", demand_name="计划名", demand_type="sales_order")
    assert DemandComputationService._resolve_computation_source_label(demand, "sales_order") is None
    plan = SimpleNamespace(customer_name="华北客户", demand_name="", demand_type="demand_plan")
    assert DemandComputationService._resolve_computation_source_label(plan, "demand_plan") is None
