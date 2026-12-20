# Dự án theo dõi tàu MarineTraffic

## Khi bắt đầu phiên

Đọc [MEMORY.md](MEMORY.md) để tiếp nối công việc. Nếu cần vận hành, xem
[docs/VAN-HANH.md](docs/VAN-HANH.md). Dùng mã và kết quả kiểm tra hiện tại làm căn cứ khi
thông tin cũ trong tài liệu khác với thực tế. Sau thay đổi quan trọng, cập nhật
MEMORY.md với ngày, quyết định, kết quả đã xác minh và phần còn mở.

- Trao đổi bằng tiếng Việt. Khi làm lâu, báo tiến độ ước tính theo mốc và khoảng mỗi phút,
  kèm số lượng thực tế. Nếu kẹt thì nêu rõ nguyên nhân và giữ nguyên phần trăm.
- Chủ động kiểm tra kết quả, đọc JSON và API local. Dọn các tab thử do mình mở.
  Tách rõ kết quả thật trong Chrome, dữ liệu phát lại và kiểm thử mô phỏng.
- Khi người dùng yêu cầu `/team`, đọc `C:/Users/viet cong/.gemini/config/skills/team/SKILL.md`
  và dùng các vai trò Gemini qua `dispatch` với `--lead "Gemini Lead"`.

## Phạm vi đã chốt

- Miễn phí. 100 tàu mỗi giờ. Chỉ thu thập tọa độ, tên, MMSI, shipid và nhãn loại tàu
  công khai (từ 20/12/2026, ví dụ `Bulk Carrier`). Lưu nguyên văn nhãn vào `vessel_type`;
  server gom về 4 nhóm `container`, `bulk`, `barge`, `other` và luôn hiện kèm nhãn gốc.
  Bảo toàn hợp đồng trigger, JSON ingest và các trường cũ có giá trị null.
- Dùng Chrome chính, đọc hình học dấu tàu công khai. Không đăng nhập MarineTraffic,
  mua gói, đọc trường khóa, dùng proxy, giả fingerprint, vượt Cloudflare hoặc CAPTCHA.
- Giữ giới hạn 5 tab nền, timeout cứng, nút Dừng, giới hạn 4 tàu khi test và đóng tab
  kể cả lỗi. Không suy vị trí từ bề rộng sidebar, tâm cửa sổ hay URL làm tròn.
- Chỉnh extension ở `chrome-extension-tau/`. Trước khi nói bản sửa đã chạy trên Chrome,
  xác nhận đường dẫn extension đang nạp, phiên bản và kết quả. Tương tự, kiểm tra thư mục
  của runner đang giữ cổng 8770. Các đường dẫn cũ có thể vẫn hoạt động.
- Không đưa token, cookie hay thông tin đăng nhập vào mã, Git, tài liệu hoặc kết quả test.
  Tệp thử cũ trong `local-history/` có tọa độ sai. Giữ riêng khỏi `data/inbox/`.

## Kiểm tra tại gốc dự án

```powershell
node --test tests/cycle.test.cjs tests/marker.test.cjs
python -B tests/check_local.py
```

Hai lệnh này không cần Chrome, GitHub hoặc server đang chạy. Bài kiểm tra tích hợp
dùng cổng loopback tạm và SQLite tạm.
