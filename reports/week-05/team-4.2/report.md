# Báo cáo tuần 5 — Team 4.2

## Scope and version

- **Team:** 4.2 — biến hệ thống soát hợp đồng thành quy trình **có giám sát** khi luật thay đổi: phát hiện văn bản mới
  trên vbpl.vn → người duyệt văn bản → tính hợp đồng bị ảnh hưởng → đề xuất sửa gói luật → soát lại → soạn phụ lục sửa
  đổi có trích dẫn → người duyệt / xuất bản; có cổng regression, audit, monitor và rollback.
- **Mục tiêu tuần:** phủ 6 mục nghiệm thu T4.2-W05-01…06 bằng **một chuỗi có ý nghĩa nghiệp vụ** thay vì các demo rời.
  Luồng dữ liệu của tuần 5 = bước phát hiện → duyệt luật → ảnh hưởng → sửa gói → soát lại; luồng sáng tạo = phụ lục.
- **Phạm vi commit:** nhánh `feat/team-4.2/w05-change-impact`, từ `ef602dc` (đầu nhánh) tới commit báo cáo này.
  Danh sách sai / thiếu / lệch đã sửa kèm mã commit: [fix list](../../../app/team-4.2/docs/superpowers/plans/2026-11-30-w05-fix-list.md).
- **Khối phụ trách (trình bày, Q&A).** Toàn bộ code của tuần do Mai Phan Anh Tùng viết; các khối được giao để từng
  thành viên nắm và trình bày phần của mình (theo spec §11):

| Ký hiệu | Họ tên | Khối phụ trách | Mã nguồn chính |
|---|---|---|---|
| A | Mai Phan Anh Tùng | Tích hợp, đề xuất sửa gói luật, phụ lục, agent | `rag/watch/pack_change.py`, `appendix.py`, `recheck.py`, `__init__.py` |
| B | Nguyễn Gia Khánh | Theo dõi nguồn, cổng regression, bench | `rag/watch/detect.py`, `gates.py`, `config/*.yaml` |
| C | Lương Quang Huy | Bản phát hành, rollback, tính ảnh hưởng | `rag/watch/releases.py`, `impact.py`, `legal/snapshots.py` |
| D | Nguyễn Anh Tú | Màn hình duyệt, monitor, cảnh báo | `contract-studio/src/ChangeDesk.tsx`, `components/W05Alerts.tsx`, `ui/w05_api.py` |
| E | Nguyễn Quốc Tuấn | Dữ liệu demo, kịch bản diễn tập | `rag/watch/demo.py`, `scripts/w05_demo_setup.py`, `scripts/w05_rehearsal.py` |

- **Đã hoàn thành:**
  - Phát hiện văn bản mới theo chu kỳ (CLI `loop`, luồng nền trong server), danh sách theo dõi sinh tự động từ gói luật
    và `seeds.yaml`; phân biệt **lỗi nguồn** (text rỗng, không ra Điều, mất quá nửa số Điều) với thay đổi luật; chống lặp.
  - Duyệt văn bản luật có sửa (tên, ngày ban hành, ngày hiệu lực áp vào thao tác, nhận/bỏ thao tác chờ hoặc xung đột),
    dựng snapshot **staging** → cổng truy xuất → công bố hoặc chặn; tính lại xung đột ngay lúc duyệt.
  - **Bản phát hành** = snapshot luật + bộ gói có phiên bản; rollback tạo bản mới mang nội dung bản đích và kiểm lại
    bằng bộ truy xuất cố định; audit rollback; ghim snapshot để luôn còn đích.
  - Tính hợp đồng bị ảnh hưởng không dùng LLM (neo điều luật + nguồn giá trị luật, lọc hợp đồng còn hiệu lực), gộp
    theo hợp đồng, lưu danh sách chưa soát / hết hạn.
  - LLM đề xuất kỳ giá trị luật mới **kèm câu trích nguyên văn**, máy tự kiểm (câu trích có thật, số có trong câu trích,
    đủ khóa, YAML nạp được, chạy thử cổng rule), hiển thị diff YAML thật; người sửa / duyệt.
  - Soát lại hợp đồng `rules_only` tại ngày luật mới có hiệu lực; cảnh báo chỉ khi **cần hành động** hoặc **thiếu dữ
    kiện**, không lặp.
  - Phụ lục: brief (có câu luật cũ và mới) → dàn ý → nháp có trích dẫn → kiểm tra bằng cách ghép vào bản sao hợp đồng và
    chạy lại luật → duyệt → xuất bản; sửa một bước xóa các bước sau; chưa duyệt không xuất bản; nháp không bao giờ vào
    kho hợp đồng.
  - Monitor (độ tươi, lỗi nguồn, hàng chờ, cổng, trích dẫn thiếu, trùng, xung đột, LLM theo loại lỗi) và trang `#w05`
    trong Contract Studio; dải cảnh báo trên trang soát hợp đồng.
  - Sửa nhãn lỗi agent hỏi đáp W04: hết giờ ghi `timeout` thay vì `tool_failure`.
