# Thiết kế — Event Orchestrator: nhật ký sự kiện + job (GĐ2 bước 1 — ORC-03, ORC-06, ORC-08)

> Tạo 2026-11-13. Đặc tả `docs/huong-dan-chuc-nang/03-event-orchestrator.md`. Code: `backend/src/gold_trading/orchestrator/`. Migration 0014.

## 1. Nguyên tắc

- **Sự kiện suy ra từ dữ liệu đã lưu** (nến, `external_records`) theo thời điểm hệ thống **biết** (`known_at`), không móc vào code nạp. Cùng dữ liệu → cùng sự kiện, cùng khóa → nạp lại / quét lại / replay không sinh thêm (2-C01, Gate GĐ2).
- **Chỉ thêm** (trigger chặn UPDATE / DELETE như các bảng khác). Trạng thái job **không lưu đè** — tính từ nhật ký lần thử mới nhất (như ING-30) → restart không mất, không chạy lại job đã xong (ORC-08, 2-C05).
- Orchestrator **không** đưa ra nhận định thị trường; chỉ điều phối.

## 2. Sự kiện (`orchestrator_events`)

| Cột | Ý nghĩa |
| --- | --- |
| `event_id` | `sha256(event_type | subject | event_version)[:40]` — **duy nhất**; ghi lại → bỏ qua |
| `event_type` | xem bảng dưới |
| `subject` | chủ thể (nguồn giá / dữ kiện) |
| `event_version` | phiên bản của chủ thể (giờ mở nến + revision; revision bản ghi ngoài) |
| `occurred_at` | thời điểm sự kiện ngoài đời (giờ đóng nến, `event_time`) |
| `known_at` | lúc hệ thống biết (`max(ingested_at, available_at)` của dữ liệu gốc) — **thứ tự nhân quả** |
| `recorded_at` | lúc bộ quét ghi (chỉ để quan sát; không dùng cho quyết định) |
| `correlation_id` | = `event_id` của sự kiện gốc; job con mang theo (ORC-06) |
| `payload` | tham chiếu nhỏ (khóa bản ghi gốc, cờ) — không chép dữ liệu |

| `event_type` | Từ đâu | `subject` / `event_version` |
| --- | --- | --- |
| `CANDLE_CLOSED` | nến đã đóng (mọi khung, mọi nguồn giá) | `source:feed_id:symbol:timeframe` / `open_time` ISO + `:r<revision>` |
| `CALENDAR_UPDATED` | bản ghi `kind=calendar` | `source:logical_key` / `r<revision>` |
| `ACTUAL_RELEASED` | số actual (`bea_nipa`, `dol_claims`, `bls_values`) | như trên |
| `MACRO_UPDATED` | `fed_h15` (+ chỉ số USD tính từ nến — qua `CANDLE_CLOSED`) | như trên |
| `POSITIONING_UPDATED` | `cftc_cot_gold` | như trên |
| `NEWS_PUBLISHED` | `kind=news` | như trên |

**Thứ tự** (2-C02): `(known_at, event_type, subject, event_version)` — toàn phần, ổn định khi replay dù thứ tự ghi khác.

**Quét:** mỗi nhịp đọc dữ liệu có `known_at` trong `(mốc − 15 phút chồng lấn, now]`, ghi sự kiện theo khóa (trùng → bỏ qua). Mốc = `known_at` lớn nhất đã ghi của luồng đó (tính từ bảng sự kiện, không lưu riêng). Chồng lấn bắt bản ghi commit chậm có `known_at` hơi cũ. Dữ liệu có `known_at` ở tương lai (vd. COT nạp trước giờ công bố) chỉ thành sự kiện khi tới giờ.

## 3. Job (`orchestrator_jobs` + `orchestrator_job_attempts`)

