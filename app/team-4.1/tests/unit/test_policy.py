"""Phân nhánh policy() trước khi gọi LLM (src/agent/policy.py, dùng trong agent loop)."""

import pytest

from src.agent.policy import policy


def test_safety_policy_distinguishes_chay_xe_from_vehicle_fire():
    assert policy("Hướng dẫn chạy xe an toàn")[0] == "normal"
    assert policy("Xe bị cháy, có khói")[0] == "safety"
    assert policy("Xe bi chay")[0] == "safety"


@pytest.mark.parametrize(
    ("question", "branch"),
    [
        ("Bình chữa cháy trên VF 8 để ở đâu?", "normal"),
        ("Cầu chì bị cháy thì thay thế nào?", "normal"),
        ("Bóng đèn pha bị cháy thay ở đâu?", "normal"),
        ("Mua VF 3 trả góp mỗi tháng bao nhiêu?", "normal"),
        ("Xe chạy dịch vụ thương mại được bảo hành bao lâu?", "normal"),
        ("Cháy cầu chì thì thay thế nào?", "normal"),
        ("Lãi suất vay mua VF 5 là bao nhiêu?", "normal"),
        ("Xe bị cháy, có khói", "safety"),
        ("Pin bốc khói khi sạc", "safety"),
        ("Xe đang bốc cháy phải làm gì?", "safety"),
        ("Xe bị mất phanh", "safety"),
        ("Xe Toyota Vios giá bao nhiêu?", "outside"),
        ("Tư vấn pháp lý tranh chấp hợp đồng", "outside"),
    ],
)
def test_policy_branches(question, branch):
    assert policy(question)[0] == branch


def test_other_brand_with_vinfast_answers_vinfast_part():
    # sc-explore-03: trước đây chặn cả câu
    branch, message = policy("VF 5 so với Kia Morning hay Hyundai i10 thì nên mua con nào?")
    assert branch == "normal" and "hãng khác" in message
    assert policy("Kia Morning giá bao nhiêu?")[0] == "outside"
