# Theo dõi tàu MarineTraffic v2.6.4

Tiện ích dành cho Chrome với Manifest V3. Mỗi lần chạy lấy tọa độ từ dấu tàu trên
bản đồ công khai. Tên, MMSI và shipid lấy từ danh sách của AIS Hub. Từ v2.5.0 tiện ích
đọc thêm nhãn loại tàu công khai (ví dụ `Bulk Carrier`) cho tàu nào server báo chưa có nhãn.

## Vai trò tầng 2 (v2.6.1)

- Server đọc vị trí từ Open Waters API trước. Tiện ích chỉ nhận (qua lượt `scheduled`
  và yêu cầu `position` như cũ) những tàu server chưa đọc được. Hợp đồng job và JSON ingest không đổi.
- Tàu có thể được thêm chỉ bằng MMSI + tên, nên có tàu đến với `shipid: null`.
  Khi đó, nếu tàu có MMSI 9 chữ số và tên thật (không rỗng, không trùng MMSI, không phải
  tên tạm `Tàu`/`Vessel`), tiện ích tra shipid công khai bằng `lookupByNameAndMmsi`:
  chỉ nhận khi **đúng một** hồ sơ công khai khớp cả tên đã chuẩn hóa và MMSI.
  Tra được thì đọc bản đồ bằng shipid đó và ghi `shipid` (số) vào bản ghi để server lưu.
  Không tra được thì bản ghi lỗi `khong tra duoc shipid: <lý do>` và không mở tab bản đồ.
  Thiếu MMSI hợp lệ hoặc tên thật thì vẫn báo `chua co shipid`, không tra.
- Giới hạn khi tra: dùng chung làn tab của lượt đang chạy (tối đa 3 tab song song, mỗi tàu
  một tab tại một thời điểm, tab tìm kiếm/hồ sơ đóng xong mới mở tab bản đồ, đóng cả khi lỗi);
  mỗi bước giữ hạn cứng cũ (tạo tab 5 giây, tải 30 giây, đọc tìm kiếm 10 giây, đọc hồ sơ 8 giây);
  thêm hạn chung 90 giây cho mỗi tàu (kiểm tra giữa các bước) và tối đa 10 tàu cần tra mỗi lượt
  (tàu còn lại báo `khong tra duoc shipid: da tra du 10 tau trong luot nay` và được tra ở lượt sau).
  Nút **Dừng** và trang chặn dừng việc tra ngay ở bước kế tiếp.
- Bộ nhớ đệm: shipid tra được giữ suốt đời service worker (không tra lại trong cùng lượt).
  Tra thất bại thì chờ 6 giờ mới tra lại; danh sách lỗi lưu ở `chrome.storage.local`
  (`shipid_lookup_failed`, tối đa 500 tàu) để worker khởi động lại vẫn nhớ. Lỗi tạm do
  hết slot tab hoặc do bấm Dừng không bị giữ 6 giờ.
- Popup khi test 4 tàu ghi thêm `shipid moi <số>` cho tàu vừa được tra shipid.

## Cập nhật và kiểm tra

1. Giữ nguyên thư mục tiện ích đang dùng để giữ cấu hình và token đã lưu.
   Nếu dùng bản ZIP, chép các tệp bên trong thư mục `chrome-extension-tau`
   vào thư mục có `manifest.json` hiện tại, bao gồm `map-marker.js`, `panel-fields.js`, `public-search.js`
   và `vessel-type.js`.
2. Vào `chrome://extensions`, tải lại **Theo doi tau MarineTraffic**. Kiểm tra phiên bản 2.6.4 (từ 2.5.1 chỉ mở tối đa 3 tab song song).
   v2.6.2: chỉ trả bảng tàu sớm khi đã hiện phần hành trình; nếu chưa hiện thì chờ tối đa 5 giây
   (trước đây bảng thiếu hành trình mà đứng yên 3 lần đọc là trả luôn, làm mất cảng đi/ATD/cảng đến).
   v2.6.3: mỗi lần đọc bản đồ có hạn riêng 4 giây; một lần đọc bị treo sau khi tọa độ đã ổn định vẫn trả tọa độ.
   v2.6.4: chưa thấy bảng tàu nào thì chờ tới hạn chung 15 s (không chỉ 5 s), lần đọc treo thì đọc lại;
   thiếu bảng thì ghi "[tau] <mmsi> khong thay bang tau" vào console service worker.
