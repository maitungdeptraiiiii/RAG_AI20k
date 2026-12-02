# Team 4.2 chạy bằng Docker (không cần mã nguồn)

Một lệnh bật đủ app: **Contract Studio** (soát hợp đồng, hồ sơ nhiều văn bản), **chat hỏi đáp luật** (kho 128 văn
bản, có chỉ mục Dense dựng sẵn), trang **W05** luật đổi → hợp đồng bị ảnh hưởng → phụ lục (có dữ liệu demo), **che PII
bằng model** (BigMed-278M, chạy CPU), **đồ thị luật / hợp đồng** trong Neo4j.

## Chạy bằng file image (không cần mạng để lấy image, không cần Docker Hub)

Người gửi tạo file `team42-images.tar` (xem "Tự build"). Máy nhận đã `git clone` mã nguồn và có Docker:

```bash
docker load -i team42-images.tar            # nạp image app (đã chứa kho luật + bộ trình diễn W05) và image Neo4j
cd app/team-4.2/docker
cp .env.example .env                        # điền OPENAI_API_KEY, JINA_API_KEY; đặt tài khoản (xem dưới)
docker compose up -d                        # dùng image đã nạp, không tải gì từ Docker Hub
```

Để bộ demo hiển thị đúng tên hợp đồng mẫu, đặt trong `.env`: `ADMIN_USERNAME=admin_demo`, `DEMO_USER_USERNAME=user_demo`
(mật khẩu tự chọn, tối thiểu 8 ký tự). Các hợp đồng mẫu thuộc tài khoản `user_demo`. Mở <http://localhost:8501/login>:
`admin_demo` vào `/admin` (nút **Cập nhật luật**, **Rollback**), `user_demo` vào trang chat và Contract Studio.
Lần đầu app mất 1-2 phút để dựng chỉ mục chat. Tập lại từ đầu: bấm **Đặt lại** trên `/admin`, hoặc `docker compose restart app`.

Máy nhận **vẫn cần khóa API của họ** (chat, soát hợp đồng và embedding gọi OpenAI / Jina). Nếu thiếu `JINA_API_KEY`: chat luật
chạy được trên kho vector có sẵn nhưng không embed được câu hỏi mới, nên không hỏi đáp được.

## Chạy từ image trên Docker Hub (không cần mã nguồn)

Cần [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows / macOS) hoặc Docker Engine + **Docker Compose ≥ 2.24** (`docker compose version`; bản cũ hơn không đọc được
`env_file` tùy chọn trong file compose).

1. Tạo một thư mục, chép vào đó **2 file**: [`docker-compose.yml`](docker-compose.yml) và [`.env.example`](.env.example)
   đổi tên thành `.env`.
2. Mở `.env`, điền `OPENAI_API_KEY` (bắt buộc), các khóa tùy chọn, và **tài khoản đăng nhập** (xem mục "Tài khoản" bên dưới).
3. Trong thư mục đó:

   ```bash
   docker compose up -d
   ```

   Mở <http://localhost:8501/login>, đăng nhập (User vào chat và Contract Studio `/contract-studio/`; Admin vào `/admin`) — trang W05 (trình bày demo): <http://localhost:8501/thay-doi-luat> hoặc mục "Thay đổi luật" ở menu trái trang chính <http://localhost:8501/>.

Lần đầu Docker tải image (~xem mục "Đã kiểm chứng") và app tự dựng dữ liệu demo W05 + nạp đồ thị luật (vài phút).
Theo dõi: `docker compose logs -f app` (xong khi thấy `Uvicorn running on http://0.0.0.0:8501`).

| Lệnh | Việc |
|---|---|
| `docker compose stop` / `start` | Tạm dừng / chạy lại (dữ liệu giữ nguyên) |
| `docker compose down` | Gỡ container, **giữ** dữ liệu |
| `docker compose down -v` | Gỡ cả dữ liệu (lần chạy sau dựng lại từ đầu) |
| `docker compose pull` rồi `up -d` | Lấy image mới: **chỉ cập nhật mã** (app, giao diện, model). Kho luật, demo W05, đồ thị đã nằm trong volume nên giữ nguyên; muốn lấy cả dữ liệu mới thì `down -v` trước (mất mọi thứ đã làm) |

## Tài khoản

Image **không có mật khẩu mặc định**. Đặt trong `.env` trước lần `docker compose up -d` đầu:

| Biến | Bắt buộc | Ý nghĩa |
|---|---|---|
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | Có (để đăng nhập được) | Tài khoản Admin: quản lý kho luật, tài liệu, trang Thay đổi luật. Mật khẩu ít nhất 8 ký tự |
| `DEMO_USER_USERNAME`, `DEMO_USER_PASSWORD` | Không | User dùng thử: soát hợp đồng, chat |
| `SESSION_SECRET` | Không | Khóa ký cookie, ít nhất 32 ký tự; trống thì app tự sinh và giữ trong volume |

