# Bộ nhớ dự án MarineTraffic

Cập nhật ngày 21/12/2026 theo giờ Việt Nam. Thư mục làm việc là `C:\trade-tracking`.

## Tích hợp pipeline tàu 2 tầng (Open Waters → MarineTraffic `2.6.4`) + API v1 + sửa lỗi — tối 21/12/2026

- **Nguồn gộp**: từ [trade-tracking.rar](trade-tracking.rar) (bản `H:\trade-tracking` nhánh `feature/vessel-type-groups`), giải nén tạm ngoài workspace (bỏ qua `.git`, `.env`, `config.json`, `data/vessels.db`). Không chạm `chrome-extension-may-bay/` hay `preview-aircraft/` (tạm gác Flightradar24 theo yêu cầu).
- **Thành phần mới & nâng cấp trong `C:\trade-tracking`**:
  - Backend: [openwaters.py](openwaters.py) (tầng 1 ẩn danh, lô 10 MMSI, timeout 1 s, keep-alive, ≤20 req/phút, xử lý `429` + `Retry-After`, đọc được khi `seen` ≤ 6 h), [api_v1.py](api_v1.py) & [docs/API-V1.md](docs/API-V1.md) (`/api/v1/vessels`, `/api/v1/vessels/{mmsi}`, `/api/v1/runs/latest`, `voyage` chỉ giữ phần giao 2 nguồn, webhook `run.completed` ký HMAC-SHA256), [app.py](app.py) (`run_tier1`, `queue_tier2`, `--no-tier1`, `POST /api/crawl/now`, cột `vessels.ais_type`, chuẩn hóa cờ ISO-2 & `nav_status`).
  - Tiện ích tàu [chrome-extension-tau/](chrome-extension-tau/) lên **`2.6.4`**: thêm `panel-fields.js`, tự tra `shipid` (MMSI + tên, tối đa 10/lượt, cache lỗi 6 h), bỏ `panel_text`, chờ bảng tàu (`PANEL_WAIT_MS = 5000`, `MARKER_PROBE_TIMEOUT_MS = 4000`, chưa thấy bảng thì chờ tới 15 s). Không BOM, giữ nguyên hằng số tương thích `tests/replay.cjs`.
  - Giao diện & kiểm thử: cập nhật `dashboard.js`, `ui.html`, `tests/check_local.py`, `tests/cycle.test.cjs`, `tests/marker.test.cjs`, `tests/replay.cjs`; thêm `tests/check_openwaters.py`, `tests/check_api_v1.py`, `tests/panel-fields.test.cjs`, `tests/fixtures/mt-panel-*.txt`.
- **Các bản sửa bổ sung khi tích hợp**:
  - `app.py` (`save_run()`): khi tầng 2 trả `ok` cùng/cũ hơn giờ AIS trước đó, giữ nguyên tọa độ & mốc thời gian cũ, xóa các dòng lỗi `status != 'ok'` bị thay thế trong cửa sổ `[previous.collected_at, collected_at]` để `last_fetch_failed = False` / `latest_attempt_status = "ok"`, và **vẫn đóng job `position`** (`status = 'done'`). Đã thêm test hồi quy `check_tier2_same_timestamp_clears_failure()` trong `tests/check_openwaters.py`.
  - `app.py`: thêm `LOG_LOCK` + `log_line()` ghi `sys.stdout` có khóa/flush cho `Handler.log_message` và log `[Tang 1]` (hết dính dòng).
  - `app.py`: thêm `::ffff:127.0.0.1` vào `LOOPBACK_IPS`.
  - `dashboard.js`: sửa `flagText()` chuẩn hóa chữ hoa trước khi kiểm tra ISO-2; sửa `vesselTypeText()` không gắn nhầm tiền tố `MT:` khi chỉ có `ais_type` từ ITU.
- **Đã xác minh (offline, loopback tạm, SQLite tạm)**:
  - `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/panel-fields.test.cjs`: **80/80 pass** (`15,92s`).
  - `python -B tests/check_local.py`: **PASS** (`32,56s`, gồm `replay.cjs`, `check_openwaters.py` và test hồi quy mới).
  - `python -B tests/check_api_v1.py`: **PASS** (`1,91s`).
  - Review (`review-low`): **PASS** (2 ghi chú nhỏ không chặn: 3 dòng `print(..., flush=True)` ngoài `LOG_LOCK` ở `app.py:1295,1649,1699`; `flagText()` gọi lại `trim().toUpperCase()`).
  - 0 byte UTF-8 BOM trên mọi tệp sửa/mới; `chrome-extension-may-bay/` và `preview-aircraft/` nguyên vẹn; không có token/secret trong diff.
- **Đã xác minh thật trên Chrome `Profile 1` (`2.6.4`) + server `8770` (`PID 27040`, `--no-crawl-schedule`) lúc `18:49 21/12/2026`**:
  - Đã chép đủ 11/11 tệp `chrome-extension-tau` **`2.6.4`** sang `C:\Users\viet cong\Downloads\chrome-extension-tau (6)\chrome-extension-tau` và người dùng đã bấm **Tải lại** trên Chrome.
  - Gọi `POST /api/crawl/now {"limit":4}` → tầng 1 `ow-2026-12-21-184906-200` (`OK 0 | Cũ hơn 6h 1 | Không có 3 | Lỗi 0`) → tầng 2 `job #107` (`run-2026-12-21-184917-452`): **4/4 OK, 0 lỗi trong 11 giây (`18:49:06` → `18:49:17`)**.
  - Log `[Tang 1]` và log HTTP tách dòng sạch. Cả 4 tàu đều `last_fetch_failed: False`, `latest_attempt_status: ok`, đọc đủ trường bảng tàu công khai (`P1 LUOI 82`: `VN`, `6.0 kn`, `334°`; `RAP GHE 38`: `VN`, `4.4 kn`, `166°`; `THUAN TRUNG 16`: `VN`, `XVNT4`, `Underway`, `5.1 kn`, `352°`, đích `Van Phong`; `VINASHINE 666`: `VN`, `XVXS2`, `Underway Using Engine`, `5.4 kn`, `161°`, mớn `4.7 m`, `ais_type: 70` từ tầng 1).
  - Đã sửa bổ sung `log_line()` tránh `UnicodeEncodeError` khi console Windows không phải UTF-8.
  - **Tìm tàu & Thêm tàu 2 tầng (tối `21/12/2026`, `~19:33`)**:
    - `openwaters.py`: thêm `Client.search()` & `search_vessels()` (`?mmsi=` hoặc `?q=` URL-encoded, không bao giờ gộp `mmsi`+`q`, không gửi `imo`, slot chờ nhanh `max_wait=0.5s`, trả `reason`: `empty`/`stale`/`timeout`/`rate_limited`/`blocked`/`error`).
    - `app.py`: `POST /api/jobs/lookup` (`Handler.jobs_lookup`) và `POST /api/import` / `POST /api/them-tau` (`Handler.handle_import` + `add_import`) đều gọi tầng 1 Open Waters **ngoài khóa SQLite** trước; trúng dữ liệu mới (≤ 6h) thì lưu `status='done'` (lookup) / `ow-import-...` (crawl vị trí) và **không đánh thức Chrome**; thiếu/cũ/lỗi/`429`/chọn tay `tier="marinetraffic"` mới chuyển tầng 2 MarineTraffic (`notify_jobs_changed()` chỉ bắn khi `tier2_jobs > 0`). Cho phép seed ứng viên Open Waters có `shipid=None` qua `preview_job_id`. `describe_job()` thêm `lookup_source`.
    - `ui.html` & `dashboard.js`: thêm ô tọa độ con trỏ chuột (5 chữ số) ở góc phải dưới (trên `.legend`); đổi nút `#lookup` thành **Tìm tàu** kèm nút dự phòng **Tìm trên MarineTraffic** ở kết quả tầng 1 và panel xem trước; `saveImport()` chỉ `wakeExtension()` khi `tier2_jobs > 0`, tự chuyển sang tab `Yêu cầu` khi `tier2Jobs > 0 || tier1Lookups > 0`.
    - Kiểm thử offline: `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/panel-fields.test.cjs` **80/80 PASS** (`16,20s`), `python -B tests/check_local.py` **PASS** (`36,47s`, gồm `check_two_tier_lookup_and_import()` bao phủ đủ a–g và sửa `check_batch_v2414` giữ ngưỡng `< 1,0s`), `python -B tests/check_api_v1.py` **PASS** (`1,99s`), review `W5-REV` phát hiện `setTab` (đã sửa ngay).
- **Còn mở**:
  - Tiến trình `8770` người dùng đang chạy (`PID 22544`) cần khởi động lại để nạp bản `app.py` / `openwaters.py` mới (và F5 trình duyệt để nạp `dashboard.js` mới); chưa kiểm chứng thật 2 tầng cho tìm tàu / thêm tàu trên `8770` sau khi restart.
  - Chưa đặt `API_KEY` (và `WEBHOOK_URL`/`WEBHOOK_SECRET` nếu dùng) trong `.env`; chưa commit các thay đổi mới; giấy phép thương mại Open Waters chưa chốt.

## Đồng bộ mã tàu và máy bay lên GitHub — 21/12/2026

- Cùng dùng nhánh `main` của `vietc3k49-design/trade-tracking`. Repo ở chế độ công khai tại thời điểm đồng bộ. Phạm vi gồm tiện ích tàu `2.5.3`, tiện ích máy bay `1.4.1`, dashboard và server máy bay ở `preview-aircraft/`, cùng mã kiểm thử.
- Giữ `trade-tracking-feature.bundle` ở máy local vì các commit trong bundle đã có trên `main`. Cấu hình và dữ liệu chạy local tiếp tục nằm ngoài Git.
- Kiểm thử trước khi push: Node **71/71**, tích hợp tàu bằng HTTP và SQLite tạm **PASS**, tích hợp máy bay **19/19** với `python -X utf8 -B tests/check_aircraft_fallback.py -v` để ghi log tiếng Việt trên Windows. Việc xác minh các phiên bản trên Chrome thật vẫn theo các ghi chú bên dưới.

## Bản vá chống gán nhầm hạ cánh & mở tab mới sạch FR24 (`v1.4.1`) — sáng 21/12/2026

- **Phát hiện sau 6,5 giờ chạy xuyên đêm (`02:13`–`08:45`)**:
  - `adsb.fi` (15s) chạy ổn định `1.559` lượt, `0` lỗi; `adsb.lol` chạy `51` sự kiện hạ cánh đúng 1 lần, tự nhận diện sân bay (`HAN`, `DAD`, `FUK`, `SGN`, `ICN`).
  - Nhưng ở nhánh FR24 (`267` POST), `background.js` có lỗi thật: ở Attempt 2 khi `findLiveLink()` đã tìm thấy link live nhưng panel không đọc được tọa độ (do Chrome bị che/tắt màn hình), code không kiểm tra `noLiveLink === true` mà vẫn trả `status: "landed"` của chuyến cũ; đồng thời server trước đó chỉ chặn `recent-cruise` trong `8 phút` và vẫn nhận gói `landed` trống (`destination=None`, `hist_callsign=None`), khiến 7 máy bay đang bay qua vùng mù bị gán nhầm `landed` giữa trời/biển.
- **Bản sửa `v1.4.1`**:
  - `chrome-extension-may-bay/` (`v1.4.1`): `tryNavigateAndPoll` theo dõi `foundLiveLink` và `noLiveLink`; `crawlOne()` Attempt 2 chỉ trả `status: "landed"` khi `res2.noLiveLink === true && !res2.foundLiveLink` (tuyệt đối không báo hạ cánh nếu đã thấy link chuyến live). `openOrNavigate()` luôn mở tab mới sạch trong cửa sổ worker (kèm guard timeout chống rò rỉ) và đóng ngay tab cũ (cả khi nhảy sang link live), tránh lớp che/timeout 5 phút của FR24.
  - `preview-aircraft/server.py`: nâng ngưỡng `HIGH_CRUISE_LANDING_MIN_AGE = 1200s` (20 phút cho `>= 15.000 ft`), `MID_AIRBORNE_LANDING_MIN_AGE = 300s` (5 phút cho `>= 5.000 ft` hoặc `>= 250 kt`), mở rộng `callsign-mismatch` lên `3600s`, và thêm guard `unverified-cruise-landed` (`UNVERIFIED_CRUISE_LANDING_MIN_AGE = 3600s`) từ chối gói `landed` thiếu cả `destination` lẫn `hist_callsign` khi máy bay đang bay hành trình cao.
- **Đã xác minh**: `python -m py_compile` & `node --check` (4 file JS) **PASS**, `node --test tests/fr24-parser.test.cjs` (**13/13**), `python -B tests/check_aircraft_fallback.py -v` (**19/19**), `node --test tests/cycle.test.cjs tests/marker.test.cjs` (**52/52**), `python -B tests/check_local.py` (**PASS**), review `review-low`: **PASS**.
- **Còn mở**: Người dùng bấm **Tải lại** tiện ích `C:\trade-tracking\chrome-extension-may-bay` trên `chrome://extensions` để Chrome chính nạp bản **`1.4.1`** và kiểm chứng thu tọa độ live FR24 thật khi máy bay đang bay ra vùng mù.

## Pipeline vòng đời 3 tầng `adsb.fi` (15s) → FR24 (30s, chỉ đang bay mất sóng) → `adsb.lol` (đọc 1 lần khi hạ cánh) (`v1.4.0`) — rạng sáng 21/12/2026

- **Kiến trúc vòng đời đã chốt & triển khai**:
  1. **Tầng 1 — `adsb.fi` (chính, `ADSB_FI_INTERVAL = 15s`, `FRESH_POSITION_AGE = 30s`)**: luôn ưu tiên tuyệt đối. Live `adsb.fi` không bao giờ bị FR24 ghi đè (`adsb-fi-live`), giành lại quyền từ FR24 trong ngưỡng lệch đồng hồ `ADSB_FI_OVERRIDE_SKEW = 60s` (chỉ khi `is_adsb_fi_live`, bản cũ >30s vẫn không đè FR24 live), và tự động xóa sạch mọi cờ `landed` / `landing_trace_fetched` khi máy bay cất cánh/bắt lại sóng. Khi máy bay `ground=True` mất sóng `adsb.fi` quá `ADSB_FI_GROUND_LANDING_AGE = 60s`, `_mark_grounded_landings_locked()` tự chốt `flight_status="landed"` và xếp đọc `adsb.lol` 1 lần.
  2. **Tầng 2 — `Flightradar24` (`chrome-extension-may-bay` `v1.4.0`, 30s/lần, CHỈ máy bay ĐANG BAY mất sóng `adsb.fi`)**:
     - `GET /api/aircraft/missing` bỏ hoàn toàn `landed_check`, chỉ trả máy bay đang bay (`flight_status != "landed"`, `ground is False` hoặc `inferred_airborne`) đã mất sóng `adsb.fi`/live. Máy bay đã hạ cánh, đậu mặt đất hoặc chưa cất cánh không bao giờ gọi FR24.
     - Chống gán nhầm chuyến cũ: `fr24-parser.js` nhận diện dòng `ESTIMATED` là đang bay (không trượt xuống dòng `LANDED` cũ phía dưới) và có `flightsConflict()` chuẩn hóa tiền tố ICAO↔IATA (`HVN`↔`VN`, `VJC`↔`VJ`, `BAV`↔`QH`, `VAG`↔`VU`, `PIC`↔`BL`, `SPQ`↔`9G`); `server.py` có thêm lớp chặn vật lý `recent-cruise` (≥15.000 ft trong 8 phút / ≥5.000 ft hoặc ≥250 kt trong 3 phút) và `callsign-mismatch` trong 30 phút.
     - Khi `/api/aircraft/missing` rỗng, extension đứng chờ sạch (0 tab mở, 0 request FR24) và hiện trạng thái chờ `idle_note` trên popup.
  3. **Tầng 3 — `adsb.lol` (đọc ĐÚNG 1 LẦN khi hạ cánh via `https://api.adsb.lol/1/trace/full/<icao>`)**:
     - Bỏ poll định kỳ 4 phút / 6 tiếng. `fetch_landing_trace_once()` chỉ chạy tối đa 1 lần cho mỗi lần hạ cánh, lưu cờ bền vững `landing_trace_fetched = True` qua restart (chỉ thử lại khi gặp HTTP 429/503; timeout bị chặn theo thời gian còn lại trước nhịp `adsb.fi` 15s; `ADSB_LOL_LANDING_GAP = 3.0s` khi xử lý backlog).
     - Tích hợp bảng `AIRPORTS` (22 sân bay dân dụng VN + 59 sân bay quốc tế) + `nearest_airport(..., max_km=30.0)`: tự nhận diện `landing_airport`, `landing_place` (vd `Tân Sơn Nhất (SGN)`), đặt `ground=True`, `altitude_ft=0`, `speed_kt=0`, lưu `landed_at_epoch` (mốc tính tuổi thời gian hạ cánh) và giữ vệt bay thật. Khi `adsb.lol` trả 404 (`used_trace=False`) mà có `destination` hợp lệ từ FR24 cách >35 km, ưu tiên neo về tọa độ sân bay đích (`position_kind="airport"`, không chèn điểm giả vào `trail`).
