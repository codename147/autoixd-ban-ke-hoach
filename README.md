# AutoIXD - bản Ban Kế hoạch

App chạy trên máy (Windows), mở trong trình duyệt. Bản tách riêng để Ban Kế hoạch chạy thử.

## Gồm gì
- **Lập báo cáo**: theo mẫu, báo cáo ngày, báo cáo tháng.
- **Hỏi đáp & Tra cứu hồ sơ**: trả lời có trích dẫn.
- **Base Request**: tổng hợp tiến độ duyệt đề xuất, tải tệp đính kèm (xem `plugins/base_request/README.md`).
- Khung chung: Tổng quan, Sổ tin công trường, Nghiệm thu, Kiểm tra file, Cấu hình.

## Yêu cầu
- Windows, Python 3.10 trở lên.
- `pip install -r requirements.txt`
- Một số chức năng báo cáo cần Microsoft Excel/Word cài trên máy.

## Cách mở
Bấm đúp `MO_AUTOIXD.bat`. Trình duyệt tự mở; đóng cửa sổ đen để tắt app.

Lần đầu vào **Cấu hình** (biểu tượng bánh răng) chọn các thư mục làm việc. App không có sẵn đường dẫn nào. Khoá AI (nếu dùng) mỗi người tự nhập trên máy mình.

## Sắp có: Soát hợp đồng
Module `modules/soat_hop_dong` (soát điều khoản, đơn giá hợp đồng và phụ lục) chưa có trong bản này, sẽ bổ sung sau.

## Lưu ý
**Không đưa dữ liệu thật lên repo**: hợp đồng, báo cáo, tệp đề xuất, khoá AI, tên người. Để dữ liệu ngoài thư mục app.

## Chạy test
`python -B -m unittest discover -s tests -q` (đặt `PYTHONUTF8=1`). Một số test giao diện cần Node.js, không có thì tự bỏ qua.
