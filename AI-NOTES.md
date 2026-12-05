# Ghi chú về việc sử dụng AI

Tôi sử dụng Claude. Claude hỗ trợ tạo khung ứng dụng, rule engine, worker và phần lớn test. Cách phân chia của tôi là dùng AI để dựng phần triển khai, còn tôi chạy `make test`, thử API bằng `curl`, đọc kết quả và chốt các quyết định nghiệp vụ như thứ tự ưu tiên rule. Sau mỗi bước chính tôi chạy test và kiểm tra API; lần chạy cuối có 60 test pass.

Một chỗ AI làm chưa tốt là test `test_get_pending_has_no_decision`: tên test nói kiểm tra listing còn `pending` và chưa có `decision`, nhưng phần assert ban đầu không kiểm tra hai điều đó. Tôi phát hiện khi đối chiếu tên test với nội dung của nó. Sau đó test được sửa để tạo listing pending có lease còn hạn, rồi assert `status`, `decision` và `decided_at`.

Ban đầu tôi clone repo, chạy `git init` và push từ PowerShell trên Windows; lúc đó mọi thứ ổn. Khi chạy `git add .`, Git cảnh báo `LF will be replaced by CRLF`. AI giải thích rủi ro line ending với `Makefile` và script chạy trong Docker Linux, đồng thời đề xuất thêm `.gitattributes`. Sau đó AI gợi ý chuyển sang WSL như một biện pháp phòng ngừa vì `make` thường không thuận tiện trên Windows thuần và môi trường chấm dự kiến là Linux. Tôi kiểm tra thấy máy đã có WSL 2 (Ubuntu-22.04) và Docker nên làm theo. Tôi chưa gặp lỗi cụ thể nào trên Windows; đây là chuyển hướng phòng ngừa do AI đề xuất.

Việc chuyển sang WSL khiến tôi mất vài giờ vì `git clone` bị từ chối xác thực: GitHub không nhận mật khẩu nên tôi phải chạy `gh auth login`. Khi cài `gh`, tôi gặp lỗi `dpkg`/vim; sau đó còn phải cài thêm `make`.

Đây là hướng ban đầu tôi đã bỏ: tiếp tục làm trực tiếp trên ổ Windows. Việc chuyển sang WSL mất vài giờ vì các vấn đề xác thực GitHub và cài đặt công cụ kể trên.
