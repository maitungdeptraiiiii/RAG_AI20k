# Sơ đồ kiến trúc và database (Mermaid)

[Kiến trúc](../ARCHITECTURE.md) · [Mô hình dữ liệu](DATA-MODEL.md) · [Agent & tools](AGENT-TOOLS.md) · [Review & cập nhật](REVIEW-AND-UPDATES.md) · [Vận hành](OPERATIONS.md)

**Status:** `Proposed` · Ngày: 2026-11-09

Bản vẽ Mermaid của hệ thống đích cuối tuần 5. Nội dung khớp với [ARCHITECTURE](../ARCHITECTURE.md) và [DATA-MODEL](DATA-MODEL.md); khi hai bên lệch nhau, tài liệu chữ là chuẩn và sơ đồ phải sửa theo.

Quy ước: nét liền = gọi trực tiếp / khóa ngoại thật; nét đứt = quan hệ logic (không có FK) hoặc thành phần chờ nguồn.

---

## 1. Bối cảnh hệ thống

```mermaid
flowchart LR
    buyer["Người mua xe"]
    owner["Chủ xe"]
    admin["Admin<br/>(API key)"]

    sys["Car Buying and Ownership Assistant"]

    subgraph SRC["Nguồn công khai — chỉ đọc"]
        vfa["vinfastauto.com + CDN<br/>manual, brochure, thông báo giá,<br/>sổ bảo hành, lịch bảo dưỡng"]
        cdn["CDN locator VinFast<br/>showroom, xưởng, trạm sạc, tủ đổi pin"]
        gov["Văn bản thuế phí nhà nước<br/>chờ nguồn"]
    end

    llm["LLM + Embedding provider<br/>OpenAI-compatible: OpenAI / OpenRouter / Gemini"]

    buyer -->|hỏi đáp| sys
    owner -->|hỏi đáp, tạo yêu cầu| sys
    admin -->|duyệt, cập nhật nguồn, nội dung, theo dõi| sys
    sys -->|tải, cào| vfa
    sys -->|tải| cdn
    sys -.->|khi có nguồn| gov
    sys -->|chỉ nội dung đã mask PII| llm
```

Hệ thống không ghi ra hệ thống bên ngoài nào; "gửi yêu cầu" là tạo bản ghi chờ Admin duyệt.

---

## 2. Container và module

```mermaid
flowchart TB
    subgraph UI["UI — Streamlit"]
        ui_user["Phía người dùng<br/>Hỏi đáp + bằng chứng"]
        ui_admin["Phía Admin<br/>Hàng đợi duyệt · Nội dung · Nguồn và snapshot · Trace · Dashboard"]
    end

    subgraph API["API — FastAPI /api/v1"]
        r_pub["chat · search · health"]
        r_adm["reviews · content · sources · snapshots<br/>traces · metrics · ingest · documents<br/>(X-API-Key)"]
    end

    subgraph ANSWER["Trả lời"]
        agent["agent<br/>loop · policy · budget"]
        tools["tools<br/>9 tool thuần + schema"]
        gen["generation<br/>prompt · LLM · citation"]
        ret["retrieval<br/>BM25 · dense · RRF · filter"]
        tracing["tracing<br/>recorder · mask"]
    end

    subgraph OPS["Vận hành"]
        review["review<br/>state machine · revision · audit"]
        content["content<br/>brief → outline → draft → check"]
        mon["monitoring<br/>metrics · alert rules"]
    end

    subgraph DATA_IN["Dữ liệu vào"]
        updates["updates — Worker CLI<br/>source watch → diff → candidate → regression gate"]
        ing["ingestion<br/>fetch → parse → validate → dedup → mask → chunk / extract"]
        idx["indexing<br/>embed · BM25"]
    end

    DB[("Supabase Postgres + pgvector")]
    LLM["LLM / Embedding provider"]
    SRC["Nguồn công khai"]

    ui_user -->|HTTP| r_pub
    ui_admin -->|HTTP + API key| r_adm

    r_pub --> agent
    r_adm --> review
    r_adm --> content
    r_adm --> mon
    r_adm --> ing

    agent --> tools
    agent --> gen
    agent --> tracing
    tools -->|search_docs| ret
    tools -->|draft_request| review

    content --> tools
    content --> gen
    content --> review

    updates --> ing
    ing --> idx
    updates -->|đề xuất snapshot candidate| review

    tools --> DB
    ret --> DB
    tracing --> DB
    review -->|kích hoạt snapshot, audit| DB
    mon --> DB
    ing --> DB
    idx --> DB

    gen --> LLM
    idx -->|embedding| LLM
    ret -->|embedding câu hỏi| LLM
    ing --> SRC
    updates --> SRC
```