- **Giao diện (`preview-aircraft/dashboard.js`, `style.css`, `index.html`)**:
  - Danh sách đội bay hiện rõ địa điểm đỗ + tuổi thời gian (`Đỗ SGN · 6 giờ trước`, `Đỗ HAN · 2 giờ trước`) và badge nguồn (`adsb.fi`, `FR24 live`, `adsb.lol`, `Sân bay`, `FR24`).
  - Thẻ chi tiết hiện `Mặt đất` + `0 kt` (không còn tốc độ bay cũ), `Địa điểm đỗ`, `Thời gian hạ cánh` kèm tuổi thời gian, `Nguồn vị trí: adsb.lol (đọc 1 lần khi hạ cánh)` / `adsb.fi (chính · 15s)` / `Flightradar24 (dự phòng · 30s)`; không dead-reckon máy bay đã hạ cánh, vẫn nội suy mượt máy bay đang bay; toàn bộ DOM dùng `textContent`.
- **Kết quả kiểm thử tự động / mô phỏng (độc lập, loopback tạm, không gọi mạng ngoài)**:
  - `python -m py_compile preview-aircraft/server.py` & `node --check` 4 file JS: **PASS**.
  - `node --test tests/fr24-parser.test.cjs`: **13/13 pass** (gồm `flightsConflict` ICAO↔IATA và dòng `Estimated` không trượt xuống `Landed`).
  - `python -B tests/check_aircraft_fallback.py -v`: **17/17 pass** (phủ đủ 3 tầng, nhịp 15s, đọc `adsb.lol` đúng 1 lần qua restart, cất cánh reset vòng đời, tự chốt `ground=True` sau 60s, fallback sân bay khi 404 không làm bẩn `trail`, 429 retry, `recent-cruise`, `callsign-mismatch`, ưu tiên `destination` khi `used_trace=False`, 400/403).
  - `node --test tests/cycle.test.cjs tests/marker.test.cjs`: **52/52 pass**; `python -B tests/check_local.py`: **PASS** (hệ thống tàu `:8770` không bị ảnh hưởng).
  - Review (`review-med` bắt 3 lỗi biên → sửa xong → `review-low` xác nhận 2 vòng): **PASS**.
- **Kết quả xác minh thực tế trên `:8772` & trình duyệt local (rạng sáng 21/12/2026)**:
  - Server chạy tại `http://127.0.0.1:8772/` với nhịp `adsb.fi` đều 15s (`02:13:01 → 02:13:16 → 02:13:31 → 02:13:46 → 02:14:01 → 02:14:16 → 02:14:31`).
  - Đọc 1 lần `adsb.lol` kéo thành công tọa độ đỗ thực tế cho 10 chiếc (điển hình `VN-A396/HVN257` từ giữa biển về đầu đường băng **Tân Sơn Nhất `SGN` `10.83577, 106.69197` lúc `20:10:54 20/12/26`**, cùng `VN-A279`, `VN-A286`, `VN-A912`, `VN-A282`, `VN-A324`, `VN-A397` tại **Nội Bài `HAN`**, `VN-A363`, `VN-A202` tại **Tân Sơn Nhất `SGN`**), cộng thêm `VN-A601` tại `DAD`, `VN-A552` tại `ICN`, `VN-A329` tại `KHH` (12/17 chiếc hạ cánh có tên sân bay đỗ, 17/17 `landing_trace_fetched=True`). Sau khi xong lượt 1 lần và sau khi restart server, `adsb.lol` phát **0 request lặp lại**.
  - Quan sát trực tiếp vòng đời thật: `VN-A332 (HVN643)` khi vào lại vùng phủ `adsb.fi` ở Cebu (`175 ft`, `10.2957, 123.9676`) tự động xóa cờ `landed` cũ và chuyển về `live / adsb.fi`; lớp bảo vệ `recent-cruise` chặn trực tiếp các POST `landed` cũ từ tiện ích `v1.3.0` chưa tải lại trên Chrome chính (`HVN356` / `VN616`).
  - Kiểm tra thực tế bằng trình duyệt local (`http://127.0.0.1:8772/`): 0 lỗi JS console, 0 lỗi HTTP local, xác minh trực quan ảnh chụp `HVN257 · VN-A396` đỗ tại Tân Sơn Nhất (`Mặt đất`, `0 kt`, `adsb.lol (đọc 1 lần khi hạ cánh)`, vệt bay dẫn thẳng về sân bay), `VN-A286` đỗ Nội Bài, và `VN-A201 (VJC895)` đang bay live mượt theo `adsb.fi` 15s.
- **Còn mở (1 thao tác phía người dùng trên Chrome chính)**:
  - Người dùng bấm **Tải lại** tiện ích `C:\trade-tracking\chrome-extension-may-bay` trên `chrome://extensions` để nâng từ `v1.3.0` lên **`v1.4.0`** (nhận đủ `TreeWalker`, chống `Estimated`/`flightsConflict`, và chế độ chờ sạch khi không có máy bay đang bay mất sóng).

## Kiến trúc ưu tiên 3 tầng `adsb.fi` > FR24 bay live > FR24 lịch sử hạ cánh (`v1.3.0`) — rạng sáng 21/12/2026

- **Quy tắc 3 tầng đã chốt và triển khai chuẩn**:
  1. **`adsb.fi` là nguồn chính đáng tin nhất**: khi `is_adsb_fi_live(pos, now)` đúng (đang bay hoặc mặt đất), `adsb.fi` luôn thắng tuyệt đối — FR24 (`ok` hay `landed`) bị từ chối với lý do `adsb-fi-live`. Khi `adsb.fi` bắt lại máy bay, `_save_locked` cho phép ghi đè nguồn khác trong độ lệch đồng hồ `ADSB_FI_OVERRIDE_SKEW = 60s` (nhưng chỉ khi bản ghi `adsb.fi` thật sự còn `is_adsb_fi_live`, không cho bản ghi `adsb.fi` cũ 30–60s đè FR24 live!) và tự xóa trạng thái `landed` cũ.
  2. **Đang bay ngoài vùng phủ `adsb.fi`** (`reason: "airborne_missing"`): đứng đầu `GET /api/aircraft/missing` (sắp xếp mới mất dấu nhất trước), tiện ích `v1.3.0` ưu tiên poll 30s (tìm kép `callsign` + `registration`, tự chuyển `landed` nếu bảng lịch sử báo đã hạ cánh).
  3. **Đã hạ cánh / trên mặt đất mà `adsb.fi` không đọc được** (`reason: "landed_check"`): nối sau `airborne_missing` (tối đa 3 chiếc/lượt, cooldown 10 phút `_fr24_checked_at` lưu bền vững trong `positions.local.json`), tiện ích mở thẳng trang HTML `/data/aircraft/<reg>` (hỗ trợ cả định dạng badge `HAN VVNB`, bỏ qua dòng `Scheduled`), lưu `flight_status="landed"`, `origin`, `destination`, `landed_at`, `landing_source="Flightradar24"`; nếu máy bay vừa cất cánh lại (`LIVE`) thì tự nâng lên đọc tọa độ live.
- **UI & chẩn đoán**:
  - `preview-aircraft/dashboard.js` + `style.css`: gắn nhãn nguồn gọn (`adsb.fi`, `FR24 live`, `FR24`) ngay trong danh sách tàu bay; bảng chi tiết ghi rõ `adsb.fi (chính)` vs `Flightradar24 (dự phòng)` + `Nguồn hạ cánh: Flightradar24`, chỉ hiện `Đang bay` khi `status === "live"`.
  - `chrome-extension-may-bay/background.js` + `popup.js` (`v1.3.0`): phát hiện cửa sổ Chrome bị che (`len < 300`, `Unlock 60+ premium`) và hiện cảnh báo rõ `occluded_hint` trên popup (đọc lịch sử hạ cánh HTML vẫn chạy bình thường ngay cả khi Chrome bị che sau Edge).
- **Kết quả xác minh (độc lập + loopback tạm + live `:8772`)**:
  - `python -m py_compile preview-aircraft/server.py` & `node --check` 4 file JS: **PASS**.
  - `node --test tests/fr24-parser.test.cjs`: **10/10 pass**.
  - `python -B tests/check_aircraft_fallback.py -v`: **11/11 pass** (phủ đủ 3 tầng ưu tiên, lệch đồng hồ 60s, không cho `adsb.fi` cũ 45s đè FR24 live, bền vững `_fr24_checked_at` qua restart, 400/403).
  - `node --test tests/cycle.test.cjs tests/marker.test.cjs`: **52/52 pass**; `python -B tests/check_local.py`: **PASS**.
  - Review (`review-med` bắt 3 lỗi biên -> sửa -> `review-low` xác nhận lại): **PASS**.
  - Server `:8772` đã chạy lại với hàng đợi 2 nhóm `airborne_missing` + `landed_check` hoạt động trực tiếp.
- **Còn mở**: Người dùng tải lại `C:\trade-tracking\chrome-extension-may-bay` (`v1.3.0`) trên Chrome và F5 `http://127.0.0.1:8772/` để kiểm chứng thực tế trên Chrome (nhớ giữ Chrome không bị che kín hoàn toàn nếu muốn FR24 dựng bản đồ live).

## Cập nhật fallback Flightradar24 v1.2.4 (trạng thái hạ cánh) — rạng sáng 21/12/2026

- **Kiểm chứng thực tế trên Chrome thật**:
  - `v1.2.1` đã thu được thật **`3/3` vị trí từ Flightradar24** lúc `00:43:12` (`VN-A332/HVN643` `19.04832, 117.76701` `505 kt`, `VN-A552/VJC978` `30.11233, 125.04218` `549 kt`, `VN-A289/VAG656` `26.619, 104.43245` `419 kt`).
  - Phát hiện bug sau đó: `altitude_ft=None` làm `ground=None` khiến `missing_aircraft()` tự loại 3 chiếc đó khỏi vòng 30s; đã sửa suy luận `ground=False` khi `speed_kt >= 60`.
  - Log `v1.2.2`/`v1.2.3` cho thấy trên trang bản đồ FR24 (kể cả cửa sổ popup `focused: false`), `document.body.innerText` chỉ trả `176–235` ký tự (`"LOG IN on Unlock 60+ premium features..."`), nên chưa đọc được lặp lại tọa độ map live ổn định.
- **Bản `v1.2.4` — đọc lịch sử hạ cánh từ `/data/aircraft/<đăng-ký>`**:
  - `fr24-parser.js`: thêm `parseAircraftHistory(text)` tách `flight_status` (`live`/`landed`/`unknown`), `origin`, `destination`, `landed_at`, `callsign`.
  - `background.js` (`v1.2.4`): khi không thấy link live trên `/data/aircraft/<reg>`, gửi `status: "landed"` kèm chặng/giờ hạ cánh về `POST /api/aircraft/fallback`; không spam tải file JSON; giữ `MAX_PARALLEL=1`, worker popup `focused: false`, cooldown 5 phút cho `khong thay chuyen live`.
  - `preview-aircraft/server.py`: chấp nhận `status: "landed"` (không bịa `lat`/`lon`, giữ nguyên vệt cũ, không ghi đè tàu `live`), lưu `flight_status`, `origin`, `destination`, `landed_at`, đặt `ground=True` để ngừng poll 30s vô ích; thêm `last_ignored_reasons` vào `live_sources["Flightradar24"]`.
  - `preview-aircraft/dashboard.js`: hiển thị **`Đã hạ cánh · <Sân bay>`** (appearance `ground`), bổ sung dòng `Trạng thái bay`, `Chặng gần nhất`, `Giờ hạ cánh` trong panel chi tiết.
- **Đã xác minh**: `node --test tests/fr24-parser.test.cjs` (**9/9**), `python -B tests/check_aircraft_fallback.py` (**6/6**), `node --test tests/cycle.test.cjs tests/marker.test.cjs` (**52/52**), `python -B tests/check_local.py` (**PASS**), review (`review-low`): **PASS**. Server `127.0.0.1:8772` đã khởi động lại (`adsb.fi` 5/20 live).
- **Còn mở**: Người dùng tải lại `C:\trade-tracking\chrome-extension-may-bay` (`1.2.4`) trên Chrome và xác nhận kết quả thật của `status: "landed"` trên `VN-A363` / `VN-A601` / `VJC129`.

## Tích hợp fallback Flightradar24 (extension v1.1.0) vào cổng 8772 — rạng sáng 21/12/2026

- **Quyết định mới (cập nhật so với quyết định 23:29 ngày 20/12)**: Theo yêu cầu người dùng, bật tầng 2 fallback
  trên demo cổng `8772` dùng tiện ích [chrome-extension-may-bay/](chrome-extension-may-bay/) (`v1.1.0`, chu kỳ 30 giây)
  để bù các máy bay mất dấu từ tầng 1 `adsb.fi` / `adsb.lol`. Giữ nguyên giới hạn: không đăng nhập, không vượt
  Cloudflare/CAPTCHA, dừng ngay khi gặp `BLOCK_MARKERS`, chỉ đọc panel công khai trên Chrome thật.
- **Server `preview-aircraft/server.py`**:
  - Thêm `GET /api/aircraft/missing` (trả các tàu bay trong `FLEET` có `status != "live"`).
  - Thêm `POST /api/aircraft/fallback` (loopback-only, giới hạn 512 KB, khóa `threading.Lock` bảo vệ `self.saved`,
    `self.snapshot`, `STATE_FILE`), lưu `position_source="Flightradar24"`, `position_kind="live"`, không ghi đè vị trí
    mới hơn (`position_at > incoming_ts`), cập nhật `live_sources["Flightradar24"]` và publish lại snapshot ngay.
- **Tiện ích `chrome-extension-may-bay/` (`v1.1.0`)**:
  - Đổi `DEFAULT_SERVER` từ `http://127.0.0.1:8770` sang `http://127.0.0.1:8772`, thêm `http://localhost/*` vào
    `host_permissions`.
  - Sửa MV3 state hydration (`ensureStateLoaded()`), khóa `polling` trong `pollMissing()`, chống rò rỉ tab khi
    `tabs.create` timeout, sửa race condition `waitTabLoaded`, kiểm tra `blocked` ở cả lần đọc thứ 2, hỗ trợ
    `icao_hex`-only và mở rộng `findLiveLink`.
  - Siết regex `callsign`/`registration` trong `fr24-parser.js` (loại `DEC2026`/`UTC07`, hỗ trợ đăng ký không gạch nối
    như `N123AB`, tránh bắt `GPS ALTITUDE` thay cho barometric altitude).
  - Sửa `popup.js` (`document.activeElement?.id`, cờ `settingsDirty` để refresh 2s không ghi đè checkbox chưa lưu).
