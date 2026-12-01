"""Diff hai kho luật ở mức phiên bản điều khoản, và digest của bản diff + tác động mà người duyệt đã xem.

So bằng TẬP phiên bản (valid_from, valid_to, text) của từng điều khoản nên thấy cả thay đổi phụ do dựng lại kho ở văn
bản khác văn bản vừa nạp, không phụ thuộc id thao tác."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator

from rag.legal.models import ProvisionVersion
from rag.legal.store import LegalStore

Versions = list[ProvisionVersion]


def _text_sha(v: ProvisionVersion) -> str:
    return hashlib.sha256(v.text.encode("utf-8")).hexdigest()[:16]


def _identity(v: ProvisionVersion) -> tuple:
    return v.valid_from, v.valid_to, _text_sha(v)


def _by_provision(store: LegalStore, key: str) -> dict[str, Versions]:
    out: dict[str, Versions] = {}
    for v in store.versions(key):
        out.setdefault(v.provision_id, []).append(v)
    return out


def differing_provisions(old: LegalStore, new: LegalStore) -> Iterator[tuple[str, str, Versions, Versions]]:
    """(document_key, provision_id, phiên bản cũ, phiên bản mới) của mọi điều khoản có tập phiên bản khác nhau, sắp theo
    (document_key, provision_id). Bỏ qua văn bản hợp nhất."""
    old_keys = {d.document_key for d in old.documents() if not d.is_consolidated}
    new_keys = {d.document_key for d in new.documents() if not d.is_consolidated}
    for key in sorted(old_keys | new_keys):
        before = _by_provision(old, key) if key in old_keys else {}
        after = _by_provision(new, key) if key in new_keys else {}
        for pid in sorted(before.keys() | after.keys()):
            a, b = before.get(pid, []), after.get(pid, [])
            if {_identity(v) for v in a} != {_identity(v) for v in b}:
                yield key, pid, a, b


def _shown(side: Versions, other: Versions) -> dict | None:
    """Phiên bản đại diện của một bên: phiên bản bắt đầu muộn nhất trong số không có ở bên kia (nếu bên này không có gì
    riêng thì muộn nhất của cả bên). None khi điều khoản không tồn tại ở bên này."""
    if not side:
        return None
    seen = {_identity(v) for v in other}
    v = max([v for v in side if _identity(v) not in seen] or side, key=lambda v: v.valid_from)
    return {"valid_from": v.valid_from.isoformat(), "valid_to": v.valid_to.isoformat() if v.valid_to else None,
            "text_sha": _text_sha(v), "status": v.verification_status}


def _versions_sha(before: Versions, after: Versions) -> str:
    """Hash toàn bộ phiên bản hai bên: `before` / `after` chỉ hiện một phiên bản mỗi bên, digest phải thấy phần còn lại."""
    sides = [sorted((v.valid_from.isoformat(), v.valid_to.isoformat() if v.valid_to else "", _text_sha(v),
                     v.verification_status) for v in side) for side in (before, after)]
    return hashlib.sha256(json.dumps(sides).encode("utf-8")).hexdigest()


def version_diff(old: LegalStore, new: LegalStore) -> list[dict]:
    return [{"document_key": key, "provision_id": pid,
             "kind": "added" if not a else "removed" if not b else "changed",
             "before": _shown(a, b), "after": _shown(b, a), "versions_sha": _versions_sha(a, b)}
            for key, pid, a, b in differing_provisions(old, new)]


def digest_of(diff: list[dict], impact_summary: dict) -> str:
    payload = json.dumps({"diff": diff, "impact": impact_summary}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


__all__ = ["differing_provisions", "digest_of", "version_diff"]
