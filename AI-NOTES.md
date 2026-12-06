# Ghi chú về cách tôi dùng AI

## Bắt đầu dự án và chọn môi trường

Tôi bắt đầu trên Windows: clone starter kit, tạo Git repository và push lên GitHub. Khi chạy `git add .`, Git cảnh báo về việc chuyển LF sang CRLF. AI giải thích rủi ro có thể ảnh hưởng đến `Makefile` và script chạy trong Docker Linux, rồi gợi ý thêm `.gitattributes` và chuyển sang WSL. Tôi chọn WSL dù chưa gặp lỗi chạy cụ thể trên Windows.

Việc chuyển môi trường mất vài giờ: GitHub từ chối xác thực bằng mật khẩu nên tôi phải cấu hình `gh auth login`; sau đó tôi gặp lỗi `dpkg`/vim và phải cài thêm `make`.

Nhìn lại, việc tiếp tục làm trực tiếp trên Windows có thể đã đủ, vì lúc đó chưa có lỗi Windows cụ thể nào cần giải quyết nhưng đây là hướng tôi đã thử rồi bỏ.

## Dùng AI để triển khai và tự rà soát

Claude hỗ trợ dựng khung ứng dụng, rule engine, worker và phần lớn test. AI viết phần lớn code; vai trò của tôi là đọc lại code AI tạo, đối chiếu với brief, tự rà soát logic và quyết định các chi tiết nghiệp vụ như thứ tự ưu tiên rule trước khi chấp nhận. Tôi cũng chạy `make test`, thử API bằng `curl` và xem kết quả để kiểm tra hành vi thực tế.

Trong lúc rà test, tôi nhận ra `test_get_pending_has_no_decision` ban đầu không kiểm tra đúng điều tên test hứa hẹn. Test cần giữ listing ở trạng thái `pending` trong lúc đọc; sau đó test được sửa để dùng lease còn hạn và kiểm tra `status`, `decision` cùng `decided_at`. Ở lần chạy cuối được ghi nhận, 73 test đều pass.

Quy tắc tôi dùng là để AI hỗ trợ viết phần triển khai, nhưng không xem code sinh ra là mặc nhiên đúng: tôi đọc lại code và kiểm tra luồng xử lý, thứ tự rule, trạng thái và kết quả API so với brief trước khi duyệt.