- **Đã xác minh**:
  - `node --test tests/fr24-parser.test.cjs`: 6/6 pass.
  - `python -B tests/check_aircraft_fallback.py`: 5/5 pass (loopback tạm & `STATE_FILE` tạm).
  - `node --test tests/cycle.test.cjs tests/marker.test.cjs`: 52/52 pass.
  - `python -B tests/check_local.py`: pass.
  - Review (`review-low`): `PASS`.
  - Đã khởi động lại server `127.0.0.1:8772` (PID cũ `31968` đã dừng): `adsb.fi` nhận 4/20 live,
    `/health` trả `ok`, `/api/aircraft/missing` trả 16 chiếc (`fresh_seconds=30`), `POST /api/aircraft/fallback`
    (mảng rỗng) trả `200 {"ok":true,...}`.
- **Còn mở**:
  - Người dùng cần nạp/tải lại `C:\trade-tracking\chrome-extension-may-bay` trong Chrome (`chrome://extensions`),
    bấm thử `Kiểm tra 1 chiếc` / chạy thật để xác nhận luồng Chrome thật -> `POST /api/aircraft/fallback`.
  - Ghi chú nhỏ từ review: `missing_aircraft()` đọc `status` từ `self.snapshot` thay vì tính lại `is_live(pos, now)`
    giữa 2 tick 30s; `popup.js` phân loại ô test không gạch nối và không phải 6-hex thành `callsign` thay vì
    nhận diện dạng đăng ký như `N123AB`.

## Gộp bundle nhánh `feature/vessel-type-groups` vào `C:\trade-tracking` — tối 20/12/2026

- Người dùng đặt `trade-tracking-feature.bundle` (từ bản sao khác, ví dụ `H:\trade-tracking`). `main` local được
  fast-forward lên `819907e` (3 commit: 4 nhóm loại tàu v2.5.0, sửa nhãn/nhóm khi nhập + lịch 60 phút v2.5.1,
  cột group/label trong CSV). Lịch thu tàu là **60 phút** (`CRAWL_INTERVAL_SECONDS = 60 * 60`), lệnh chạy server không đổi.
- Bản 2.4.17 chưa commit ở máy này (tải bản đồ 25 giây, đọc dấu tàu 15 giây) được cất vào `git stash`
  ("local v2.4.17 map timeout ..."). Theo lựa chọn người dùng, chỉ mang phần đọc dấu tàu sang:
  tiện ích **2.5.2** thêm `MAP_MARKER_TIMEOUT_MS = 15000` cho `stablePosition`; tải trang giữ `LOAD_TIMEOUT_MS = 30000`
  của nhánh, `MAX_PARALLEL = 3`. Đã kiểm tra: Node 63/63, `python -B tests/check_local.py` đạt.
- Tối 20/12/2026, người dùng chạy server `C:\trade-tracking` trên cổng 8770. API `/health` trả `ok`; lượt
  định kỳ #93 được xếp lúc khởi động 20:32:02 và hoàn tất với `run-2026-12-20-203624-42` trên tiện ích cũ.
  Lịch server là 60 phút. Chữ 15 phút trong popup cũ của tiện ích 2.4.17 là nội dung cố định.
- Lúc ~20:36, đã chép tiện ích **2.5.2** vào `C:\Users\viet cong\Downloads\chrome-extension-tau (6)\chrome-extension-tau`,
  đường dẫn đã đối chiếu với cấu hình Chrome `Profile 1`. Mã băm 9/9 tệp chạy khớp nguồn.
  Còn mở: người dùng sẽ bấm **Tải lại**; chưa xác minh Chrome đã nạp và chạy bản 2.5.2, chưa commit bản này.
- Lúc ~20:41 ngày 20/12/2026, theo yêu cầu người dùng, tiện ích **2.5.3** bỏ ô và nút lưu token server local
  khỏi popup. Tiện ích vẫn gửi token đã lưu từ bản trước nếu có; phần cấu hình GitHub của Muse vẫn hoạt động.
  Đã chép vào cùng thư mục cài và đối chiếu 9/9 tệp. Kiểm thử popup mô phỏng, 63/63 bài Node và
  `python -B tests/check_local.py` đều đạt.
  Người dùng tự bấm **Tải lại**. Tại lúc kiểm tra API cổng 8770, không có lượt đang chạy.

## Demo riêng cổng 8772 — 21:11 ngày 20/12/2026

- Đã thay hai tệp sao chép trong `preview-aircraft/` bằng giao diện máy bay và thêm `server.py`, `style.css`.
  Chạy bằng `python -X utf8 -B -u preview-aircraft/server.py` từ gốc dự án. Tiến trình Python trên loopback 8772
  gọi một lượt adsb.fi toàn cầu mỗi 30 giây cho đúng 10 mã mẫu bên dưới. Bản đồ dùng cấu hình Mapbox công khai
  đọc từ 8770, có lớp Esri nếu thiếu cấu hình. Demo chỉ hiển thị máy bay và không ghi vào server hay DB tàu.
- Lưu tọa độ, mốc nhận tín hiệu, trạng thái mặt đất và tối đa 240 điểm vệt gần nhất mỗi chiếc trong
  `preview-aircraft/positions.local.json` (Git bỏ qua). Khi mất dữ liệu mới, giữ vị trí cuối đã lưu; chiếc chưa từng
  có tọa độ hiện `Chưa có dữ liệu`. Demo dùng adsb.fi và giãn chu kỳ theo `Retry-After` khi máy chủ yêu cầu.
- Đã xác minh HTTP 200 cho trang, JS, CSS, `/health`, API đúng 10 chiếc và hai lượt adsb.fi thành công cách nhau
  30,007 giây, mỗi lượt có 4/10 vị trí. Kiểm thử mô phỏng đạt với vệt bay, chọn tàu bay, lưu vị trí qua khởi động
  lại và giữ điểm khi mất dữ liệu. Người dùng tự mở giao diện; chưa xem trong trình duyệt theo yêu cầu.
  Server 8770 vẫn cùng tiến trình và `/health` trả `ok`.
- Đã triển khai trên 8772 tối 20/12/2026: dấu máy bay nhìn từ trên xoay theo Bắc bản đồ, ưu tiên `true_heading`
  đủ mới, dùng `track` làm hướng di chuyển khi thiếu hướng mũi. Dùng `track` và `speed_kt` để ước tính vị trí khi
  đang bay tối đa 30 giây từ mốc ghi tọa độ. Hết hạn dùng tọa độ đã đo, vệt bay chỉ nối điểm thật. Đã kiểm tra
  mô phỏng `359° → 1°`, thiếu hướng, vượt đường đổi ngày và hết thời gian ước tính. API thật đã thấy VN-A200 có
  `track` 257,79° và 411,3 kt. Demo chạy một tiến trình, khóa cổng riêng trên Windows, chu kỳ đo 29,993 giây.
- Theo yêu cầu tiếp theo, đã thêm vĩ độ và kinh độ tại con trỏ ở góc dưới bên phải riêng 8772, hiển thị 5 chữ số
  thập phân. Mô phỏng xác minh cập nhật bằng sự kiện bản đồ, chuẩn hóa kinh độ và làm trống khi chuột rời bản đồ.
  Người dùng tự tải lại trang để kiểm tra trực quan. Cổng chính 8770 giữ cùng tiến trình và trả `ok`.
- Sau đó đã chuyển riêng giao diện 8772 sang bố cục bản đồ toàn màn hình với danh sách nổi. Rê lên dấu hoặc dòng
  máy bay hiện thẻ thông tin, nhãn chuyến trên dấu và làm nổi vệt đã ghi. Bấm dấu hoặc dòng để ghim. Dấu đang
  bay màu vàng, dấu trên mặt đất màu xanh, dấu có vị trí cuối trên không màu xám nhạt bán trong suốt. Vệt đo có
  lớp mờ cho các máy bay đã có điểm và lớp nổi khi xem. Kiểm thử mô phỏng đạt với rê, ghim, màu, vệt, tọa độ con
  trỏ. Tài nguyên mới trả HTTP 200 từ 8772. Khi kiểm tra API, có 4/10 máy bay đã tích lũy ít nhất 2 điểm.