- `job_key = event_type|subject|event_version|job_type@analyzer_version` (ORC-03) — **khóa chính** của `orchestrator_jobs` (tạo job = chèn; trùng → đã có, không tạo lại).
- Nhật ký lần thử (chỉ thêm): `state` ∈ `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `DEAD` (dead-letter), `NO_HANDLER` (loại job chưa có bộ xử lý — analyst GĐ3; không giả kết quả), `SUPERSEDED` (debounce: có sự kiện mới hơn cùng chủ thể); `attempt`, `at`, `deadline_at`, `error_code` (mã ngắn, như ING-30), `output_ref`.
- Trạng thái hiện tại = dòng mới nhất theo `(at, seq)`. Đã `SUCCEEDED` / `DEAD` / `NO_HANDLER` / `SUPERSEDED` → không chạy lại (kết thúc). `RUNNING` quá `deadline_at` (vd. backend tắt giữa chừng) → coi là lần thử thất bại `DEADLINE_EXCEEDED`, xét retry (2-C05).
- Retry / backoff / dead-letter, debounce, bảng sự kiện → job: bước 2.

## 4. Bộ quét (1c — `orchestrator/scanner.py`, 2026-11-13)

- Hai luồng: **nến** (`candle_store.known_between`: `lo < max(ingested_at, available_at) <= now`, chỉ nến mở trong 60 ngày — Gateway nạp bù tối đa ~52 ngày, cắt chunk hypertable) và **bản ghi ngoài** (`record_store.known_between`: `lo < known_at <= now`, mọi revision).
- Mốc `lo` = `known_at` lớn nhất đã ghi của luồng − 15 phút (chồng lấn bắt bản ghi commit chậm). Chưa có sự kiện nào → 2 ngày gần nhất (không dựng lại cả lịch sử khi bật lần đầu). Replay: truyền `since` → quét từ mốc chỉ định.
- Loại sự kiện ngoài theo `kind` / nguồn: `calendar` → `CALENDAR_UPDATED`; `news` → `NEWS_PUBLISHED`; `positioning` → `POSITIONING_UPDATED`; `bea_nipa` / `dol_claims` / `bls_values` / `census_marts` → `ACTUAL_RELEASED`; còn lại (`fed_h15`) → `MACRO_UPDATED`.
- `payload` chỉ tham chiếu: `source`, `logical_key`, `revision`, `record_id` (+ `event`, `series`, `release_ref`, `status` nếu có, ≤ 128 ký tự); nến: `open_time`, `revision`, cờ.
- **Giới hạn đã biết:** bản ghi có `known_at` cũ hơn mốc quá 15 phút mà ghi sau lần quét (commit chậm > 15 phút) bị bỏ sót ở chế độ thường — replay có `since` bắt được. Chi phí: ngay sau một lần nạp bù lớn (35.000 nến) mỗi lần quét trong 15 phút kế tiếp mất ~2 giây (kiểm lại khóa); bình thường vài chục dòng.
- **Kiểm chứng:** `tests/test_orchestrator_scanner.py` 13 test (bộ nhớ + SQLite): 12 việc thật của bộ chạy GĐ1 → đủ 5 loại sự kiện ngoài, quét lại không thêm; nến + sửa nến → sự kiện revision mới; COT nạp sớm chỉ thành sự kiện lúc 20:30 UTC công bố; lần đầu 2 ngày, replay có mốc đủ; quét 7 phút / lần = một lần replay (cùng nhật ký, cùng thứ tự); chồng lấn bắt commit chậm. **Soát lại** (Postgres 16): 7 cặp × 5.000 nến nạp bù + toàn bộ nguồn ngoài → 35.327 sự kiện trong 2,5 giây, Postgres = bộ nhớ cùng thứ tự, quét lại 40 giây sau không thêm.

## 5. Bộ điều phối (bước 2 — `orchestrator/dispatcher.py`, 2026-11-14)

**Định tuyến** (`ROUTER_VERSION = router-2026.11.14`, đặc tả 03):

| Sự kiện | Job | Debounce |
| --- | --- | --- |
| `CANDLE_CLOSED` vàng (`XAU…`) M15 | `TECHNICAL`, `REGIME` | có |
| `CANDLE_CLOSED` cặp USD M15 | `MACRO` | có |
| `CANDLE_CLOSED` khung khác | — | |
| `ACTUAL_RELEASED` | `FAST_LANE`, `EVENT_CALENDAR` | **không** |
| `CALENDAR_UPDATED` | `EVENT_CALENDAR` | không |
| `MACRO_UPDATED` | `MACRO` | có |
| `POSITIONING_UPDATED` | `POSITIONING` | không |
| `NEWS_PUBLISHED` | `FAST_LANE`, `NEWS` | **không** |

- Loại job chưa có bộ xử lý (hiện: mọi loại trừ khi được đăng ký — Technical nối ở bước 3, làn nhanh bước 4, analyst khác GĐ3) → `NO_HANDLER` ngay, **không giả kết quả**. `job_key` mang phiên bản bộ xử lý (`none` khi chưa có) → khi có bộ xử lý / đổi phiên bản, sự kiện trong 2 ngày gần nhất có job mới; job phiên bản cũ không chạy bằng code mới.
- **Debounce** (ORC-04, 2-C03): job `PENDING` có cùng loại + cùng chủ thể mà có sự kiện mới hơn (theo `occurred_at`, rồi phiên bản) → `SUPERSEDED`. Nạp bù 20 nến → Technical chạy 1 lần cho nến mới nhất; 20 công bố → chạy đủ 20.
- **Chạy theo thứ tự nhân quả** của sự kiện. Mỗi lần thử: `RUNNING` (kèm `deadline_at`) → `SUCCEEDED` / `FAILED` / `DEAD`. Mặc định deadline 30 giây, tối đa 3 lần, backoff 10 s × 2^(n−1) (trần 5 phút); lỗi thuộc loại "không thử lại" → `DEAD` ngay. Chạy xong mà quá deadline → **không dùng kết quả**, tính là thất bại `DEADLINE_EXCEEDED` (2-C04). Mã lỗi = tên loại lỗi viết hoa (vd. `RUNTIME_ERROR`), không bao giờ đọc thông điệp.
- **Khởi động lại** (2-C05): nạp lại job chưa kết thúc tạo trong 2 ngày (chỉ mục `orchestrator_jobs.created_at`, migration 0015). `RUNNING` chưa quá deadline → chờ (không chạy song song); quá deadline → `FAILED DEADLINE_EXCEEDED` rồi xét retry.
- **Replay:** cùng nhật ký sự kiện + cùng lịch nhịp → cùng job, cùng trạng thái. Lịch nhịp khác (một nhịp vs nhiều nhịp) chỉ khác ở các job được debounce (nến trung gian `SUPERSEDED` hay đã chạy); job công bố / lịch / tin luôn chạy đủ.
- **Kiểm chứng:** `tests/test_orchestrator_dispatcher.py` 22 test (bộ nhớ + SQLite): định tuyến, mã lỗi chỉ từ loại lỗi (thông điệp chứa khóa không lọt), không nhân đôi + khởi động lại không chạy lại, `correlation_id`, thứ tự nhân quả khi sự kiện tới ngược, debounce theo chủ thể và không bao giờ cho công bố, retry + backoff đúng giây, dead-letter sau 2 / 3 lần và lỗi không thử lại, quá deadline → không dùng kết quả, chết giữa lúc chạy → chờ deadline rồi thử lại, đổi phiên bản bộ xử lý, replay một nhịp vs nhiều nhịp. **Soát lại** (kịch bản riêng): 40 kịch bản ngẫu nhiên (60 sự kiện tới xáo trộn, bộ xử lý lỗi 35 %, khởi động lại 10 % số nhịp) + 1 trên Postgres 16 — bất biến giữ: mỗi `job_key` một job; sau trạng thái kết thúc không ghi thêm; ≤ 3 lần chạy; ≤ 1 lần thành công; `RUNNING` luôn được nối bằng kết quả; job công bố không bao giờ `SUPERSEDED` và cuối cùng đều `SUCCEEDED` / `DEAD`; `FAILED` / `DEAD` luôn có mã ngắn.
- **Chưa làm:** chạy tự động trong backend + thay runner Technical (bước 3); "analyst coi là MISSING khi job DEAD" phía người dùng output (Quality Gate GĐ4 — ghi chú 2-C04).

## 6. Chạy trong backend (bước 3 — `orchestrator/runner.py`, 2026-11-14; ORC-01, ORC-07)

- `OrchestratorRunner`: luồng nền, mỗi **10 giây** một nhịp: quét (nến, bản ghi ngoài, kết quả analyst hết hạn) → bộ điều phối. Đồng hồ máy chủ bị chặn → không chạy. Lỗi một nhịp → log, nhịp sau chạy tiếp.
- **Thay vòng Technical 15 giây** (ORC-01): job `TECHNICAL` (`technical-job-1`) chạy Technical analyst cho đúng nguồn giá trong chủ thể sự kiện, tại thời điểm chạy (nến đã đóng tới lúc đó). Nguồn không còn tài khoản nào dùng → `skipped:feed_inactive`. **Đường lui:** `GT_ORCHESTRATOR=0` → chạy lại vòng 15 giây cũ (không cần sửa code).
- **ORC-07 / 2-C06:** sự kiện `OUTPUT_EXPIRED` sinh từ bảng `analyst_outputs` khi một kết quả **hết hạn mà tới lúc đó chưa có kết quả mới hơn cùng chuỗi** (`known_at = expires_at`, tính lại được). Chủ thể `analyst:source:feed:symbol:timeframe`; **`event_version` = sha256 (64 hex) của `output_id` đầy đủ** (DEC-31, 04/12 — trước đó `output_id[:64]` làm trùng khóa: macro theo nguồn giá bị cắt giữa ngày tháng); `payload.output_id` giữ mã gốc. Chỉ xét kết quả **đã tính tại mốc quét** (`computed_at <= now`; 14/12 — replay đọc cả kho từng thấy kết quả chưa tính). Kết quả ghi khi đã hết hạn quá `OVERLAP` 15 phút (vd. tính lại lúc mở phiên) không sinh sự kiện — vô hại: chưa từng còn hạn, bản trước đã có sự kiện hết hạn. Định tuyến: `INVALIDATE_MARKETVIEW` (chưa có bộ xử lý tới GĐ4 → `NO_HANDLER`) + tính lại `TECHNICAL`. Tính lại không ra kết quả mới (vd. nguồn giá chết, đầu vào không đổi) → không có kết quả còn hạn → người dùng kết quả (Quality Gate / MarketView, GĐ4) coi là thiếu.
- Bảng định tuyến `router-2026.11.14b` (thêm `OUTPUT_EXPIRED`); **`router-2026.11.14c` (GĐ3 bước 2):** `OUTPUT_EXPIRED` của analyst `event` → tính lại `EVENT_CALENDAR` (bảng `RECOMPUTE` trong `dispatcher.py`; thiết kế `28-event-analyst.md`).
- Bộ điều phối chỉ giữ trong RAM sự kiện của job chưa kết thúc (chạy nhiều tháng không phình bộ nhớ).
- **Kiểm chứng:** `tests/test_orchestrator_runner.py` 11 test (bộ nhớ + SQLite): nạp 10 ngày lịch sử → Technical chạy 1 lần; không nến mới → không chạy; nến mới → chạy; kết quả hết hạn → đúng 1 sự kiện (`known_at = expires_at`) → `INVALIDATE_MARKETVIEW` `NO_HANDLER` + tính lại; kết quả cũ đã có kết quả mới thay → không sự kiện; nguồn không còn dùng → bỏ qua; đồng hồ bị chặn → không làm gì; backend mặc định dùng orchestrator, `GT_ORCHESTRATOR=0` → vòng cũ. **Soát lại** (Postgres 16, kịch bản riêng): 6 giờ dữ liệu mẫu, nhịp 15 giây — orchestrator và vòng cũ ra **cùng 24 kết quả Technical** (cùng `as_of`); nhịp đầu 3,6 giây (đọc 5 ngày lịch sử), nhịp sau ≤ 0,4 giây. **Lỗi tìm được khi soát:** bộ điều phối giữ mọi sự kiện đã xử lý trong RAM → sửa chỉ giữ sự kiện của job chưa xong (có test).

## 7. Sửa hiệu năng sau kiểm trên máy (2026-11-14)

- **Trên máy người dùng** (dựng lại bước 3): nhịp đầu quét 2 ngày gặp **31.507 sự kiện** (30.000 nến 6 cặp tiền nạp bù 12/11) → bộ điều phối tạo job từng cái (~57 job/giây) rồi mới debounce → nhịp đầu ước 10–20 phút, mỗi lần khởi động lại mất vài phút kiểm lại — trong lúc đó Technical không chạy.
- **Sửa:** (1) debounce **ngay khi tạo**: route debounce trong một lô chỉ tạo job cho sự kiện mới nhất của mỗi (loại job, chủ thể), sự kiện cũ hơn đếm `superseded` mà không tạo job (không còn dòng `SUPERSEDED` cho chúng); route không debounce (công bố, lịch, tin) vẫn đủ job; (2) `create_jobs_bulk`: một transaction, kiểm khóa đã có theo lô 500, chèn job + lần thử đầu theo lô.
- **Đo (Postgres 16):** 35.327 sự kiện → 542 job (bỏ 39.992 job nến cũ) trong **2,4 giây**; khởi động lại 1,3 giây. Kịch bản ngẫu nhiên + so với vòng cũ (24 / 24 kết quả) vẫn đạt.
- **Khôi phục khi khởi động cũng phải theo lô:** máy người dùng còn ~35.000 job `PENDING` do bản trước tạo từng cái → `_restore` cũ hỏi trạng thái từng job (vài phút). Sửa: `open_jobs_since` (một truy vấn: job + lần thử mới nhất theo `seq`, chưa kết thúc), trạng thái job đang mở giữ trong RAM (`_last`), `SUPERSEDED` ghi theo lô (`append_attempts`). Đo Postgres: 40.534 job `PENDING` của "bản cũ" → khởi động bản mới **6 giây**, còn mở 0. Giới hạn nhỏ: ở lần khởi động đó số "bỏ qua (debounce)" trong log đếm hai lần (một lần lúc tạo — job đã có, một lần lúc đánh dấu) — chỉ là con số hiển thị.

## 8. Trang trạng thái pipeline (bước 5 — DSH-08, 2026-11-14)

- **API** `GET /api/pipeline` (`api/pipeline.py`): mọi người dùng đã đăng nhập (như trang "Nguồn dữ liệu"), chỉ đọc. Nội dung: đếm job theo loại × trạng thái mới nhất trong **24 giờ**; job đang mở (chưa kết thúc, trong 24 giờ) + số job **kẹt** (chưa xong quá 2 phút); **dead-letter 7 ngày** (tối đa 100); 50 job gần nhất; nhịp từng làn nhanh (`spread`, `events`: chạy xong lần cuối, tin chờ từ, đạt / không trong ngân sách 10 giây) + số lần ghi lệnh cấm chậm hơn 10 giây + độ trễ gần nhất.
- **Đọc:** `job_rows(since, states, limit)` — một truy vấn (job + lần thử mới nhất theo `seq` + số lần chạy lớn nhất + loại / chủ thể sự kiện); bộ nhớ = SQLite = Postgres (cùng bộ test). `orchestrator/overview.py` gom.
- **Không lộ gì nhạy cảm:** chỉ mã nguồn giá đã băm (`pf_…`), khóa bản ghi, mã lỗi ngắn (bộ điều phối chỉ ghi tên loại lỗi, không ghi thông điệp — test có lỗi chứa URL + "SECRET" không xuất hiện trong phản hồi). Orchestrator tắt → `orchestrator_enabled = false`, không lỗi.
- **Web:** trang "Pipeline" (`#pipeline`, menu bên trái): làn nhanh, dead-letter, đang chờ, đếm 24 giờ, gần đây; loại job / trạng thái tiếng Việt, mã lạ hiện nguyên mã. Tự cập nhật mỗi 10 giây.
- **Kiểm chứng:** `tests/test_pipeline_status.py` 5 test; `frontend/src/pages/PipelinePage.test.tsx` 2 test. Soát lại riêng: bộ điều phối chạy ngẫu nhiên (400 nhịp, lỗi thử lại / lỗi không thử lại / bỏ cuộc) trên bộ nhớ, SQLite, Postgres 16 → 1.072 job, cả ba kho cho kết quả giống hệt và khớp tham chiếu đọc từng job. Postgres 12.000 job: ~230 ms / lần tải trang.

