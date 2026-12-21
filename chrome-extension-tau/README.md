# Theo dõi tàu MarineTraffic v2.5.3

Tiện ích dành cho Chrome với Manifest V3. Mỗi lần chạy lấy tọa độ từ dấu tàu trên
bản đồ công khai. Tên, MMSI và shipid lấy từ danh sách của AIS Hub. Từ v2.5.0 tiện ích
đọc thêm nhãn loại tàu công khai (ví dụ `Bulk Carrier`) cho tàu nào server báo chưa có nhãn.

## Cập nhật và kiểm tra

1. Giữ nguyên thư mục tiện ích đang dùng để giữ cấu hình và token đã lưu.
   Nếu dùng bản ZIP, chép các tệp bên trong thư mục `chrome-extension-tau`
   vào thư mục có `manifest.json` hiện tại, bao gồm `map-marker.js`, `public-search.js`
   và `vessel-type.js`.
2. Vào `chrome://extensions`, tải lại **Theo doi tau MarineTraffic**. Kiểm tra phiên bản 2.5.3 (từ 2.5.1 chỉ mở tối đa 3 tab song song).
3. Chọn **Chạy ngay: test 4 tàu đầu**. Khi chạy xong, mở lại popup để xem
   tọa độ hoặc lý do lỗi của từng tàu. Nút này gửi kết quả qua cùng đường
   với chu kỳ thường. Server xếp lượt đầu khi khởi động và tiếp tục mỗi 60 phút.
   **Dừng chu kỳ đang chạy** dừng lượt hiện tại và đóng tab do tiện ích mở.

## Cách xác định tọa độ

- Mỗi lô xử lý tối đa 5 tàu song song. Tiện ích đóng các tab của lô trước và nghỉ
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

## Nhãn loại tàu

- Chỉ đọc khi danh sách từ server có khóa `vessel_type` rỗng cho tàu đó. Tàu đã có nhãn
  và server cũ (không gửi khóa này) thì tiện ích không đọc gì thêm.
- Đọc trước ở bảng tàu trên chính tab bản đồ đang mở (bảng nằm trong shadow DOM mở):
  dòng ngay dưới tên tàu, và chỉ nhận khi MMSI trong bảng khớp tàu đang đọc. Sau khi tọa độ
  ổn định, tiện ích chờ bảng thêm tối đa 3 giây.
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
  riêng VIFISH 24 chưa có shipid nên sẽ báo lỗi.
- Kết quả gửi tới `POST http://127.0.0.1:8770/api/ingest`. Từ v2.5.3, tiện ích
  vẫn dùng token server đã lưu từ bản cũ nếu có. Nếu gửi lỗi, tệp `run-*.json` được lưu vào Downloads.
  Server tự chuyển tệp hợp lệ vào `trade-tracking\data\inbox\` và nạp theo `run_id`.
- Giữ các khóa JSON cũ. Với bản ghi `ok`, `ais_received_at` là giờ thu thập theo
  hợp đồng cũ. Tuổi AIS dùng `ais_age_seconds_at_read` và giờ đọc tương ứng.
  Với bản ghi lỗi, hai tọa độ và `ais_received_at` đều là `null`.
