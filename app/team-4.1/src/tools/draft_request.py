"""Tool ghi duy nhất: tạo nháp trong review, không gửi ra hệ thống bên ngoài."""

import re
import unicodedata

from src.domain.tools import ToolFailure, ToolResult, ToolSource
from src.tools.common import model_for, need


def requests_write(question: str) -> bool:
    text = unicodedata.normalize("NFD", question.casefold().replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    if re.search(r"\b(khong|chua|dung)\s+(?:(?:muon|dinh|can)\s+)?(?:gui|tao|dang ky)", text):
        return False
    if re.search(
        r"\b(cach|huong dan|quy trinh|thu tuc|muon biet|nhu the nao|ra sao|la gi|co can|co duoc)\b",
        text,
    ):
        return False
    return bool(
        re.search(
            r"\b(dang ky|tao (?:giup |ho )?(?:toi |minh )?(?:yeu cau|ho so)|"
            r"gui (?:giup |ho )?(?:toi |minh )?yeu cau)\b",
            text,
        )
    )


class DraftRequest:
    def __init__(self, review):
        self.review = review

    def run(self, args, ctx):
        if not ctx.write_allowed or not requests_write(ctx.question):
            raise ToolFailure("not_permitted", "Người dùng chưa yêu cầu tạo/gửi bản nháp")
        model = model_for(args.model, ctx)
        if model is None:
            return need("model")
        evidence = []
        payload = args.model_dump(mode="json") | {"model": model}
        if args.kind == "warranty_request":
            check = ctx.warranty_checks.get(args.warranty_check_ref or "")
            if check is None or check.status != "ok" or check.result.get("model") != model:
                raise ToolFailure("not_permitted", "Cần check_warranty hợp lệ trong cùng request")
            payload["warranty_check"] = check.result
            evidence = [s.model_dump(mode="json") for s in check.sources]
        else:
            missing = [
                name for name in ("preferred_city", "preferred_date") if getattr(args, name) is None
            ]
            if missing:
                return need(*missing)
            if args.preferred_date < ctx.as_of:
                return need("preferred_date")
        if ctx.draft_id:
            raise ToolFailure("not_permitted", "Mỗi câu hỏi chỉ tạo một bản nháp")
        review_id, token = self.review.create_request(args.kind, payload, evidence, ctx)
        ctx.draft_id = review_id
        if token:
            # Chỉ đưa cho API/UI sau loop, không gửi token cho LLM hay trace.
            ctx.actions.append({"kind": "contact_form", "review_id": review_id, "token": token})
        result = {
            "review_id": review_id,
            "state": "draft",
            "next_step": "Bổ sung liên hệ qua form riêng để nhân viên xem xét",
        }
        return ToolResult(
            status="ok",
            result=result,
            sources=[
                ToolSource(
                    kind="request",
                    ref="review:" + review_id,
                    title="Bản nháp yêu cầu",
                    source_uri="review://" + review_id,
                    locator="draft",
                    quote=f"Đã tạo bản nháp {review_id}, chưa gửi ra ngoài",
                )
            ],
        )
