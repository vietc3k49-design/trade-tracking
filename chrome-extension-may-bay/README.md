# Theo dõi máy bay Flightradar24 v1.4.1 (fallback)

Tiện ích Chrome Manifest V3 phối hợp với server local theo vòng đời máy bay 3 tầng:
1. **Tầng 1 — `adsb.fi` (mỗi 15 giây trên server)**: nguồn ADS-B chính theo dõi máy bay đang bay.
2. **Tầng 2 — Tiện ích FR24 (mỗi 30 giây, CHỈ cho máy bay đang bay mất sóng `adsb.fi`)**: không bao giờ poll máy bay đã hạ cánh. Nếu phát hiện chuyến bay vừa hạ cánh trên trang lịch sử FR24, tiện ích trả `status: "landed"` về server để chốt hạ cánh và gỡ khỏi hàng đợi FR24.
3. **Tầng 3 — `adsb.lol` (gọi đúng 1 lần khi hạ cánh trên server)**: lấy điểm hạ cánh/route bổ sung khi chuyến bay kết thúc.

## Cài đặt

1. Vào `chrome://extensions`, bật **Developer mode**, chọn **Load unpacked** và trỏ vào thư mục `chrome-extension-may-bay` (nơi có `manifest.json`).
2. Bấm biểu tượng tiện ích. Mặc định server local `http://127.0.0.1:8772`, có thể đổi trong mục **Thiết lập** của popup.
3. Test tay 1 máy: nhập callsign (ví dụ `VJC507`), registration (ví dụ `VN-A633`, `N123AB`) hoặc `icao_hex` (ví dụ `88813C`) rồi bấm **Test máy này ngay**. Nút **Dừng chu kỳ đang chạy** hủy hàng đợi và đóng toàn bộ cửa sổ/tab worker.

## Thay đổi chính ở v1.4.1

- **Chặn báo nhầm `status: "landed"` khi vẫn có link chuyến live (`noLiveLink` guard)**: ở lượt 2 (`crawlOne`), chỉ trả `status: "landed"` khi `noLiveLink === true && !foundLiveLink` và lịch sử báo `landed`. Nếu `findLiveLink()` tìm thấy chuyến live nhưng đọc panel thất bại (ví dụ Chrome bị che/occluded), trả lỗi kèm `occluded_hint` thay vì báo hạ cánh.

## Thay đổi chính ở v1.4.0

- **Gọn hóa theo vòng đời 3 tầng mới**: bỏ nhánh `landed_check`; `GET /api/aircraft/missing` chỉ trả về máy bay đang bay mất sóng `adsb.fi`.
- **Tra cứu kép thống nhất trong `crawlOne()`**:
  - Lượt 1: `https://www.flightradar24.com/<callsign>` -> đọc panel live.
  - Lượt 2: `https://www.flightradar24.com/data/aircraft/<registration|icao_hex>` -> đọc bảng lịch sử và tìm link live. Nếu thấy link live thì mở đọc tọa độ (`status: "ok"`, kèm `origin`/`destination`); nếu không còn chuyến live và lịch sử báo `landed` thì trả `status: "landed"`, `flight_status: "landed"`, `origin`, `destination`, `landed_at` để server chốt hạ cánh, gọi `adsb.lol` 1 lần và không poll FR24 nữa.
- **Trạng thái chờ rõ ràng (`idle_note`, `last_poll_at`)**: khi server trả danh sách rỗng (`[]`), tiện ích không gửi request nào tới FR24 và hiển thị trạng thái chờ trên popup mà không xóa kết quả mẫu trước đó.
- Giữ nguyên cơ chế an toàn: cửa sổ popup worker `focused: false` luôn đóng trong `finally`/Stop, `MAX_PARALLEL = 1`, stream POST từng máy về server, phát hiện `BLOCK_MARKERS`, cảnh báo `occluded_hint`, cooldown 5 phút khi `khong thay chuyen live`.

## Cách chạy

- Mỗi 30 giây (và ngay khi bật Chrome/cài tiện ích) tiện ích gọi `GET /api/aircraft/missing`. Server trả `[]` thì đứng chờ với 0 request FR24; server tắt hoặc lỗi thì bỏ qua chu kỳ.
- Dùng 1 cửa sổ popup worker không chiếm focus (`MAX_PARALLEL = 1`), gửi kết quả từng máy ngay khi đọc xong.
- Đọc panel công khai: `LATITUDE`/`LONGITUDE`, `GROUND SPEED`, `BAROMETRIC ALTITUDE`, `TRACK`; kiểm chứng khớp định danh (registration/ICAO/callsign) và đọc lại sau 2 giây.
- Không đăng nhập, không đọc trường trả phí (`VERTICAL SPEED`, `GPS ALTITUDE`). Gặp trang chặn thì dừng chu kỳ và báo popup.

## Contract API server local

`GET /api/aircraft/missing`:

```json
{"aircraft": [
  {"registration": "VN-A633", "callsign": "VJC507",
   "icao_hex": "88813C", "last_seen_at": "2026-12-20T23:40:00+07:00"}
]}
```

`POST /api/aircraft/fallback`:

```json
{"collected_at": "2026-12-20T23:45:00+07:00",
 "source": "flightradar24-extension",
 "aircraft": [
   {"registration": "VN-A633", "callsign": "VJC507", "icao_hex": "88813C",
    "lat": 21.12345, "lon": 105.12345, "altitude_ft": 35000,
    "ground_speed_kt": 450, "track_deg": 120,
    "origin": "HAN", "destination": "SGN",
    "status": "ok", "error": null},
   {"registration": "VN-A634", "callsign": "VJC508", "icao_hex": "88813D",
    "lat": null, "lon": null, "altitude_ft": null,
    "ground_speed_kt": null, "track_deg": null,
    "status": "landed", "flight_status": "landed",
    "origin": "SGN", "destination": "HAN", "landed_at": "22:15",
    "error": null}
 ]}
```

`status: "ok"` chỉ khi có lat/lon và khớp định danh; `status: "landed"` khi lịch sử FR24 xác nhận chuyến bay vừa hạ cánh; máy lỗi có `status: "error"` và `error` mô tả lý do. Nếu POST thất bại khi có tọa độ live, tiện ích tải file `flightradar24-fallback-*.json` xuống Downloads.
