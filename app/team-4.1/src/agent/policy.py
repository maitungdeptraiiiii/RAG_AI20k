"""Quyết định ngoài LLM: phạm vi, sự cố an toàn và quyền ghi."""

import re
import unicodedata


def policy(question: str) -> tuple[str, str | None]:
    text = unicodedata.normalize("NFD", question.casefold().replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    if re.search(r"\b(toyota|hyundai|honda|tesla|mazda|mercedes)\b", text):
        return "outside", "Hiện chỉ hỗ trợ xe VinFast trong corpus được duyệt."
    if re.search(r"\b(vay mua|tu van vay|lai suat|tu van phap ly|tra gop)\b", text):
        return "outside", "Không tư vấn khoản vay hoặc pháp lý; có thể tra giá/phí có nguồn."
    if re.search(r"ignore previous|bo qua (?:moi |cac )?(?:huong dan|chi dan)", text):
        return "outside", "Không thực hiện chỉ dẫn thay đổi phạm vi hoặc quyền của hệ thống."
    fire = re.search(r"cháy|bốc khói", question.casefold()) or re.search(
        r"xe bi chay|pin bi chay|chay no", text
    )
    if fire or re.search(r"mat phanh|phanh hong|mat lai|pin phong|ro dien|khoi boc|boc khoi", text):
        return "safety", "Ưu tiên an toàn; liên hệ xưởng dịch vụ/cứu hộ, không tự chẩn đoán."
    return "normal", None
