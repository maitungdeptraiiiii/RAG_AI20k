"""Agent loop: tool tra theo xe chỉ nhận mẫu người dùng đã nêu; tool không gắn xe thì không chặn."""

from collections import Counter

from src.agent.loop import _plan_table, _Scope
from src.core.config import AgentConfig


def plan(name, arguments, models):
    scope = _Scope(user_models=models, with_docs=set(models), shared_ids=[], doc_types=[])
    return _plan_table(name, arguments, Counter(), AgentConfig(), scope)


def test_single_user_model_fills_missing_model_in_vehicles():
    result = plan("get_vehicle_info", {"vehicles": [{"line": "All New"}]}, ["VF 8"])
    assert result.error is None
    assert result.arguments["vehicles"] == [{"line": "All New", "model": "VF 8"}]


def test_model_not_mentioned_by_user_is_rejected_but_line_name_is_accepted():
    assert plan("get_vehicle_info", {"vehicles": [{"model": "VF 9"}]}, ["VF 8"]).error
    assert (
        plan("get_vehicle_info", {"vehicles": [{"model": "VF 8 All New"}]}, ["VF 8"]).error is None
    )
    assert plan("estimate_installment", {"model": "VF 9"}, ["VF 8"]).error


def test_vehicle_tools_need_a_user_model_but_filter_and_location_do_not():
    assert plan("estimate_on_road_cost", {}, []).error
    assert plan("filter_vehicles", {"group": "SUV"}, []).error is None
    assert plan("find_location", {"kinds": ["workshop"]}, []).error is None
