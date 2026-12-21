# API v1 – vị trí tàu cho dự án chính

Server tàu (`app.py`, cổng 8770) cung cấp hai cách lấy dữ liệu:

1. **Kéo (pull):** dự án chính gọi `GET /api/v1/...` có khóa.
2. **Đẩy (webhook):** sau mỗi lượt thu mới (khoảng 1 giờ/lần), server POST toàn bộ vị trí
   mới nhất sang URL của dự án chính.

Phần thu thập chạy bằng Chrome trên máy này nên máy này luôn là nguồn dữ liệu.
Các API cũ (`/api/vessels`, `/api/jobs`…) vẫn chỉ dành cho giao diện và extension trên máy này.

## Cấu hình (`.env` ở gốc dự án, không đưa vào Git)

```
API_KEY=<chuoi ngau nhien dai>
WEBHOOK_URL=https://du-an-chinh.example/hooks/vessels   # bo trong = tat webhook
WEBHOOK_SECRET=<chuoi ngau nhien khac>
```

Tạo chuỗi ngẫu nhiên:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Server đọc `.env` ở mỗi yêu cầu, nên khi đổi khóa không cần khởi động lại. Khi khởi động,
server in ra trạng thái `API v1: bat/...` và `Webhook: bat/tat`.

### Cho máy khác gọi vào (cùng mạng LAN)

Mặc định server chỉ nghe `127.0.0.1`. Muốn máy khác trong LAN gọi được, chạy thêm `--host 0.0.0.0`:

```powershell
python -B -u app.py serve --host 0.0.0.0 --port 8770 --watch-minutes 5 --downloads-dir data/inbox
```

Lần đầu chạy, Windows sẽ hỏi có cho Python qua tường lửa không: chọn **Private network**.
Từ máy khác, server **chỉ** trả `/api/v1/*` (cần khóa) và `/health`. Mọi đường khác, kể cả
giao diện bản đồ, trả 403. Dự án chính ở cloud thì dùng webhook, hoặc tunnel cho riêng `/api/v1`.

## Xác thực

Gửi một trong hai header:

```
X-API-Key: <API_KEY>
Authorization: Bearer <API_KEY>
```

| Mã | Khi nào |
|---|---|
| 401 | Thiếu khóa hoặc sai khóa |
| 503 | Server chưa đặt `API_KEY` |
| 400 | Tham số sai (ví dụ `group` lạ) |
| 404 | Không có tàu hoặc không có API này |

Lỗi luôn có dạng `{"error": "..."}`.

## Endpoint

### `GET /api/v1/vessels[?group=container|bulk|barge|other]`

Trả các tàu đang theo dõi, mỗi tàu kèm vị trí mới nhất.

```json
{
  "api_version": "1",
  "generated_at": "2026-12-21T14:40:00+07:00",
  "count": 102,
  "vessels": [ { ...Vessel... } ]
}
```

### `GET /api/v1/vessels/{mmsi}`

`{"api_version": "1", "vessel": { ...Vessel... }}`. Trả 404 nếu không có tàu này.

### `GET /api/v1/runs/latest`

```json
{"api_version": "1", "run": {"run_id": "run-2026-12-21-142852-415",
  "collected_at": "2026-12-21T14:28:52+07:00", "vessel_count": 102, "ok_count": 100, "error_count": 2}}
```

`run` là `null` nếu server chưa có lượt thu nào.

### Đối tượng Vessel

Đối tượng luôn có đủ các trường dưới đây. Trường nào chưa có dữ liệu thì có giá trị `null`.

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `mmsi` | string | Mã MMSI 9 số, là khóa chính |
| `shipid` | string/null | Mã tàu trên MarineTraffic |
| `name` | string/null | Tên tàu |
| `vessel_type` | string/null | Nhãn loại tàu gốc MarineTraffic, ví dụ `Bulk Carrier`; chưa có thì nhãn thô từ mã ITU, ví dụ `Cargo` |
| `vessel_type_source` | string/null | `marinetraffic` hoặc `ais_itu` (nhãn thô từ mã ITU) |
| `ais_type` | number/null | Mã loại tàu ITU do tàu phát qua AIS (từ Open Waters), ví dụ `70` |
| `vessel_group` | string | `container`, `bulk`, `barge` hoặc `other` |
| `vessel_label` | string/null | Nhãn đặt tay, chỉ có khi nhóm là `other` |
| `tracking` | bool | Tàu có đang được theo dõi không |
| `lat`, `lon` | number/null | Vị trí hợp lệ mới nhất |
| `position_time` | ISO/null | Thời điểm AIS ước tính của vị trí |
| `position_age_hours` | number/null | Số giờ kể từ `position_time` |
| `position_source` | string/null | Nguồn của vị trí: `openwaters` (tầng 1, Open Waters API) hoặc `marinetraffic` (tầng 2, tiện ích Chrome) |
| `position_tier` | number/null | `1` hoặc `2` theo nguồn trên |
| `collected_at` | ISO/null | Lượt thu đã lấy được vị trí này |
| `last_status` | string/null | Kết quả lần thu gần nhất: `ok` hoặc `error` |
| `last_error` | string/null | Lý do lỗi của lần thu gần nhất, ví dụ `khong co dau tau tren ban do` |
| `last_attempt_at` | ISO/null | Thời điểm lần thu gần nhất |
| `imo` | string/null | Số IMO 7 chữ số (đã kiểm tra chữ số kiểm tra), ví dụ `"9312597"` |
| `callsign` | string/null | Hô hiệu, ví dụ `"BPBY"` |
| `flag` | string/null | Cờ tàu, mã ISO 3166 alpha-2, ví dụ `"VN"`, `"CN"` |
| `voyage` | object | Hành trình/AIS của cùng bản ghi vị trí hợp lệ mới nhất, xem bảng dưới. Luôn có đủ khóa |

