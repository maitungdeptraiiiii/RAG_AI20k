# W04 — Tú: bộ hồ sơ demo, kịch bản, Contract Studio

Phân công gốc: `app/team-4.2/docs/phan_cong_w04/tu.md` (D1–D5). Người làm thực tế: Tú (nhận lại phần này ngày 22/11).
Chi tiết từng mục (mã trong ngoặc): `app/team-4.2/docs/superpowers/notes/w04-rule-engine/han_che_va_loi_ton_dong.md`, các mục "Hồ sơ nhiều văn bản", T, U.

## Đã làm

- **Hồ sơ mẫu ba miền** trong `app/team-4.2/tests/fixtures/rete/`:
  - lao động: a1 (một HĐ + 3 phụ lục theo thời gian), b1–b5 (nhiều HĐ của một NLĐ: giới hạn số lần ký, ngoại lệ, chuyển loại HĐ, kết luận tự rút lại khi bổ sung HĐ bị sót, thử việc lại cùng công việc);
  - vay: 7 hợp đồng; thuê nhà: 10 hợp đồng + hồ sơ r1;
  - thêm consumer (6) và commercial (4).
- **Kịch bản demo** theo bước (tải → bổ sung văn bản → trả lời câu hỏi → đổi ngày soát) cho a1, b1/b2, b3/b4, r1.
- **Contract Studio**:
  - soát hồ sơ nhiều văn bản tải lên (`#ho-so`): nhận diện loại, người dùng xác nhận, ra kết quả rule xuyên văn bản;
  - **bổ sung văn bản** (phụ lục hoặc HĐ khác → phiên bản mới, so với bản trước, bản cũ chỉ đọc). Chạy thật với hồ sơ b4: phụ lục nâng lương đổi đúng 1/55 mục; thêm HĐ bị sót thì tính lại 3/55 rule.

## Hạn chế

| # | Hạn chế | Hậu quả | Mã |
|---|---|---|---|
| 1 | **Giao diện "Bổ sung văn bản" chưa thử trên trình duyệt**, chưa chạy với PDF/DOCX thật | Có thể còn lỗi giao diện chưa ai thấy | U.11, T.6 |
| 2 | Bản nháp (văn bản đã đọc, dữ kiện đã trích) chỉ giữ trong **bộ nhớ server** | Khởi động lại server là mất nháp, người dùng phải tải lại | T.3, U.7 |
| 3 | Ghi đĩa khi công bố phiên bản **không trọn gói** | Lỗi giữa chừng có thể để lại hợp đồng dở dang trên đĩa | U.8 |
| 4 | Màn hồ sơ chỉ hiện **rule xuyên văn bản**; chỉ gói lao động khai cách tách đối tượng | Hồ sơ thuê / vay / mua bán tải lên ra 0 đối tượng; lương tối thiểu theo kỳ phải xem ở màn từng hợp đồng | T.1, T.5 |
| 5 | Trả lời câu hỏi trên một phiên bản chỉ chạy lại rule của hợp đồng đó | Bảng "So với bản trước" và rule liên hợp đồng không cập nhật theo câu trả lời | U.4, U.3 |
| 6 | UI chưa dùng dữ liệu gộp "một điều khoản vi phạm nhiều quy định" và "đạt chỉ vì có mặt"; chưa có chỗ sửa loại hợp đồng nhận diện sai | Báo cáo trên UI còn dòng trùng / dòng "đạt" gây nhiễu; sửa loại phải qua API | S.15, R.7 |
| 7 | Hồ sơ vay, thuê, tiêu dùng, thương mại là bộ lẻ, **chưa có kịch bản**; dòng thời gian a1 chưa so với gold | Demo theo bước chỉ có miền lao động và r1 | R.3, 7.10 |
| 8 | Bảng đối chiếu phiên bản không kèm lời văn căn cứ luật, mục mâu thuẫn không liệt kê các giá trị xung đột | Người xem phải mở cây giải thích mới biết vì sao | U.6 |

Xem thêm: H.4–H.6, T.4, T.7, U.2, U.9, U.10, R.2.

## Định hướng khắc phục

