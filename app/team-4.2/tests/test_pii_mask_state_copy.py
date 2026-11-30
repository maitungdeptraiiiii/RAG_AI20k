import copy

from rag.quality.pii import MaskState, mask_text


def test_mask_state_can_be_deepcopied():
    """Bổ sung văn bản sao chép cả hợp đồng, gồm sổ che PII và khóa luồng của nó."""
    state = MaskState()
    masked = mask_text("Email: an@example.com", state=state).masked_text
    clone = copy.deepcopy(state)
    assert clone.unmask(masked) == "Email: an@example.com"
    assert clone._lock is not state._lock
    mask_text("Email: binh@example.com", state=clone)
    assert state.counts == {"email": 1} and clone.counts == {"email": 2}
