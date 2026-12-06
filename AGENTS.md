# Hướng dẫn cho coding agent

## Quy định API và hành vi

- Dùng `openapi.yaml` và brief làm nguồn yêu cầu cho API và hành vi. Không tự ý đổi đường dẫn, payload hoặc mã HTTP đã quy định. Nếu thật sự cần đổi, hãy ghi rõ lý do.
- Request không hợp lệ phải trả HTTP 400. FastAPI mặc định trả 422, nên cần giữ cách xử lý validation hiện tại. HTTP 422 dành cho seller hoặc category không tồn tại.
- Giữ hỗ trợ `PORT` và cách chạy dự án bằng `make run` / `make test`. Các dịch vụ phụ thuộc phải chạy được bằng Docker.

## Ranh giới trong code

- Giữ logic moderation trong `app/rules.py` thuần và xác định: hàm rule không truy cập database và không tạo side effect.
- Để `app/worker.py` đọc dữ liệu cần cho rule, chạy moderation và xử lý retry.
- Nạp sellers, categories và banned keywords từ thư mục `seed/` lúc khởi động bằng `app/seed.py`.
- Khi đổi kết quả rule hoặc vòng đời listing, cập nhật lý do giải thích và test liên quan.
- So sánh ngưỡng giá bằng số nguyên, không dùng số thực, để tránh sai số làm tròn.

## Tính đúng đắn và cấu hình

- Giữ các câu cập nhật PostgreSQL có điều kiện khi commit kết quả moderation tự động và quyết định của moderator. Kết quả cũ không được ghi đè một pha đã commit.
- Không xóa `pytest.ini`. Dòng `pythonpath = .` trong file này bảo pytest tìm code từ thư mục gốc của dự án (`.` nghĩa là thư mục hiện tại). Nhờ đó test tìm được `app`; nếu xóa cấu hình này, `make test` có thể báo không tìm thấy `app`.
- Mỗi recipe trong `Makefile` phải bắt đầu bằng ký tự Tab thật, không phải dấu cách.