- **Chưa hoàn thành:**
  - Bench agent test 50 mới kiểm bằng phát lại cache (đầu vào giống hệt run6); chưa đo lại với lời gọi LLM mới.
  - Slides và tổng kết toàn khóa (mục 06) làm riêng sau báo cáo này.
  - Các giới hạn còn lại: [limitations-and-mitigations.md](limitations-and-mitigations.md).
- **Commit/snapshot/cấu hình:** diễn tập dùng kho luật thật `app/team-4.2/data/team-4.2/legal` (128 văn bản), dựng bản
  nền demo `s20261130125302-56d1f2` (gỡ NĐ 293/2025 và kỳ lương vùng 2026-01-01 của gói `labor`). Ngưỡng cổng
  `src/rag/watch/config/gates.yaml` version `2026-11-30`. LLM: model của app (`Settings.llm_model`). Neo4j không chạy
  trong mọi lần đo (đồ thị ghi `unavailable`, không chặn).
- **Chạy lại** (từ `app/team-4.2`):

  ```powershell
  .venv/Scripts/python.exe scripts/w05_rehearsal.py --out data/team-4.2/w05-rehearsal --results ../../evals/team-4.2/results/w05/rehearsal
  .venv/Scripts/python.exe -m pytest -q tests/test_watch_*.py tests/test_w05_*.py tests/test_snapshots_stage.py tests/test_packs_root.py
  cd contract-studio; npm test; npm run build
  ```

  Vận hành, biến môi trường, quy trình duyệt và rollback: [W05_VAN_HANH.md](../../../app/team-4.2/docs/W05_VAN_HANH.md).

## Design decisions

| Bài toán | Lựa chọn | Phương án đã cân nhắc | Trade-off |
|---|---|---|---|
| Biết hợp đồng nào bị ảnh hưởng | Khớp điều bị đổi với neo + nguồn giá trị của gói (không LLM), chỉ soát lại ứng viên | Soát lại mọi hợp đồng bằng LLM; chỉ báo "cần soát lại" | Rẻ, giải thích được; nhưng ngưỡng nằm trong YAML nên phải có thêm bước sửa gói |
| Ngưỡng luật nằm trong YAML | LLM đề xuất kỳ mới **kèm câu trích**, máy kiểm, người duyệt | Người tự sửa YAML; LLM ghi thẳng | Có đáp án kiểm được, có chốt người; thêm một chốt duyệt |
| Công bố có điều kiện | `stage` → cổng → `publish`; rollback = bản phát hành **mới** chép nội dung bản cũ | Lùi `CURRENT` về snapshot cũ | Chỉ mục chat chỉ nhận snapshot mới hơn, nên không thể lùi con trỏ; đổi lại snapshot nhiều hơn (đã ghim) |
| Cổng regression | Gói: rule chỉ được đổi từ **ngày hiệu lực văn bản**; luật: 22 câu truy xuất cố định | Chỉ "rule bị chạm được đổi" | Bắt được lỗi nhập sai ngày áp dụng mà tự kiểm không chặn |
| Nội dung sáng tạo | Phụ lục sửa đổi, kiểm bằng cách ghép vào bản sao và chạy lại luật | Báo cáo soát, bản tin | Có kiểm tra khách quan; LLM phải viết đúng dạng "Sửa đổi Điều X…" để bộ nhận diện sửa đổi hiểu |
| Cảnh báo | Chỉ "cần hành động" / "thiếu dữ kiện", không lặp khi cảnh báo cùng hợp đồng + quy định còn mở | Báo mọi hợp đồng có căn cứ đổi | Ít báo động giả; "để biết" chỉ ghi lại |
| Bật trên server | `W05_ENABLED=1` | Bật mặc định | Không đổi hành vi server khi đang phát triển gói trong repo |