`SESSION_SECRET` ngắn hơn 32 ký tự làm container thoát ngay lúc khởi động, và `restart: unless-stopped` khiến nó khởi động lại liên tục: đọc `docker compose logs app` (dòng báo lỗi nêu tên biến) rồi sửa `.env`.

Thiếu `ADMIN_USERNAME` / `ADMIN_PASSWORD` thì app vẫn chạy nhưng **không ai đăng nhập được**: log báo cảnh báo; đặt biến rồi
`docker compose up -d` lại. Tài khoản đã có không bị đổi mật khẩu khi khởi động lại. Thêm / đặt lại / khóa tài khoản sau đó:

```bash
docker compose exec app python ui/manage_users.py create alice user
docker compose exec app python ui/manage_users.py set-password admin
docker compose exec app python ui/manage_users.py list
```

Chi tiết (vai trò, sở hữu hợp đồng, giới hạn đã biết): `app/team-4.2/docs/PHAN_QUYEN.md` trong mã nguồn.

## Khóa API

| Biến | Bắt buộc | Thiếu thì |
|---|---|---|
| `OPENAI_API_KEY` | Có | Chat, đề xuất sửa gói luật, soạn phụ lục, trích dữ kiện hợp đồng báo lỗi |
| `JINA_API_KEY` | Có (hoặc embedder cấu hình khác) | Không còn chế độ BM25. Thiếu khóa và chưa có `legal/vector-v2` điền sẵn: chat luật báo chưa sẵn sàng và mọi thay đổi luật bị giữ `index_not_ready` (Admin không vượt được) |
| `TYPESAFE_API_KEY` | Không | Không rerank |
| `OPENROUTER_API_KEY` | Không | Tắt OCR ảnh / PDF scan (PDF có lớp chữ vẫn đọc được); tesseract trong image chỉ dùng chấm độ tin cậy OCR |
| `NEO4J_PASSWORD` | Không | Dùng `team42-local`. Nếu tự đặt: **ít nhất 8 ký tự** (Neo4j từ chối mật khẩu ngắn). Mật khẩu chỉ áp dụng khi tạo dữ liệu lần đầu: đổi sau đó phải `docker compose down -v` |
| `APP_PORT` | Không | Cổng 8501 |

Khóa chỉ nằm trong `.env` của bạn; image không chứa khóa nào. Mọi lời gọi LLM / embed / OCR đi tới nhà cung cấp tương
ứng bằng khóa của bạn.

**Mạng:** app chỉ mở trên `127.0.0.1` (máy của bạn). App có đăng nhập nhưng **chưa dùng HTTPS** và dùng khóa API của bạn, nên không
mở ra mạng LAN / Internet. Nếu thật sự cần cho máy khác truy cập, sửa dòng `ports` trong `docker-compose.yml` thành
`"${APP_PORT:-8501}:8501"` và tự chịu rủi ro (mật khẩu đăng nhập đi qua mạng không mã hóa; ai vào được và đoán được mật khẩu sẽ dùng khóa API của bạn).

**Neo4j lỗi** (mật khẩu sai, thiếu RAM): app vẫn chạy, chỉ thiếu đồ thị; app thử nạp lại đồ thị mỗi lần khởi động.
Xem `docker compose logs neo4j`.

## Máy cần

- Docker cấp cho máy ảo ít nhất **8 GB RAM** (Docker Desktop → Settings → Resources). App (model PII + chỉ mục Dense) và
  Neo4j chạy cùng lúc.
- Ổ đĩa trống ~10 GB (image + dữ liệu demo + Neo4j).
- Image dựng cho `linux/amd64`. Máy Mac chip M chạy qua giả lập: được nhưng chậm.

## Dùng thử W05

Trang `/thay-doi-luat` → tab hàng chờ có mục **NĐ 293/2025** (phát lại văn bản thật). Duyệt → hệ thống tính hợp đồng bị ảnh
hưởng, AI đề xuất mức lương vùng mới kèm câu trích → duyệt gói → 3 hợp đồng demo cần sửa → soạn phụ lục → kiểm tra →
duyệt → tải về. Mọi bước sửa / duyệt / từ chối đều ghi lịch sử (mục "Lịch sử" của từng mục); tab "Bản phát hành"
có nút rollback về bản trước.

## Tự build và xuất file image (người có mã nguồn)

```powershell
cd app/team-4.2
# 1. Dữ liệu trình diễn (một lần; server phải tắt vì kho vector bị khóa): xem docs/W05_VAN_HANH.md
.venv/Scripts/python.exe scripts/w05_present_prepare.py --owner user_demo          # ~12 phút, gọi API thật
.venv/Scripts/python.exe scripts/w05_present_prepare.py --rollback-only            # ~2 phút
# 2. Đóng gói dữ liệu cho image: data/docker-build/legal (kho luật di động) + present.tar (bộ trình diễn)
.venv/Scripts/python.exe scripts/docker_prepare_data.py --present data/team-4.2/w05-present
# 3. Build rồi xuất image + Neo4j ra một file
docker compose -f docker/docker-compose.build.yml build
docker save maitung123/team42-legal-app:latest neo4j:5.26.0-community -o team42-images.tar
```