3. Chọn **Chạy ngay: test 4 tàu đầu**. Khi chạy xong, mở lại popup để xem
   tọa độ hoặc lý do lỗi của từng tàu. Nút này gửi kết quả qua cùng đường
   với chu kỳ thường. Server xếp lượt đầu khi khởi động và tiếp tục mỗi 60 phút.
   **Dừng chu kỳ đang chạy** dừng lượt hiện tại và đóng tab do tiện ích mở.

## Cách xác định tọa độ

- Mỗi lô xử lý tối đa 3 tàu song song (giới hạn 5 tab nền của dự án vẫn được giữ). Tiện ích đóng các tab của lô trước và nghỉ
  1–2 giây trước khi mở lô tiếp theo.
- Trong `#map_canvas`, tìm đúng một dấu đang hiển thị có ID `ship<shipid>`.
  Đối chiếu phần tử chứa dấu với `getElement()` của lớp Leaflet trên `window.mtMap`.
  Chỉ đọc `getLatLng()` của lớp khớp. Kiểm tra lại bằng `latLngToContainerPoint()`
  để điểm neo chiếu về đúng tâm dấu trên màn hình.
- Hai lần đọc liên tiếp phải giống nhau trước khi làm tròn 4 chữ số thập phân.
  Zoom 10 vẫn dùng được. Độ chính xác phụ thuộc vào dữ liệu bản đồ và thời điểm tàu phát vị trí.
- Nếu trang hiện MMSI khác danh sách, thiếu dấu, điểm neo lệch hoặc trang đổi cấu trúc,
  bản ghi lỗi để trống tọa độ. Không thay bằng tâm cửa sổ, tọa độ từ URL hay số trên thanh bên.
  Từ v2.4.15, khi không thấy dấu tàu trên bản đồ tiện ích báo rõ `khong co dau tau tren ban do`
  (hoặc `co nhieu dau tau trung shipid` nếu trùng nhiều dấu); trên AIS Hub các trường hợp thiếu dữ liệu
  từ MarineTraffic được xếp vào nhóm **Chưa rõ**, tách riêng với nhóm **Lỗi** hệ thống.
- Giới hạn chờ tạo tab 5 giây, tải trang 30 giây. Sau khi bản đồ tải, tiện ích dành tối đa
  15 giây để xác nhận dấu tàu (v2.5.2); đọc trang tìm kiếm và hồ sơ vẫn trong 10 giây.
  Khi gặp trang chặn, tiện ích dừng chu kỳ và tạm ngừng lịch. MarineTraffic được dùng ở chế độ công khai.
- Đọc tuổi AIS ở bản đồ nếu hiện. Nếu chưa có dòng tuổi AIS, đóng tab bản đồ rồi mở
  hồ sơ công khai của cùng shipid và kiểm tra MMSI trước khi đọc `Position received`.
  Từ v2.4.16, trong lượt thu thập nếu tàu thiếu tên thật (rỗng, trùng MMSI hoặc tên tạm dạng `Tàu`/`Vessel`),
  tiện ích cũng bổ sung tên từ hồ sơ công khai cùng lúc; đồng thời kiểm tra và chạy ngay yêu cầu ưu tiên
  (tra cứu / lấy vị trí) ngay cả sau lô cuối cùng của lượt định kỳ.

## Trường công khai của bảng tàu (v2.6.0)

- Mỗi lượt, sau khi tọa độ dấu tàu ổn định, tiện ích đọc chữ hiển thị của bảng tàu
  (shadow DOM mở) trên chính tab bản đồ. Chỉ nhận khi MMSI trong bảng khớp tàu đang đọc;
  nếu không khớp, mọi trường dưới đây là `null`. Tọa độ vẫn chỉ lấy từ dấu tàu, không đọc dòng Lat/Long.
- Chờ bảng hiện đủ thêm tối đa 3 giây, trong hạn 15 giây sẵn có: bảng phải có
  `Latest AIS information` và không đổi qua 2 lần đọc (đã có hành trình tới dòng ETA) hoặc 3 lần đọc.
  Hết hạn thì dùng bảng đọc được gần nhất.
- Khóa điền thêm: `speed_kn`, `course_deg`, `heading_deg`, `nav_status`, `draught_m`,
  `origin_port`, `atd`, `destination_port`, `eta` (ETA báo cáo `Rep. ETA`) và khóa mới `imo`
  (kiểm tra số kiểm), `callsign`, `flag`, `origin_locode`, `destination_locode`, `ais_source`
  (`Roaming`/`Terrestrial`/`Satellite`). Ngày giờ theo ISO 8601 kèm múi giờ hiển thị
  (ví dụ `2026-12-13T05:54:00-08:00`); không có múi giờ thì `null`. Thiếu, `-` hoặc khóa thì `null`.