Các quyết định khác bản thiết kế đầu (19 mục, có lý do): spec §14.

## Evaluation

### Diễn tập toàn chuỗi với LLM thật (K1)

Một lần chạy `scripts/w05_rehearsal.py` trên bản nền demo, 6 hợp đồng mẫu, tổng **834 s**. Kết quả đầy đủ:
[rehearsal.json](../../../evals/team-4.2/results/w05/rehearsal/rehearsal.json), báo cáo cổng
[regression/](../../../evals/team-4.2/results/w05/rehearsal/regression/), phụ lục mẫu
[phu-luc-demo-low-amendment-0010.md](../../../evals/team-4.2/results/w05/rehearsal/phu-luc-demo-low-amendment-0010.md).

| Bước | Kỳ vọng | Thực tế |
|---|---|---|
| Phát hiện (phát lại NĐ 293/2025) | 1 mục văn bản luật, liên quan NĐ 74/2024 đang theo dõi | 1 mục, `watched = [293/2025, 74/2024]` |
| Duyệt văn bản luật | Cổng truy xuất đạt, phát hành | `r-0002`; 22 câu: không câu nào đổi ngoài dự kiến (~182 s, gồm dựng staging) |
| Đề xuất gói (LLM) so với đáp án repo | 4 mức Vùng I–IV + ngày 2026-01-01 | **4/4 đúng**, ngày đúng, 4 câu trích nguyên văn, 0 lỗi tự kiểm |
| Người duyệt sửa sai ngày áp dụng thành 2025-01-01 | Tự kiểm cảnh báo; cổng rule chặn | Cảnh báo + dự báo chặn; cổng **chặn** (59 ca, 6 đổi ngoài dự kiến ở năm 2025) |
| Sửa lại đúng, duyệt gói | Phát hành | `r-0003`; 59 ca, 3 đổi đều trong phạm vi được phép |
| Soát lại 5 hợp đồng còn hiệu lực | 3 vi phạm, 1 để biết, 1 thiếu dữ kiện; `demo-expired` bị bỏ qua | Đúng như kỳ vọng; 4 cảnh báo; 3 brief phụ lục |
| Phụ lục `demo-low` (LLM) | Ghép vào hợp đồng thì hết vi phạm | Dàn ý 1 mục, nháp có đủ trích dẫn, kiểm tra **đạt** (0 vi phạm mới), xuất bản |
| 2 văn bản DEMO cùng sửa một khoản cùng ngày | Văn bản thứ hai bị chặn tới khi chọn | Bị chặn; người bỏ thao tác xung đột → thao tác `rejected`, không còn điều khoản xung đột |
| Rollback về `r-0001` | Kiểm truy xuất khớp bản đích | `r-0006`, **22/22** khớp; phụ lục dở bị từ chối |

**Chi phí / độ trễ LLM** (cả lần diễn tập): 22 lời gọi, 0 lỗi, độ trễ trung vị 1,27 s, ~69,7 nghìn ký tự vào và ~2,4
nghìn ký tự ra (client không trả số token nên ghi ký tự). Phần tính ảnh hưởng, soát lại, cổng rule không gọi LLM.

### Kiểm thử tự động (K2, K3)

- Test W05 (`test_watch_*`, `test_w05_*`, `test_snapshots_stage`, `test_packs_root` và phần thêm vào test cũ): chạy xanh
  sau mỗi thay đổi; giao diện 18/18 (`npm test`), `tsc` 0 lỗi, build đạt.