`docker_prepare_data.py` chỉ lấy snapshot đang công bố, đổi đường dẫn tuyệt đối của máy bạn thành đường dẫn trong
container (cả trong bộ trình diễn) và kiểm đủ file gốc (exit 1 nếu thiếu). Snapshot dùng chung giữa các bản mẫu chỉ nằm một
lần. Hợp đồng đã upload, `.env`, cache không vào image (`.dockerignore`). Không có `--present` thì image dựng demo W05 lúc
khởi động như trước (cần khóa API, ~3 phút).

## Đã kiểm chứng bản có dữ liệu trong image

02/12/2026, image `0fb79b3` (7,6 GB trên đĩa; file `docker save | gzip` để gửi đi), chạy trên **volume sạch**, project
compose riêng, không có khóa API thật:

| Bước | Kết quả |
|---|---|
| `docker compose up -d` | Lên trong vài giây, entrypoint nhận "chế độ trình diễn W05"; không dựng demo lúc khởi động |
| Đăng nhập `admin_demo` / `user_demo` | Cả hai vào được; `user_demo` bị chặn ở `/admin` |
| Nút **Cập nhật luật** | 5 hợp đồng mẫu của `user_demo` được báo ảnh hưởng; đề xuất gói giữ lại chờ duyệt |
| Duyệt gói, xem thay đổi bản phát hành | Gói labor 0.1 → 0.2, vùng I 4.960.000 → 5.310.000; r-0002 có nguồn vbpl.vn, 36 điều khoản thêm |
| Nút **Rollback** về r-0001 | Tạo r-0004; danh sách hợp đồng bị ảnh hưởng về trống |
| Chỉ mục chat ở cả ba trạng thái | Dựng được từ `legal/vector-v2` có sẵn **không gọi API** (thử bằng khóa Jina giả: nếu thiếu vector sẽ báo lỗi xác thực) |
| Nhật ký container | Không có lỗi thiếu file |

Chưa thử trong container (cần khóa thật, chạy trên máy nhận): chat hỏi đáp luật, tải và soát hợp đồng mới.

Lỗi tìm ra trong lúc kiểm và đã sửa: dữ liệu có đường dẫn **tương đối** `data	eam-4.2\legalaw\...` (chạy được ở máy
nguồn vì cùng thư mục làm việc) làm đồ thị luật báo `FileNotFoundError` trong container; giờ đóng gói đổi cả dạng này.

## Đã kiểm chứng

01/12/2026, image `adc1e6b` (Windows 11 + Docker Desktop, máy ảo 7,5 GB RAM), thư mục chỉ có `docker-compose.yml` + `.env`
(khóa OpenAI, Jina, Typesafe; không có OpenRouter), volume trống, không mount mã nguồn:

| Bước | Kết quả |
|---|---|
| Image | 6,2 GB trên đĩa, ~1,7 GB tải về (torch CPU 2.15, model PII 1,1 GB, kho luật 0,7 GB) |
| Lần đầu `docker compose up -d` | Sẵn sàng sau **196 s** (dựng demo W05, phát hiện `law_change-0001`, nạp đồ thị luật vào Neo4j); healthcheck đạt |
| W05 trong container (`docker/verify_llm_steps.py`) | Duyệt văn bản luật (258 s, gồm cổng truy xuất) → AI đề xuất **đúng 4/4** mức lương vùng + ngày 2026-01-01 → duyệt gói → soát lại → AI soạn phụ lục, kiểm tra **đạt**; 21 lời gọi LLM, 0 lỗi |
| Chat luật | Trả lời có trích dẫn (vd. Vùng I 5.310.000 đ/tháng, NĐ 293/2025). Chỉ mục dense của snapshot mới được dựng TRƯỚC khi công bố nên không có giai đoạn BM25; cần `legal/vector-v2` đã điền (chạy `migrate`) và khóa embed, nếu không chat luật chưa dùng được |
| Che PII bằng model (CPU) | Che đủ tên, CCCD, điện thoại, địa chỉ; lần đầu 10 s (nạp model), sau đó 0,06 s |
| Đồ thị luật | `python -m rag.legal graph status`: đã dựng đúng snapshot đang dùng |
| Khởi động lại | Lên lại vài giây, không dựng lại demo / đồ thị, dữ liệu còn đủ |
| Khóa trong image | Quét toàn bộ hệ thống file đã giải nén (4,35 GB) + metadata image: 0 lần thấy giá trị khóa (đối chứng: quét `.env` thấy đủ 3) |
| Bộ nhớ | App ~0,3 GB lúc rảnh, ~1 GB lúc dựng demo; Neo4j ~1,2 GB |

Lỗi tìm ra trong lúc kiểm và đã sửa: đường dẫn `seeds.yaml` tính theo bố cục repo làm `rag.watch.detect` hỏng khi
import trong container (`d4192a1`, `f1901d7`); entrypoint đặt `OCR_ENGINE` sai giá trị làm container khởi động lại
liên tục (`adc1e6b`).