Ba tiến trình chạy chung codebase và database: **API** (`uvicorn src.api.main:app`), **UI** (`streamlit run ui/app.py`), **Worker** (`python -m scripts.source_watch`, chạy một lượt rồi thoát).

---

## 3. Quy tắc phụ thuộc giữa module

```mermaid
    flowchart LR
        api --> agent
        api --> review
        api --> content
        api --> monitoring
        agent --> tools
        agent --> tracing
        tools --> retrieval
        tools --> generation
        content -->|search_docs| tools
        content --> generation
        content --> review
        updates --> ingestion
        updates --> review
        updates -.-> eval_runner["eval runner"]
        ingestion --> indexing

        retrieval --> storage
        generation --> storage
        tools --> storage
        tracing --> storage
        review --> storage
        monitoring --> storage
        indexing --> storage
        storage --> domain

        core["core<br/>dùng ở mọi nơi"]
```

- `agent` không gọi thẳng `storage`; mọi truy cập dữ liệu đi qua tool để trace ghi đủ.
- `review` là nơi duy nhất đổi trạng thái `review_items`, kích hoạt snapshot và ghi `audit_log`. `updates` chỉ tạo snapshot `candidate` và đề xuất.
- `domain` không import module nào khác.

---

## 4. Luồng hỏi đáp qua agent

Ví dụ với nguồn chính thức (brochure VF 9, thông báo giá tháng 09/2026, locator `2529`); số liệu cụ thể điền khi đã trích bảng:

```mermaid
sequenceDiagram
    autonumber
    actor U as Người dùng
    participant API as API /chat
    participant AG as agent
    participant LLM as LLM
    participant T as tools
    participant DB as Postgres
    participant TR as tracing

    U->>API: "So sánh VF 9 Eco và Plus về quãng đường và giá,<br/>rồi chỉ showroom ô tô gần Cầu Giấy"
    API->>AG: question, session_id
    AG->>AG: mask PII · policy: trong phạm vi
    AG->>LLM: câu hỏi + schema 9 tool
    LLM-->>AG: get_vehicle_info(VF 9 Eco) + get_vehicle_info(VF 9 Plus)
    AG->>T: get_vehicle_info × 2 (song song)
    T->>DB: specs, prices thuộc snapshot active
    DB-->>T: quãng đường từ brochure · giá từ thông báo giá hiện hành
    T-->>AG: ToolResult + sources (dòng bảng, khoảng hiệu lực)
    AG->>TR: ghi bước 1
    AG->>LLM: kết quả tool
    LLM-->>AG: find_location(kind=showroom, vehicle_segment=car, city=hanoi)
    AG->>T: find_location
    T->>DB: locations
    DB-->>T: danh sách showroom ô tô
    T-->>AG: ToolResult + data_as_of + needs_review
    AG->>TR: ghi bước 2
    AG->>LLM: kết quả tool
    LLM-->>AG: câu trả lời cuối có citation
    AG->>AG: post-check: mọi con số có trong ToolResult
    AG->>TR: ghi trace (stop_reason = final)
    AG-->>API: Answer
    API-->>U: trả lời + nguồn + ngày lấy dữ liệu
```

Khi chạm giới hạn (6 bước, 45 s, ngân sách): agent gọi LLM một lượt cuối với `tool_choice="none"`, không fallback sang RAG.

---

## 5. Luồng cập nhật nguồn

```mermaid
flowchart LR
    watch["source watch<br/>(Worker)"] --> changed{"Nguồn đổi?<br/>etag / checksum"}
    changed -->|không| done["ghi source_checks<br/>unchanged"]
    changed -->|có| ingest["ingest bản mới<br/>doc_id mới"]
    ingest --> diff["diff với bản cũ"]
    diff --> cand["snapshot candidate"]
    cand --> gate["regression gate<br/>eval trước / sau → pass | fail"]
    gate --> item["review_items<br/>kind = source_update<br/>(kèm kết quả gate)"]
    item --> adm{"Admin duyệt<br/>fail cần reason"}
    adm -->|reject| rej["snapshot rejected"]
    adm -->|approve + publish| act["review.activate_snapshot<br/>reload retriever · audit_log"]
```