- Bộ test toàn phần lần 1 (trước review): 3992 pass, 60 fail. Đối chiếu từng tên test trên commit trước W05
  (`ef602dc`) với **cùng môi trường**: 59 lỗi trùng khớp (lỗi có sẵn: PII, agent theo ngày, hội thoại, kho cũ, trình bày
  câu trả lời); 1 lỗi chập chờn (`test_bridge_tagger`, chạy riêng 5/5 qua). **Không có lỗi mới do W05.**
- Bộ test toàn phần lần 2 (sau lượt sửa review, `6280aff`): chạy theo 6 lô vì máy thiếu bộ nhớ khi chạy một lần; đủ
  **4114/4114** test thu thập: 4012 pass, 59 fail, 27 skip, 16 xfail. Cả 59 lỗi nằm trong danh sách lỗi có sẵn của lần 1
  (một lỗi có sẵn lần này qua). **Không có lỗi mới.** Riêng test W05: 231/231 qua.

### Trên trình duyệt (K4)

Edge điều khiển tự động đi trọn vòng trên server thật bật W05: phát hiện → duyệt luật → đề xuất gói (diff YAML) → duyệt
gói → brief → cảnh báo → monitor → rollback (22/22) → dải cảnh báo trên trang hợp đồng. Lỗi console duy nhất là thiếu
`favicon.ico`.

### Review toàn nhánh (K6)

Một reviewer mới (model mạnh nhất, không chung ngữ cảnh) đọc toàn bộ diff `ef602dc..1a7025a`. Kết luận: *With fixes*
— 1 lỗi nghiêm trọng, 7 lỗi quan trọng, 11 lỗi nhỏ. Cả 8 lỗi nghiêm trọng / quan trọng đã sửa trong một lượt; mỗi lỗi có
test **đỏ trước khi sửa, xanh sau khi sửa** (commit `a387b20`…`6280aff`). 11 lỗi nhỏ ghi lại, chưa sửa (M1–M11 trong
ledger; những lỗi ảnh hưởng người dùng đã đưa vào [limitations](limitations-and-mitigations.md)).

| Mã | Lỗi | Hậu quả nếu không sửa | Test chứng minh |
|---|---|---|---|
| C1 | Thư mục gói tạm của cổng rule đặt cho **cả tiến trình** | Trong lúc cổng chạy, server soát hợp đồng bằng bộ gói chưa duyệt; ngược lại server đổi bản phát hành làm cổng đọc sai gói | `test_override_is_per_thread_and_survives_global_changes` |
| I1 | Lỗi ở bước sau khi bấm duyệt | Mục kẹt ở `approved`, staging / bộ gói dở còn lại | `test_stage_failure_blocks_instead_of_stuck_approved` (+2) |
| I2 | Kho trạng thái kiểm rồi mới ghi, không nguyên tử | Hai người cùng bấm duyệt / từ chối thì cả hai cùng thắng (đã tái hiện) | `test_concurrent_transitions_only_one_wins` (+1) |
| I3 | Không khóa tuần tự bản phát hành | Duyệt gói và rollback chạy chồng sinh hai bản phát hành cùng cha | `test_release_busy_refuses_and_keeps_state` (+1) |
| I4 | Bước LLM của phụ lục ghi đè | Người sửa dàn ý trong lúc LLM viết nháp thì mất chỉnh sửa | `test_llm_step_does_not_overwrite_concurrent_edit[outline/draft/check]` |
| I5 | Chuỗi sau phát hành đứt giữa chừng | Một hợp đồng bị xóa làm dừng soát lại các hợp đồng khác, không chạy lại được | `test_deleted_contract_does_not_break_the_chain`, `test_reprocess_*` |
| I6 | Upload luật bằng luồng cũ khi W05 bật | `CURRENT` lệch `RELEASE`; rollback / duyệt sau đó gỡ mất văn bản vừa upload | `test_upload_outside_w05_is_adopted_before_next_release` |
| I7 | Văn bản đã có mà nội dung đổi | Không sinh thay đổi nào → không tính ảnh hưởng | `test_changes_between_detects_rewritten_text_of_existing_document` |

