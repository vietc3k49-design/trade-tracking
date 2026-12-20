# Vận hành dự án tại C:\trade-tracking

[Trở về bộ nhớ dự án](../MEMORY.md) · [Chi tiết tiện ích](../chrome-extension-tau/README.md)

## Chạy MVP trên máy local

Với Chrome chính đang nạp tiện ích từ Downloads, cập nhật tệp trong chính thư mục đó
để giữ cấu hình đã lưu. Chạy một lần trong PowerShell.

```powershell
cd 'C:\trade-tracking'
$aisExtensionDir = Join-Path $env:USERPROFILE 'Downloads\chrome-extension-tau (6)\chrome-extension-tau'
if (-not (Test-Path -LiteralPath (Join-Path $aisExtensionDir 'manifest.json') -PathType Leaf)) {
    throw 'Kiem tra duong dan tai trang chi tiet tien ich Chrome.'
}
Copy-Item -Path '.\chrome-extension-tau\*.js', '.\chrome-extension-tau\popup.html', '.\chrome-extension-tau\manifest.json' -Destination $aisExtensionDir -ErrorAction Stop
```

Trong `chrome://extensions`, bấm **Tải lại** ở tiện ích **Theo doi tau MarineTraffic**
và xác nhận phiên bản **2.4.15**. Nếu Chrome dùng thư mục khác, sửa `$aisExtensionDir`
theo đường dẫn trên trang chi tiết. Trong popup, để **Muse kích hoạt qua GitHub** tắt
khi dùng lịch server.

```powershell
cd 'C:\trade-tracking'
python -B -u app.py serve --port 8770 --watch-minutes 5
```

