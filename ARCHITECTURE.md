# Kiến trúc

## Thành phần và ranh giới

- **Ứng dụng FastAPI (`app/main.py`)** ghép các route vào ứng dụng, khởi tạo database và seed khi khởi động, rồi chạy worker. Khi ứng dụng dừng, file này dừng worker và đóng kết nối database. Nó cũng đổi lỗi validation thành HTTP 400 và cung cấp `/livez` cùng `/readyz`.
- **Các route FastAPI (`app/routes.py`)** nhận và kiểm tra yêu cầu HTTP, xử lý idempotency key, định dạng dữ liệu trả về và ghi quyết định của moderator.
- **PostgreSQL (`app/schema.sql`, `app/db.py`)** lưu dữ liệu seed, listing, hash idempotency, quyết định/lý do, số lần thử và lease của worker. Trạng thái listing và quyết định hiện tại được ghi trong cùng lần cập nhật một hàng.
- **Bộ nạp seed (`app/seed.py`)** đọc các file JSON và upsert dữ liệu khi ứng dụng khởi động. Khóa advisory trong một transaction PostgreSQL tuần tự hóa việc khởi tạo schema/seed khi nhiều process cùng khởi động.
- **Rule engine (`app/rules.py`)** là logic xác định, không thực hiện I/O. Worker lấy dữ liệu seller/category/keyword/duplicate từ DB rồi gọi engine.
- **Worker chạy trong process (`app/worker.py`)** polling PostgreSQL, nhận việc pending bằng `FOR UPDATE SKIP LOCKED`, đặt lease, đánh giá rule, commit kết quả có điều kiện, thử lại lease hết hạn và publish các hàng `auto_approved`.

## Vì sao chọn PostgreSQL và không dùng queue riêng

PostgreSQL vừa lưu listing vừa làm hàng đợi công việc: listing `pending` chính là việc cần xử lý. Unique constraint trên idempotency key, `FOR UPDATE SKIP LOCKED` khi claim và `UPDATE` có điều kiện khi commit đặt các quy tắc nhất quán cốt lõi trong cùng hệ thống giao dịch.

Với quy mô prototype này, chưa cần thêm broker. Nếu ghi listing vào PostgreSQL rồi gửi job riêng, hai thao tác có thể lệch nhau (dual-write): listing có thể được lưu mà job không được gửi, hoặc job được gửi dù thao tác lưu thất bại. Dùng outbox và vận hành thêm broker sẽ giải quyết được vấn đề đó nhưng tăng độ phức tạp chưa cần thiết ở đây.

## Vòng đời và tính đồng thời

`POST /v1/listings` tạo hàng `pending` rồi trả về mà không đánh giá ngay. Ràng buộc unique trên `idempotency_key` cùng hash request body giúp các request retry đồng thời nhận cùng listing; nếu cùng key nhưng body khác thì trả về conflict.

Commit tự động dùng `UPDATE ... WHERE status = 'pending'`. Quyết định của người duyệt dùng `UPDATE ... WHERE status = 'needs_human'`. PostgreSQL tuần tự hóa các lần cập nhật cạnh tranh nên chỉ một cập nhật trong mỗi pha có thể đổi hàng. Kết quả tự động cũ không thể ghi đè quyết định của người duyệt. Bản thân việc chạy rule có thể lặp lại.

Worker nhận việc bằng cách tăng `attempts` và đặt `lease_until`. Nếu một lần xử lý thất bại hoặc process dừng, listing có thể được nhận lại khi lease hết hạn. Sau `WORKER_MAX_ATTEMPTS` lần (mặc định là 5), listing pending đã hết lease được chuyển sang `needs_human` với lý do `SYSTEM`; đây là cách đưa việc lỗi tới moderator, có thể tìm qua `GET /v1/listings?status=needs_human`. Worker ghi lỗi của từng lần thử và lỗi của tick vào log, nhưng hiện chưa có alert hay metrics để báo cho operator. Khi kết quả tự động là approved, `tick()` chuyển listing từ `auto_approved` sang `published` ngay sau xử lý trong cùng tick.

R1–R5 chỉ đọc dữ liệu tham chiếu và không tạo side effect bên ngoài database, nên có thể chạy lại rule an toàn; kết quả moderation được bảo vệ bằng cập nhật có điều kiện trong DB. Nếu sau này thêm tác động ngoài hệ thống, chẳng hạn gửi thông báo, cần có idempotency key riêng ở đích nhận hoặc dùng outbox để quản lý việc retry riêng với lần commit quyết định nội bộ.

### R3: kiểm tra tin trùng

R3 tạo fingerprint từ seller, tiêu đề, mô tả, giá và category. Chữ hoa/thường và khoảng trắng trong tiêu đề/mô tả được chuẩn hóa trước khi so sánh. Một tin được coi là đang hoạt động nếu trạng thái của nó là `pending`, `auto_approved`, `needs_human` hoặc `published`.

