# AutoIXD - bản Ban Kế hoạch

App chạy trên máy (Windows), mở trong trình duyệt. Bản tách riêng để Ban Kế hoạch chạy thử.

## Gồm gì
- **Lập báo cáo**: theo mẫu, báo cáo ngày, báo cáo tháng.
- **Hỏi đáp & Tra cứu hồ sơ**: trả lời có trích dẫn từ sổ tin, hợp đồng hạng mục, Base Request. Nguồn "Hồ sơ & Spec" cần thêm app ngoài "Tra cứu hồ sơ 1.2" (không kèm trong repo); không có thì phần này không dùng được.
- **Base Request**: tổng hợp tiến độ duyệt đề xuất, tải tệp đính kèm (xem `plugins/base_request/README.md`).
- Khung chung: Tổng quan, Sổ tin công trường, Nghiệm thu, Kiểm tra file, Cấu hình.

## Yêu cầu
- Windows, Python (đã thử trên 3.13).
- Cài thư viện ngay trong thư mục app (file .bat tự dùng `.venv`):
  `python -m venv .venv`
  `.venv\Scripts\python -m pip install -r requirements.txt`
- Chức năng AI gọi công cụ dòng lệnh cài sẵn trên máy (Claude Code, Codex hoặc agy), đăng nhập bằng tài khoản của mỗi người. Không có thì dùng được phần không AI.
- Một số chức năng báo cáo cần Microsoft Excel/Word cài trên máy.

## Cách mở
Bấm đúp `MO_AUTOIXD.bat`. Trình duyệt tự mở; đóng cửa sổ đen để tắt app.

Lần đầu vào **Cấu hình** (biểu tượng bánh răng) chọn các thư mục làm việc. App không có sẵn đường dẫn nào.

## Zalo Sync
Bản này không kèm module Zalo Sync. Giao diện còn các mục "Sổ tin công trường (Zalo Sync)", "Nhật ký Zalo": chúng đọc thư mục báo cáo chọn trong Cấu hình hoặc tin ghi tay; chưa có dữ liệu thì để trống.

## Sắp có: Soát hợp đồng
Module `modules/soat_hop_dong` (soát điều khoản, đơn giá hợp đồng và phụ lục) chưa có trong bản này, sẽ bổ sung sau.

## Lưu ý
**Không đưa dữ liệu thật lên repo**: hợp đồng, báo cáo, tệp đề xuất, khoá AI, tên người. Để dữ liệu ngoài thư mục app.

## Chạy test
`python -B -m unittest discover -s tests -q` (đặt `PYTHONUTF8=1`). Một số test giao diện cần Node.js, không có thì tự bỏ qua.
