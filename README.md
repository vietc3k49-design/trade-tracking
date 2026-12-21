# AIS Hub — Hệ thống theo dõi tàu biển 2 tầng (`trade-tracking`)

Hệ thống thu thập và hiển thị vị trí tàu biển trên bản đồ **AIS Hub** (`http://127.0.0.1:8770/`), chạy hoàn toàn trên máy local bằng **thư viện chuẩn Python 3.10+** (không cần `pip install`), SQLite và tiện ích Chrome Manifest V3.

Điểm cốt lõi là **pipeline 2 tầng** (áp dụng cho cả **lịch thu tự động**, **Tìm tàu** và **Thêm tàu / Lấy vị trí ngay**): ưu tiên nguồn API công khai **Open Waters** trước, chỉ đẩy sang tiện ích Chrome đọc **MarineTraffic** khi tầng 1 không có dữ liệu, dữ liệu cũ hơn 6 giờ, lỗi, quá timeout hoặc bị giới hạn tốc độ (`429`).

---

## Kiến trúc 2 tầng

```mermaid
flowchart LR
    UI["Giao diện AIS Hub (:8770)"] --> SRV["app.py (Python + SQLite)"]
    EXT_API["Dự án chính (API v1 / Webhook)"] <--> SRV
    SRV --> T1["Tầng 1: Open Waters AIS API<br/>(openwaters.py · lô 10 MMSI · timeout 1s)"]
    T1 -- "Mới (<= 6h)" --> DB[("data/vessels.db")]
    T1 -- "Thiếu / cũ > 6h / lỗi / 429" --> T2["Tầng 2: Chrome Extension v2.6.4<br/>(chrome-extension-tau/)"]
    T2 -- "POST /api/ingest · /api/jobs/finish" --> SRV
    SRV --> DB
```

| Tầng | Nguồn | Vai trò & Giới hạn chính |
|---|---|---|
| **Tầng 1** | [openwaters.py](openwaters.py) (`https://ais.openwaters.io`) | Gọi ẩn danh từ server, tối đa `10` MMSI/lô, timeout `1s`, giữ kết nối keep-alive, ≤ `20` truy vấn danh sách/phút, tôn trọng `429` + `Retry-After`. Chấp nhận tọa độ khi `seen` ≤ **6 giờ**. |
| **Tầng 2** | [chrome-extension-tau/](chrome-extension-tau/) (`v2.6.4`) | Chạy trên Chrome thật, chỉ nhận các tàu tầng 1 không đọc được. Đọc hình học dấu tàu công khai trên Leaflet (`map-marker.js`) và các trường công khai trên bảng tàu (`panel-fields.js`). Tự tra `shipid` nếu thiếu. Tối đa 5 tab nền (`MAX_PARALLEL = 3`), luôn đóng tab kể cả khi lỗi. |

> **Phạm vi dữ liệu công khai:** Không đăng nhập MarineTraffic, không đọc trường bị khóa (`Lat/Long`, `Load status`, `Calc. ETA`, `Upgrade to unlock`), không dùng proxy, không vượt Cloudflare hay CAPTCHA.

---

## Yêu cầu

- **Python 3.10+** (chỉ dùng thư viện chuẩn: `http.server`, `sqlite3`, `json`, ...)
- **Google Chrome** (để nạp tiện ích [chrome-extension-tau/](chrome-extension-tau/) cho tầng 2)
- **Node.js** *(tùy chọn, chỉ cần khi chạy bộ test JS)*

---

## Khởi chạy nhanh

### 1. Chạy server local (cổng `8770`)

```powershell
cd C:\trade-tracking
python -X utf8 -B -u app.py serve --port 8770 --watch-minutes 5 --downloads-dir data/inbox
```

- Mở giao diện bản đồ tại: `http://127.0.0.1:8770/`
- Khi khởi động, server tự xếp một lượt thu 2 tầng cho toàn bộ danh sách tàu và lặp lại mỗi **60 phút**.
- Khi thấy dòng `Tang 1 Open Waters: bat (...)` nghĩa là hệ thống đã chạy đủ 2 tầng.