Khi kiểm tra tin B, truy vấn chỉ tìm tin trùng đứng trước B theo `(created_at, id)`. Mục đích là giữ tin cũ hơn và từ chối tin đến sau. Trong trường hợp bình thường, nếu A đã được lưu trước khi worker kiểm tra B, A vẫn được tính dù còn `pending`; worker thấy A và từ chối B.

**Ví dụ về khe hở khi hai request chạy cùng lúc:**

1. Request A bắt đầu lưu trước, nên nhận `created_at` sớm hơn. Giao dịch của A bị chậm và chưa commit; worker khác chưa nhìn thấy A.
2. Request B bắt đầu sau A nhưng lưu xong trước. Worker xử lý B khi A còn chưa nhìn thấy được, nên B được duyệt.
3. A commit sau đó. Worker xử lý A nhưng chỉ tìm các tin có thứ tự trước A. B có `created_at` muộn hơn A, nên truy vấn bỏ qua B. A cũng có thể được duyệt.

Kết quả có thể là cả A và B cùng được duyệt. Đây là khe hở đã biết; test hiện có kiểm tra trường hợp tuần tự, chưa kiểm tra lịch chạy cạnh tranh này. Nguyên nhân là `created_at` dùng PostgreSQL `now()`, tức thời điểm giao dịch bắt đầu, còn một tin chỉ hiện ra với giao dịch khác sau khi commit. Thứ tự bắt đầu giao dịch vì thế có thể khác thứ tự commit.

## Lưu trữ, topology worker và phạm vi restart

Topology được hỗ trợ gồm một API container và một dịch vụ PostgreSQL, theo `docker-compose.yml`. API process khởi chạy `WORKER_COUNT` daemon thread (mặc định 2); mỗi process chạy ứng dụng sẽ khởi chạy worker riêng. PostgreSQL row lock và cập nhật trạng thái có điều kiện phối hợp các thread cũng như nhiều API process dùng chung database.

Khi cùng PostgreSQL data directory còn được giữ, listing, quyết định, idempotency key, số lần thử và lease vẫn còn sau khi API process hoặc worker thread khởi động lại. Lease đang chạy khiến việc nhận lại listing phải chờ đến khi lease hết hạn; sau restart, việc dở dang có thể chờ tối đa 60 giây kể từ lần claim cuối (giá trị mặc định). Compose hiện tại không khai báo named database volume; khi `make run` thoát, target dọn volume, vì vậy dữ liệu không được đảm bảo tồn tại sau khi dừng toàn bộ Compose stack. Prototype này không cam kết dữ liệu bền vững sau khi xóa stack hoặc mất host.

## Health probe

- `/livez` trả về `200 {"status":"ok"}` khi HTTP process phản hồi. Endpoint này cố ý không truy vấn PostgreSQL.
- `/readyz` chỉ trả về `200 {"status":"ok"}` sau khi seed nạp thành công và truy vấn `SELECT 1` thành công; nếu không sẽ trả 503.

## Hành vi rule hiện được cài đặt

Thứ tự ưu tiên là R1 (từ cấm) trước tất cả rule; tiếp đến R4 (seller đáng tin cậy) bỏ qua R2/R3/R5; R3 duplicate bị từ chối trước khi xét R2/R5; lý do R2 và R5 được gộp khi cần chuyển người duyệt. Listing thông thường không kích hoạt rule nào sẽ được duyệt. Lý do và chi tiết rule được trả về trong quyết định hiện tại. R1 còn bỏ dấu tiếng Việt; xem cách diễn giải và hệ quả trong A4 của `ASSUMPTIONS.md`.

## Những việc nên làm đầu tiên nếu đưa lên production

1. Đóng khe hở R3 bằng `pg_advisory_xact_lock` theo khóa `(seller_id, fingerprint)`. Ví dụ, hai tin cùng seller và cùng fingerprint sẽ phải lần lượt lấy cùng một khóa: worker thứ hai chờ worker thứ nhất kiểm tra và commit xong, rồi mới kiểm tra. Nhờ vậy nó thấy quyết định của tin thứ nhất. Phải giữ khóa từ trước bước tìm tin trùng đến sau khi quyết định được commit; nếu thả khóa ngay sau khi tìm thì cả hai worker vẫn có thể cùng duyệt tin của mình.
2. Dùng lưu trữ bền vững và bổ sung quy trình vận hành cho backup, migration, giám sát worker. Cảnh báo khi lỗi lặp lại hoặc hàng đợi `pending`/`needs_human` tồn đọng lâu.
3. Thêm xác thực quyền và audit cho quyết định của moderator; xác định chính sách retention/expiry trước khi cài đặt trạng thái `expired`.
4. Quy định rõ cách đồng bộ seed: hiện startup cập nhật các bản ghi đã biết và thêm keyword mới, nhưng không xóa seed đã bị gỡ khỏi file nguồn.