Rollback gọi cùng hàm `review.activate_snapshot` từ route Admin, không cần review item, bắt buộc reason ([REVIEW §2.4](REVIEW-AND-UPDATES.md#24-kích-hoạt-snapshot)).

---

## 6. Thiết kế database

### 6.1 Nguồn và phát hành

```mermaid
erDiagram
    documents ||--o{ chunks : "chia thành"
    chunks ||--o{ chunk_embeddings : "embed theo model"
    documents ||--o{ assets : "chứa ảnh"
    assets |o--o{ chunks : "image_caption"
    documents |o--o{ documents : "supersedes"
    snapshots ||--o{ snapshot_documents : "gồm"
    documents ||--o{ snapshot_documents : "được phát hành trong"
    snapshots |o--o{ snapshots : "parent_snapshot_id"
    source_checks }o..o{ documents : "doc_family (logic)"

    documents {
        text doc_id PK "1 phiên bản tài liệu"
        text doc_family "nhóm các phiên bản"
        text title
        text source_uri
        text format
        text doc_type
        text model
        int model_year "đời xe ghi trên tài liệu"
        date effective_date
        char(64) checksum_sha256 UK
        timestamptz retrieved_at
        text source_tier "official | synthetic | generated"
        text content_origin "source | generated | approved_generated"
        text quality_status "pending | passed | failed | needs_review"
        jsonb quality_report
        text supersedes FK
        timestamptz ingested_at
    }
    chunks {
        text chunk_id PK
        text doc_id FK
        int seq
        text text
        int page_start
        int page_end
        text[] section_path
        text chunker
        char(8) chunk_config_hash
        text content_origin
        text chunk_kind "text | table_summary | table_rows | image_caption"
        text asset_id FK
        text table_ref
    }
    chunk_embeddings {
        text chunk_id PK, FK
        text embedding_model PK
        vector(1536) embedding
    }
    assets {
        text asset_id PK
        text doc_id FK
        int page
        text kind "warning_light | diagram | infographic | photo"
        text storage_path
        char(64) checksum_sha256
        text caption_model
        text caption_status "generated | approved | rejected"
    }
    snapshots {
        text snapshot_id PK
        char(8) chunk_config_hash
        text embedding_model
        text status "candidate | active | retired | rejected; đúng 1 active"
        text parent_snapshot_id FK
        jsonb eval_summary
        timestamptz created_at
        timestamptz activated_at
        text activated_by
    }
    snapshot_documents {
        text snapshot_id PK, FK
        text doc_id PK, FK
    }
    source_checks {
        text source_uri PK
        text doc_family
        interval check_every
        timestamptz last_checked_at
        timestamptz last_changed_at
        text etag
        text last_modified
        char(64) last_checksum
        text last_status "unchanged | changed | failed | blocked"
    }
```

### 6.2 Bảng có cấu trúc — nguồn chính thức đã có

Mọi bảng có cột chung `row_id` (PK), `doc_id` (FK → `documents`), `source_locator`, `from_image`. `version_key` là khóa logic, không có FK vì `vehicle_versions` unique theo `(doc_id, version_key)`. Nguồn: thông báo giá (`vehicle_versions`, `prices`), brochure (`specs`), sổ bảo hành (`warranty_*`), trang lịch bảo dưỡng (`maintenance_items`), locator (`locations`).

```mermaid
erDiagram
    documents ||--o{ vehicle_versions : "doc_id"
    documents ||--o{ prices : "doc_id"
    documents ||--o{ specs : "doc_id"
    documents ||--o{ warranty_rules : "doc_id"
    documents ||--o{ warranty_exclusions : "doc_id"
    documents ||--o{ maintenance_items : "doc_id"
    documents ||--o{ locations : "doc_id"
    vehicle_versions ||..o{ prices : "version_key (logic)"
    vehicle_versions |o..o{ specs : "version_key, null = cấp mẫu"
    component_aliases }o..|| warranty_rules : "component_group (logic)"

    documents {
        text doc_id PK "vd. vf9-brochure-vi-2026, vn-locations-2529"
    }
    vehicle_versions {
        text row_id PK
        text doc_id FK
        text source_locator
        boolean from_image
        text version_key UK "unique cùng doc_id"
        text model "trùng vehicles.yaml"
        text version_name "chữ của nguồn"
    }
    prices {
        text row_id PK
        text doc_id FK
        text version_key
        bigint list_price_vnd
        boolean vat_included "null nếu nguồn không ghi"
        date valid_from "hiệu lực mức dòng"
        date valid_to "null = nguồn không ghi"
        text date_basis "invoice | deposit | booking | purchase | unspecified"
        text condition
        text[] notes
    }
    specs {
        text row_id PK
        text doc_id FK
        text model
        text version_key "null = áp dụng mọi phiên bản"
        text attribute "range_km, length_mm, ..."
        text test_cycle "NEDC | WLTP | null"
        text variant "6_seats | 7_seats | null"
        numeric value_num
        text[] value_list
        text value_text "đúng 1 trong 3 value_*"
        text unit
        text raw_value
        boolean from_image
    }
    warranty_rules {
        text row_id PK
        text doc_id FK
        text model
        text component_group
        int max_months
        int max_km
        text limit_logic "whichever_first | months_only | km_only"
        text clause_ref
        text clause_text
    }
    warranty_exclusions {
        text row_id PK
        text doc_id FK
        text model
        text component_group "null = mọi nhóm"
        text condition_key
        text clause_ref
        text clause_text
    }
    component_aliases {
        text alias PK
        text component_group
    }
    maintenance_items {
        text row_id PK
        text doc_id FK
        text model
        text item "chữ của nguồn"
        int milestone_km
        int milestone_months
        text action "inspect | replace | note"
        text raw_value "O | ● | chữ của ô"
    }
    locations {
        text row_id PK
        text doc_id FK
        text entity_id UK "id điểm trong nguồn"
        text kind UK "showroom | workshop | charging | battery_swap"
        text vehicle_segment UK "car | escooter | car_partner | bus | gsm | battery_swap"
        text name
        text address
        text city "hanoi | hcmc"
        text match_basis
        boolean needs_review
        float8 lat
        float8 lng
        text hotline
        text open_time_sales
        text close_time_sales
        text open_time_service
        text close_time_service
        text access_type "Public | Restricted"
        boolean parking_fee
        text charging_status "trạng thái tại retrieved_at"
    }
```

### 6.3 Bảng có cấu trúc — chờ nguồn

Chỉ tạo migration khi đã có văn bản nhà nước. Cột chung giống §6.2.

```mermaid
erDiagram
    documents ||..o{ fee_rules : "doc_id"

    fee_rules {
        text row_id PK
        text doc_id FK
        text fee_type "registration_tax | plate_fee | road_maintenance_fee_1y | compulsory_insurance_1y | inspection_fee"
        text region "mã tỉnh | nhóm | *"
        text vehicle_class
        text calc "rate_of_price | fixed_vnd"
        numeric rate
        bigint amount_vnd
        date valid_from
        date valid_to
        text condition
    }
```

### 6.4 Bảng vận hành

```mermaid
erDiagram
    review_items ||--|{ review_revisions : "mỗi lần sửa 1 rev"
    review_items ||..o{ audit_log : "target_type = review_item"
    snapshots ||..o{ audit_log : "target_type = snapshot"
    snapshots |o--o{ review_items : "snapshot_id"
    snapshots |o..o{ traces : "snapshot_id (không FK)"
    traces |o..o{ review_items : "trace_id (logic)"

    review_items {
        text review_id PK "rv-YYYYMMDD-6hex"
        text kind "warranty_request | test_drive_request | source_update | data_conflict | generated_content | asset_caption"
        text state "draft | in_review | approved | rejected | published | cancelled"
        text title
        int current_rev
        jsonb contact "chỉ *_request; không vào prompt / trace"
        text created_by "user:session | worker | admin:tên"
        uuid trace_id
        text snapshot_id FK
        timestamptz created_at
        timestamptz updated_at
        int version "optimistic lock"
    }
    review_revisions {
        text review_id PK, FK
        int rev PK
        jsonb payload
        jsonb evidence
        text edited_by
        timestamptz edited_at
    }
    audit_log {
        bigint id PK
        timestamptz at
        text actor "admin:tên | worker"
        text action "submit | approve | reject | edit | publish | activate_snapshot | rollback | cancel"
        text target_type "review_item | snapshot"
        text target_id
        text from_state
        text to_state
        int rev
        jsonb diff
        text reason
    }
    snapshots {
        text snapshot_id PK
    }
    traces {
        uuid trace_id PK
        timestamptz at
        text origin "chat | eval_baseline | content"
        text question_masked
        jsonb steps
        text behavior
        text stop_reason "final | max_steps | timeout | budget | loop | error"
        text snapshot_id
        text prompt_version
        text llm_model
        int input_tokens
        int output_tokens
        numeric cost_usd
        int latency_ms
        text eval_run_id
    }
    alerts {
        bigint id PK
        text rule
        text dedup_key "unique khi chưa resolved"
        text severity "info | warn | critical"
        text message
        timestamptz first_at
        timestamptz last_at
        int count
        timestamptz resolved_at
    }
```

`audit_log` chỉ insert. `alerts` độc lập, không tham chiếu bảng khác.

### 6.5 Vòng đời trạng thái

`review_items.state` (mọi chuyển trạng thái đi qua module `review` và ghi `audit_log`):

```mermaid
stateDiagram-v2
    [*] --> draft : tạo (người dùng / worker / Admin)
    draft --> in_review : submit
    draft --> cancelled : cancel
    in_review --> approved : Admin approve
    in_review --> rejected : Admin reject (bắt buộc reason)
    in_review --> cancelled : cancel
    approved --> in_review : sửa sau duyệt → rev mới
    approved --> published : publish (source_update, generated_content)
    rejected --> [*]
    cancelled --> [*]
    published --> [*]
```

`snapshots.status`:

```mermaid
stateDiagram-v2
    [*] --> candidate : worker / script ingest tạo
    candidate --> rejected : Admin reject đề xuất
    candidate --> active : Admin duyệt + publish → review.activate_snapshot
    active --> retired : snapshot khác được kích hoạt
    retired --> active : rollback
    rejected --> [*]
```
