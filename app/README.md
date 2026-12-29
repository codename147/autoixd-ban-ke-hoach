# Chạy thử AutoIXD (bản Ban Kế hoạch)

1. Chạy `python -I -u app/chay.py` ở gốc repo. Thêm `--cong` để đổi cổng hoặc `--mo` để mở trình duyệt mặc định.
2. Truy cập địa chỉ máy chủ in ra. Mở `app/index.html` trực tiếp để xem giao diện mẫu.
3. Kiểm thử bằng `python -I -u -B -m unittest discover -s tests`.

Đường dẫn tệp nhập tay có thể là đường dẫn tuyệt đối hoặc tính từ gốc repo. Tệp cần nằm trong thư mục đã cấu hình, `BO_DATA`, `out/input` hoặc thư mục phiên. Tệp tải lên tối đa 30 MB. Tệp phiên và bản sạch được lưu dưới `BO_DATA/phien` hoặc `app/out/phien`.

Để mở trực tiếp ứng dụng ngoài trên Windows, điền đường dẫn tệp `.exe` hoặc lối tắt `.lnk` trong Cấu hình. Điền đường dẫn thư mục để mở thư mục bằng Explorer. Công tắc Mở cùng Windows lưu tùy chọn trong cấu hình.

Sổ công trường đọc các báo cáo `DAILY_REPORT_YYYYMMDD.md` bằng `tools/zalo_nhat_ky.py`. Chọn thư mục dành riêng cho báo cáo nhóm công trường trong Cấu hình. Giao diện hiển thị giờ, nội dung và nhóm việc.