### Cổng tay: bench agent test 50

Chạy 01/12 trên `bae7c70`, cùng cấu hình run6 tuần 4
([run7](../../../evals/team-4.2/results/w04-agent-vs-baseline/run7-w05-tools-v4-test-20261201/README.md)). Task success
agent **84%** = run6, tụt **0 câu** (ngưỡng `agent_max_drop: 2`) → **đạt**. Cả 50/50 câu trả từ cache LLM và trùng
từng ký tự với run6: cache khóa theo toàn bộ prompt, nên mọi đầu vào của agent (truy xuất, công cụ, prompt) không đổi
sau W05. Lần chạy này không đo độ dao động của LLM khi gọi mới; độ trễ / token của nó không dùng làm số chi phí.

## Failure analysis

| Case | Kỳ vọng / thực tế | Bằng chứng | Bước gây lỗi | Cách sửa / kết quả chạy lại |
|---|---|---|---|---|
| Hai văn bản luật mới chạm cùng hợp đồng | 1 mục ảnh hưởng / thực tế tạo mục và brief **trùng** | Diễn tập lần 1 (hàng chờ phụ lục 6) | Tính ảnh hưởng tạo mục theo (bản phát hành, hợp đồng) | Gộp vào mục đang mở; diễn tập lần 2: 2 brief đúng 2 hợp đồng |
| Bỏ thao tác xung đột | Thao tác bị bỏ / thực tế vẫn `auto_accepted`, văn bản vẫn công bố | Đối chiếu spec sau code | Quyết định chỉ áp khi có mục duyệt mở | Ghi thẳng quyết định cho thao tác tự nhận; diễn tập lần 2: `rejected` |
| Sửa ngày hiệu lực | Thao tác mang ngày mới / thực tế giữ ngày cũ | Đối chiếu spec | Chỉ sửa metadata văn bản | Bản sửa của người cho thao tác mang ngày chung |
| Tăng phiên bản gói | Đổi 1 dòng / thực tế định dạng lại cả `pack.yaml` | Ảnh diff YAML trên trình duyệt | Ghi lại cả file bằng ruamel | Chỉ sửa đúng dòng `version` |
| Rollback | Cảnh báo của luật đã gỡ đóng lại / thực tế vẫn mở | Ảnh trang sau rollback | Rollback không xử lý cảnh báo | Đóng cảnh báo (người đóng: system) |
| Bộ test PII lỗi hàng loạt | Như trước / 37 lỗi "bộ che chưa sẵn sàng" | Lần chạy toàn phần đầu | `uv add ruamel.yaml` đồng bộ lại môi trường, gỡ extra `pii` | Cài lại `uv sync --inexact --extra pii`; chỉ còn lỗi có sẵn |

## Findings and limitations

- **Được dữ liệu hỗ trợ:** với nghị định lương vùng thật, LLM đọc đúng bảng số liệu và câu trích kiểm được; phần quyết
  định (hợp đồng nào vi phạm, phụ lục có khắc phục không) do engine tất định làm nên tái lập được.
- **Chưa đủ dữ liệu để kết luận:** một kịch bản luật thật (lương vùng) + 2 văn bản giả lập cho xung đột; chưa đo trên
  nhiều loại thay đổi luật (sửa điều kiện rule, luật mới thay cả bộ luật) và trên hợp đồng thật.
- **Rủi ro còn lại** (chi tiết và hướng khắc phục: [limitations-and-mitigations.md](limitations-and-mitigations.md)):
  soát lại tại một ngày chứ chưa theo khoảng thời gian thực hiện hợp đồng; đề xuất gói chỉ cho giá trị có `periods`;
  cổng truy xuất BM25 22 câu; bench agent là cổng tay (đạt bằng phát lại cache); gói đã duyệt phải chép tay về repo.
- **Việc tiếp theo:** đưa bench agent vào lịch chạy đêm; soát theo dòng thời gian hợp đồng; mở rộng đề xuất gói sang ngưỡng cố
  định; tự động hóa đưa bộ gói đã duyệt về repo qua PR.
