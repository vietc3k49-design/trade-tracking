# Bộ nhớ dự án MarineTraffic

Cập nhật ngày 20/12/2026 theo giờ Việt Nam. Thư mục làm việc là `C:\trade-tracking`.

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
  API các nguồn chỉ trả máy bay đang phát tín hiệu, không trả vị trí cuối, nên **server phải tự lưu vị trí cuối và vệt
  bay** từ các lượt gọi 30 giây. "API trả trống" = "đang không phát", không phải "nguồn không phủ".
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