| Ưu tiên | Việc | Sửa # | Cần quyết |
|---|---|---|---|
| 1 | Chạy thử giao diện trên trình duyệt với b4 và một PDF thật, ghi lỗi | 1 | — |
| 2 | Lưu nháp ra đĩa; công bố phiên bản ghi vào thư mục tạm rồi đổi tên một lần | 2, 3 | — |
| 3 | UI dùng `shared_clauses` / `presence_only` để gộp và ẩn; thêm ô chọn lại loại hợp đồng | 6 | — |
| 4 | Trả lời câu hỏi thì tính lại cả rule liên hợp đồng và bảng so sánh | 5 | — |
| 5 | Viết kịch bản cho một hồ sơ vay và một hồ sơ thuê; so dòng thời gian a1 với gold | 7 | — |
| 6 | Khai cách tách đối tượng cho gói thuê / vay khi có rule xuyên văn bản có căn cứ | 4 | Phụ thuộc phần luật (Tuấn) |
| 7 | Bảng đối chiếu kèm câu luật và các giá trị xung đột | 8 | — |

# W04 — Tuấn: phân tích luật thành bản liệt kê rule, danh sách kind, nhãn gold

Phân công gốc: `app/team-4.2/docs/phan_cong_w04/tuan.md` (T1–T6). 
Chi tiết từng mục (mã trong ngoặc): `app/team-4.2/docs/superpowers/notes/w04-rule-engine/han_che_va_loi_ton_dong.md`, các mục 3, 5, V, L, M, N, O.

## Đã làm

- **Bản liệt kê rule** trong `app/team-4.2/docs/rule_inventory/`: mỗi mục chép nguyên văn câu luật kèm ngoại lệ, đặt cạnh ví dụ đạt / vi phạm / chưa đủ dữ kiện. Có cho lao động (Đ20, 22, 25 BLLĐ), BLDS phần chung, vay, thuê nhà (BLDS + Luật Nhà ở theo hai kỳ 2014 / 2023), BVQLNTD 2023, LTM 2005. Test kiểm mọi câu trích có thật trong kho và mọi ví dụ chạy đúng qua engine.
- Điều đã đọc mà **không thành rule** được ghi lý do ở cuối từng bản liệt kê.
- **Danh sách kind chung** cho mọi gói: 46/51 khái niệm có kind, 5 khái niệm thai sản "không vừa" có lý do, 4 kind dùng ở ≥ 2 miền.
- **Nhãn gold** cho 11 thư mục hồ sơ: 166 nhãn, viết từ luật **trước** khi chạy engine. Đã duyệt ngày 24/11, kể cả các cách đọc gắn cờ (Đ428.2, Đ477/478 thuê, Đ25.12 tiêu dùng, lãi chậm trả thương mại, b4).

## Hạn chế

| # | Hạn chế | Hậu quả | Mã |
|---|---|---|---|
| 1 | Gold viết **song song** với engine mới, cùng một người viết rule và nhãn; engine khớp 166/166 ngay lần đầu | Không có góc nhìn độc lập: điểm 100% không chứng minh nhiều, lỗi đọc luật chung sẽ không lộ ra | Q.4, H.1 |
| 2 | Gói vay (12 nhãn) và thương mại (10 nhãn) **mỏng**, thiếu ca khó | Chưa đủ để nói hai miền này đúng | Q.4 |
| 3 | Một số kết luận là **cách đọc của người soạn** (luật không nói điều khoản trái là vô hiệu): Đ428.2, Đ477/478, Đ172.3 Luật Nhà ở, Đ25.12 BVQLNTD | Nếu cách đọc sai thì báo vi phạm thừa; đã duyệt nhưng chưa có người làm pháp lý thứ hai xem | 7.21, M.4, L.7, N.7 |
| 4 | Đ470.2 (trả nợ trước hạn khoản vay có lãi) **chưa chọn cách đọc** nên chưa có rule | Thiếu một quy định chính của gói vay | M.3 |
| 5 | Chưa thành rule: lãi chỉ khi có thỏa thuận (Đ463), lãi 50% trần khi không rõ (Đ468.2), phạt cùng lãi quá hạn; thuê nhà: báo trước 30 ngày, cho thuê lại, giá nhà ở xã hội; tiêu dùng: Đ25.15, hình thức chữ; thương mại: phạt trên toàn bộ giá trị / theo ngày | Các gói ngoài lao động phủ chưa hết điều kiểm được trên văn bản | V.6, L.9, L.14, N.5, O.4 |
| 6 | Câu hỏi pháp lý chưa đóng: "liên tiếp" ở Đ20.2.c; ca biên đúng 30 ngày; rule thời hạn dùng loại ghi trong HĐ thay vì loại thực tế; Đ177.4 mới mô hình hóa thành ngoại lệ | Ca biên có thể ra kết luận sai | 7.8, 3.12, 3.18, 3.14, 3.15 |
| 7 | **NĐ 145/2020** có trong kho nhưng chưa đọc phần liên quan Đ20, 22, 25; thiếu QĐ 2868 (lãi cơ bản trước 2017), Luật BVQLNTD 2010, danh mục QĐ 07/2024 | Có thể sót hướng dẫn làm rõ / sửa các rule lao động; vay trước 12/2010 và HĐ tiêu dùng trước 07/2024 chưa soát được | K.3, V.3, N.6, K.2 (mục K) |
| 8 | Nhiều kind có **slot rỗng** | Kiểm khái niệm theo kind chỉ có ý nghĩa với 4 kind | L.6 |

