# Plugin Base Request (tắt mặc định)

Plugin thu thập danh sách đề xuất, chi tiết, thảo luận và danh sách tệp đính kèm theo định dạng `base_request.v2` (vẫn đọc được `base_request.v1`), để nhập vào ứng dụng và xuất báo cáo Excel (`.xlsx`), HTML (`.html`) hoặc Markdown (`.md`) theo thời gian.

## Nguyên tắc an toàn
- **Tắt mặc định** trong ứng dụng; chỉ chạy khi người dùng tự bật.
- Chạy trên trình duyệt **đã đăng nhập của người dùng**, chỉ đọc nội dung đang hiển thị.
- Chỉ được bấm hai loại phần tử: tiêu đề đề xuất trong danh sách (để nạp chi tiết) và nút "Tải thêm các thảo luận trước". Không bấm gì khác.
- Không gọi API, không gửi yêu cầu mạng, không đăng nhập tự động; không đọc cookie, token hay mật khẩu; miền lấy từ `location.origin`.
- Hai chế độ thu thập JSON không đọc đường dẫn tải tệp. Riêng nút "📎 Base tệp đính kèm" đọc đường dẫn "Tải xuống" của trang để trình duyệt tải ngay tại chỗ, chỉ nhận máy `api` cùng miền Base; đường dẫn không được ghi vào JSON, console hay gửi đi đâu.
- Dữ liệu thật (có số điện thoại, hợp đồng) lưu ngoài Git (thư mục dữ liệu cấu hình hoặc `out/`).

## Cách dùng (3 bước)
1. Mở trang danh sách Base Request (tài khoản đã đăng nhập). Cuộn để danh sách hiện đủ các đề xuất cần lấy.
2. Mở DevTools (`F12` -> tab **Console**), dán toàn bộ nội dung `thu_thap.js` rồi nhấn `Enter`. Tiêu đề tab hiện `i/N · còn ~X giây`; đợi đến khi xong, không bấm gì trên trang. Nếu 3 đề xuất liền không nạp được, script dừng, tiêu đề tab ghi `DỪNG ...` và không tải tệp.
3. Trình duyệt tải về `base_request_YYYY-MM-DD.json`. Đưa tệp này vào tab **Base Request** của ứng dụng, hoặc chạy qua `tools/base_request.py`.

## Tải tệp đính kèm (thẻ 4 trong app)
1. Bấm nút "📎 Base tệp đính kèm" trên trang danh sách. Script mở từng đề xuất, tải một bảng kê `base_tep_<lượt>.json` (tên thật, dung lượng, không có đường dẫn) rồi lần lượt tải từng tệp với tên mã `BR_<lượt>_<mã đề xuất>_<số>`.
2. Chờ Chrome tải xong, bấm **Xếp tệp vào thư mục** trong app. App chuyển tệp từ Downloads vào `<thư mục lưu>\Tep dinh kem <ngày>\<mã - tiêu đề>\` với tên thật; không ghi đè, báo tệp thiếu hoặc sai dung lượng, bấm lại được nhiều lần.

## Hai hằng cấu hình (đầu `thu_thap.js`)
- `TU_NGAY = ""`: định dạng `YYYY-MM-DD`; nếu có thì bỏ đề xuất có "Thời gian tạo" sớm hơn ngày đó.
- `GIOI_HAN = 200`: số đề xuất tối đa mỗi lượt.

## Đổi JSON sang Markdown
```python
from tools import base_request
data = base_request.doc("base_request_2026-12-04.json")
base_request.xuat_md(data, "out/base_request_2026-12-04.md")
```
Các đề xuất xếp theo thời gian tạo tăng dần; mục nào không đọc được ngày xếp cuối.

## Ghi chú về dữ liệu
- Trường không đọc được ghi `[?]`; lỗi từng đề xuất nằm trong mảng `canh_bao` của JSON.
- Trường `moc` (tuỳ chọn, mảng) lấy từ mục "HÀNH ĐỘNG CHÍNH" của trang chi tiết; không có mục thì `[]`. Mỗi mốc: `{"gio": "YYYY-MM-DD HH:MM" hoặc "[?]", "hanh_dong": "tao" | "duyet" | "tu_choi" | "khac", "ai": "Họ tên" hoặc "[?]", "mo_ta": "dòng mô tả gốc"}`. Trang chỉ ghi "DEC 02" không có năm: năm lấy từ "Thời gian tạo", tháng nhỏ hơn tháng tạo thì cộng 1 năm.
- Bảng tổng hợp tiến độ duyệt (mỗi đề xuất một dòng, Excel 3 sheet):
```python
data = base_request.doc("base_request_2026-12-04.json")
base_request.xuat_xlsx_tien_do(data, "out/tien_do_duyet.xlsx")
```
  Trạng thái "Đã chấp thuận" tính tiến độ 100%; trạng thái khác là số người đã duyệt / tổng người xét duyệt (đếm theo mốc trong `moc`). Giờ là giờ địa phương, không múi giờ.
- Bản `v1` (chỉ danh sách) vẫn dùng được cho `tong_hop`, `xuat_xlsx`, `xuat_html`.