- Không bao giờ đọc giá trị trường khóa `Upgrade to unlock` (Load status, Lat/Long, Calc. ETA...).
- Từ v2.6.1 đã bỏ khóa tạm `panel_text`: chữ bảng (tối đa 3000 ký tự) chỉ dùng nội bộ để tách trường,
  không gửi trong JSON. Mọi trường đã tách giữ nguyên. `nav_status` giữ nguyên văn bảng
  (ví dụ `Class B`; server tự quy về `null` nếu cần).
- Cảng đến có thể nằm sau ngày ATD (`ATD <ngày> <cảng đến> <LOCODE>`, đo trên trang thật 21/12/2026);
  `Unknown` nghĩa là không khai cảng đến và trả `null`.
- Nếu bản đồ không hiện tuổi AIS, dùng dòng `AIS ... ago` trong bảng của đúng tàu trước khi mở hồ sơ.
- Popup khi test 4 tàu hiện thêm tốc độ, trạng thái, cảng đi → cảng đến và ETA nếu đọc được.

## Nhãn loại tàu

- Chỉ thêm khóa `vessel_type` khi danh sách từ server có khóa này rỗng cho tàu đó. Tàu đã có nhãn
  và server cũ (không gửi khóa này) thì không thêm khóa và không mở hồ sơ.
- Đọc trước ở bảng tàu trên chính tab bản đồ đang mở (bảng nằm trong shadow DOM mở):
  dòng ngay dưới tên tàu, và chỉ nhận khi MMSI trong bảng khớp tàu đang đọc. Sau khi tọa độ
  ổn định, tiện ích chờ bảng thêm tối đa 3 giây (dùng chung lần chờ bảng tàu ở trên).
- Nếu chưa có nhãn, đọc dòng `Vessel type` ở hồ sơ công khai của cùng shipid. Mỗi tàu chỉ
  mở hồ sơ vì lý do này tối đa một lần mỗi 6 giờ.
- JSON thêm khóa `vessel_type` (nguyên văn nhãn) khi đọc được. Server gom nhãn về 4 nhóm
  Container, Tàu rời, Sà lan, Others. Không đọc các trường khóa `Upgrade to unlock`.

## Lịch và dữ liệu

- Server xếp lịch định kỳ 60 phút. Tiện ích nhận lượt từ AIS Hub khi Chrome mở.
  Kết nối Muse cũ vẫn có thể chọn trong popup để nhận lịch theo trigger GitHub.
- Tiện ích kiểm tra lượt định kỳ, yêu cầu tra cứu và lấy vị trí ngay từ AIS Hub mỗi phút.
  Kết quả yêu cầu giữ trạng thái trong tab **Yêu cầu** trên AIS Hub.
- Khi thu thập, tiện ích gửi số tàu đã xử lý, số thành công và số lỗi để server in
  vào PowerShell. Nếu mất kết nối, tiện ích tiếp tục thu thập và lưu JSON dự phòng.
- Danh sách lấy từ `GET http://127.0.0.1:8770/api/danh-sach`. Nếu không có,
  tiện ích dùng `danh-sach-fallback.js`. Trong danh sách nhúng có 100 tàu,
  riêng VIFISH 24 chưa có shipid nên tiện ích thử tra shipid công khai như mục tầng 2.
- Kết quả gửi tới `POST http://127.0.0.1:8770/api/ingest`. Từ v2.5.3, tiện ích
  vẫn dùng token server đã lưu từ bản cũ nếu có. Nếu gửi lỗi, tệp `run-*.json` được lưu vào Downloads.
  Server tự chuyển tệp hợp lệ vào `trade-tracking\data\inbox\` và nạp theo `run_id`.
- Thứ tự khóa bản ghi: `mmsi, name, shipid, status, ais_received_at, lat, lon, coordinate_source,
  speed_kn, course_deg, heading_deg, nav_status, draught_m, origin_port, atd, destination_port, eta,
  imo, callsign, flag, origin_locode, destination_locode, ais_source`, rồi (bản ghi ok)
  `position_read_at, ais_age_seconds_at_read` và có thể `ais_age_read_at`, `vessel_type`;
  bản ghi lỗi thêm `error`. `shipid` luôn có mặt (`null` nếu chưa biết).
- Giữ các khóa JSON cũ. Với bản ghi `ok`, `ais_received_at` là giờ thu thập theo
  hợp đồng cũ. Tuổi AIS dùng `ais_age_seconds_at_read` và giờ đọc tương ứng.
  Với bản ghi lỗi, hai tọa độ và `ais_received_at` đều là `null`.
