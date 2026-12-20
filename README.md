# Theo dõi tàu MarineTraffic

Bắt đầu với [bộ nhớ dự án](MEMORY.md), [hướng dẫn vận hành](docs/VAN-HANH.md)
và [tiện ích Chrome](chrome-extension-tau/README.md).

Server Python xếp lượt thu thập khi khởi động và tiếp tục mỗi 60 phút. Tiện ích Chrome
chính nhận lượt, đọc vị trí của dấu tàu và gửi dữ liệu về [AIS Hub](http://127.0.0.1:8770/).
Server nhận yêu cầu tra cứu, nhập tàu, lấy vị trí ngay và tự nạp tệp dự phòng từ Downloads.
Chạy từ gốc dự án bằng `python -B -u app.py serve --port 8770 --watch-minutes 5`.

Hộp **Thêm tàu vào AIS Hub** có ô **Nhóm** (Tự động / Sà lan / Tàu rời / Container / Others)
và ô **Nhãn riêng (Others)** trên mỗi dòng, tương đương bấm **Sửa nhãn** sau khi lưu. Để
**Tự động** thì server gom nhóm theo nhãn MarineTraffic. Dòng thiếu shipid cần chọn lại nhóm
sau khi tra cứu. CSV nhận thêm hai cột cuối tùy chọn `group,label` (ví dụ
`457583000,DONG HO,408596,Others,Tàu khách`). `POST /api/import` nhận thêm `group`, `label` tùy chọn trên mỗi phần tử `rows`.
Chi tiết ở [hướng dẫn vận hành](docs/VAN-HANH.md).

## Tài liệu MVP cũ để đối chiếu

Phần dưới ghi lại phương án ban đầu. Lịch Muse, cổng, nhịp đồng bộ và quy tắc
ingest hiện hành nằm trong [hướng dẫn vận hành](docs/VAN-HANH.md).

Server + database chạy hoàn toàn trên máy local, **chỉ dùng thư viện chuẩn
Python 3.10+** (không cần `pip install` gì thêm): `http.server` + SQLite.

## Kiến trúc đóng gói chạy liên tục

Bản chất hệ thống (chế độ chính, miễn phí): **lịch crawl nằm trong Muse**,
mỗi giờ Muse chia subagent song song theo lô tàu trong `data/danh-sach-tau.txt`,
mỗi subagent làm đúng các bước thu thập đã kiểm chứng (mở MarineTraffic theo
shipid, xác nhận MMSI, đọc bảng thông tin, trỏ chuột đọc hộp tọa độ), ghi
file run JSON vào **repo GitHub private**; `runner.py` trên máy local mỗi giờ
`git pull` + nạp database + phục vụ web. Hiệu quả như gọi API, chỉ khác chỗ
đặt lịch, và không tốn phí bên thứ ba.

Để khép vòng: thư mục này chính là gốc repo GitHub private (chứa
`data/danh-sach-tau.txt` và `data/inbox/*.json`). Muse cần quyền ghi vào repo đó
qua GitHub connector; máy local clone repo về và chạy `run_continuous.bat`.

Chế độ tùy chọn `useapi` vẫn còn trong code nếu sau này muốn runner tự gọi
Muse qua API của useapi/muse-api (bên thứ ba, 15 USD/tháng, cần token
`USEAPI_TOKEN` qua `setup_useapi.ps1`), nhưng mặc định tắt:
`config.json` để `"mode": "cron-github"`.

## Chạy

```powershell
cd <thư mục mvp-server-local>
python app.py serve
```

Mở trình duyệt: http://127.0.0.1:8765

Hoặc bấm đúp `run.bat`. Server tự nạp mọi file JSON trong `data/inbox/`
trước khi mở, nên dữ liệu mẫu tàu 574710294 hiện ngay lần đầu.

## Lệnh khác

```powershell
python app.py init     # tạo database + nạp danh sách tàu từ data/vessels.json
python app.py ingest   # nạp mọi file JSON trong data/inbox/
python app.py ingest data/inbox/<file>.json
```

## Luồng dữ liệu theo phương án chính

1. Muse chạy lịch mỗi giờ, chia subagent mở MarineTraffic đọc từng tàu.
2. Muse ghi file run JSON vào repo GitHub private miễn phí.
3. Máy local `git pull` về thư mục `data/inbox/` (hoặc copy file vào đó).
4. `python app.py ingest` nạp vào SQLite `data/vessels.db`.
5. Web local hiển thị bảng tàu, sơ đồ vị trí, tuổi tín hiệu AIS.

Chống trùng bằng khóa `(mmsi, ais_received_at)`: nạp lại cùng file không
nhân đôi dữ liệu. Mỗi run được ghi vào bảng `collection_runs`, JSON gốc lưu
ở `raw_payloads` để đối chiếu.

## Định dạng file run JSON

Xem mẫu `data/inbox/sample-run-2026-12-19-1536.json`. Trường bắt buộc mỗi
tàu: `mmsi`. Nên có: `ais_received_at` (ISO 8601 kèm múi giờ), `lat`, `lon`,
`coordinate_source`, `speed_kn`, `course_deg`, `status` (`ok`/`error`).

## API local

- `GET /` — giao diện web
- `GET /api/vessels` — danh sách tàu + quan sát mới nhất + tuổi tín hiệu
- `GET /api/vessels/{mmsi}` — chi tiết một tàu
- `GET /api/vessels/{mmsi}/history` — lịch sử quan sát
- `GET /api/runs/latest` — lần cập nhật gần nhất
- `GET /health` — kiểm tra server sống
- `POST /api/ingest` — nạp trực tiếp một run JSON; chỉ bật khi đặt biến môi
  trường `INGEST_TOKEN` và gửi header `X-Ingest-Token` khớp.

## Thêm tàu theo dõi

Sửa file **`data/danh-sach-tau.txt`**, mỗi dòng một tàu theo định dạng:

```
MMSI | Tên tàu | shipid MarineTraffic (nếu biết, có thể bỏ trống)
```

Ví dụ: `574710294 | P1 LUOI 82 B12 75 | 6659092`. Dòng bắt đầu bằng `#` là
ghi chú. Chỉ MMSI là bắt buộc; có shipid thì Muse mở thẳng trang tàu, nhanh
hơn tìm kiếm. Sửa xong chạy `python app.py init` (server đang chạy cũng tự
nạp lại danh sách mỗi chu kỳ watch).

## Chạy mỗi 1 giờ

Hai nhịp mỗi giờ khớp nhau:

1. **Phía Muse (crawl):** lịch trong Muse chạy mỗi giờ, đọc MarineTraffic
   theo danh sách `danh-sach-tau.txt`, ghi file run JSON vào repo GitHub private.
2. **Phía máy local (nạp):** chọn một trong hai cách:
   - Để server tự nạp: `python app.py serve` đã tự nạp lại `data/inbox/`
     mỗi 60 phút (đổi bằng `--watch-minutes N`, tắt bằng `--watch-minutes 0`).
     Chỉ cần file JSON mới xuất hiện trong `data/inbox/`.
   - Windows Task Scheduler: chạy một lần
     `powershell -ExecutionPolicy Bypass -File .\register_hourly_task.ps1`
     để đăng ký task `CapNhatTauMoiGio` chạy `sync_and_ingest.ps1` mỗi giờ
     (git pull nếu thư mục là repo, rồi ingest). Cách này chạy cả khi server
     web đang tắt.

## Bảo mật

Server mặc định chỉ nghe `127.0.0.1` (máy này). Muốn máy khác trong mạng
nội bộ xem thì chạy `python app.py serve --host 0.0.0.0`, nhưng đừng mở ra
internet khi chưa có xác thực.