Mở [AIS Hub](http://127.0.0.1:8770/). Giữ máy thức, Chrome chính và PowerShell
đang chạy. Server xếp lượt đầu ngay khi khởi động xong và tiếp tục theo mốc 60 phút.
Chrome hỏi hàng đợi ngay khi tải lại tiện ích và mỗi phút khi đang mở. Khi Chrome bận hoặc chưa mở, server
giữ tối đa một lượt định kỳ đang chờ hoặc đang chạy. Nút **Lấy vị trí ngay** xếp
yêu cầu riêng giữa hai lượt. Dừng server bằng `Ctrl+C`. Khi mở lại, mốc 60 phút
bắt đầu lại. Lượt Chrome đã nhận có thể hoàn tất và lưu JSON dự phòng khi server tắt.
Khi MarineTraffic hiện trang chặn, tiện ích dừng lượt hiện tại. Sau khi trang công khai
truy cập lại bình thường, một lượt thử 4 tàu thành công cho phép Chrome nhận việc trở lại.

Chrome thu thập theo từng lô tối đa 5 tàu và chờ đóng tab của lô trước khi mở lô mới.
Khi nhận lượt, PowerShell hiện `[Thu thap] Da xu ly N/T tau` kèm số thành công và lỗi.
Nếu lô còn chờ, Chrome gửi lại tiến độ mỗi 15 giây. Server in `Da nap` sau khi lưu kết quả.
Các lượt thăm dò HTTP thành
công của giao diện và tiện ích được ẩn bớt để dễ theo dõi tiến độ.

Tìm tàu đã lưu bằng tên hoặc MMSI. Để tra cứu bằng cả hai, nhập tên ở ô đầu và
MMSI ở ô **MMSI đối chiếu**, rồi bấm **Tìm trên MarineTraffic**. Chrome ưu tiên
kết quả theo tên và đọc hồ sơ công khai để đối chiếu MMSI. Nếu cần, tiện ích tìm
theo MMSI rồi đối chiếu tên. Khi điền cả hai, chỉ một hồ sơ xác minh được cả tên
và MMSI mới xuất hiện để chọn trong mục **Yêu cầu**. Chọn **Kiểm tra Ship ID** trên
một tàu đã lưu để gửi lại yêu cầu tra cứu bằng định danh đang có. Hộp
**Thêm tàu** nhận nhiều dòng hoặc CSV có các cột `mmsi,name,shipid` (thêm `group,label` nếu muốn), trong đó có thể
dùng link MarineTraffic ở cột `shipid`. Dùng **Lưu và lấy vị trí ngay** để gửi yêu cầu
cho các dòng đã xác định được tàu. Giao diện gồm 2 tab (**Tất cả** | **Yêu cầu**): tab
**Yêu cầu** hiển thị kết quả từng yêu cầu; giới hạn 100 tàu đã được gỡ bỏ và mọi tàu thêm
mới mặc định đều được theo dõi định kỳ. Trên mỗi tàu có nút **Xóa tàu** trực tiếp: xóa tàu,
lịch sử tọa độ và các job `position` đang chờ, đồng thời ghi MMSI vào bảng `deleted_vessels`
để chống tự nạp lại khi đồng bộ danh sách hoặc nhận run cũ (chỉ thêm lại được khi người dùng
chủ động nhập qua **Thêm tàu**). Bản cập nhật này chỉ thay đổi server/UI; tiện ích Chrome giữ
nguyên phiên bản **2.4.15**.

Mỗi dòng trong hộp **Thêm tàu vào AIS Hub** có thêm ô **Nhóm** (Tự động / Sà lan / Tàu rời /
Container / Others) và ô **Nhãn riêng (Others)**, chỉ nhập được khi chọn Others, tối đa 60 ký tự.
Chọn nhóm ở đây tương đương bấm **Sửa nhãn** sau khi lưu. Để **Tự động** thì server gom nhóm
theo nhãn loại tàu công khai của MarineTraffic. Dòng thiếu shipid phải tra cứu MarineTraffic
trước nên nhóm chưa được lưu; chọn lại nhóm sau khi tra cứu xong. CSV dán vào hoặc tải
lên nhận thêm hai cột cuối tùy chọn: `mmsi,name,shipid,group,label` (tên cột có thể viết `nhóm`,
`nhãn riêng`). Cột nhóm nhận mã (`barge`, `bulk`, `container`, `other`) hoặc tên tiếng Việt
(Sà lan, Tàu rời, Container, Others), không phân biệt hoa thường và dấu. Có nhãn riêng mà để
trống nhóm thì hiểu là Others; nhãn riêng đi kèm nhóm khác Others bị báo lỗi. `POST /api/import` nhận thêm hai trường tùy chọn
`group` và `label` trên mỗi phần tử `rows`; không gửi thì hoạt động như cũ.

Tuổi AIS trên bản đồ tính từ nhãn công khai tại thời điểm đọc và đồng hồ hiện tại.
Khi bảng AIS chưa xuất hiện trên bản đồ ở tab nền, tiện ích lấy dòng công khai
`Position received` trong hồ sơ có cùng shipid và MMSI.
Vị trí cũ của một tàu bị thay khi server nhận tọa độ hợp lệ với thời điểm đọc mới hơn.
Dữ liệu cũ dùng giờ thu thập nếu thiếu thời điểm đọc. Lượt lỗi giữ vị trí và mốc tuổi
AIS thành công trước đó. JSON gốc và các bản sao lưu giữ nguyên để đối chiếu.
Từ v2.4.15, các tàu không có dấu tàu (`khong co dau tau tren ban do`), chưa có `shipid` hoặc
không tìm thấy trên MarineTraffic được phân vào bộ lọc **Chưa rõ** thay vì **Lỗi**; bộ lọc **Lỗi**
chỉ giữ các lỗi hệ thống (timeout tải trang, bị chặn, tab đóng, người dùng dừng...).

## Kiểm tra độc lập trước khi chạy thật

Mở PowerShell tại gốc dự án. Server dùng Python 3.10+ và thư viện chuẩn. Các bài thử
extension và phát lại cần Node.js có `fetch` tích hợp, đã kiểm tra bằng Node 24.

```powershell
Set-Location -LiteralPath 'C:\trade-tracking'
node --test tests/cycle.test.cjs tests/marker.test.cjs tests/search.test.cjs tests/classify.test.cjs
python -B tests/check_local.py
python -B tests/check_mvp.py
```

Bài phát lại lấy 4 mẫu cũ, mô phỏng các tab và dùng mã xử lý thật của extension,
handler HTTP và SQLite trong thư mục tạm. Nó kiểm tra danh sách nhúng với server,
MMSI khi thanh bên chưa hiện, tên, shipid, tọa độ, POST và chống trùng. Bài thử
không gọi MarineTraffic hoặc GitHub và không ghi vào DB vận hành.

## Chuyển sang thư mục mới

1. Xem tiến trình đang giữ cổng và dữ liệu mới nhất trước khi chuyển.

   ```powershell
   Get-NetTCPConnection -LocalPort 8770 -State Listen -ErrorAction SilentlyContinue
   Invoke-RestMethod 'http://127.0.0.1:8770/api/runs/latest'
   git status --short --branch
   ```

2. Nếu runner cũ còn chạy, đợi hết chu kỳ đang ghi rồi dừng bằng Ctrl+C tại cửa sổ
   chạy nó. Nếu DB cũ phát sinh dữ liệu sau ngày sao lưu, đối chiếu các run trước khi
   chuyển. Sao lưu SQLite bằng phương thức `sqlite3.Connection.backup` vào tệp khác,
   giữ cả hai bản cho đến khi đối chiếu xong. Đối chiếu cả `data/inbox/` và danh sách tàu.
   Không chạy hai runner cùng cổng hoặc nạp 13 tệp lịch sử thử nghiệm vào DB.
3. Chạy từ thư mục mới bằng `run_continuous.bat` hoặc lệnh sau.

   ```powershell
   Set-Location -LiteralPath 'C:\trade-tracking'
   python runner.py
   ```

   Cấu hình `config.json` đặt `127.0.0.1:8770`, chu kỳ 5 phút và bật Git pull.
   `python app.py serve` không tham số mặc định dùng 8765 và không chạy vòng Git của runner.
   Lần pull đầu ở thư mục mới có thể phụ thuộc vào xác thực Git sẵn có trên máy.
4. Kiểm tra server bằng một cửa sổ PowerShell khác.

   ```powershell
   $api = 'http://127.0.0.1:8770'
   Invoke-RestMethod "$api/health"
   (Invoke-RestMethod "$api/api/danh-sach").vessels.Count
   Invoke-RestMethod "$api/api/runs/latest"
   ```

   Kỳ vọng `status=ok` và danh sách 100 tàu. Nếu danh sách trả 404, kiểm tra đường dẫn
   runner và thời điểm khởi động tiến trình. Extension có danh sách dự phòng.
5. Mở `chrome://extensions` trên Chrome chính. Xem phần Chi tiết để biết đường dẫn.
   Nút Reload chỉ nạp lại thư mục đã chọn. Để chuyển hẳn, tắt bản cũ, giữ nguyên dữ liệu
   cấu hình của bản đó và dùng **Load unpacked** chọn
   `C:\trade-tracking\chrome-extension-tau`. Không cần chọn thư mục gốc của cả repo.
   Đổi đường dẫn có thể tạo ID mới. Kiểm tra lại chế độ Muse, token GitHub chỉ đọc và
   token ingest nếu có. Chỉ để một bản tạo lịch. Nếu cần quay lại, tắt bản mới rồi bật
   lại bản cũ. Đừng gỡ bản cũ trước khi xác nhận việc chuyển cấu hình.
6. Chọn **Chạy ngay: test 4 tàu đầu** khi không có chu kỳ khác. Nút này ghi dữ liệu
   thật. Kiểm tra 4 tab đã đóng, popup hiện kết quả, mã run mới và 4 dòng tương ứng.
   Tàu có thể di chuyển nên các tọa độ mẫu trong MEMORY.md chỉ dùng để phát lại.

## Xác minh đầu ra

```powershell
$api = 'http://127.0.0.1:8770'
$run = Invoke-RestMethod "$api/api/runs/latest"
$run | Select-Object run_id, collected_at, vessel_count, ok_count, error_count
$ids = '574710294', '574565562', '574014764', '574403259'
foreach ($id in $ids) {
    Invoke-RestMethod "$api/api/vessels/$id/history" |
        ForEach-Object { $_ } |
        Where-Object { $_.run_id -eq $run.run_id } |
        Select-Object mmsi, lat, lon, status, error
}
```

`GET /api/vessels` cho biết lần thành công gần nhất của từng tàu, có thể thuộc chu kỳ
trước. Đối chiếu đúng `run_id` khi kiểm tra. UI ở [http://127.0.0.1:8770/](http://127.0.0.1:8770/).

Khi khởi động và mỗi 5 phút, server kiểm tra Downloads, chuyển JSON dự phòng hợp lệ
vào `data/inbox/` rồi nạp. Mỗi `run_id` chỉ nạp một lần. Server chỉ tự chuyển tệp
có định dạng tên `run-YYYY-MM-DD-HHMMSS-n.json` từ tiện ích. Bản trùng do Chrome thêm
` (1)` cũng được nhận diện. Tệp thử định dạng cũ có thể được nạp thủ công bằng
`python app.py ingest <đường-dẫn-tệp>` sau khi đã đối chiếu. Nếu Chrome lưu ở thư mục
khác, truyền `--downloads-dir 'đường dẫn'` vào lệnh chạy server.
Nếu cấu hình `INGEST_TOKEN`, extension gửi `X-Ingest-Token` khớp. Nếu không đặt biến
này, mã server hiện tại chỉ chấp nhận ingest từ loopback. Không chia sẻ token trong chat.

## Sự cố hay gặp

| Dấu hiệu | Kiểm tra |
|---|---|
| Trình duyệt hạ zoom từ 17 xuống 10 | Chờ dấu tàu vẽ xong. Vị trí lấy từ điểm neo Leaflet. |
| Báo thiếu dấu, sai lớp, tọa độ chưa ổn định | Kiểm tra shipid và dấu đang hiển thị trên bản đồ. Xem trang có đổi DOM không. Không đặt độ lệch pixel cố định. |
| Thiếu shipid của VIFISH 24 | Chờ có shipid được xác minh trước khi sửa cả danh sách nguồn và danh sách nhúng. |
| Trang chặn | Dừng chu kỳ, không thử vượt kiểm tra hay chạy dồn dập. |
| Không nhận trigger | Kiểm tra Chrome đang mở, đúng một bản bật Muse, token được đọc Contents và `run_id` mới. |
| Popup chạy bản cũ | So đường dẫn trong Chrome với thư mục thực sự đã sửa và xác nhận số phiên bản. |
