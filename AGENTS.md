# Hướng dẫn dành cho AI coding agent

- Xem `openapi.yaml` và brief bài tập là hợp đồng về API và hành vi. Không thay đổi path, payload hoặc response code đã quy định nếu chưa ghi rõ lý do.
- Giữ rule moderation trong `app/rules.py` dưới dạng logic xác định, không side effect. Truy cập database và xử lý retry thuộc `app/worker.py`.
- Giữ các cập nhật PostgreSQL có điều kiện cho việc commit quyết định tự động và quyết định của moderator; kết quả cũ không được ghi đè một pha đã commit.
- Giữ dữ liệu seed trong `seed/` làm nguồn sellers, categories và banned keywords ban đầu. Nạp seed lúc khởi động qua `app/seed.py`.
- Khi thay đổi kết quả rule hoặc vòng đời, cập nhật lý do giải thích và test tương ứng.
- Hợp đồng chạy là `make run` / `make test`; duy trì hỗ trợ `PORT` và các dependency chạy bằng Docker.
- Không xóa `pytest.ini`: cấu hình `pythonpath = .` cần để `make test` import được package `app`.
- Các recipe trong `Makefile` phải bắt đầu bằng ký tự Tab thật, không thụt bằng dấu cách.
- Lỗi validation request phải trả HTTP 400 theo hợp đồng này (FastAPI mặc định trả 422; mã 422 dành cho seller/category không tồn tại).
- So sánh ngưỡng giá bằng số nguyên, không dùng số thực để tránh sai số làm tròn.
- Ghi cách diễn giải brief còn chưa rõ hoặc được suy luận vào `ASSUMPTIONS.md`. Không tự tạo trải nghiệm cá nhân trong `AI-NOTES.md`; hãy hỏi chủ dự án.
