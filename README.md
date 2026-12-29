# AutoIXD - bản Ban Kế hoạch

App chạy trên máy (Windows), mở trong trình duyệt. Bản tách riêng để Ban Kế hoạch chạy thử.

## Gồm gì
Bốn mục trên thanh chính:
- **Base Request**: tổng hợp tiến độ duyệt đề xuất, tải tệp đính kèm (xem `plugins/base_request/README.md`).
- **Lập báo cáo**: theo mẫu, báo cáo ngày, báo cáo tháng.
- **Soát hợp đồng**: đối chiếu điều khoản và đơn giá trong hợp đồng, phụ lục, báo giá và đơn đặt hàng.
- **Dữ liệu giá vật tư**: sắp có.

Kèm tiện ích đọc PDF `tools/ocr` và trang Cấu hình (bánh răng) cho AI.

## Yêu cầu
- Windows, Python (đã thử trên 3.13).
- Cài thư viện ngay trong thư mục app (file .bat tự dùng `.venv`):
  `python -m venv .venv`
  `.venv\Scripts\python -m pip install -r requirements.txt`
- Một số chức năng báo cáo cần Microsoft Excel/Word cài trên máy.

## Không có AI cài sẵn
App vẫn dùng được AI miễn phí trên web (claude.ai, ChatGPT, Gemini...). Trong **Lập báo cáo**, chọn mẫu, nạp nguồn rồi bấm **Hỏi AI qua web**:
1. Tải các tệp app liệt kê và đính kèm vào trang AI.
2. Bấm chép câu lệnh, dán vào AI.
3. Dán câu trả lời (hoặc tải tệp .json / .txt AI trả) vào app, bấm kiểm. App kiểm định dạng và đánh dấu chỗ cần xem lại.

Máy có Claude Code, ChatGPT (Codex) hoặc Gemini CLI / Antigravity (đăng nhập bằng tài khoản của mỗi người) thì chọn chế độ AI để app tự gọi.
Base Request không dùng AI.

## OCR (đọc PDF scan)
`tools.ocr.doc_pdf("tep.pdf")` trả chữ theo từng trang: trang có lớp chữ thì lấy thẳng, trang scan thì OCR.
PDF scan cần thêm:
- Tesseract-OCR cài trên máy (tự tìm trong PATH, Program Files; hoặc đặt biến `TESSERACT_CMD`).
- Dữ liệu tiếng Việt `vie.traineddata`: chọn khi cài Tesseract, hoặc chép vào `tools/ocr/tessdata/`.

Thiếu thì app báo lỗi rõ, không trả trang trống.

## Cách mở
Bấm đúp `MO_AUTOIXD.bat`. Trình duyệt tự mở; đóng cửa sổ đen để tắt app.

Lần đầu vào **Cấu hình** (biểu tượng bánh răng) chọn các thư mục làm việc. App không có sẵn đường dẫn nào.

## Soát hợp đồng

1. Mở **Soát hợp đồng**. Ở tab **Điều khoản**, chọn hợp đồng và phụ lục. Ở tab **Đơn giá**, chọn nguồn giá gốc và chứng từ cần soát.
2. Trong tab **Điều khoản**, chọn tệp quy tắc JSON ở mục **Mẫu gốc**. Có thể thử với bộ quy tắc giả đi kèm. Khi dùng quy tắc thật của công ty, lưu tệp JSON và đặt `BO_DATA` tới một thư mục dữ liệu ngoài repo trước khi mở app. Nạp tệp bằng **Tải tệp quy tắc**. App lưu bản đã nạp trong `BO_DATA/quy_tac_soat`.
3. Bấm **Soát**, đối chiếu kết quả với tài liệu gốc và xuất bảng XLSX hoặc HTML.

PDF scan cần Tesseract-OCR và gói tiếng Việt `vie.traineddata`. Xem mục **OCR (đọc PDF scan)** để đặt gói ngôn ngữ. Sau khi soát điều khoản, có thể dùng AI dòng lệnh đã bật trong **Cấu hình** hoặc tự chép câu lệnh sang AI qua web và đưa câu trả lời về ứng dụng.

## Sắp có: Dữ liệu giá vật tư
Kho giá vật tư dùng chung phục vụ lập tờ trình, khảo sát giá (đầu việc 3). Chưa có trong bản này.

## Lưu ý
**Không đưa dữ liệu thật lên repo**: hợp đồng, báo cáo, tệp đề xuất, khoá AI, tên người. Để dữ liệu ngoài thư mục app.

## Chạy test
`python -B -m unittest discover -s tests -q` (đặt `PYTHONUTF8=1`). Một số test giao diện cần Node.js, không có thì tự bỏ qua.