- Lúc 21:44–21:46 ngày 20/12/2026, thử riêng adsb.lol theo yêu cầu. API trực tiếp `/v2/hex/` trả 0/5 vị trí
  cho các chiếc chưa có tọa độ trong demo. API lịch sử công khai `/1/trace/full/{icao_hex}` trả HTTP 200 và
  vệt JSON nén gzip cho cả 5 chiếc. Tính giờ điểm cuối bằng `timestamp` cộng số giây của điểm. Giờ Việt Nam:
  VN-A201 19:57:48, VN-A279 20:36:41, VN-A286 20:58:54, VN-A396 18:45:07, VN-A886 17:57:29.
  Cả 5 điểm cuối có độ cao trên không. Một lượt cho VN-A886 bị 429 rồi trả 200 sau khi chờ.
  Endpoint vệt tính vào hạn mức nguồn và khác kho tệp theo ngày. Mới thử độc lập, chưa tích hợp vào demo.
  [Lược đồ công khai adsb.lol](https://api.adsb.lol/api/openapi.json).
- Lúc 21:52–21:54 cùng ngày, đã tích hợp và chạy trên 8772. Mỗi lượt adsb.fi 30 giây vẫn tra đủ 10 mã.
  Nếu thiếu mẫu mới, tra vệt adsb.lol tối đa một chiếc mỗi lượt, ưu tiên chiếc chưa từng có tọa độ, cách ít
  nhất một giờ mỗi mã qua các lần khởi động và theo `Retry-After` của nguồn. Chỉ thay bằng tọa độ mới hơn.
  Vệt lịch sử được lưu cùng nguồn, thời gian và tối đa 240 điểm. Giao diện hiện `Lần cuối thấy`, ghi nguồn
  `Lịch sử adsb.lol` trong thẻ và không chạy nội suy điểm lịch sử. Đã xác minh API thật có tọa độ cho 10/10,
  phục hồi và ghi đĩa đủ 5/5 chiếc thiếu dữ liệu. Mô phỏng UI đạt, Node 52/52, `tests/check_local.py` đạt.
  Cổng chính 8770 vẫn trả `ok`. Người dùng tự tải lại trang để xem.
- Lúc 22:06–22:12, đã trao đổi trong side chat mới của Muse, đo chéo và mở rộng 8772 lên 20 chiếc dân dụng Việt Nam.
  Thêm 10 mã quan sát từ dữ liệu công khai: `88823a`, `8880ac`, `88821b`, `888187`, `888061`, `888217`,
  `8881ba`, `88808b`, `8880a5`, `888226`. Tra toàn cầu bằng ICAO; trong phép đo lúc 22:07, adsb.fi có 9/20
  điểm tuổi dưới 30 giây, hợp với adsb.lol thành 10/20 nhờ thêm VN-A200. OpenSky API mẫu 6 mã trả 0 và điều
  khoản yêu cầu thỏa thuận bằng văn bản cho tích hợp tự động, nên demo không tích hợp OpenSky.
- Bản hiện hành gọi adsb.fi mỗi 30 giây và dùng `/v2/hex/` adsb.lol cho các mã thiếu điểm mới, tối đa một lô
  mỗi 4 phút; `/1/trace/full/` tối đa một lượt mỗi mã trong 6 giờ, ưu tiên mã chưa có tọa độ. Hai loại cộng
  tối đa 440 lượt/ngày cho 20 chiếc. Ghi mốc trước khi gọi, dùng chung `Retry-After` cho adsb.lol và lưu
  qua khởi động lại. Chỉ vị trí đo trực tiếp đủ mới mới hiện đang bay, vệt lịch sử luôn là `Lần cuối thấy`.
- Xác minh 22:12:09 API 8772 có tọa độ đã ghi đĩa đủ 20/20, 7 vị trí mới và 13 vị trí cuối, chu kỳ 30 giây.
  Test cô lập giả lập nguồn chính lỗi dùng API adsb.lol thật, trả 4 chiếc có vị trí mới qua HTTP demo tạm.
  Mô phỏng UI, bài kiểm tra hết tuổi điểm và 429, Node 52/52 và `tests/check_local.py` đều đạt. 8770 vẫn `ok`.

### Thử FlyItalyADSB trên 8772 — 23:06 ngày 20/12/2026

- Đọc `FLYITALYADSB_API_KEY` từ `preview-aircraft/.env` (ngoài Git, HTTP trả 404). Người dùng đã điền key và
  thử API thật trả HTTP 200: FlyItalyADSB có 4/20 vị trí mới, adsb.fi có 6/20, hợp hai nguồn vẫn 6/20 trong lượt đo đó.
- Một request FlyItalyADSB tra toàn cầu đủ 20 mã ICAO mỗi 15 giây, tối đa 178.560 lượt trong tháng 31 ngày cho demo.
  adsb.fi tra bù tối đa một lượt mỗi 30 giây khi còn mã thiếu vị trí mới. adsb.lol giữ lịch dự phòng/lịch sử cũ.
  Chỉ nhận điểm cùng hoặc mới hơn tọa độ đã lưu. Tuổi vị trí mới và giới hạn ước tính vẫn 30 giây.
  Khi FlyItalyADSB yêu cầu chờ qua `Retry-After`, nguồn dự phòng vẫn tiếp tục. Giao diện ghi nguồn FlyItalyADSB và CC BY-SA 4.0.
- Đã chạy demo PID 15276, kiểm tra tài nguyên HTTP 200, API 20/20 có tọa độ và lịch 15 giây trên log thật.
  Mô phỏng kiểm tra batch, 429, lịch dự phòng và ghi đè theo thời gian. Node 52/52 và `tests/check_local.py` đạt.
  Cổng 8770 cùng PID 25416 và `/health` trả `ok`. Người dùng tự mở demo để xem giao diện.

- Lúc 23:09–23:11, kiểm tra vì VN-A396 (`8880a4`) vẫn hiện điểm adsb.lol lúc 18:45:07. Ba API trực tiếp đều
  vắng mã này. FlyItalyADSB `/api/aircraft/v2/hex/` trả điểm lịch sử lúc 18:59:16 ở 36.000 ft. So sánh cùng
  20 mã, endpoint cũ `/v2/icao/` có 3 vị trí mới, endpoint `/hex/` có cùng 3 vị trí mới và 19 tọa độ tổng.
- Đã chuyển request FlyItalyADSB 15 giây hiện có sang `/api/aircraft/v2/hex/`, nhận vị trí cuối tối đa 48 giờ
  và gắn nhãn lịch sử với điểm cũ hơn 90 giây. Ngưỡng hiển thị mới vẫn 30 giây. Giữ tọa độ mới hơn có sẵn
  và bỏ bản sao của cùng điểm lịch sử lệch dưới 1 giây. Kiểm thử mô phỏng đạt. API thật PID 28792 đã hiện
  VN-A396 lúc 18:59:16 (`last_seen`, nguồn `FlyItalyADSB`), VN-A286 đang nhận qua adsb.fi và 20/20 chiếc có
  tọa độ tại thời điểm đo. Cổng 8770 giữ cùng tiến trình và `/health` trả `ok`.
  [Tài liệu tra vị trí cuối FlyItalyADSB](https://flyitalyadsb.com/data/api/docs/adsbx-v2/).

### Ngắt FlyItalyADSB trên 8772 — 23:29 ngày 20/12/2026

- Người dùng yêu cầu quay về adsb.fi mỗi 30 giây và thử lấy vị trí qua tiện ích giống luồng tàu khi mất dấu.
  Đã bỏ chế độ gọi FlyItalyADSB và đọc key khỏi server demo. Tọa độ đã lưu từ nguồn này được giữ ở trạng thái
  lịch sử và vẫn ghi đúng nguồn trong giao diện. Tệp `.env` cục bộ nằm ngoài Git và không được server sử dụng.
- Đã xem Flightradar24 theo ví dụ tọa độ công khai. Điều khoản 2.3 giới hạn thu thập tự động vào API chính thức,
  vốn yêu cầu đăng ký trả phí, nên demo không thêm tiện ích thu tự động từ website. Luồng miễn phí vẫn xét mã
  thiếu vị trí sau mỗi vòng và dùng adsb.lol trong giới hạn 4 phút/lô trực tiếp, 6 giờ/mã lịch sử.
- Demo khởi động lại trên 8772, API xác nhận nguồn chính adsb.fi, nhịp 30 giây và 20/20 chiếc có tọa độ đã ghi.
  Kiểm thử mô phỏng chỉ tra mã thiếu và giữ điểm cũ đạt. Node 52/52, `python -B tests/check_local.py` đạt.
  Cổng chính 8770 còn PID 25416 và `/health` trả `ok`.
  [Điều khoản Flightradar24](https://www.flightradar24.com/terms-of-service).

## Ghép máy bay với tàu trên cổng 8770 (CHƯA viết mã) — BẢN CHỐT lúc ~18:00 giờ VN ngày 20/12/2026

**Đọc khối này trước; nó thay mọi con số và đề xuất cũ trong phần nhật ký bên dưới.**

- **Mục tiêu:** một bản đồ cổng 8770 hiện cả tàu và máy bay. Tàu 1 giờ một lượt qua tiện ích Chrome (đã đổi
  `CRAWL_INTERVAL_SECONDS = 60 * 60`). Máy bay **30 giây một lượt, cố định**. Phải **miễn phí hoàn toàn**, không khóa trả phí.
- **Phạm vi máy bay:** danh sách cố định ~20 máy bay theo id riêng của người dùng, **không theo vùng**. Lưu và tra bằng
  **mã ICAO hex** (cố định cho từng chiếc); nếu người dùng đưa số đăng ký thì đổi sang hex một lần lúc nhập.
- **Gọi kiểu toàn cầu (yêu cầu người dùng):** tra theo hex trên toàn mạng, không dùng truy vấn theo điểm/bán kính, để theo
  được máy bay ở bất kỳ đâu trên thế giới. Endpoint đã đo, nhận nhiều hex một lượt:
  `https://opendata.adsb.fi/api/v2/hex/a,b,c` · `https://api.adsb.lol/v2/hex/a,b,c` ·
  `https://opensky-network.org/api/states/all?icao24=a&icao24=b`.
- **Truy vết (yêu cầu người dùng):** mỗi máy bay luôn có một trong hai trạng thái trên bản đồ — **đang bay** (vị trí mới
  từ lượt gọi gần nhất) hoặc **lần cuối cùng thấy** (vị trí, giờ, trên không hay mặt đất, đã mất tín hiệu bao lâu).
  API vị trí trực tiếp chỉ trả dữ liệu nguồn vừa nhận được, nên **server phải tự lưu vị trí cuối và vệt bay** từ các lượt
  gọi 30 giây. Vắng bản ghi nghĩa là nguồn chưa có dữ liệu mới ở lượt đó; không suy ra đã đỗ, tắt máy hay tắt phát đáp.
- **Nguồn 3 tầng:** tầng 1 **adsb.fi** (giới hạn 1 lượt/giây, không hạn mức ngày; 30 giây = 2.880 lượt/ngày). Tầng 2
  **adsb.lol** (500 lượt/ngày mỗi IP, đặt lại 07:00 giờ VN, không có hạn mức tuần/tháng) và **OpenSky** ẩn danh (400
  lượt/ngày): chỉ gọi cho máy bay mất dấu **khi đang bay**; lần cuối thấy là trên mặt đất thì coi như đã đỗ, không gọi.
  Đọc số lượt còn lại từ tiêu đề phản hồi, hết hoặc 429 thì chuyển nguồn và giãn chu kỳ. Tầng 3 **Flightradar24 qua tiện
  ích Chrome** (tuyến bay, hãng, nhóm Cargo, trạng thái đỗ) mới là đề xuất, người dùng chưa xác nhận; làm sau phần vị trí.
- **Bắt buộc:** giao diện ghi nguồn adsb.fi kèm liên kết về trang họ. Người dùng chọn adsb.fi sau khi được báo điều khoản
  của họ chỉ cho dùng cá nhân, phi thương mại; chưa trả lời dự án là việc công ty hay cá nhân. Không dùng dữ liệu vệt bay
  nội bộ của `globe.adsb.fi` (ngoài API công khai); chỉ dùng trang đó để tra tay.
- **Server/giao diện dự kiến:** bảng máy bay riêng trong cùng SQLite, API riêng, không đổi hợp đồng JSON/trigger của tàu;
  lớp máy bay riêng trên bản đồ, làm mới nhanh hơn 10 giây của lớp tàu, nội suy dấu theo tốc độ và hướng giữa hai lượt;
  mỗi máy bay ghi rõ nguồn và tuổi vị trí.
- **Đang chặn việc viết mã:** (1) chưa có danh sách 20 máy bay và loại id; (2) tab khác của người dùng đang có thay đổi
  chưa commit trên 12 tệp gồm `app.py`, `dashboard.js`, `ui.html`, tiện ích — chờ người dùng xác nhận đã xong.

### Thử API adsb.fi ở nhịp 30 giây lúc 20:58–20:59 ngày 20/12/2026

- Người dùng nhắc lại nhịp **1 lượt gọi mỗi 30 giây** và yêu cầu thử API trước khi triển khai. Tên `adsb.li`
  không phản hồi trong phép thử HTTPS; dùng `opendata.adsb.fi` theo tài liệu chính thức và thiết kế đã chốt.
- Gọi thật 3 lượt trên máy local, cách nhau đúng 30 giây, cả 3 HTTP 200, độ trễ 688 / 610 / 578 ms. Lượt đầu dùng
  truy vấn vùng để chọn 20 mã mẫu. Hai lượt `/api/v2/icao/<danh sách>` tra toàn cầu cùng 20 mã trong một yêu cầu mỗi
  lượt, lần lượt trả tọa độ cho 20/20 và 18/20. 18/18 máy bay có mặt ở cả hai lượt đổi tọa độ.
- Đây là phép thử ngắn, chưa chạy dài hạn. Đã dừng thử sau 3 lượt; chưa triển khai cổng 8772. Cổng 8770 vẫn trả `ok`.

- **Mẫu 10 máy bay đăng ký Việt Nam, thử lúc 21:04–21:05:** `VN-A200/888224`, `VN-A201/888225`,
  `VN-A279/88820e`, `VN-A286/888220`, `VN-A329/88808f`, `VN-A332/888093`, `VN-A396/8880a4`,
  `VN-A619/88816a`, `VN-A643/888140`, `VN-A886/8880e4`. Cả 3 lượt dùng một yêu cầu toàn cầu
  `/api/v2/icao/<10 mã>` mỗi 30 giây, HTTP 200 trong 594 / 594 / 609 ms. Mỗi lượt đều có vị trí mới cho
  `VN-A200` (gần Nội Bài), `VN-A329` (khu vực eo biển Đài Loan) và `VN-A619` (khu vực Bangkok).
  Bảy chiếc còn lại vắng cả 3 lượt. Bản đồ công khai adsb.fi hiện `VN-A643` (VJC903) lần cuối trên mặt đất
  ở Suvarnabhumi, tốc độ 11 kt, vị trí lúc 20:30:08, khoảng 35 phút trước khi kiểm tra. Đây là mốc nhận dữ liệu,
  không phải mốc tắt động cơ hay tắt phát đáp. Đã đóng tab thử, chưa chạy cổng 8772.

### Nhật ký khảo sát và đo (theo thứ tự thời gian; có chỗ đã bị bản chốt ở trên thay thế)

- Quyết định ban đầu của người dùng: nguồn máy bay là **Flightradar24**; hiển thị chung với tàu trên cổng chính 8770;
  máy bay cập nhật nhanh hơn, tàu giữ **1 giờ một lượt**. Người dùng đã tự chỉnh `app.py:50` thành
  `CRAWL_INTERVAL_SECONDS = 60 * 60` (đã xác nhận trong mã). FR24 không thuộc Kpler và Kpler không có web theo dõi máy bay.
- Đã báo người dùng: điều khoản FR24 cấm thu thập tự động, đường chính thức là API trả phí. Người dùng vẫn chọn FR24.
- Khảo sát thật trên trình duyệt trong ứng dụng (`flightradar24.com/20.92,106.06/10`, không đăng nhập, chọn
  `Disagree and close` ở hộp cookie): bản đồ hiện máy bay công khai, nhưng vẽ bằng **WebGL canvas trên Google Maps**
  (3 canvas, 0 phần tử DOM cho máy bay). Không có dấu DOM/Leaflet để đọc như MarineTraffic. Chưa xác định cách đọc
  tọa độ công khai (bấm từng máy bay để đọc bảng, hay cách khác); chưa đo.
- Đang bàn realtime (đề xuất cập nhật 5–10 giây/lần + nội suy trên giao diện), 4 cách đọc:
  A. Bắt dữ liệu trang tự tải: nhanh nhưng là API ẩn, trái điều khoản FR24 và nguyên tắc dự án; chưa đo thật.
  B. Bấm từng máy bay đọc bảng công khai: giữ nguyên tắc nhưng quá chậm để realtime.
  C. API chính thức FR24: trả phí theo lượt gọi.
  D. ADS-B mở (adsb.lol, OpenSky): miễn phí, nhanh, không phải FR24, chưa đo độ phủ Việt Nam.
  Giữ cả "FR24 + miễn phí + realtime" thì chỉ còn cách A. Lưu ý tab FR24 phải ở cửa sổ riêng luôn hiển thị vì Chrome bóp tab nền.
- **Smoke test thật lúc ~13:42 ngày 20/12/2026 (thay các dòng "chưa đo" ở trên), không sửa mã:**
  - D. `GET https://api.adsb.lol/v2/point/20.92/106.06/100` → HTTP 200 trong 1,0 giây, 10 máy bay trong bán kính
    100 hải lý, có `hex, flight, r, t, lat, lon, alt_baro, gs, track, seen_pos` (vị trí mới 0,6–7 giây).
    OpenSky `states/all` theo khung → 200, 9 máy bay, có bản ghi vị trí cũ ~80 giây. `api.airplanes.live` → 403.
  - B. Bấm một máy bay trên FR24 (không đăng nhập): URL thành `/CMA731/430f2c2c`, `body.innerText` có công khai
    `LATITUDE`, `LONGITUDE`, `BAROMETRIC ALT.`, `GROUND SPEED`, `TRACK`, `ICAO 24-BIT ADDRESS`, `REGISTRATION`, loại máy
    bay, hãng, `AIRCRAFT CATEGORY` (Cargo), tuyến HAN→CDG. Đọc 6 lần cách 4 giây: tọa độ đổi 5/6 lần, tức bảng **tự cập
    nhật ~4–8 giây** khi tab đang hiển thị. Vậy B không chậm nếu giữ tab theo từng máy bay, nhưng chỉ theo được số máy
    bay bằng số tab (trần 5) và không liệt kê được máy bay trong vùng (canvas).
  - Đối chiếu chéo cùng máy bay `39B225` (CMA731, F-HMRF): adsb.lol 13:42:59 `20.9887,105.9719`, 13:43:12
    `20.9783,105.9690`; FR24 13:43:30 `20.9569,105.9532`. Cùng một quỹ đạo.
  - A. Luồng vị trí của FR24 không hiện trong danh sách fetch/XHR của trang (chỉ thấy `mobile/gettime`,
    `gto.../firstparty`); chưa xác định kênh. Không đào tiếp.
  - Chưa đo: tab FR24 chạy nền/thu nhỏ, chạy liên tục nhiều giờ, mở thẳng một chuyến bằng URL, giới hạn tần suất của
    adsb.lol, cách C (cần khóa API).
- **Giới hạn adsb.lol (đo ~14:10 ngày 20/12/2026):** tiêu đề phản hồi `x-ratelimit-limit: 500;w=86400`, tức **500 lượt/ngày
  mỗi IP khi không có khóa** (≈ 1 lượt mỗi 173 giây). Tài liệu `adsb.lol/docs/open-data/api/` (cập nhật 04/12/2026): khóa
  miễn phí `adhoc` 1.000/ngày, khóa `feeder` (miễn phí nếu góp dữ liệu từ đầu thu ADS-B) 7.200/ngày; không có hạn mức
  tuần/tháng; quá hạn trả 429 kèm `Retry-After`; giấy phép ODbL 1.0. Vậy chu kỳ 30 giây (2.880 lượt/ngày) KHÔNG chạy
  được nếu không có khóa feeder. Người dùng yêu cầu miễn phí hoàn toàn.
- **Người dùng muốn nhiều nguồn và chu kỳ máy bay 2 phút (720 lượt/ngày).** Đo ~17:30 ngày 20/12/2026, cùng vùng 100 hải lý:
  `opendata.adsb.fi/api/v3/lat/20.92/lon/106.06/dist/100` → 200 trong 0,5 giây, **18 máy bay**, giới hạn 1 lượt/giây, nhưng
  README ghi "personal, non-commercial use only" và phải ghi nguồn adsb.fi kèm liên kết. OpenSky ẩn danh → 200, 6 máy bay,
  400 lượt/ngày (`X-Rate-Limit-Remaining: 398`), ít trường hơn. `api.airplanes.live` và `api.adsb.one` → 403 từ máy này;
  `api.theairtraffic.com` không kết nối được. Không dùng adsb.fi thì adsb.lol 500 + OpenSky 400 = 900 lượt/ngày, đủ cho
  2 phút nếu gọi xen kẽ; gộp theo mã ICAO hex, giữ vị trí mới nhất. Chưa hỏi xong: dự án có tính là thương mại không.
- **Người dùng chốt theo dõi theo danh sách ~20 máy bay có id riêng, không theo vùng.** Đo ~17:45 ngày 20/12/2026: cả ba
  nguồn nhận **nhiều mã ICAO hex trong một lượt gọi** (`api.adsb.lol/v2/hex/a,b,c`, `opendata.adsb.fi/api/v2/hex/a,b,c`,
  OpenSky `states/all?icao24=a&icao24=b`), nên 20 máy bay vẫn chỉ tốn 1 lượt mỗi nguồn mỗi chu kỳ (2 phút = 720 lượt/ngày).
  Độ phủ bù nhau: hỏi 4 mã, CMA731 (`39b225`, lúc đó trên Ấn Độ `27.89,79.11`) chỉ adsb.fi và OpenSky thấy, adsb.lol
  không thấy; UAE389 (`8966fd`) adsb.lol và adsb.fi thấy, OpenSky không. Máy bay đã hạ cánh/tắt phát thì không nguồn nào
  trả. Chưa biết "id" của người dùng là mã ICAO hex, số đăng ký hay số hiệu chuyến bay.
- **QUYẾT ĐỊNH của người dùng (~18:00 ngày 20/12/2026): dùng adsb.fi làm nguồn vị trí chính**, chu kỳ 2 phút, theo danh
  sách ~20 máy bay; adsb.lol và OpenSky làm dự phòng khi adsb.fi lỗi; server tự gọi, không cần tiện ích Chrome cho phần
  vị trí. Người dùng quyết định sau khi đã được báo hai lần rằng điều khoản adsb.fi chỉ cho dùng cá nhân, phi thương
  mại; người dùng chưa trả lời dự án là việc công ty hay cá nhân. Bắt buộc khi làm: giao diện phải ghi nguồn adsb.fi kèm
  liên kết về trang họ. adsb.lol: tài liệu ghi "there is no weekly or monthly quota", cửa sổ ngày đặt lại 07:00 giờ VN.
- **Đối chiếu adsb.fi với FR24 (đo 10:29–10:31 UTC, tức 17:29–17:31 giờ VN, ngày 20/12/2026):**
  - Máy bay đang bay AFL655 (`152036`, RA-73782, A333): số hiệu, số đăng ký, loại, độ cao 37.000 ft, tốc độ 511–512 kts,
    hướng 49° **khớp hoàn toàn**. Vị trí xen kẽ nằm trên một đường: FR24 10:30:18 `21.50784,106.15030` → adsb.fi 10:30:26
    `21.527338,106.174520` → adsb.fi 10:30:32 `21.537393,106.186981` → FR24 10:30:39 `21.54749,106.19949`. adsb.fi đi trước
    FR24 khoảng 5 giây (ước tính từ tốc độ).
  - Máy bay người dùng gửi ảnh, VJC152 (VN-A643, A321, vừa hạ cánh Nội Bài, 0 kts; FR24 ghi "Tracked via satellite by
    Aireon"): `adsb.fi/api/v2/callsign/VJC152` và `/registration/VN-A643` trả **0 bản ghi** lúc 10:29 UTC; adsb.lol theo số
    đăng ký và số hiệu cũng 0. Cùng lúc adsb.fi vẫn thấy 3 máy bay khác quanh Nội Bài (1 chiếc trên mặt đất, vị trí cũ 22
    giây). Vậy nguồn miễn phí có lỗ hổng với máy bay trên mặt đất / máy bay FR24 thấy nhờ vệ tinh. Chưa rõ nguyên nhân
    chính xác cho riêng chiếc này.
- **ĐÍNH CHÍNH ca VJC152 (10:44 UTC ngày 20/12/2026, theo gợi ý người dùng kiểm trên bản đồ toàn cầu):** tìm `VN-A643` trên
  `globe.adsb.fi` ra hex **`888140`**, VJC152, A321, `on ground`, `21.219,105.809`, 14 kt, nguồn ADS-B, **Last Seen 36 phút**
  (≈10:08 UTC), có vẽ cả vệt bay tiếp cận Nội Bài. Tức adsb.fi **đã theo được** chuyến này tới lúc hạ cánh và lăn, rồi mất
  tín hiệu khi vào bến. API `opendata.adsb.fi/api/v2/hex/888140` cùng lúc vẫn trả 0 bản ghi: **API chỉ trả máy bay đang có
  tín hiệu, không trả vị trí cuối cùng**; bản đồ globe thì giữ. Hệ quả thiết kế: server phải tự lưu vị trí cuối và vệt bay
  từ các lượt gọi 2 phút; "API trả trống" nghĩa là "đang không phát", không phải "nguồn không phủ". Tra theo số đăng ký
  trên API cũng chỉ ra khi máy bay đang phát, nên cần đổi sẵn danh sách sang hex.
- **Đo chu kỳ nhanh trên adsb.fi (10:46 UTC ngày 20/12/2026, mỗi mức 8 lượt, theo máy bay LAO312):** cách 2 giây → 8/8
  HTTP 200, vị trí đổi 6/7 lượt; cách 1 giây → 8/8 HTTP 200 nhưng vị trí chỉ đổi 3/7 lượt, các lượt liền nhau trả **y hệt
  nhau theo từng cặp** (cùng `seen_pos`), tức phía họ làm mới dữ liệu khoảng 2 giây một lần. Mỗi lượt mất 240–430 ms.
  Kết luận: 1 giây không cho dữ liệu mới hơn 2 giây; **2 giây là mức nhanh nhất có ích**. Chưa đo chạy liên tục lâu.
- **QUYẾT ĐỊNH chu kỳ (người dùng, ~17:50 giờ VN ngày 20/12/2026): máy bay 30 giây một lượt, cố định** (thay mức 2 phút ghi
  ở trên; 2.880 lượt/ngày trên adsb.fi). Thiết kế đã thống nhất: tầng 1 adsb.fi theo danh sách ~20 máy bay; tầng 2
  adsb.lol/OpenSky chỉ gọi cho máy bay mất dấu **khi đang bay**, không gọi khi lần cuối thấy là trên mặt đất; tầng 3 FR24
  qua tiện ích (đề xuất, người dùng chưa xác nhận) cho tuyến bay và trạng thái đỗ. Server tự lưu vị trí cuối và vệt bay.
- Các câu hỏi cũ đã được trả lời: theo danh sách cố định (không theo vùng), không dùng cách A, chu kỳ 30 giây. Xem bản chốt.

## Phân loại tàu 4 nhóm kèm nhãn gốc, v2.5.0, ngày 20/12/2026

- Quyết định của người dùng (theo yêu cầu sếp và khách): chỉ phân 4 nhóm **Container, Tàu rời, Sà lan,
  Others**; tàu nào cũng phải hiện kèm nhãn nguyên văn đọc được trên MarineTraffic. "Tàu rời" hiểu là
  hàng rời khô (`Bulk Carrier`); tàu dầu/tàu bồn nằm ở Others với nhãn `... Tanker`. Còn mở: chưa hỏi lại
  sếp xem có muốn gộp tàu dầu vào "tàu rời" không.
- Đo thật trên MarineTraffic (trình duyệt trong ứng dụng, tab hiển thị, tàu `EN MAY` shipid `5210340`):
  bảng tàu trên bản đồ nằm trong **shadow DOM mở** của một `div`, nên `document.body.innerText` không thấy;
  phần đầu bảng là `tên / nhãn loại tàu / IMO / MMSI`. Trang hồ sơ `/en/ais/details/ships/shipid:<id>` có
  dòng công khai `Vessel type` (cạnh `Vessel category` và `Vessel subtype`) trong `body.innerText`.
- Tiện ích `2.5.0`: tệp mới `vessel-type.js` (`cleanVesselType`, `parsePanelVesselType`);
  `readVisibleMarker(..., wantPanel)` trả `panelText`; `stablePosition` chờ bảng tàu thêm tối đa 3 giây sau
  khi tọa độ ổn định; `fetchPublicDetails(..., requireType)` đọc `Vessel type`. Chỉ đọc nhãn khi server gửi
  khóa `vessel_type` rỗng cho tàu đó; nhãn chỉ nhận khi MMSI trong bảng khớp. Hồ sơ dự phòng cho nhãn mở
  tối đa một lần mỗi 6 giờ cho mỗi tàu (bộ nhớ service worker). JSON thêm khóa `vessel_type` khi đọc được.
- Server (`app.py`): `clean_vessel_type`, `vessel_group` (xét `barge|pontoon` trước, rồi `container`, rồi
  `bulk|ore carrier`, còn lại `other`; tính lúc đọc, không lưu); `save_run` ghi nhãn cho cả tàu đã có và giữ
  nhãn cũ khi bản ghi mới thiếu nhãn; `/api/danh-sach`, lượt định kỳ và việc lấy vị trí gửi kèm `vessel_type`;
  `/api/vessels` thêm `vessel_type`, `vessel_group` (`UI_VESSEL_FIELDS` thành 14 trường). Không đổi schema.
- Giao diện: hàng lọc `#group-bar` (Mọi loại, Container, Tàu rời, Sà lan, Others), dòng `Nhóm · nhãn gốc`
  ở từng tàu và ở thẻ tàu đang chọn; tàu chưa có nhãn hiện `Others · chưa có nhãn`.
- Đã kiểm tra: `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/search.test.cjs tests/classify.test.cjs`
  đạt 63/63; `python -B tests/check_local.py` đạt (thêm `check_vessel_type`); giao diện xem trên DB tạm cổng
  8772 với 6 tàu mẫu hiện đúng nhóm, nhãn và số đếm.
- Chạy thật trên Chrome: server cổng 8770 khởi động lại lúc 12:28 (lệnh cũ, qua cấu hình `ais-hub` trong
  `.claude/launch.json`), người dùng tải lại tiện ích. Lượt `run-2026-12-20-123251-626` (12:30:03 → 12:32:51,
  2 phút 48 giây, không chậm hơn lượt thường) đạt 98/100 OK và thu nhãn cho đủ 98 tàu OK ngay trong một lượt;
  2 tàu không nhãn là 2 ca lỗi cũ `NGO QUYEN` và `VIFISH 24`. Chưa xác định nhãn đến từ bảng tàu hay trang hồ sơ.
- Nhãn thật của 100 tàu: Unspecified Vessel 16, Passenger 10, Dredging Vessel 9, Dry Cargo 8, Multi Purpose
  Offshore Vessel 8, Tanker 7, Tug 6, Pilot Vessel 4, General Cargo Ship 4, High-Speed Craft 4, Fishing 3,
  Bulk Carrier 2, Container Ship 2, Oil Chemical Tanker 2, Tug Supply Vessel 2, còn lại mỗi nhãn 1.
  Gom nhóm: Others 93, Sà lan 3, Tàu rời 2 (`AN PHU OCEAN`, `NASICO EAGLE`), Container 2 (`BIENDONG MARINER`,
  `HAIAN IRIS`). `P1 LUOI 82 B12 75` giữ nhãn cũ `Multipurpose / Service` có sẵn trong DB nên không được đọc lại.
- Đối chiếu 3 tàu Others trên trang hồ sơ thật (`CAI MEP 20`, `DUONG DONG 09`, `49-100TRAN+100THANG`): nhãn đã
  lưu khớp MarineTraffic. Với `Dry Cargo` và `Tanker`, trang ghi `Vessel type: Unspecified`, tức MarineTraffic
  chỉ biết nhóm lớn; nhãn trên bảng tàu là thứ cụ thể nhất họ có. Others nhiều là do danh sách (~72 tàu không
  phải tàu hàng) và do nguồn ghi chung chung, không phải đọc sai.
- Chỉnh nhóm bằng tay (theo yêu cầu người dùng, cùng ngày): cột mới `vessels.vessel_group_manual` (null = tự gom;
  `connect()` tự `ALTER TABLE` cho DB cũ), `POST /api/vessels/group {mmsi, group}` với `group` thuộc
  `container|bulk|barge|other` hoặc `null`; `/api/vessels` trả thêm `vessel_group_manual` (`UI_VESSEL_FIELDS` 15
  trường). Thẻ tàu đang chọn có ô chọn **Nhóm**; tàu chỉnh tay hiện `Sà lan (chỉnh tay) · <nhãn gốc>`. Lượt thu
  và `upsert_vessel` không xóa lựa chọn tay; xóa tàu thì mất. Đã kiểm tra: `check_local.py` đạt (thêm chỉnh tay,
  trả về tự gom, nâng cấp DB cũ, HTTP 200/400/404), 63/63 test Node, thử ô chọn trên DB tạm cổng 8772.
- Sửa nhãn kiểu 4 nút (theo yêu cầu người dùng, 13:00 cùng ngày, CHƯA commit): ô chọn thả xuống được thay bằng nút
  **Sửa nhãn** mở 4 nút `1 · Sà lan`, `2 · Tàu rời`, `3 · Container`, `4 · Others`; Others mở ô nhập tay nhãn riêng
  (tối đa 60 ký tự, có thể để trống), kèm `Về tự động` và `Hủy`. Cột mới `vessels.vessel_label_manual` (tự `ALTER`
  cho DB cũ), `POST /api/vessels/group {mmsi, group, label}`; nhãn riêng chỉ nhận khi `group = other`, đổi sang nhóm
  khác thì xóa. Nhãn gốc MarineTraffic không bao giờ bị ghi đè: thẻ hiện `Others (chỉnh tay) · <nhãn riêng> · MT:
  <nhãn gốc>`. `UI_VESSEL_FIELDS` 16 trường. Đã kiểm tra: `check_local.py` đạt, 63/63 test Node, thử trên DB tạm
  cổng 8772 (nhập nhãn Others, đổi sang Sà lan, về tự động; console không lỗi).
- **MarineTraffic trả HTTP 429 từ khoảng 12:49 ngày 20/12/2026.** Lượt 12:48 chỉ đạt 61/100, lượt 13:02 đạt 0/100,
  tất cả báo `khong co dau tau tren ban do`. Đo trên trình duyệt trong ứng dụng (profile khác, cùng IP): bảng tàu
  vẫn hiện tên và nhãn nhưng mọi yêu cầu `/getData/get_data_json_4/...` trả 429 nên bản đồ không có dấu tàu. Bối
  cảnh: 4 lượt trong 35 phút (12:30, 12:44, 12:48, 13:02) vì **mỗi lần khởi động server là xếp ngay một lượt**
  (`restart_crawl_schedule`), rồi lặp mỗi 15 phút (`CRAWL_INTERVAL_SECONDS`); lần khởi động lại lúc 12:47 làm lượt
  12:48 chạy sát ngay sau lượt 12:44. Extension không nhận 429 là bị chặn nên vẫn chạy tiếp mỗi 15 phút. Không
  tìm cách vượt giới hạn. Bài học: không khởi động lại server ngay sau một lượt vừa chạy; gom thay đổi rồi khởi
  động lại một lần. Còn mở: extension nên nhận biết 429 và tự nghỉ.
- **Lịch thu đổi từ 15 phút sang 60 phút** (người dùng yêu cầu lúc ~13:10 ngày 20/12/2026, sau sự cố 429):
  `CRAWL_INTERVAL_SECONDS = 60 * 60` trong `app.py`. Server vẫn xếp một lượt ngay khi khởi động. Các ghi chú cũ
  bên dưới nói "lịch 15 phút" là lịch sử, không còn đúng.
- **LỊCH THU TỰ ĐỘNG ĐANG TẮT từ 13:29 ngày 20/12/2026** (người dùng: "từ từ đã nhé tắt cái vòng lặp mỗi 1 tiếng
  đi", để chờ MarineTraffic gỡ 429). Thêm cờ `app.py serve --no-crawl-schedule`: không xếp lượt khi khởi động,
  không chạy luồng lặp 60 phút; lượt định kỳ dở dang vẫn được dọn. Cờ này đang nằm trong `.claude/launch.json`
  (cấu hình `ais-hub`). Không có cờ thì hành vi như cũ. Thu theo yêu cầu riêng (thêm tàu, "Lấy vị trí ngay")
  vẫn hoạt động. **Bật lại:** bỏ cờ khỏi `launch.json` rồi khởi động lại server (sẽ xếp ngay một lượt 100 tàu).
  Chỉ bật lại khi người dùng nói.
- **Extension v2.5.1: giảm từ 5 xuống 3 tab song song** (người dùng yêu cầu ~13:15 cùng ngày): `MAX_PARALLEL = 3`
  trong `background.js`; test `cycle.test.cjs` sửa theo, 63/63 đạt. CHƯA xác nhận trên Chrome: cần người dùng tải
  lại extension và thấy bản 2.5.1. Lượt 13:11 (sau khởi động lại server) vẫn 0/100; đo lại lúc 13:17 trên trình
  duyệt trong ứng dụng: trang tự nhảy về vị trí tàu, bảng tàu hiện đủ, nhưng 18 yêu cầu `get_data_json_4` vẫn
  trả 429 nên không có dấu tàu. Tức là nhìn bằng mắt trang "vẫn chạy" nhưng lớp dấu tàu thì không. Chữ trong popup extension đã sửa nhưng chỉ hiện sau khi
  tải lại extension.
- **Trạng thái tối 20/12/2026:** MarineTraffic đã hết 429, lượt 16:56 đạt 98/100. Người dùng tự chạy server
  bằng cmd, đã bật lại lịch 60 phút (bỏ `--no-crawl-schedule`); cờ này vẫn còn trong `.claude/launch.json`.
  Database có 101 tàu (người dùng thêm DONG HO 457583000 lúc 17:22, chỉnh tay nhóm Container).
- **Hộp "Thêm tàu" có ô Nhóm và Nhãn riêng (Others)** (người dùng hỏi ~17:20 ngày 20/12/2026): `/api/import`
  và `/api/them-tau` nhận thêm `group`, `label` tùy chọn trên mỗi dòng; `add_import` gọi `set_vessel_group`
  cho dòng "ready". Không gửi thì như cũ. Dòng thiếu shipid (phải tra cứu) KHÔNG lưu nhóm, giao diện có ghi
  chú. CSV nhận thêm 2 cột cuối tùy chọn `group,label` (người dùng yêu cầu ~18:00 cùng ngày): tên cột và tên
  nhóm viết tiếng Việt được (`IMPORT_GROUP_ALIASES`, `fold_text`), có nhãn mà trống nhóm thì là Others. Đã thử trên DB tạm cổng 8772 và trên bản sao DB thật. Backend cần khởi động lại
  server mới có hiệu lực (giao diện gửi `group` cho server cũ thì bị bỏ qua, không lỗi).
- **Crawl không ghi đè nhãn chỉnh tay** (đã kiểm chứng bằng 3 lượt nạp thử trên bản sao DB): `save_run` và
  `upsert_vessel` chỉ ghi `vessel_type`; hai cột `vessel_*_manual` chỉ do `set_vessel_group` ghi.
- **Thêm tàu phải bấm "Lưu" ở hộp nhập mới vào database**; thẻ "Xem trước · Chưa lưu" chưa ghi gì. Database
  hiện tại được dựng lại lúc 11:07 ngày 20/12/2026 từ `data/danh-sach-tau.txt` (100 dòng).
- Còn mở về bảng gom: 3 tàu vào nhóm Sà lan đều không phải sà lan chở hàng — `PTSC GUARDIAN` (`Barge Carrier`,
  tàu chở sà lan), `HOANG SA` (`Crane Barge`), `TRUONG SA` (`Pipe Laying Barge`). 8 tàu `Dry Cargo` là nhãn
  chung của MarineTraffic, có thể gồm tàu rời hoặc tàu hàng tổng hợp. Chờ người dùng quyết định.

## Timeout tải trang 30 giây ngày 20/12/2026

- Theo yêu cầu người dùng, `LOAD_TIMEOUT_MS` trong `chrome-extension-tau/background.js` tăng từ 15000 lên 30000
  (phiên bản manifest giữ 2.4.16). `tests/cycle.test.cjs` và README tiện ích đã đổi theo. Đã kiểm tra:
  58/58 test Node và `tests/check_local.py` đạt. Chrome hồ sơ `Profile 2` nạp tiện ích trực tiếp từ
  `H:\trade-tracking\chrome-extension-tau`. Còn mở: chưa xác minh chạy thật sau khi tải lại tiện ích.

## Lịch server và khôi phục JSON từ Downloads ngày 20/12/2026

- Xác minh chạy thật trên Chrome với bản v2.4.13 ngày 20/12/2026:
  - Lượt định kỳ #20 (`01:26:20` → `01:29:59`): đạt 98/100 OK, 2 lỗi đúng `NGO QUYEN` và `VIFISH 24`
    (hiện chấm đỏ rõ trên bản đồ). Lượt định kỳ kế tiếp chạy `01:41:44` và hoàn tất `01:45` (98/100 OK).
  - Độ trễ nhận việc qua `wake-bridge` đo được `0.02–0.07s` ở các lượt #21, #23, #24, #25
    (lượt #22 tra cứu MMSI `636093325` mất `25.87s`).
  - Xem trước tọa độ khi tra cứu xác minh chạy thật cho `636093325` (`LIANG XIANG 85`) và
    `413573730` (`EN JIE 15`) — cả hai lưu ở trạng thái chưa theo dõi do `TRACKING_LIMIT=100`
    đã đầy (tổng 102 tàu, 100 đang theo dõi).

- Bản v2.4.16 (tích hợp Mapbox GL JS lên cổng chính, làn chạy song song `<=5` tab & bù tên tàu thiếu):
  - Mapbox GL JS trên cổng chính (`app.py`, `ui.html`, `dashboard.js`):
    - `app.py` thêm `load_mapbox_token()` (đọc `.env` bỏ qua Git, không log token), `is_allowed_host()`
      (`127.0.0.1:<port>`, `localhost:<port>`, `[::1]:<port>`), và `GET /api/map-config` (loopback + Host
      check + `nosniff` + `no-store`).
    - `ui.html` / `dashboard.js` chuyển từ Leaflet sang Mapbox GL JS `v3.9.4` với 5 lớp (`Vệ tinh` mặc định
      qua endpoint `/styles/v1/mapbox/{style}/tiles/512/{z}/{x}/{y}@2x` né lỗi HTTP 429 trên token chưa gắn thẻ,
      `Vệ tinh + Đường`, `Tối`, `Sáng`, `Esri cũ` dự phòng không gắn Mapbox `glyphs`/`vessel-labels`);
      `setMapStyle(..., { diff: false })` + khôi phục `vessels`/`preview` layers trên `style.load`/`styledata`;
      nâng `#selection` (`bottom: 42px`) và `.legend` (`bottom: 30px`).
    - Bản xem trước `preview-mapbox/` (cổng test `8771`) đã xác minh trực quan trên trình duyệt (ảnh Vũng Tàu
      HD HTTP 200, giữ chấm tàu & halo cyan khi đổi style, không che logo Mapbox).
  - Làn chạy song song + hàng đợi ưu tiên dự phòng (`chrome-extension-tau/background.js`, `manifest.json` `2.4.16`):
    - Thêm `laneTabs`, `laneCreating`, `closeLaneTabs()`, `waitForTabSlot()`, `runParallelPriorityLane()`.
    - Khi đang chạy lượt định kỳ 15 phút (`scheduledActive`), `poll_now` kích hoạt ngay làn `priority`
      chạy **song song** trong tổng giới hạn cứng `MAX_PARALLEL = 5` tab (`batchCap` nhường 1 slot cho `priority`,
      không đóng chéo tab của `scheduled`, vẫn giữ `runPendingPriorityJobs()` làm dự phòng cuối lô/giữa lô).
    - Đã bọc `try/catch` trong `runParallelPriorityLane()` và cập nhật `collect_downloads()` trong `app.py`
      nhận thêm `source = "MarineTraffic Chrome extension (priority)"` (`CHROME_RUN_SOURCES`).
  - Bù tên tàu thiếu & giữ nguyên tên thật (`app.py`, `chrome-extension-tau/background.js`):
    - Đọc DB thật `mode=ro` lúc `10:29`: trong `105` tàu chỉ có đúng 2 tàu thiếu tên (`574014414` shipid `6445928`,
      `574569029` shipid `7293455`).
    - `app.py`: thêm `is_real_vessel_name()` (regex đồng bộ với `background.js`), sửa `upsert_vessel()`
      không bao giờ ghi đè tên thật bằng chuỗi rỗng/MMSI/placeholder, và cập nhật `save_run()` tự bù tên
      cho tàu đã tồn tại khi tên cũ chưa thật và tên mới là tên thật.
    - `background.js` `2.4.16`: `crawlOne()` gọi `fetchPublicDetails(shipid, needAge, needName)` khi thiếu tên
      (không tốn thêm request cho tàu đã có tên thật).
  - Kiểm thử đã xác minh (repo local, DB/cổng tạm): `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/search.test.cjs tests/classify.test.cjs`
    đạt **58/58 PASS** (gồm test chạy song song `poll_now` `peak <= 5` và test bù tên);
    `python -B tests/check_local.py` **PASS** (gồm `check_map_config_and_name_backfill()`); cú pháp 3 tệp Python
    + 5 tệp JS **PASS**; `dashboard.js` có `0` `L.`/`innerHTML`/`outerHTML`/`eval`/`console.log`;
    `30/30` ID DOM khớp; `manifest.json` = `2.4.16`; `.env` bị Git bỏ qua.
  - Phần còn mở: cần **chép tiện ích `2.4.16`** vào `Downloads\chrome-extension-tau (6)\chrome-extension-tau`
    + bấm **Tải lại** trong `chrome://extensions`, **khởi động lại server cổng `8770`**, và bấm **`F5`**
    để áp dụng toàn bộ lên cổng chính (và xác minh bù tên thật cho `574014414` / `574569029` ở lượt quét kế tiếp).
    Lưu ý cách tính lượt: endpoint `/styles/v1/.../tiles/512/.../@2x` tính theo lượt tile thay vì `map load`.

- Bản bỏ trần 100 tàu, mặc định theo dõi tất cả, xóa tàu & thu gọn 2 tab (chỉ sửa server/UI, tiện ích giữ `2.4.15`):
  - Quan sát từ ảnh người dùng lúc `02:15`: `v2.4.15` đã hiển thị đúng `Chưa rõ 2`, `Lỗi 0`,
    `Có mốc AIS 98 / 100 · 2 chưa rõ từ MT`, `Kết nối server · 02:15`, xem trước `574014414` (`103` tổng, `100` theo dõi).
  - Quyết định (theo yêu cầu trực tiếp người dùng, thay giới hạn 100 tàu cũ): bỏ hẳn `TRACKING_LIMIT = 100`
    trên toàn luồng theo dõi/nhập/crawl; mọi tàu đang có và tàu thêm mới đều mặc định `tracking = 1`;
    giữ trần kỹ thuật theo từng lô (`IMPORT_BATCH_LIMIT = 1000`, `PROGRESS_MAX_TOTAL = 10000`).
  - Backend (`app.py`): thêm bảng `deleted_vessels` (`mmsi PK, deleted_at`) và `POST /api/vessels/delete`
    (validate 9 số -> `400`, không có -> `404`, xóa nguyên tử `observations`, `vessels`, `jobs` queued `position`,
    ghi `deleted_vessels`); `load_vessel_list(conn)` (giữ tương thích `runner.py`) và `save_run()` bỏ qua
    MMSI trong `deleted_vessels` chống hồi sinh; `add_import()` gỡ khỏi `deleted_vessels` và luôn bật `tracking = 1`
    cho cả tàu mới lẫn tàu cũ; thêm `enable_all_tracking(conn)` chạy duy nhất khi khởi động `serve` để bật lại
    các tàu cũ đang `tracking = 0`; gắn `X-Content-Type-Options: nosniff` và `Cache-Control: no-store` cho
    `GET /` và `GET /dashboard.js`.
  - Giao diện (`ui.html`, `dashboard.js`): thu gọn 3 tab thành **2 tab** (`Tất cả` mặc định | `Yêu cầu`),
    bỏ `#tab-count-tracked` và bỏ nút `Tạm dừng/Bật theo dõi`; header `#tracked` bỏ `/ 100`; bỏ hẳn dòng cảnh báo
    màu vàng (`Đã theo dõi 100 tàu...`, `.notice` ẩn khi rỗng và dùng màu trung tính `#b5c5d8` / lỗi `#ff8080`);
    bỏ cảnh báo `100/100` ở khung xem trước; thêm nút **`Xóa tàu`** với xác nhận 2 bước ngay trong `#selection`;
    nâng giới hạn dòng nhập từ 100 lên 1000. Giữ nguyên phân loại rời nhau `Lỗi hệ thống` / `Chưa rõ` của `v2.4.15`.
  - Kiểm thử đã xác minh (repo local, DB/cổng tạm): `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/search.test.cjs tests/classify.test.cjs`
    đạt **56/56 PASS**; `python -B tests/check_local.py` **PASS** (gồm `check_unlimited_and_delete()` kiểm tra
    105 tàu, bật lại tàu `tracking=0`, `enable_all_tracking`, `DELETE` 400/404/200, chống hồi sinh, thêm lại,
    header `GET /` & `/dashboard.js`); cú pháp 3 tệp Python + 5 tệp JS **PASS**; 28/28 ID `$("...")` khớp,
    0 chuỗi cũ bị cấm; `manifest.json` = `2.4.15`; `data/danh-sach-tau.txt` giữ nguyên 100 dòng seed;
    `review-low` **LGTM**.
  - Phần còn mở: cần **khởi động lại server cổng `8770`** và bấm **`F5`** trên `http://127.0.0.1:8770/`
    để áp dụng (khi khởi động lại, `enable_all_tracking()` sẽ tự bật theo dõi các tàu cũ đang `tracking=0`,
    nâng số theo dõi từ 100 lên toàn bộ tàu đang lưu). Lưu ý vận hành: vì giữ lịch 15 phút trên bản miễn phí
    MarineTraffic, nếu danh sách phình quá lớn (nhiều trăm tàu) cần theo dõi thời gian mỗi lượt và rủi ro chặn;
    giữ nguyên `MAX_PARALLEL = 5` và dừng khi bị chặn.

- Bản v2.4.15 (tách lỗi thiếu dữ liệu phía MarineTraffic sang `Chưa rõ` không chồng chéo với `Lỗi` hệ thống):
  - Quyết định: giữ nguyên `app.py`, schema DB và 12 trường `UI_VESSEL_FIELDS` để bảo toàn hợp đồng cũ;
    mỗi tàu trên UI chỉ thuộc đúng 1 nhóm (`failed` | `unknown` | `fresh` | `aging` | `stale`).
  - Extension (`chrome-extension-tau/`): `map-marker.js` tách `0` dấu (`khong co dau tau tren ban do`)
    và `>1` dấu (`co nhieu dau tau trung shipid`); `background.js` thêm `SOURCE_MISSING_ERRORS` bỏ tiền tố
    `timeout:` cho 6 mã lỗi thiếu/sai dấu tàu trên bản đồ (giữ `stopReason()` ưu tiên và giữ nguyên
    `"chua co shipid"`); `manifest.json` nâng lên `2.4.15`.
  - Giao diện (`dashboard.js`, `ui.html`): thêm các hàm thuần `hasAttemptFailure`, `normalizeAttemptError`,
    `isSourceMissingError`, `isFetchFailed`, `isSourceMissing`, `vesselBucket`, `formatAttemptReason`;
    đổi `#filter-bar` và `markerStyle`/`ageTick`/`renderPanel`/`renderSelection`/`#ais-count` tách rõ
    `Lỗi hệ thống` (đỏ, gồm timeout load/tab/Leaflet/blocked/dừng tay) khỏi `Chưa rõ` (xám, thiếu dữ liệu
    phía MarineTraffic như `NGO QUYEN`, `VIFISH 24`, cả bản ghi cũ `timeout: khong co dau tau duy nhat`);
    sửa luôn ghi chú LOW cũ (`#import-csv` xóa `state.importPreviewJobId`).
  - Kiểm thử đã xác minh (repo local, DB/cổng tạm): `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/search.test.cjs tests/classify.test.cjs`
    đạt 56/56 PASS; `python -B tests/check_local.py` PASS cả 4 mục; cú pháp `app.py` + 5 tệp JS PASS;
    `manifest.json` = `2.4.15`; `data/danh-sach-tau.txt` đủ 100 tàu (giữ `NGO QUYEN` và `VIFISH 24`);
    `review-low` LGTM. Dry-run đọc chỉ-đọc API đang chạy (102 tàu) qua `dashboard.js` trong Node `vm`:
    `fresh: 75`, `aging: 9`, `stale: 16`, `unknown: 2`, `failed: 0` (tổng 102, không đếm kép);
    `NGO QUYEN` → `unknown` (*Không thấy dấu tàu trên bản đồ MarineTraffic*),
    `VIFISH 24` → `unknown` (*Chưa có shipid / chưa thấy hồ sơ trên MarineTraffic*).
  - Phần còn mở: v2.4.15 (cùng toàn bộ thay đổi v2.4.14) CHƯA chép sang
    `Downloads\chrome-extension-tau (6)\chrome-extension-tau`, CHƯA tải lại trong Chrome và server
    cổng 8770 CHƯA khởi động lại (đang chạy v2.4.13).

- Bản v2.4.14 (UX bản đồ/danh sách, tối ưu API, bảo mật & long-poll đa trình duyệt):
  - Giao diện (`ui.html`, `dashboard.js`): thanh lọc (`<1h`, `1-6h`, `>6h`, `Chưa rõ`, `Lỗi`) kèm
    bộ đếm trực tiếp đồng bộ danh sách + bản đồ + số đếm tab; đổi `#server-status` thành
    `Kết nối server · ...` có tooltip; bỏ dropdown `#area`; thay `#search-mmsi` bằng `#search-name`
    (`Tên tàu đối chiếu`); bấm ghim bản đồ zoom và cuộn sidebar; thêm `selectionRing` + `bringToFront()`
    cho cả thao tác bấm danh sách lẫn bấm bản đồ.
  - Server (`app.py`): hỗ trợ `preview_job_id` trong `/api/import` để nạp sẵn tọa độ xem trước và bỏ
    lượt thu thập thừa; thêm `GET /api/vessels?view=ui` gọn (12 trường, mặc định `/api/vessels` vẫn giữ
    các trường cũ `null`); thêm header bảo mật (`X-Content-Type-Options: nosniff`, `Cache-Control: no-store`),
    `/favicon.ico` trả `204`, lỗi 400/500 dùng thông báo chung không lộ traceback.
  - Long-poll ngắn đa trình duyệt: `POST /api/jobs/wait` (xác thực worker, không giữ kết nối DB khi chờ,
    hỗ trợ `SHUTDOWN_EVENT`); tiện ích v2.4.14 tách `waitForLocalJob`/`abortWait` khỏi `pollingQueue`
    kèm chống vòng lặp bận (anti-busy-loop).
  - Kết quả kiểm thử đã xác minh: 49/49 Node tests PASS, `python -B tests/check_local.py` PASS cả 4 mục,
    kiểm tra cú pháp & manifest `2.4.14` PASS, `review-low` LGTM (1 ghi chú LOW: input `#import-csv`
    trong `dashboard.js` chưa reset `importPreviewJobId`).
  - Phần còn mở: v2.4.14 CHƯA chép sang Downloads / chưa tải lại trong Chrome, và server cổng 8770
    CHƯA khởi động lại cho v2.4.14.

- Bản v2.4.13 bổ sung đánh thức tiện ích tức thì từ AIS Hub và rút chu kỳ dự phòng còn 30 giây:
  - `chrome-extension-tau/wake-bridge.js`: content script giới hạn phạm vi `http://127.0.0.1:8770/*`
    (`document_idle`), kiểm tra chặt `source`/`origin`/`type`, chặn lỗi ngữ cảnh bị hủy
    (invalidated context), không thêm quyền mới trong manifest.
  - `chrome-extension-tau/background.js`: thêm handler `poll_now` có xác thực người gửi,
    gộp tín hiệu qua microtask `pendingWake`, và giảm `QUEUE_ALARM` `periodInMinutes`
    từ `1` xuống `0.5` (dự phòng mỗi 30 giây).
  - `dashboard.js`: gọi `wakeExtension()` sau `/api/jobs/position`, `/api/jobs/lookup`
    và `/api/import` (khi `crawl && jobs.length > 0`). `app.py` không đổi ở v2.4.13.
  - Kết quả kiểm thử đã xác minh: 46/46 Node tests PASS, `python -B tests/check_local.py`
    PASS, kiểm tra cú pháp & manifest 2.4.13 PASS, `review-low` LGTM.
  - Phần còn mở & lưu ý: v2.4.13 (bao gồm cả xem trước tọa độ tra cứu của v2.4.12)
    chưa chép sang Downloads và chưa tải lại trong Chrome/Edge; cần khởi động lại
    server cổng 8770 một lần để thay đổi `app.py` từ v2.4.12 có hiệu lực. Cầu đánh thức
    chỉ hoạt động khi AIS Hub và tiện ích chạy trong CÙNG trình duyệt; nếu khác trình duyệt
    thì dùng chu kỳ dự phòng 0,5 phút của alarm.

- Xác minh chạy thật trên Chrome với bản v2.4.11 ngày 20/12/2026:
  - Lượt #17 (`run-2026-12-20-010111-818`): đạt 98/100 OK; 2 lỗi đúng 2 ca
    `NGO QUYEN` (MMSI `574000111`) và `VIFISH 24` (MMSI `574952599`), cả hai đều
    có `last_fetch_failed=true` và giữ nguyên tọa độ cũ (`14.571168/109.06228` và
    `14.57106/109.061915`, `position_read_at` `2026-12-19T18:32:00+07:00`); AIS Hub
    hiển thị đúng `98/100 · 2 lỗi lượt gần nhất`.
  - Lượt #18 (tra cứu MMSI `232018900`): tìm ra `HYUNDAI NEPTUNE` (`shipid` `4144348`),
    nhận việc sau ~42 giây.

- Bản v2.4.12 bổ sung xem trước tọa độ khi tra cứu tàu trước khi lưu:
  - `chrome-extension-tau/background.js`: tái sử dụng `crawlOne()` (tối đa 5 tab nền,
    đóng tab trong `finally`, dừng khi gặp trang chặn hoặc bấm Dừng, không gọi
    `/api/ingest`) cho tối đa 5 ứng viên đã xác minh.
  - `app.py`: `POST /api/jobs/finish` giữ và xác thực tọa độ/tuổi AIS xem trước
    bằng helper dùng chung `iso_timestamp`/`estimate_ais_epoch`, không ghi vào
    `vessels`/`observations` và in log `[Tim tau]`.
  - `ui.html` + `dashboard.js`: hiển thị chấm xem trước màu cyan nét đứt tách biệt
    khỏi `pins`/`fitMap`/`ageTick`, tự mở và zoom tới kết quả vừa tìm (đọc
    `res.jobs[0]`), thẻ `Xem trước · Chưa lưu` có nút `Thêm vào danh sách` (tự gọi
    Xem trước).
  - Kết quả kiểm thử đã xác minh: `node --test tests/cycle.test.cjs tests/marker.test.cjs tests/search.test.cjs`
    đạt 43/43 PASS; `python -B tests/check_local.py` đạt PASS (gồm `check_lookup_preview`
    xác nhận 0 dòng ghi vào `vessels`/`observations`); `review-low` LGTM.
  - Phần còn mở: v2.4.12 chưa chép sang Downloads, chưa tải lại trong Chrome thật,
    và server cổng 8770 chưa khởi động lại cho bản v2.4.12.

- Bản v2.4.11 bổ sung cảnh báo đỏ trên AIS Hub khi lần lấy mới nhất lỗi và gia cố
  tiện ích Chrome:
  - AIS Hub: `app.py` (`latest_vessels`) thêm `latest_attempt_status`,
    `latest_attempt_error`, `latest_attempt_at`, `latest_attempt_run_id`,
    `last_fetch_failed` nhưng vẫn giữ nguyên tọa độ/mốc AIS của lần `ok` cũ và
    các trường `null` theo hợp đồng cũ; `ui.html` + `dashboard.js` hiển thị dấu
    bản đồ, dòng danh sách, chú giải, hộp chọn màu đỏ kèm số tàu lỗi ở `#ais-count`
    (được bảo vệ trong `ageTick()`).
  - `POST /api/jobs/progress` nhận thêm các trường tùy chọn `current_vessel`,
    `last_error`, `reason` (làm sạch qua `clean_log_text`).
  - Tiện ích v2.4.11 bọc timeout cho `downloads.download` (10s) và `storage`/`alarms`
    (1,5s), sửa rò rỉ `tabsCreating` và đóng tab mồ côi mở trễ trong `openMapTab`,
    gửi chẩn đoán qua `reportProgress` kèm `console.warn`, giới hạn `recent_errors`
    tối đa 5 mục, và kiểm tra `chrome.runtime.lastError` trong `popup.js`.
  - Kết quả đã xác minh: `node --test tests/cycle.test.cjs tests/marker.test.cjs`
    đạt 36/36; `node --test tests/search.test.cjs` đạt 5/5;
    `python -B tests/check_local.py` đạt (cả phát lại lẫn API `latest_attempt`/progress);
    duyệt mã PASS (1 ghi chú LOW: khả năng tăng kích thước chỉ mục dòng lỗi trên
    bảng `observations` về sau).
  - Phần còn mở: v2.4.11 chưa chép sang Downloads và chưa tải lại trên Chrome thật;
    server cổng 8770 (PID 13884) chưa khởi động lại nên lượt #16 vẫn mở cho đến khi
    người dùng khởi động lại; 2 ca khó `NGO QUYEN` và `VIFISH 24` vẫn còn trong
    danh sách 100 tàu; 10 tệp `run-*.json` cũ trong Downloads giữ nguyên.

- Lượt thật #16 được Chrome nhận lúc 00:29:31 và ghi `0/100`. Trạng thái cục bộ
  đã ghi đến lúc mở nhóm tàu đầu nhưng chưa có tàu hoàn tất. Hàng đợi vẫn báo
  `running` lúc 00:34, chưa phát sinh kết quả. Kiểm thử tái hiện được cùng triệu
  chứng khi giả lập ghi trạng thái popup bị lỗi hoặc treo. Chưa xác định lỗi
  storage cụ thể nào đã xảy ra trên Chrome thật.
- Bản 2.4.10 tách ghi trạng thái popup khỏi thu thập, xử lý theo lô tối đa 5 tàu
  và đóng tab lô trước khi mở lô tiếp theo. Chrome gửi lại số liệu sau 15 giây khi
  đang chờ. Server có thể cấp lại lượt định kỳ khi Chrome gửi đúng mã lượt và thời
  điểm nhận việc đã lưu. Lượt #16 bắt đầu trước khi Chrome lưu thông tin này, nên
  cần khởi động lại server để kết thúc lượt treo và xếp lượt đầu mới. Đã qua 39
  bài Node, hai bộ kiểm thử tích hợp và phát lại 4 mẫu. Bản 2.4.10 chưa chạy thật.

- Bản v2.4.9 gửi tiến độ thu thập để PowerShell hiện số tàu đã xử lý trên tổng số,
  số thành công và số lỗi. Server in thêm dòng sau khi nạp bản ghi và ẩn các dòng
  thăm dò HTTP thành công thường xuyên. Kiểm thử Node 35/35 và hai bài kiểm tra
  tích hợp đạt. Bài phát lại qua HTTP trên cổng tạm in đúng `0/4`, `1/4`, `4/4` và
  kết quả nạp. Bản 2.4.9 hỏi hàng đợi ngay khi Chrome tải lại tiện ích và khi tắt
  chế độ Muse. Lúc 00:28, server vận hành đang chạy và lượt định kỳ #16 đã xếp
  lúc 00:26:32 vẫn chờ Chrome. Đã chép ba tệp của v2.4.9 vào thư mục cài đặt trong
  Downloads và đối chiếu mã băm. Người dùng cần bấm Tải lại trong Chrome. Chưa
  xác minh lượt #16 chạy trên Chrome thật.

- `app.py serve` xếp lượt đầu ngay khi khởi động xong, sau đó theo mốc 15 phút.
  Mỗi lần khởi động đặt lại mốc lịch và kết thúc yêu cầu định kỳ còn treo
  của phiên trước. Server giữ tối đa một yêu cầu định kỳ đang chờ hoặc đang chạy.
  Nút **Lấy vị trí ngay** dùng hàng đợi cũ và được ưu tiên khi Chrome rảnh.
  Đã xác minh lượt khởi động nhận đủ danh sách 100 tàu ngay và lịch tiếp tục
  theo mốc 15 phút qua HTTP trên cổng tạm. Đã quan sát API server trên cổng 8770
  xếp lượt ngay sau khi người dùng khởi động lại.
- Tiện ích v2.4.8 bỏ lịch thu thập tự đặt trong Chrome. Khi chế độ Muse tắt, mỗi
  phút Chrome hỏi server và nhận danh sách tại lúc lấy việc. Giữ tối đa 5 tab nền.
  Hợp đồng trigger GitHub cũ vẫn dùng được khi chọn chế độ Muse. JSON có thể kèm mã
  lượt định kỳ và thời điểm nhận việc để hoàn tất đúng yêu cầu khi nhập lại tệp.
- Server kiểm tra Downloads lúc khởi động và mỗi 5 phút với lệnh vận hành. Tệp JSON
  đủ định dạng tên `run-YYYY-MM-DD-HHMMSS-n.json`, nguồn đúng và nội dung phù hợp
  được đưa vào `data/inbox/` rồi nạp. Tệp định dạng cũ được giữ riêng vì có kết quả
  chưa xác minh. Cùng `run_id` chỉ nạp một lần, kể cả đã nhận qua HTTP trước đó.
- Từng tàu chỉ thay tọa độ khi lần đọc hợp lệ mới hơn. Nếu thiếu thời điểm đọc,
  dùng giờ thu thập. Lượt lỗi giữ vị trí và mốc AIS trước đó. NGO QUYEN (`574000111`)
  và VIFISH 24 (`574952599`) vẫn nằm trong danh sách 100 tàu để theo dõi ca khó.
- Ca tra cứu v2.4.7 đã chạy thật cho hai tàu, kết quả 0/2 hồ sơ được xác minh cả
  tên và MMSI. Hồ sơ NGO QUYEN `shipid:897143` khớp tên và có IMO `8838946`, nhưng
  MMSI và thời điểm nhận vị trí trống, trang báo `Vessel is Out-of-Range`. MarineTraffic
  trả `No Records Found` khi người dùng tìm MMSI của VIFISH 24.
- Đã kiểm tra 35 bài Node, hai bài tích hợp trên cổng tạm và phát lại hai tệp Downloads
  trên bản sao SQLite. Tệp `run-2026-12-19-234417-246` có 5/100 tọa độ hợp lệ. Tệp
  `run-2026-12-20-000204-447` có 98/100. Cả hai ca khó giữ vị trí cũ sau khi phát lại.
  Tệp Downloads gốc và DB vận hành không bị sửa trong lúc thử.
- Người dùng tự khởi động và nạp lại tiện ích khi sẵn sàng. Phiên bản cuối đã
  xác nhận trực tiếp trong Chrome là v2.4.7 ở
  `C:\Users\viet cong\Downloads\chrome-extension-tau (6)\chrome-extension-tau`.
  Lệnh cập nhật và chạy tại [hướng dẫn vận hành](docs/VAN-HANH.md).

## Nhật ký MVP tối 19/12/2026

Người dùng đã yêu cầu triển khai toàn bộ MVP. Dùng lịch 15 phút cho giai đoạn MVP,
chạy thật 4 tàu trước rồi mới chạy toàn bộ 100 tàu. Giữ máy thức, Chrome chính mở và
server chạy. Mã nguồn ở `C:\trade-tracking`; bản chạy là `app.py serve --port 8770
--watch-minutes 5`. Cổng 8770 đã chuyển khỏi runner cũ và đã kiểm tra API trả 100 tàu.
Chrome chính đang nạp v2.4.5 từ
`C:\Users\viet cong\Downloads\chrome-extension-tau (6)\chrome-extension-tau`.
Mã nguồn mới nhất trong `chrome-extension-tau/` là v2.4.6, chưa nạp vào Chrome.

- Máy local chạy server và mở Chrome chính liên tục. Dùng lịch tự chạy 15 phút của
  tiện ích cho toàn bộ danh sách đang theo dõi, với tối đa 100 tàu mỗi lượt.
  Tiện ích đọc dấu tàu công khai và gửi JSON về `POST /api/ingest`. Luồng MVP chạy
  độc lập với Muse và dừng lượt thu thập nếu MarineTraffic hiện trang chặn.
- AIS Hub tại cổng 8770 giữ bản đồ vệ tinh, danh sách tàu và dấu vị trí như ảnh tham
  chiếu. Chọn tàu để đưa bản đồ đến vị trí và xem tên, MMSI, tọa độ, giờ thu thập.
  Người dùng giao phần thiết kế bổ sung của MVP cho trợ lý.
- Tra cứu hoặc thêm tàu bằng tên hay MMSI. Dùng vị trí gần nhất đang có khi tra cứu.
  Với tàu mới, xác định và lưu `shipid` để tiện ích mở đúng dấu; nếu trùng tên, cho
  người dùng chọn bằng MMSI. Đọc lại danh sách từ server ở đầu mỗi lượt thu thập.
- Hỗ trợ nhập hàng loạt bằng CSV hoặc điền nhiều dòng trên giao diện. Cho xem trước
  và báo rõ dòng lỗi, dòng trùng hoặc cần chọn tàu. Sau khi nhập có nút **Lấy vị trí
  ngay**. Server đưa yêu cầu vào hàng đợi để tiện ích xử lý và UI hiển thị kết quả.
  Dùng chung lượt lấy vị trí nếu tàu đã được xếp trong lượt định kỳ.
- Chỉ giữ vị trí thành công gần nhất của từng tàu. Khi có tọa độ mới hợp lệ của một
  tàu, lưu bản mới và xóa vị trí cũ của riêng tàu đó. Nếu lấy không thành công, giữ
  tọa độ và giờ thu thập của bản thành công gần nhất. Ví dụ lượt đầu A và B đều có
  vị trí; lượt hai chỉ A thành công thì A dùng vị trí mới, B giữ vị trí lượt đầu.
  Phạm vi dọn tọa độ cũ trong JSON gốc và bản sao lưu còn cần xác định khi triển khai.
- Tuổi AIS trên AIS Hub tự cập nhật giữa hai lượt thu thập. Tiện ích cần đọc tuổi
  AIS công khai của đúng tàu (ví dụ `Position received: 6 minutes ago`) và lưu cùng
  thời điểm đọc của tàu đó. UI lấy tuổi lúc đọc cộng thời gian thực đã trôi qua,
  ví dụ lúc đầu là 6 phút, sau 20 phút hiện khoảng 26 phút. Tính từ đồng hồ hiện tại
  để khi quay lại tab vẫn hiện đúng. Lượt thành công cập nhật cả tọa độ lẫn mốc tuổi
  AIS; nếu lượt lấy vị trí lỗi thì giữ mốc cũ và tiếp tục tính tuổi từ mốc đó. Nếu
  lấy được vị trí nhưng trang chưa hiển thị tuổi AIS, ghi chưa rõ thời điểm AIS.
  Lịch lấy vị trí trong MVP là 15 phút một lượt. `ais_received_at` giữ hợp đồng cũ
  dùng giờ thu thập; tuổi AIS đọc công khai có mốc riêng. Nếu tab bản đồ nền chỉ
  hiện dấu tàu, tiện ích đóng tab bản đồ và đọc `Position received` ở hồ sơ công
  khai của đúng MMSI. Tổng cộng không quá 5 tab nền.

Lượt Chrome thật `run-2026-12-19-232819-353` trả 4/4 tọa độ, 4/4 mốc AIS. Hồ sơ
VINASHINE 666 báo 4 phút và THUAN TRUNG 16 báo 6 phút tại lúc đọc. Trang AIS Hub
được thấy hiển thị 5 và 7 phút sau đó khi vẫn cùng lượt dữ liệu. Hai tàu thử còn lại
có tuổi khoảng 17 và 22 giờ. Đã quan sát nhập CSV trên UI với 1 dòng hợp lệ, 1 dòng
trùng, 1 dòng sai và gửi yêu cầu thật lấy vị trí P1 thành công. Tra cứu công khai
`BATAVIA EXPRESS` trả hai shipid, trong đó `686512` xác minh được MMSI `563213100`.

Server giữ vị trí thành công gần nhất trong bảng quan sát. Dữ liệu JSON gốc và bản
sao lưu để đối chiếu được giữ riêng. Bản sao trước khi chuyển là
`local-history/before-mvp-20261219-231629.db`; toàn vẹn SQLite đạt khi sao lưu.
Lượt Chrome thật toàn danh sách `run-2026-12-19-233241-624` có 98/100 tọa độ hợp lệ
và 98/100 mốc AIS; AIS Hub hiển thị đúng các số này. VIFISH 24 (`574952599`) thiếu
shipid sau khi thử tra theo cả tên lẫn MMSI. NGO QUYEN (`574000111`, shipid `897143`)
chưa hiện dấu đúng hạn, kể cả khi lấy riêng. Cả hai giữ vị trí của `run-2026-12-19-1832`.
98 tàu thành công còn đúng vị trí mới nhất trong bảng quan sát. SQLite toàn vẹn đạt.

### Hai tàu tạm dừng thử lại theo yêu cầu người dùng

| Tàu | Bằng chứng hiện có | Vị trí đang giữ từ lượt `run-2026-12-19-1832` |
|---|---|---|
| VIFISH 24 (`574952599`) | Thiếu shipid. Tra cứu công khai theo tên và MMSI chưa có kết quả đã xác minh. | `14.57106, 109.061915` |
| NGO QUYEN (`574000111`, shipid `897143`) | Hết hạn vì không có dấu tàu duy nhất khớp shipid. Lượt thử riêng `run-2026-12-19-233620-971` cho cùng lỗi. Nguyên nhân gốc còn mở. | `14.571168, 109.06228` |

Tạm dừng yêu cầu lấy vị trí và tra cứu riêng cho hai tàu này để trao đổi nguyên nhân với
người dùng. Hai tàu vẫn nằm trong danh sách theo dõi và server giữ vị trí cũ của từng tàu.

### Phần còn mở của MVP

Lịch Chrome đang bật 15 phút và báo lượt kế tiếp 23:44:06. Lúc 23:38, `/health` trả `ok`
và lượt 100 tàu gần nhất vẫn là lượt chạy ngay lúc 23:32. Lượt tự động còn chờ xác minh.
Tra theo MMSI đã quan sát thấy kết quả công khai có dạng `563213100(MMSI)`, khác
hình thức `MMSI 563213100` trong hồ sơ. Mã v2.4.6 xử lý cả hai dạng và cần nạp lại,
thử thật một lượt tra cứu. Giữ Chrome chạy v2.4.5 đến sau lượt tự động 23:44 để giữ
mốc lịch hiện tại. Bộ Node hiện đạt 31/31, gồm kiểm tra lịch 15 phút, đọc hồ sơ công
khai và định dạng kết quả tìm theo MMSI. Hai bài thử HTTP/SQLite tạm đã chạy đạt trong phiên.

## Trạng thái bàn giao trước MVP

| Thành phần | Trạng thái đã kiểm tra |
|---|---|
| Mã nguồn | Bản sao Git độc lập của `vietc3k49-design/trade-tracking`, nhánh `main`, mốc `a29c0ab`. Các tệp mới được lưu cục bộ. Chưa push. |
| Tiện ích | `chrome-extension-tau/`, Manifest V3, v2.3.0. Khi gom dự án, cả 7 tệp trùng bản đã sửa ở Downloads. |
| DB tại thời điểm sao lưu | `data/vessels.db` sao lưu bằng SQLite, kiểm tra toàn vẹn đạt. Có 100 tàu, 436 quan sát, 21 lần chạy và 21 payload gốc. |
| Danh sách | 100 dòng trong `data/danh-sach-tau.txt` khớp thứ tự và định danh của bản nhúng. 99 tàu có shipid. VIFISH 24, MMSI `574952599`, chưa có shipid. |
| Chrome thật | Đo trực tiếp 4 tàu trong 4 tab nền qua hàm đọc dấu tàu. Mỗi tàu trả hai mẫu khớp, cả 4 tab tự đóng. Chưa xác nhận chu kỳ thật từ popup v2.3.0 đến DB đang chạy. |
| Kiểm thử trong dự án | 27/27 kiểm thử Node đạt. Phát lại dữ liệu 4 tàu qua mã chu kỳ, HTTP và SQLite tạm đạt. Gửi hai lần vẫn có 1 run, 4 quan sát. Chưa chạy 100 tàu thật trên v2.3.0. |

### Thư mục đang chạy và bản mới

Lúc gom dự án, tiến trình `python runner.py` trên cổng 8770 xuất phát từ
`C:\Users\viet cong\trade-tracking`. Chrome chính từng nạp tiện ích từ
`C:\Users\viet cong\Downloads\chrome-extension-tau (6)\chrome-extension-tau`.
Phiên bản quan sát trước khi sửa là 2.1.0. Tệp ở đó đã nâng lên 2.3.0,
chưa xác nhận Chrome tải lại. Không có thao tác đổi đường dẫn Chrome hay khởi động lại runner
khi gom dự án. Hai bản trên đĩa có thể thay đổi độc lập, kể cả dữ liệu SQLite.

**Việc tiếp theo khi chuyển sang chạy tại đây** là kiểm tra dữ liệu mới từ runner cũ,
chuyển sang một runner duy nhất và một tiện ích duy nhất, sau đó chạy test 4 tàu, kiểm tra
JSON và DB như [hướng dẫn vận hành](docs/VAN-HANH.md). Kiểm tra lại token và chế độ Muse
nếu đổi thư mục nạp tiện ích. GitHub và lịch Muse chưa được chỉnh trong lần bàn giao này.

## Mục tiêu và luồng dữ liệu

Theo dõi danh sách cố định 100 tàu mỗi giờ, miễn phí. Giao diện AIS Hub tại
[127.0.0.1:8770](http://127.0.0.1:8770/) tự làm mới mỗi 10 giây. Chỉ cần tên, MMSI,
shipid và tọa độ. Tên cùng các mã lấy từ danh sách. Bản đồ cung cấp vị trí.

1. Theo thiết kế người dùng mô tả, Muse chạy mỗi giờ và ghi `data/trigger.json` vào repo
   GitHub private bằng token chỉ có quyền đọc/ghi Contents trên repo đó. Ví dụ đã thấy trên đĩa
   là `{"run_id":"trigger-2026-12-19-2058","requested_at":"2026-12-19T20:58:36+07:00","limit":100,"source":"muse-cron"}`.
2. Khi bật chế độ Muse, extension kiểm tra trigger qua GitHub mỗi phút bằng token **chỉ đọc**
   riêng. Lưu `last_trigger_run_id` trước khi chạy để tránh lặp. Nếu tắt chế độ Muse, lịch cục bộ
   chạy mỗi 60 phút khi Chrome mở. Không khởi tạo thêm lịch chạy song song.
3. Lấy danh sách từ `GET /api/danh-sach`, lỗi thì dùng `danh-sach-fallback.js`.
   Mỗi dòng gốc có dạng `MMSI | Tên | shipid`. Nếu đổi danh sách, đối chiếu lại bản nhúng.
   Tôn trọng `limit`. Test 4 lấy 4 dòng đầu và gửi kết quả giống chu kỳ thường.
4. Mỗi worker mở một tab nền theo `/en/ais/home/zoom:17/shipid:<id>`. Tối đa 5 tab,
   nghỉ 1–2 giây giữa các tàu. Hạn tạo 5 giây, tải 15 giây, đọc dấu 10 giây.
   Đóng tab trong `finally`. Dừng cả hàng đợi khi gặp trang chặn hoặc người dùng bấm Dừng.
5. Extension POST JSON tới `http://127.0.0.1:8770/api/ingest`. Khi POST lỗi, tải
   `run-*.json` về Downloads. Runner Python stdlib dùng cấu hình `cron-github`,
   `git pull --ff-only` và nạp `data/inbox/` mỗi 5 phút. Runner không tự quét Downloads.
   Chế độ trả phí `useapi` là mã cũ, đang tắt.

## Quyết định về tọa độ

Chrome cloud và Playwright local từng bị Cloudflare chặn. Chrome chính của người dùng
hiển thị được bản đồ công khai. Không dùng dịch vụ trả phí, API ẩn, proxy, giả fingerprint,
giải CAPTCHA hay đọc trường Lat/Long bị khóa.

- Bản cũ dùng `centerx/centery` từ URL chỉ có một số thập phân. Các lần đo P1 bằng tâm
  cửa sổ và trừ sidebar 400 px cho kinh độ 106.7471 và 106.2047. Phương án trừ 200 px
  được nhắc ở v2.2, chưa có kết quả kiểm chứng. Bản trong thư mục (6) ban đầu là v2.1.0.
- Trên trang thật, URL có thể tự đổi từ zoom 17 xuống 10. Tab nền và tab đang hiển thị
  có thể đặt dấu chọn ở vị trí khác nhau. Hai tàu sát nhau từng trả cùng tọa độ.
- v2.3.0 dùng `map-marker.js` trong ngữ cảnh trang. Xác định duy nhất `#ship<shipid>`
  trong `#map_canvas`, tìm phần tử `.leaflet-marker-icon`, rồi đối chiếu với
  `getElement()` của lớp trên `window.mtMap`. Chỉ đọc `getLatLng()` của dấu khớp.
  Dùng `latLngToContainerPoint()` để kiểm tra tâm dấu, dung sai 1,5 px mỗi trục.
  Pixel chỉ phục vụ đối chiếu. [Tài liệu Leaflet](https://leafletjs.com/reference.html#marker-getlatlng).
- Hai lần đọc liên tiếp phải giống nhau, tọa độ phải hợp lệ. Đối chiếu MMSI trên trang
  khi thấy. Nếu thanh bên chưa hiện, mẫu đo có thể có `mmsi: null`. Bản ghi cuối dùng
  MMSI từ danh sách. Nếu thấy sai MMSI hoặc hết hạn mà không xác minh được dấu, trả lỗi.
- Hiện JSON làm tròn 4 chữ số thập phân. Đã bàn phương án lưu nguyên độ chính xác và
  chỉ làm tròn trên UI. Chưa đổi chính sách này trong mã 2.3.0.

### Mẫu đo thực tế ngày 19/12/2026 ở zoom 10

| Tên | MMSI | shipid | Vĩ độ gốc | Kinh độ gốc |
|---|---|---|---:|---:|
| P1 LUOI 82 B12 75 | 574710294 | 6659092 | 17.84251 | 106.47191 |
| RAP GHE 38 A25 | 574565562 | 7065150 | 18.304646 | 106.14114 |
| VINASHINE 666 | 574014764 | 7652596 | 17.927692 | 106.5159 |
| THUAN TRUNG 16 | 574403259 | 9517162 | 17.929899 | 106.51498 |

Mẫu P1 cách mốc tham khảo `17.8424, 106.4718` khoảng 17 m. Chênh lệch này chưa xác định
sai số thực tế của tín hiệu. Không dùng các mẫu lịch sử làm vị trí hiện tại. Các dòng báo
thiếu dấu lúc zoom 17 trong trang đo thử là trạng thái tải tạm thời. Sau đó cả 4 dấu
đều xuất hiện. Mẫu dùng để phát lại nằm tại `tests/markers-2026-12-19.json`.

## Hợp đồng dữ liệu và điểm cần nhớ

- Giữ `run_id`, `collected_at`, `source`, `vessels[]` và các khóa của `emptyRecord()`.
  Mã run kết quả có dạng `run-YYYY-MM-DD-HHmm` theo giờ Việt Nam, độc lập với mã trigger.
  Hai lượt trong cùng phút có thể trùng mã.
- `status="ok"` đi với `coordinate_source="marinetraffic_map"` và
  `ais_received_at=collected_at`. Giá trị này là giờ thu thập, không cam kết thời điểm
  tàu phát tín hiệu. Speed, course, heading, trạng thái hành trình, mớn nước, cảng và
  các mốc hành trình để null. Lỗi trả `error` cùng `lat`, `lon`, `ais_received_at` null.
- Server dùng khóa `(mmsi, ais_received_at)`, thay thời gian thiếu bằng giờ thu thập
  khi nạp. UI lấy quan sát thành công gần nhất. Không diễn giải một lần lỗi là tọa độ mới.
- Bản cũ v1.6 trong Downloads (3) từng thử đọc AIS và hành trình. Phạm vi hiện tại
  đã bỏ các trường đó. Không trộn các bản cài cũ. Bản sao trước khi sửa và 13 JSON
  lịch sử được lưu tại `local-history/`, ngoài Git và ngoài inbox.
- Cổng 8770 từng trả 404 cho `GET /api/danh-sach`, trong khi mã trên đĩa có route
  và bài kiểm tra cổng tạm trả 200. Cần kiểm tra đúng tiến trình khi chuyển. Dùng POST
  để kiểm tra ingest. GET trên `/api/ingest` không kiểm chứng được POST.
- Token của Muse, token chỉ đọc trên Chrome, biến `INGEST_TOKEN` và cookie không nằm
  trong bộ nhớ dự án. Không ghi các giá trị này vào tài liệu.
