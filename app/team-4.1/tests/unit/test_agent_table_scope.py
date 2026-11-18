"""Agent loop: tool bảng tra được mọi mẫu; người dùng nêu một mẫu thì điền `model` còn trống."""

from collections import Counter

from src.agent.loop import _plan_table, _Scope
from src.core.config import AgentConfig


def plan(name, arguments, models):
    scope = _Scope(user_models=models, with_docs=set(models), shared_ids=[], doc_types=[])
    return _plan_table(name, arguments, Counter(), AgentConfig(), scope)


def test_single_user_model_fills_missing_model():
    result = plan("get_vehicle_info", {"vehicles": [{"line": "All New"}]}, ["VF 8"])
    assert result.error is None
    assert result.arguments["vehicles"] == [{"line": "All New", "model": "VF 8"}]
    assert plan("estimate_on_road_cost", {}, ["VF 5"]).arguments == {"model": "VF 5"}


def test_model_not_mentioned_by_user_is_allowed():
    # Tư vấn chọn xe: bot tra mẫu filter_vehicles gợi ý, người dùng chưa nêu
    result = plan("get_vehicle_info", {"vehicles": [{"model": "VF 6"}, {"model": "VF 7"}]}, [])
    assert result.error is None
    assert plan("estimate_installment", {"model": "VF 9"}, ["VF 8"]).arguments == {"model": "VF 9"}


def test_missing_model_not_filled_when_user_named_zero_or_several():
    assert plan("estimate_on_road_cost", {}, []).arguments == {}
    assert plan("estimate_on_road_cost", {}, ["VF 5", "VF 6"]).arguments == {}
    assert plan("filter_vehicles", {"group": "SUV"}, []).error is None
    assert plan("find_location", {"kinds": ["workshop"]}, []).error is None
