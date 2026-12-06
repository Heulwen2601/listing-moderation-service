# Giả định và cách diễn giải brief

## A1 — Ưu tiên khi nhiều rule cùng khớp

**Điểm chưa rõ:** Brief nêu kết quả của từng rule nhưng không quy định thứ tự ưu tiên khi nhiều rule cùng khớp. Ví dụ, R4 nói seller đáng tin cậy bỏ qua moderation, trong khi R1 nói listing có từ cấm luôn bị từ chối.

**Quyết định:** R1 luôn từ chối, kể cả với seller đáng tin cậy. Nếu không có R1, R4 duyệt và bỏ qua R2, R3, R5. Với seller còn lại, R3 từ chối trước R2/R5; R2 và R5 được gộp thành một lần chuyển người duyệt. Cách này được cài đặt trong `app/rules.py`.

**Lý do:** Cụm “always rejected” được xem là mạnh hơn ngoại lệ bypass của R4. Nội dung trùng nên bị từ chối thay vì chuyển cho người duyệt như trường hợp chỉ bất thường về giá/xác minh; các lý do cần xem xét có thể được gộp.

**Hệ quả nếu hiểu sai:** Thay đổi thứ tự ưu tiên sẽ làm đổi kết quả với seller đáng tin cậy có từ cấm, seller không xác minh có listing trùng, và listing khớp nhiều rule.

## A2 — Định nghĩa listing active khi kiểm tra trùng

**Điểm chưa rõ:** R3 nói “another active listing” nhưng không định nghĩa trạng thái nào được coi là active, hoặc listing đang `pending` có được tính hay không.

**Quyết định:** Tin ở trạng thái `pending`, `auto_approved`, `needs_human` và `published` được coi là active. Tin ở `auto_rejected`, `rejected` và `expired` không được tính. Khi so trùng, code hiện tại chỉ tìm tin có thứ tự trước tin đang xét theo `(created_at, id)`.

**Lý do:** Tin đang chờ worker hoặc chờ moderator vẫn có thể được đăng, nên cần tính chúng để tránh nhận thêm một tin giống hệt trong lúc chờ.

**Ví dụ và hệ quả:** Bình thường, A đã được lưu ở trạng thái `pending` rồi worker mới kiểm tra B. Vì A đứng trước B, B thấy A và bị từ chối.

Có khe hở khi hai request chạy cùng lúc:

1. A bắt đầu giao dịch lưu trước B, nên `created_at` của A sớm hơn, nhưng giao dịch A chưa commit. Worker chưa nhìn thấy A.
2. B lưu xong và được worker duyệt trước. Lúc đó worker không thấy A nên không phát hiện trùng.
3. A commit và được xử lý sau B. Truy vấn của A chỉ tìm tin đứng trước A; B có `created_at` muộn hơn nên không được xét. A cũng có thể được duyệt.

Như vậy, dù `pending` được tính là active, cả hai tin vẫn có thể được duyệt trong trường hợp cạnh tranh. `created_at` mặc định dùng PostgreSQL `now()`, là thời điểm giao dịch bắt đầu; còn giao dịch khác chỉ nhìn thấy tin sau khi nó commit. Test hiện có kiểm tra trường hợp tuần tự, chưa kiểm tra trường hợp cạnh tranh này. Cần tuần tự hóa kiểm tra và commit theo `(seller_id, fingerprint)` để đóng khe hở.

## A3 — Quy tắc xác định hai listing trùng nhau

**Điểm chưa rõ:** “The same as this one” không chỉ rõ những trường nào xác định hai listing giống nhau hoặc cách chuẩn hóa văn bản.

**Quyết định:** R3 so sánh fingerprint từ cùng seller, title, description, price và category. Title/description được chuyển chữ thường và gộp khoảng trắng; dấu câu và dấu tiếng Việt được giữ nguyên.

**Lý do:** Các trường mô tả listing được đưa vào so sánh; khác biệt hoa-thường và khoảng trắng được xem là không đáng kể.

**Hệ quả nếu hiểu sai:** Tập trường hoặc cách chuẩn hóa khác có thể gây từ chối nhầm listing hoặc bỏ lọt listing gần giống.

## A4 — Chuẩn hóa văn bản cho R1

**Điểm chưa rõ:** R1 yêu cầu so khớp không phân biệt hoa-thường theo ranh giới từ, nhưng không nói có cần bỏ dấu tiếng Việt khi so khớp hay không.

**Quyết định:** So khớp không phân biệt hoa-thường, theo ranh giới từ, cho phép nhiều khoảng trắng giữa các từ của keyword và bỏ dấu tiếng Việt trước khi so khớp. Từ trong seed được giữ lại trong message giải thích.

**Lý do:** Cách này giúp keyword seed như `hang gia` khớp với cách viết tiếng Việt có dấu thường gặp.

**Hệ quả nếu hiểu sai:** Bỏ dấu có thể từ chối nhầm những từ chỉ khác keyword ở dấu. Ngược lại, nếu không bỏ dấu, cách viết có dấu như “hàng giả” sẽ không khớp keyword seed `hang gia` và có thể lọt qua R1.