## Định hướng khắc phục

| Ưu tiên | Việc | Sửa # | Cần quyết |
|---|---|---|---|
| 1 | Nhờ một người khác trong nhóm (hoặc người có chuyên môn luật) gắn nhãn độc lập một mẫu, ví dụ 30 nhãn trải đủ miền, rồi so với gold hiện có | 1, 3 | Ai làm |
| 2 | Chọn cách đọc Đ470.2, viết rule | 4 | Tùng |
| 3 | Đọc NĐ 145/2020 phần Đ20, 22, 25; trả lời "liên tiếp" và ca biên 30 ngày | 6, 7 | — |
| 4 | Thêm ca khó cho vay và thương mại (lãi theo tháng, phạt theo ngày, hợp đồng lai) | 2 | — |
| 5 | Lần lượt thành rule các mục ở dòng 5, theo thứ tự lao động → vay → thuê | 5 | — |
| 6 | Tải QĐ 2868, Luật BVQLNTD 59/2010, phụ lục QĐ 07/2024 | 7 | Cho phép crawl |

# W04 — Khánh: nạp luật mới · benchmark rule engine · eval · router chat

Phân công gốc: `app/team-4.2/docs/phan_cong_w04/khanh.md` (K1–K4). Người làm: Nguyễn Gia Khánh (nhận lại phần này ngày 23/11, kế hoạch `app/team-4.2/docs/superpowers/plans/2026-11-23-khanh-ingest-bench-eval.md`).
Chi tiết từng mục (mã trong ngoặc): `app/team-4.2/docs/superpowers/notes/w04-rule-engine/han_che_va_loi_ton_dong.md`, các mục K (tải luật), Q, S.16–S.23.

## Đã làm

- **K1, nạp luật**: 11/11 văn bản có trong kho có phiên bản, ngày hiệu lực khớp (`evals/team-4.2/results/w04-rule-engine/legal_ingest.md`). Sửa discovery để bắt được nghị định sửa nghị định và văn bản sửa nhiều luật. Đã kiểm: LTM Đ301, 306, 315 mà gói thương mại dùng **không bị sửa**. Snapshot hiện hành `s20261123194403-83cf3b`, Neo4j đã dựng lại.
- **K2, benchmark** (`evals/team-4.2/results/w04-rule-engine/bench/summary.md`): hai trục (số rule tới 10.000; số đối tượng mỗi hồ sơ), 6 kịch bản, 0 ca lệch giữa hai engine. Kết quả, báo đúng cả chỗ mạng không thắng:
  - mạng tăng dần nhanh khoảng 100× khi cập nhật 1 dữ kiện ở 10.000 rule, khoảng 20× với câu hỏi gợi ý;
  - ngang engine tham chiếu ở lần đánh giá đầu;
  - tốn 140–160 ms biên dịch ở 10.000 rule.
- **K3, eval** (`evals/team-4.2/results/w04-rule-engine/eval/summary.md`): 11 thư mục hồ sơ, 166 nhãn. Engine mới (cả hai cách chạy) đúng 166/166. Engine cũ thiếu 18 nhãn, đều là rule xuyên văn bản; đúng thiết kế vì engine cũ không nhận hồ sơ nhiều văn bản.

## Hạn chế