`imo`, `callsign`, `flag` là thông tin tĩnh: lượt thu không đọc được thì giữ giá trị cũ.

Các khóa trong `voyage` (thêm từ 21/12/2026; tàu chưa có vị trí thì tất cả là `null`). Chỉ gồm các trường
cả hai nguồn (Open Waters và MarineTraffic) đều cho được; không có cảng đi, giờ rời cảng, ETA.

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `speed_kn` | number/null | Tốc độ (hải lý/giờ), 0–102.3 |
| `course_deg` | number/null | Hướng đi (COG), 0–360 |
| `heading_deg` | number/null | Hướng mũi tàu, 0–359 |
| `nav_status` | string/null | Trạng thái hành trình, ví dụ `"Underway Using Engine"`, `"At Anchor"`, `"Moored"`; riêng MarineTraffic có thể ghi `"Stopped"` |
| `draught_m` | number/null | Mớn nước (m), 0–30 |
| `destination_port` | string/null | Cảng đến. Tầng 2 là tên cảng chuẩn (`"Tianjin"`); tầng 1 là chữ thuyền viên tự gõ (`"CN TSN"`, `"HAIPHONG"`) |

Server kiểm tra từng giá trị khi nạp: sai kiểu hoặc ngoài khoảng thì lưu `null`, không bỏ lượt thu.

Nếu lần thu gần nhất lỗi, `lat` và `lon` vẫn giữ vị trí tốt trước đó, và `last_status` là `error`.
Thời gian theo ISO 8601 có múi giờ, ví dụ `+07:00`.

**Lịch sử:** server chỉ giữ vị trí mới nhất của mỗi tàu, không có API lịch sử hành trình.
Dự án chính cần hành trình thì tự lưu mỗi sự kiện webhook (khóa `mmsi` + `collected_at`).

## Webhook `run.completed`

Sau mỗi lượt thu **mới** (không gửi lại khi một lượt bị nộp trùng), server gửi:

```
POST <WEBHOOK_URL>
Content-Type: application/json; charset=utf-8
X-Event: run.completed
X-Timestamp: 1797838135
X-Signature: sha256=<hex>
```

```json
{
  "event": "run.completed",
  "api_version": "1",
  "sent_at": "2026-12-21T14:28:53+07:00",
  "run": { ...như /runs/latest... },
  "count": 102,
  "vessels": [ { ...Vessel... } ]
}
```

- **Chữ ký:** `HMAC_SHA256(WEBHOOK_SECRET, X-Timestamp + "." + raw_body)`, dạng hex.
  Bên nhận nên từ chối khi chữ ký sai hoặc khi `X-Timestamp` lệch quá 5 phút.
- **Trả lời:** bên nhận trả 2xx là thành công.
- **Thử lại:** server thử tối đa 3 lần (ngay lập tức, sau 30 giây, sau 2 phút) khi gặp lỗi
  mạng, 5xx, 408 hoặc 429. Các mã 4xx khác thì không thử lại.
- **Không chặn lượt thu:** webhook gửi trong luồng riêng, lỗi webhook không ảnh hưởng việc lưu tàu.
- **Log server:** mỗi lần gửi in một dòng `[Webhook] Da gui ... -> HTTP 204` hoặc `[Webhook] Lan 1/3 loi ...`.

Ví dụ kiểm chữ ký (Python):

```python
import hmac, hashlib, time

def verify(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    if abs(time.time() - int(timestamp)) > 300:
        return False
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest("sha256=" + mac, signature)
```

## Gọi thử

```powershell
$h = @{ "X-API-Key" = "<API_KEY>" }
Invoke-RestMethod http://127.0.0.1:8770/api/v1/runs/latest -Headers $h
Invoke-RestMethod "http://127.0.0.1:8770/api/v1/vessels?group=bulk" -Headers $h
```

## Cam kết ổn định

v1 chỉ **thêm** trường mới, không đổi tên, không đổi kiểu, không xóa trường. Thay đổi
phá vỡ tương thích sẽ đi vào `/api/v2`. Test hợp đồng nằm ở `tests/check_api_v1.py`.
