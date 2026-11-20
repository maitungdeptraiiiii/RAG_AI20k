from pathlib import Path

from src.agent.vehicles import detect_models, load_vehicle_names

MANIFEST = Path(__file__).parents[4] / "data" / "team-4.1" / "manifest" / "vehicles.yaml"
NAMES = {
    "VF 3": ["VF 3", "VF3"],
    "VF 6": ["VF 6", "VF6"],
    "Lạc Hồng 900 LX": ["Lạc Hồng 900 LX", "Lạc Hồng"],
    "VF e34": ["VF e34", "e34"],
}


def test_aliases_spacing_case_and_accents():
    assert detect_models(["con vf3 nhà em"], NAMES) == ["VF 3"]
    assert detect_models(["xe VF-6 bản Plus"], NAMES) == ["VF 6"]
    assert detect_models(["lac hong co gi hay"], NAMES) == ["Lạc Hồng 900 LX"]
    assert detect_models(["E34 sạc bao lâu"], NAMES) == ["VF e34"]


def test_order_of_appearance_and_no_partial_match():
    assert detect_models(["So sánh VF 6 với VF 3"], NAMES) == ["VF 6", "VF 3"]
    assert detect_models(["mã vf35", "avf 3", "pin 59,6 kWh"], NAMES) == []


def test_load_real_manifest():
    names = load_vehicle_names(MANIFEST)
    assert names["VF 3"] == ["VF 3", "VF3"]
    assert detect_models(["Xe tôi là VF3"], names) == ["VF 3"]
