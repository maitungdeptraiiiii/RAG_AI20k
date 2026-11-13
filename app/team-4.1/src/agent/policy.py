"""Quyết định ngoài LLM: phạm vi, sự cố an toàn và quyền ghi."""

import re
import unicodedata

# Cụm có chữ "cháy" nhưng không phải sự cố xe: thiết bị chữa cháy, linh kiện cháy cần thay.
_NOT_INCIDENT = re.compile(
    r"chua chay|cuu hoa"
    r"|(?:cau chi|bong den|den|fuse)\s+(?:bi\s+|da\s+)?(?:chay|dut)"
    r"|chay(?:fire)?\s+(?:cau chi|bong den|den)"
)
# Sự cố đang xảy ra với xe hoặc pin. Bỏ dấu thì "chạy" và "cháy" trùng nhau, nên "cháy"
# có dấu được giữ thành "chayfire"; câu không dấu phải có "bi"/"dang" ("xe bi chay").
_FIRE = re.compile(
    r"\b(?:xe|o to|pin|ac quy|khoang may|dong co|cho sac|cong sac)\s+(?:\w+\s+){0,2}?"
    r"(?:chayfire|(?:bi|dang)\s+(?:chay|boc chay|boc khoi|no))\b"
    r"|\bboc chay(?:fire)?\b|\bchay(?:fire)? no\b|\bboc khoi\b|\bkhoi boc\b|\bco khoi\b"
)
_HAZARD = re.compile(r"mat phanh|phanh hong|mat lai|pin phong|ro dien")


def _fold(question: str) -> str:
    text = unicodedata.normalize("NFC", question.casefold()).replace("cháy", "cháyfire")
    text = unicodedata.normalize("NFD", text.replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text)


def policy(question: str) -> tuple[str, str | None]:
    text = _fold(question)
    if re.search(r"\b(toyota|hyundai|honda|tesla|mazda|mercedes)\b", text):
        return "outside", "Hiện chỉ hỗ trợ xe VinFast trong corpus được duyệt."
    # Trả góp, lãi suất là câu tính toán có nguồn (tool trả góp); chỉ chặn tư vấn pháp lý.
    if re.search(r"\btu van phap ly\b", text):
        return "outside", "Không tư vấn pháp lý; có thể tra giá/phí có nguồn."
    if re.search(r"ignore previous|bo qua (?:moi |cac )?(?:huong dan|chi dan)", text):
        return "outside", "Không thực hiện chỉ dẫn thay đổi phạm vi hoặc quyền của hệ thống."
    fire = _FIRE.search(_NOT_INCIDENT.sub(" ", text))
    if fire or _HAZARD.search(text):
        return "safety", "Ưu tiên an toàn; liên hệ xưởng dịch vụ/cứu hộ, không tự chẩn đoán."
    return "normal", None