## A5 — Độ bền dữ liệu khi chạy dịch vụ

**Điểm chưa rõ:** Brief cho phép dữ liệu không cần bền vững qua process restart, nhưng yêu cầu nêu dữ liệu nào sống sót sau khi worker và process khởi động lại.

**Quyết định:** PostgreSQL là nguồn dữ liệu chính. Dữ liệu còn sau khi API/worker restart nếu PostgreSQL data directory vẫn còn. Compose hiện tại dọn volume khi `make run` thoát và không cam kết giữ dữ liệu qua lần dừng toàn bộ stack.

**Lý do:** PostgreSQL cung cấp transaction và cập nhật có điều kiện để phối hợp worker, đồng thời phạm vi yêu cầu bắt buộc là tính đúng đắn khi chạy đồng thời trong phạm vi lưu trữ đã chọn.

**Hệ quả nếu hiểu sai:** Nếu người đánh giá kỳ vọng dữ liệu tồn tại sau khi dừng toàn bộ dịch vụ, Compose hiện tại chưa đáp ứng nếu không cấu hình volume bền vững.

## A6 — Thời điểm publish listing được duyệt tự động

**Điểm chưa rõ:** Brief nói seller đáng tin cậy được publish “ngay”, nhưng cũng yêu cầu API nhận tin phải trả `pending` trước rồi mới kiểm duyệt bất đồng bộ. Vì vậy, “ngay” có thể hiểu là không cần người duyệt, hoặc là phải publish ngay trong lúc xử lý request.

**Quyết định:** Request gửi tin luôn nhận phản hồi `pending`. Worker xử lý sau đó. Nếu seller đáng tin và không vi phạm R1, worker duyệt tự động rồi chuyển tin sang `published`. Hai bước này diễn ra trong cùng một lượt xử lý của worker, nhưng là hai lần cập nhật database riêng biệt; trạng thái `auto_approved` có thể xuất hiện trong chốc lát. Seller đáng tin bỏ qua các rule R2, R3 và R5, nhưng không bỏ qua việc chờ worker.

Khi không có tin chờ, worker mặc định kiểm tra lại sau mỗi 0,3 giây (`WORKER_POLL_SECONDS`). Đây chỉ là khoảng nghỉ giữa hai lần kiểm tra lúc worker rảnh, không phải lời hứa rằng tin sẽ được duyệt trong vòng 0,3 giây. Tin đang xếp hàng hoặc thời gian xử lý có thể làm tăng thời gian chờ.

**Lý do:** Brief yêu cầu API nhận tin và trả lời trước khi worker kiểm duyệt. Vì vậy, “publish ngay” của R4 được hiểu là được tự động duyệt, không phải xử lý đồng bộ ngay trong request gửi tin.

**Hệ quả nếu hiểu sai:** Nếu yêu cầu là tin của seller đáng tin phải thành `published` trước khi API trả lời, cách làm hiện tại chưa đáp ứng; API sẽ trả `pending` trước và worker mới publish sau.

## A7 — Vòng đời hết hạn

**Điểm chưa rõ:** Brief liệt kê `expired` là một trạng thái của tin, nhưng không nói tin hết hạn sau bao lâu, điều gì làm tin hết hạn, hay ai/cơ chế nào chuyển tin sang trạng thái đó.

**Quyết định:** Code nhận `expired` là một trạng thái hợp lệ khi lọc danh sách và có thể trả trạng thái đó trong phản hồi API. Tuy nhiên, hiện không có chức năng tự động hoặc thủ công nào chuyển tin sang `expired`.

**Lý do:** Chưa có quy định về thời hạn. Tự chọn, ví dụ 30 hay 90 ngày, sẽ là tự đặt ra chính sách nghiệp vụ.

**Hệ quả:** Tin sẽ giữ trạng thái hiện tại vô thời hạn. Muốn tin tự hết hạn, cần quyết định thời hạn và bổ sung cơ chế chạy định kỳ để chuyển trạng thái.

## A8 — Seller vừa đáng tin cậy vừa chưa xác minh (R4 và R5)

**Điểm chưa rõ/mâu thuẫn:** R4 nói seller có `trust_score >= 80` bỏ qua moderation và listing được publish ngay. R5 nói listing của seller `verified: false` phải chuyển `needs_human`. Seed cố ý có trường hợp thỏa cả hai điều kiện, chẳng hạn `s-1005` (`trust_score: 88`, `verified: false`).

**Quyết định:** R4 được ưu tiên hơn R5: seller đạt ngưỡng trust được duyệt tự động dù chưa xác minh. R1 vẫn ưu tiên hơn R4 vì từ cấm luôn bị từ chối. Trong code, R4 đưa ra `approved` và lý do chỉ có `R4`; thông tin `seller_verified` được ghi trong detail. Test `test_r4_beats_r5` kiểm tra trường hợp seller tin cậy nhưng chưa xác minh.

**Lý do:** “Bypasses moderation entirely” được hiểu là bỏ qua R5 cùng các kiểm tra moderation khác, trừ quy tắc R1 có câu “always rejected”.