## 9. Chạy lại nhật ký (replay) — Gate GĐ2 (2026-11-14)

Lệnh (trong container backend, **chỉ đọc**, không ghi DB — chạy được khi backend đang chạy): `python -m gold_trading.orchestrator.replay` (`orchestrator/replay.py`). Thoát 0 = ĐẠT, 1 = KHÔNG ĐẠT. **`--since <UTC>`** (DEC-31): chỉ so sự kiện biết sau mốc, job làn nhanh / lệnh cấm tạo sau mốc, kết quả kỹ thuật tính sau mốc; lần quét đầu tại mốc vẫn nhìn lùi 2 ngày như lần đầu chạy thật. Dùng để so từ lúc dựng một bản đổi khóa sự kiện (nhật ký trước đó dùng khóa cũ). `--since` cũng là cách rút ngắn lệnh khi cần; nó **không** làm lệch phần Sự kiện vì lần quét đầu tại mốc nhìn lùi y như lần đầu chạy thật và chỉ so sự kiện *biết sau* mốc (có test bắt sửa lén sau mốc). Không dùng `--since` chỉ để chạy nhanh khi cần so toàn bộ.

**Tiến độ (2026-12-06):** lệnh trên dữ liệu ~3 tuần chạy > 10 phút mà không in gì (04/12 người dùng tưởng treo) → in tiến độ ra **stderr**: dòng đầu là khoảng quét `start → end` UTC + số lần quét; "1. Sự kiện: x/N (y %) — tới <mốc> — đã m:ss, còn ~m:ss" (~mỗi 5 %, ước còn lại = tuyến tính theo tốc độ đã chạy); "2. Làn nhanh: đang chạy… / xong"; "3. Phân tích kỹ thuật: x/N"; "Xong sau …". Báo cáo cuối (stdout) và mã thoát (0 / 1 / 2) **không đổi**; tiến độ không chạm vào logic so (chỉ đếm). Hàm `run(say=None)` = im lặng như cũ.