| # | Hạn chế | Hậu quả | Mã |
|---|---|---|---|
| 1 | **K4 (router + guardrail chat cho luật mới) chưa làm** | Chat hỏi đáp có thể chặn nhầm câu hỏi về BLDS / thương mại / tiêu dùng / nhà ở; chưa có bộ ≥20 câu trong / ngoài phạm vi | Q |
| 2 | Benchmark **chạy một lần, trên một máy**; tính lặp lại mới kiểm trong cùng tiến trình | Chưa có dao động giữa các lần chạy | Q.6 |
| 3 | Lỗi nhỏ của benchmark: kịch bản "100 hồ sơ" của gói labor lặp lại ~15 hồ sơ mẫu; số "tính lại" gồm cả lần khởi động; cột tỉ lệ kịch bản 1 vô nghĩa khi engine tham chiếu ≈ 0 ms | Vài con số trong bảng dễ đọc sai | Q.6 |
| 4 | Eval 166/166 dựa trên gold viết song song với engine; **chưa đếm vi phạm báo ngoài gold**; gold trỏ sai tên bị bỏ mà không báo | Điểm eval có thể đẹp hơn thực tế | Q.4, Q.6 |
| 5 | Bảng chọn gói chỉ xét hợp đồng chính đầu tiên của hồ sơ; chưa có văn bản lai; đệm kết quả nhận diện không gắn phiên bản prompt | Đổi prompt mà quên xóa đệm thì số cũ | Q.5, Q.6 |
| 6 | Kho luật: QĐ 07/2024 thiếu phụ lục danh mục; Luật 44/2019 sửa LTM chưa vào kho; lỗi kiểm đồ thị trong báo cáo K1 chỉ in ra màn hình, không vào báo cáo | Thiếu danh mục hợp đồng mẫu phải đăng ký; lỗi kiểm có thể bị bỏ qua | K.2 (mục K), S.17, S.11 |

## Định hướng khắc phục

| Ưu tiên | Việc | Sửa # | Cần quyết |
|---|---|---|---|
| 1 | Làm K4: mở phạm vi router cho 4 luật mới, thêm ≥20 câu có nhãn, báo tỉ lệ chặn nhầm; kiểm điểm chat cũ không giảm | 1 | — |
| 2 | Eval đếm vi phạm báo ngoài gold; báo gold trỏ sai thay vì bỏ im lặng | 4 | — |
| 3 | Chạy benchmark 3 lần (3 seed, máy rảnh), báo dao động; kịch bản 4 sinh đủ 100 hồ sơ khác nhau; tách lần khởi động khỏi "tính lại" | 2, 3 | — |
| 4 | Gắn phiên bản prompt vào khóa đệm nhận diện; bảng chọn gói xét mọi văn bản chính | 5 | — |
| 5 | Ghi lỗi kiểm đồ thị vào báo cáo K1 và mã thoát; tìm nguồn phụ lục QĐ 07/2024 | 6 | Cho phép crawl |

# W04 — Tùng: rule engine, gói luật, agent hỏi đáp

Phân công gốc: `app/team-4.2/docs/phan_cong_w04/tung.md`. Người làm: Mai Phan Anh Tùng.
Chi tiết từng mục (mã trong ngoặc): `app/team-4.2/docs/superpowers/notes/w04-rule-engine/han_che_va_loi_ton_dong.md`.

## Đã làm

- **Rule engine mới**: rule viết bằng YAML theo gói luật. Kết quả có ba trị (đạt / vi phạm / chưa đủ dữ kiện), có ngoại lệ và kết luận trung gian. Hai cách chạy cho cùng kết quả: `reference` (tính lại từ đầu) và `network` (mạng tăng dần, chỉ tính lại phần bị ảnh hưởng khi dữ kiện đổi). Đối chiếu ngẫu nhiên 300 seed × 60 bước: 0 ca lệch.
- **Rule xuyên văn bản**: đếm, kiểm tồn tại, kiểm không tồn tại trên nhiều hợp đồng / phụ lục của cùng một người, ví dụ giới hạn số lần ký HĐ xác định thời hạn (Đ20.2) và cấm phụ lục sửa thời hạn (Đ22.2).
- **6 gói luật**: labor, civil_general, civil_loan, civil_lease, consumer, commercial. Thêm loại hợp đồng mới chỉ cần thêm YAML, không sửa lõi; có test chặn tái phát cho việc này.
- **Giải thích + câu hỏi gợi ý + diff**: mỗi kết luận có cây giải thích về tới câu trích trong hợp đồng. Engine gợi ý nên hỏi người dùng dữ kiện nào trước. Khi bổ sung dữ kiện hoặc văn bản thì báo rule nào đổi trạng thái.
- **Agent hỏi đáp luật dùng công cụ** (tìm luật, đọc điều, theo dẫn chiếu, hỏi lại, từ chối): trên tập test 50 câu, agent đạt 84%, baseline 70%. Câu nhiều bước dẫn chiếu: 79% so với 50%. Kết quả ở `evals/team-4.2/results/w04-agent-vs-baseline/run6-tools-v4-test-20261126/REPORT.test.md`.