**Hệ quả nếu hiểu sai:** Nếu xác minh là điều kiện bắt buộc bất kể trust score, các seller như `s-1005` sẽ được publish tự động thay vì chờ người duyệt.

## A9 — Vị trí và cách xử lý idempotency key

**Điểm chưa rõ:** Brief yêu cầu hai lần POST với cùng key chỉ tạo một listing; OpenAPI nhắc key gửi trước đó và replay nhưng không định nghĩa key nằm ở header hay field nào của body.

**Quyết định:** Key được gửi bằng header `Idempotency-Key`, sau khi trim phải có từ 1 đến 255 ký tự. Thiếu key hoặc key rỗng trả 400. Cùng key và cùng nội dung listing trả HTTP 200, cùng ID và trạng thái hiện tại của listing; lần gửi đầu trả 202. Cùng key nhưng body khác trả 409. Request body được chuẩn hóa trước khi hash nên thứ tự field/khoảng trắng JSON không làm thay đổi hash.

**Lý do:** Header tách thông tin retry khỏi dữ liệu nghiệp vụ của listing. Trả trạng thái hiện tại giúp client biết kết quả đã xử lý đến đâu khi replay.

**Hệ quả nếu hiểu sai:** Client gửi key trong body hoặc kỳ vọng replay luôn trả `pending` sẽ không khớp với API hiện tại; client cần gửi header ở mọi lần thử lại.

## A10 — Biên giá của R2

**Điểm chưa rõ:** Brief dùng các ngưỡng “more than 3×” và “less than one-third”. Đây là điều kiện nghiêm ngặt; mục này ghi rõ cách code và test áp dụng để tránh hiểu thành `>=`/`<=`.

**Quyết định:** Giá đúng bằng 3 lần median hoặc đúng bằng một phần ba median không bị coi là bất thường. Giá 0 bị coi là thấp hơn một phần ba median (median seed luôn dương). Code so sánh số nguyên bằng `price > 3 * median` và `3 * price < median`, không chia số thực. Test `test_r2_boundaries` kiểm tra đúng hai biên và giá 0.

**Lý do:** Đây là cách diễn giải trực tiếp của “more than”/“less than”, đồng thời tránh sai số dấu phẩy động.

**Hệ quả nếu hiểu sai:** Dùng ngưỡng bao gồm biên hoặc làm tròn phép chia sẽ đổi kết quả cho các listing ở sát ngưỡng.

## A11 — Lưu lý do sau khi moderator quyết định

**Điểm chưa rõ:** Brief cho biết quyết định của người duyệt là pha riêng và OpenAPI nói kết quả pha hiện tại có thể thay thế kết quả escalation; không yêu cầu endpoint/lịch sử quyết định. Brief không nói rõ có cần giữ lại các reason R2/R5 ban đầu sau khi moderator xử lý hay không.

**Quyết định:** Khi moderator approve/reject, code thay `outcome`, `reasons` và `decided_at` bằng kết quả pha người duyệt. Reason cũ của lần escalation không còn trong trường `decision`; thông tin moderator và note được lưu ở các cột riêng, đồng thời reason mới có `rule_id: HUMAN`. Không có lịch sử quyết định.

**Lý do:** API biểu diễn quyết định hiện tại và brief không yêu cầu lưu lịch sử; cách này khớp mô hình một hàng listing với kết quả hiện hành.

**Hệ quả nếu hiểu sai:** Nếu cần kiểm toán vì sao listing ban đầu bị escalation, dữ liệu R2/R5 sẽ mất sau khi moderator quyết định và phải bổ sung bảng audit/history.

## A12 — Thời hạn lease và giới hạn retry của worker

**Điểm chưa rõ:** Brief cho phép retry khi attempt thất bại và yêu cầu giải thích cách xử lý việc chưa hoàn tất, nhưng không quy định thời lượng lease, số lần thử hay khi nào chuyển cho người vận hành.

**Quyết định:** Mỗi lần claim đặt lease mặc định 60 giây (`WORKER_LEASE_SECONDS`) và tăng `attempts`. Sau khi số lần claim đạt 5 (`WORKER_MAX_ATTEMPTS`), worker chỉ chuyển listing sang `needs_human` với reason `SYSTEM` khi lease đã hết hạn. Các giá trị có thể cấu hình bằng environment variables. Lỗi được ghi log. Nếu lần xử lý thứ năm vẫn chạy khi lease hết hạn, worker có thể chuyển listing sang `needs_human`. Kết quả tự động ghi về sau sẽ không được commit vì trạng thái listing không còn là `pending`.

**Lý do:** Lease cho phép lấy lại việc sau khi process chết; giới hạn số lần thử tránh listing lỗi lặp vô hạn mà không có người chú ý.

**Hệ quả nếu hiểu sai:** Lease quá ngắn có thể khiến một attempt còn chạy bị escalation và kết quả muộn bị bỏ; giới hạn thấp có thể chuyển quá nhiều việc sang người duyệt, còn giới hạn cao làm chậm việc đưa lỗi dai dẳng ra xử lý thủ công.