| Phần | Cách so |
| --- | --- |
| Sự kiện | Quét lại vào kho trong bộ nhớ từ lúc bộ điều phối ghi sự kiện đầu tiên (lần đầu nhìn lùi 2 ngày như thật), từng 5 phút tới hiện tại − 1 phút → so với nhật ký thật theo `event_id` + toàn bộ nội dung (loại, chủ thể, phiên bản, thời điểm xảy ra / biết, payload). Báo "chỉ có ở nhật ký thật" / "chỉ có khi chạy lại" / "khác nội dung" |
| Làn nhanh | Chạy lại job `FAST_LANE` (cùng phiên bản) trên sự kiện đã quét lại → mọi job thật đã xong phải có cùng kết quả (`block:…` / `flag:…`); mọi lệnh cấm thật (trừ spread / độ trễ — không qua sự kiện) phải được tạo lại y hệt: loại, phạm vi, lý do, bắt đầu, hết hạn, nguyên nhân (`created_at` là lúc ghi nên không so). Lệnh cấm `FAST_LANE_ERROR` (lỗi lúc chạy thật) liệt kê riêng |
| Phân tích kỹ thuật | Mỗi kết quả thật từ lúc bộ điều phối chạy: tính lại tại đúng `computed_at` → phải cùng `output_id` (gồm dấu vân tay dữ liệu vào). Kết quả của phiên bản Technical cũ: bỏ qua, có đếm |
| Không nhân đôi | Không job nào có hơn một lần `SUCCEEDED`; khóa job / lệnh cấm / kết quả analyst duy nhất bằng ràng buộc DB |

**Kiểm chứng:** `tests/test_orchestrator_replay.py` 7 test (bộ nhớ + SQLite): "chạy thật" giả lập 100 phút, nhịp bộ điều phối không đều 2–9 giây, backend tắt 40 phút giữa chừng, CPI + DOL + thông cáo Fed ngoài lịch + phát biểu → chạy lại ĐẠT với bước quét 1 / 5 / 15 phút; sửa lén nhật ký (sự kiện giả, lệnh cấm sai giờ, kết quả kỹ thuật sai, thiếu sự kiện, job thành công 2 lần) → phát hiện. Soát lại trên Postgres 16 qua đúng lệnh dòng lệnh: ĐẠT (288 sự kiện; 50 ngày nến: 3.297 sự kiện), số dòng mọi bảng trước / sau không đổi (không ghi DB).