## Hạn chế

| # | Hạn chế | Hậu quả | Mã |
|---|---|---|---|
| 1 | Soát theo **ngày ký**, chưa chia theo khoảng thời gian hợp đồng đang thực hiện | HĐ ký trước khi luật mới có hiệu lực nhưng vẫn đang thực hiện có thể phải soát theo luật mới, engine chưa thể hiện được | V.4, S.2, S.3, S.5 |
| 2 | Rule xuyên văn bản chỉ ghép được theo **một biến** (ví dụ "các HĐ của cùng NLĐ"), chưa ghép cặp hai loại văn bản theo điều kiện trên cả hai | Một số quy định liên văn bản phải viết vòng qua thuộc tính, khó đọc | 7.3 |
| 3 | Giải thích của rule xuyên văn bản dừng ở **con số đếm**, chưa chỉ ra từng hợp đồng nào được đếm | Người dùng thấy "đã ký 3 lần" nhưng không thấy ngay đó là 3 HĐ nào | 7.7 |
| 4 | Đếm số lần ký HĐ xác định thời hạn **không kiểm "liên tiếp"** | Hai HĐ cách nhau nhiều năm vẫn bị đếm, có thể báo vi phạm thừa | 7.8 |
| 5 | **Đổi ngày soát** thì dựng lại toàn bộ phiên, không tính tăng dần | Dòng thời gian (nhiều ngày soát) chậm hơn cần thiết; số "node tính lại" hiển thị là cả mạng | H.5, S.11 |
| 6 | Câu hỏi gợi ý chỉ hỏi được dữ kiện đã khai **miền giá trị**; miền số do người viết chọn tay | Vài dữ kiện (vùng lương, điều kiện lao động, tháng thai) không bao giờ được hỏi; đổi ngưỡng luật mà quên đổi miền thì thứ tự câu hỏi sai | 4.1, 4.2 |
| 7 | Mỗi hợp đồng chỉ nhận **một loại** | Hợp đồng thuê / vay mà một bên là người tiêu dùng không tự chạy thêm gói consumer, phải chỉ định tay | N.3 |
| 8 | Agent: điểm test mới đo **một lần**; giám khảo cùng họ model với hệ thống; Think trên trang hợp đồng vẫn dùng agent cũ; lỗi hết token / hết giờ bị ghi nhầm là "lỗi công cụ" | Số 84% chưa có khoảng dao động; trang hợp đồng chưa hưởng cải tiến; thống kê lỗi sai nhãn | ghi chú bench 25–26/11 |

Xem thêm (nhỏ, không đổi kết luận): 1.6–1.11, 2.5–2.7, 4.3, 4.4, 7.12, 7.20, 7.24, S.14.

## Định hướng khắc phục

| Ưu tiên | Việc | Sửa # | Cần quyết |
|---|---|---|---|
| 1 | Thêm thao tác "đổi ngày soát" tăng dần trong phiên, dùng chung cho dòng thời gian | 5 | — |
| 2 | Cây giải thích rule xuyên văn bản mở tới từng hợp đồng / ứng viên chưa rõ | 3 | — |
| 3 | Soát theo khoảng thực hiện cho điều khoản chuyển tiếp (BLDS Đ688, BVQLNTD Đ80, BLLĐ Đ220) | 1 | Cách đọc điều chuyển tiếp: Tùng |
| 4 | Kiểm "liên tiếp" cho Đ20.2.c (khoảng cách giữa hai HĐ) | 4 | Ngưỡng "liên tiếp" theo luật: cần đọc lại NĐ 145/2020 |
| 5 | Agent: chạy lại test 3 lần để có dao động, thêm người rà mẫu chấm; nối agent mới vào Think trang hợp đồng; sửa nhãn lỗi (cần duyệt vì đụng `generate/llm.py`) | 8 | Duyệt sửa nhãn lỗi |
| 6 | Cho một hợp đồng nhận nhiều loại (ví dụ thuê + tiêu dùng) | 7 | Thiết kế chọn gói |
| 7 | Ghép nhiều biến trong rule xuyên văn bản; miền câu hỏi tự suy từ ngưỡng luật | 2, 6 | — |