### 2. Nạp tiện ích Chrome tầng 2 (`v2.6.4`)

1. Mở Chrome → truy cập `chrome://extensions`
2. Bật **Developer mode** (Chế độ dành cho nhà phát triển)
3. Chọn **Load unpacked** (Tải tiện ích đã giải nén) → trỏ tới thư mục `chrome-extension-tau/`
4. Kiểm tra phiên bản hiển thị **`2.6.4`**

> Chi tiết vận hành tiện ích xem [chrome-extension-tau/README.md](chrome-extension-tau/README.md).

---

## Các lệnh vận hành thường dùng

### Chế độ kiểm thử nhỏ (không tự quét 100 tàu khi mở server)

```powershell
# Khởi động server ở chế độ tắt lịch tự động
python -X utf8 -B -u app.py serve --port 8770 --watch-minutes 5 --downloads-dir data/inbox --no-crawl-schedule

# Kích hoạt thử 4 tàu đầu theo pipeline 2 tầng
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8770/api/crawl/now" -ContentType "application/json" -Body '{"limit":4}'
```

### Kích hoạt ngay 1 lượt đủ toàn bộ danh sách tàu (khi server đang chạy)

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8770/api/crawl/now" -ContentType "application/json" -Body '{}' -TimeoutSec 300
```

### Các tùy chọn & lệnh phụ khác

| Lệnh / Cờ | Công dụng |
|---|---|
| `--no-tier1` | Tắt tầng 1 Open Waters, giao toàn bộ tàu cho tiện ích Chrome |
| `--no-crawl-schedule` | Tắt lịch tự động 60 phút (chỉ thu khi có yêu cầu riêng) |
| `--host 0.0.0.0` | Cho phép máy khác trong mạng LAN gọi `/api/v1/*` (các đường khác vẫn chặn `403`, chỉ loopback mới xem được UI và API nội bộ) |
| `--watch-minutes N` | Chu kỳ kiểm tra `data/inbox/` và thư mục Downloads (mặc định `60`, đặt `0` để tắt) |
| `python app.py init` | Khởi tạo SQLite và nạp danh sách tàu từ `data/vessels.json` |
| `python app.py ingest [file]` | Nạp thủ công JSON trong `data/inbox/` hoặc một tệp chỉ định |

---

## Cấu hình biến môi trường (`.env`)

Tạo tệp `.env` ở thư mục gốc (đã có trong `.gitignore`, **không đưa lên Git**):

```env
# Bản đồ nền Mapbox (tùy chọn; thiếu thì dùng lớp vệ tinh Esri miễn phí)
MAPBOX_TOKEN=

# Khóa xác thực cho API v1 (/api/v1/*). Bỏ trống thì API v1 trả HTTP 503
API_KEY=

# Webhook đẩy sự kiện run.completed sang dự án chính (bỏ trống = tắt)
WEBHOOK_URL=
WEBHOOK_SECRET=

# Token tùy chọn bảo vệ POST /api/ingest khi đặt qua biến môi trường
INGEST_TOKEN=
```

Tạo khóa ngẫu nhiên:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

## Đầu vào & Đầu ra

### Đầu vào

- **Bắt buộc khi thêm/theo dõi tàu**: **`MMSI` (9 chữ số)** + **tên tàu**.
- **Tùy chọn**:
  - `shipid`: không cần nhập trước — tầng 1 chỉ dùng MMSI; khi cần tầng 2, tiện ích `2.6.4` tự tra công khai theo `tên + MMSI`.
  - `IMO`: không phải đầu vào; server tự lưu nếu nguồn dữ liệu trả về.
  - `group` (`container`, `bulk`, `barge`, `other`) và `label` (nhãn đặt tay cho nhóm `other`).
- Có thể thêm từng dòng hoặc dán/tải tệp CSV qua hộp **Thêm tàu** trên giao diện (`mmsi,name,shipid,group,label`).

### Đầu ra (hợp đồng API v1 — phần giao của 2 nguồn)

Chỉ xuất các trường **cả Open Waters và MarineTraffic đều cung cấp được** (không xuất cảng đi, `ATD`, `ETA`, kích thước tàu trong API v1):

- **Định danh & phân loại**: `mmsi`, `name`, `shipid`, `vessel_type` (ưu tiên nhãn MarineTraffic, fallback nhãn thô ITU), `vessel_type_source` (`marinetraffic` | `ais_itu`), `ais_type`, `vessel_group`, `vessel_label`, `tracking`
- **Vị trí & nguồn**: `lat`, `lon`, `position_time`, `position_age_hours`, `position_source` (`openwaters` | `marinetraffic`), `position_tier` (`1` | `2`), `collected_at`
- **Trạng thái gần nhất**: `last_status` (`ok` | `error`), `last_error`, `last_attempt_at`
- **Thông tin tĩnh**: `imo`, `callsign`, `flag` (mã ISO 3166 alpha-2 như `VN`, `CN`)
- **`voyage`**: `speed_kn`, `course_deg`, `heading_deg`, `nav_status` (`Class B` chuẩn hóa về `null`, giữ `Stopped`), `draught_m`, `destination_port`

Tài liệu chi tiết và ví dụ kiểm chữ ký webhook `HMAC-SHA256`: **[docs/API-V1.md](docs/API-V1.md)**.

### Danh sách endpoint chính

| Endpoint | Mô tả |
|---|---|
| `GET /` | Giao diện web **AIS Hub** |
| `GET /health` | Kiểm tra server đang sống |
| `GET /api/vessels` | Danh sách tàu + vị trí mới nhất + trạng thái tầng 1/2 (nội bộ loopback) |
| `GET /api/danh-sach` | Danh sách tàu cho tiện ích Chrome |
| `GET /api/jobs` | Lịch sử yêu cầu tìm tàu / lấy vị trí / thu tầng 2 |
| `POST /api/jobs/lookup` | Tìm tàu 2 tầng (`{"query": "..."}` hoặc `{"name": "...", "mmsi": "..."}`, tùy chọn `"tier": "auto" \| "marinetraffic"`) |
| `POST /api/import` | Thêm tàu / lưu và lấy vị trí ngay 2 tầng (`"crawl": true`, `"preview_job_id"`) |
| `POST /api/crawl/now` | Kích hoạt thu 2 tầng ngay (`{"limit": N}` hoặc `{}` cho toàn bộ danh sách) |
| `POST /api/ingest` | Tiện ích Chrome gửi kết quả thu thập về server |
| `GET /api/v1/vessels[?group=...]` | Lấy vị trí mới nhất cho dự án chính (cần `X-API-Key` / `Bearer`) |
| `GET /api/v1/vessels/{mmsi}` | Lấy chi tiết 1 tàu (API v1) |
| `GET /api/v1/runs/latest` | Thông tin lượt thu mới nhất (API v1) |

---

## Tính năng giao diện AIS Hub

- **Lọc linh hoạt**: theo tuổi tín hiệu AIS (`< 1h`, `1–6h`, `> 6h`, `Chưa rõ`, `Lỗi`) và theo 4 nhóm loại tàu (`Container`, `Tàu rời`, `Sà lan`, `Others`).
- **5 kiểu nền bản đồ**: Vệ tinh, Vệ tinh + Đường, Tối, Sáng (Mapbox) và **Esri cũ** (không cần token).
- **Tọa độ con trỏ chuột**: hiển thị **Vĩ độ / Kinh độ** (5 chữ số thập phân) ở góc phải dưới màn hình khi di chuột trên bản đồ.
- **Tìm tàu & Thêm tàu 2 tầng**: nút **Tìm tàu** thử Open Waters trước (không đánh thức Chrome nếu trúng dữ liệu mới ≤ 6h); luôn có nút **Tìm trên MarineTraffic** để tra cứu chéo hoặc lấy `shipid`.
- **Thẻ chi tiết tàu**: hiện rõ nguồn vị trí tầng 1/2, cờ tiếng Việt và các trường `voyage` công khai.

---

## Cấu trúc thư mục

```text
trade-tracking/
├── app.py                     # Server HTTP, SQLite, điều phối 2 tầng, API nội bộ & API v1
├── openwaters.py              # Client tầng 1 Open Waters AIS API (lô MMSI, tìm theo tên, chuẩn hóa)
├── api_v1.py                  # Định dạng API v1, xác thực API key & webhook HMAC-SHA256
├── ui.html                    # Giao diện web AIS Hub
├── dashboard.js               # Logic bản đồ, bộ lọc, tìm/thêm tàu 2 tầng, tọa độ con trỏ
├── chrome-extension-tau/      # Tiện ích Chrome MV3 tầng 2 (v2.6.4)
│   ├── background.js          # Điều phối tab nền, hàng đợi, tự tra shipid, gửi ingest
│   ├── map-marker.js          # Đọc hình học dấu tàu công khai trên Leaflet
│   ├── panel-fields.js        # Tách các trường công khai trong bảng tàu
│   ├── public-search.js       # Tra cứu công khai shipid theo tên + MMSI
│   └── manifest.json          # Cấu hình MV3 (v2.6.4)
├── docs/
│   ├── API-V1.md              # Tài liệu hợp đồng API v1 & webhook
│   └── VAN-HANH.md            # Sổ tay vận hành chi tiết
├── tests/                     # Bộ kiểm thử offline (Node & Python, SQLite/loopback tạm)
├── preview-aircraft/          # Demo riêng theo dõi máy bay (cổng 8772, tách biệt khỏi 8770)
├── chrome-extension-may-bay/  # Tiện ích Chrome cho bản demo máy bay
├── data/                      # Danh sách tàu, inbox JSON và database local (DB nằm ngoài Git)
└── MEMORY.md                  # Nhật ký quyết định, phiên bản và các điểm còn mở
```

---

## Kiểm thử (chạy offline)

Các lệnh kiểm thử dùng cổng loopback tạm và SQLite tạm, **không cần Chrome, GitHub hay server đang chạy**:

```powershell
# Kiểm thử tiện ích Chrome & parser bảng tàu (Node.js)
node --test tests/cycle.test.cjs tests/marker.test.cjs tests/panel-fields.test.cjs

# Kiểm thử tích hợp server, Open Waters, tìm/thêm tàu 2 tầng & replay
python -B tests/check_local.py

# Kiểm thử hợp đồng API v1 & webhook HMAC
python -B tests/check_api_v1.py
```

---

## Bảo mật & Lưu ý giấy phép

- Mặc định server chỉ lắng nghe `127.0.0.1`. Khi mở `--host 0.0.0.0` trong mạng LAN, máy ngoài **chỉ** gọi được `/health` và `/api/v1/*` (có khóa `API_KEY`).
- **Không commit** `.env`, `config.json`, `data/vessels.db`, cookie, token hay dữ liệu thử trong `local-history/` vào Git.
- **Giấy phép Open Waters:** gói ẩn danh miễn phí chỉ áp dụng cho mục đích cá nhân / phi thương mại. Nếu triển khai cho doanh nghiệp, cần kiểm tra và chọn gói phù hợp hoặc vận hành với vai trò contributor.

---

## Tài liệu liên quan

- [docs/API-V1.md](docs/API-V1.md) — Hợp đồng API v1 và webhook cho dự án chính
- [docs/VAN-HANH.md](docs/VAN-HANH.md) — Hướng dẫn vận hành & xử lý sự cố
- [chrome-extension-tau/README.md](chrome-extension-tau/README.md) — Chi tiết tiện ích Chrome tầng 2
- [MEMORY.md](MEMORY.md) — Lịch sử thay đổi, kết quả xác minh thực tế và các việc còn mở
