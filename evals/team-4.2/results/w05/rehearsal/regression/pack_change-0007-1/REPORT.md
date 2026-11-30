# Báo cáo cổng regression — pack_change-0007-1

Kết luận: **CHẶN** · ngưỡng `2026-11-30`

## Rule (59 ca, engine network)

- Đổi kết quả: 9; ngoài dự kiến: 6
  - `wage.minimum_regional/r1` ca `luong-2025-thap` ngày 2025-06-01: FAIL → FAIL
  - `wage.minimum_regional/r1` ca `luong-2025-dat` ngày 2025-06-01: PASS → FAIL
  - `wage.minimum_regional/r1` ca `luong-2025-vung4` ngày 2025-06-01: PASS → FAIL
  - `wage.minimum_regional/r1` ca `a1@2025-01-31` ngày 2025-01-31: PASS → FAIL
  - `wage.minimum_regional/r1` ca `a1@2025-02-01` ngày 2025-02-01: PASS → FAIL
  - `wage.minimum_regional/r1` ca `a1@2025-12-31` ngày 2025-12-31: PASS → FAIL
