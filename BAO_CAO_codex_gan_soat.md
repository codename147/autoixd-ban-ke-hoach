# Báo cáo gắn module Soát hợp đồng

## Tệp thay đổi

- `modules/soat_hop_dong/` chứa manifest, API, bộ đọc PDF/Word/Excel, đối chiếu điều khoản và đơn giá, xuất kết quả, giao diện hai tab và `quy_tac_mau.json` với dữ liệu giả.
- `app/giao_dien.js` mở hai module nội bộ từ thanh chính và chuyển mã phiên, chủ đề, chiều cao khung. `app/may_chu.py` và `app/quan_ly_module.py` phục vụ module qua manifest hiện có.
- `tools/ocr/__init__.py` cung cấp phần đọc PDF và gọi Tesseract dùng chung, cùng thông báo khi thiếu Tesseract hoặc gói tiếng Việt. Module giữ cách ghép chữ theo hàng để đọc bảng đơn giá trong PDF có lớp chữ.
- `tests/test_soat_hop_dong.py` là bộ test nguồn đã cập nhật theo tiện ích OCR chung. `tests/test_module.py` kiểm tra Soát hợp đồng được bật mặc định.
- `README.md` hướng dẫn chọn tệp, nạp quy tắc **Mẫu gốc**, soát và xuất kết quả. Dùng `BO_DATA` ngoài repo để lưu các quy tắc thật đã nạp. `PROCESSTASK_codex_gan_soat.md` ghi giờ từng bước.

## Kết quả kiểm tra

- Unittest với `PYTHONUTF8=1` và `python -B -m unittest discover -s tests -q` đạt 269 test trong 407,359 giây. Bộ kiểm thử riêng Soát hợp đồng đạt 19 test. Lượt xác nhận chạy qua cơ chế cấp quyền của công cụ vì sandbox chặn quyền trên thư mục tạm và tiến trình con của Windows.
- API cổng `60317` trả HTTP 200, gồm 7 điểm cần xem ở tab điều khoản và 1 dòng đơn giá lệch 5%. Xuất XLSX/HTML hoạt động ở cả hai tab. Tesseract đọc được một trang PDF scan giả với `vie.traineddata`.
- Đã kiểm tra luồng hỏi AI thủ công bằng câu trả lời JSON giả, và luồng gọi AI dòng lệnh bằng agent giả lập.
- Edge headless chụp hai tab với kết quả giả và 0 lỗi console. Máy chủ đã tắt.

## Quét dữ liệu

Quét các tệp văn bản thuộc phần bàn giao. Kết quả sau khi đối chiếu các mẫu khớp là 0 đường dẫn ổ dữ liệu được nêu trong đề, 0 đường dẫn Base Request nội bộ thật, 0 tên công ty trong danh sách và 0 số tài khoản thật. Các URL khớp thuộc fixture Base Request dùng máy chủ công khai, còn các số tài khoản khớp thuộc fixture giả của `test_soat_hop_dong.py`. Tệp giao đề `DE_CODEX_GAN_SOAT_HOP_DONG.md` có sẵn ngoài Git và chứa các chuỗi dùng làm tiêu chí quét.

## Ảnh Edge

- [Soát điều khoản](out/anh_soat/anh_tab_dieu_khoan.png)
- [Soát đơn giá](out/anh_soat/anh_tab_don_gia.png)

Hai ảnh và nhật ký kiểm tra nằm trong `out/` đã được Git bỏ qua.

## Commit

Commit gắn module trên `main` là `959ffa9cbd4b96a992768c20da1c238194d6d5a0`. Hook `git-guard` đã chạy. Các commit nằm trong repo cục bộ.
