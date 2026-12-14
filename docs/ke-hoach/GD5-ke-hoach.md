# GĐ5 — Kế hoạch giao dịch (hồ sơ rủi ro + chiến lược + Risk Engine + Ledger paper): kế hoạch + checklist

> Tạo 2026-11-16. Nguồn sự thật cho mã việc / case: [`docs/giai-doan/GD5-ke-hoach-giao-dich.md`](../giai-doan/GD5-ke-hoach-giao-dich.md). Đặc tả: `docs/huong-dan-chuc-nang/06-strategy-engine.md`, `07-risk-engine-va-ledger.md`. Xong bước nào tick ở **cả hai** file.
>
> **Trạng thái: NGƯỜI DÙNG ĐÃ DUYỆT 2026-11-16** (Q1–Q7 chốt). Code bước 0–2 ở **phiên chat mới** (người dùng chọn). Bước 3 trở đi: hỏi H1–H11 khi tới.
>
> **Làm song song (DEC-28, người dùng 2026-11-16).** **Không đóng GĐ5 trước GĐ1 → GĐ2 → GĐ3 → GĐ4.** Việc kiểm trên máy GĐ1/GĐ2 theo [`lich-kiem-tren-may.md`](lich-kiem-tren-may.md) được ưu tiên (phiên nào có việc kiểm trên máy thì làm việc đó trước). **Không có lệnh thật nào:** GĐ5 chỉ tạo ý định (`TradeIntent`) + quyết định Risk + sổ cái **paper**; không gọi Gateway để gửi lệnh (gửi lệnh từ GĐ8/GĐ9). **Không tự đặt số rủi ro** — mọi con số rủi ro / ngưỡng lỗ lấy từ tài liệu quản lý vốn của người dùng (KN-12, DEC-09: 0,25–0,5 %/lệnh + ngưỡng lỗ ngày/tuần là luật cứng); chưa có số → Risk **từ chối mọi intent** (mặc định an toàn). **16/11: người dùng đã gửi tài liệu "Quản lý vốn khi giao dịch vàng (XAU/USD)" v1.0** (16 chương + 7 phụ lục) — áp dụng ở mục "Áp dụng tài liệu Quản lý vốn" bên dưới. Tài liệu tự ghi mọi con số là **ví dụ minh họa** → số của hồ sơ rủi ro vẫn do người dùng chọn (hỏi từng câu), không chép số ví dụ.

## Nhánh code

- Code GĐ5 làm trên **nhánh riêng tách từ `claude/affectionate-einstein-8ypy59`** (đã gồm KN-03 spread theo phút — `market/quote_minutes.py`, đã gộp từ `claude/vigilant-hopper-f4wuqk`; KN-05 lịch sử thông số broker — `storage/broker_history.py`, `spec_at`, migration 0023; KN-21 `model_copy` kiểm lại). Tên đề xuất: `gd5-rui-ro` (đặt khi bắt đầu code).
- **Chưa lên `develop`** cho tới khi người dùng chọn lịch dựng lại (sau Gate GĐ1 + GĐ2, sau khi nhánh chờ đã lên). Migration GĐ5 đánh số **sau 0023**; nếu nhánh chờ đổi số trước khi lên `develop` → đánh lại số trước khi gộp.
- Mỗi bước: test + ruff (+ `npm run build` nếu sửa giao diện), **kiểm mã thoát thật** (`echo $?` / `PIPESTATUS`, không dựa vào chữ "passed"), rồi commit (nhắc mã việc) → push nhánh GĐ5 → kiểm CI (job `docker` TimescaleDB thật).

## Hiện trạng code (đọc ngày 16/11 trên nhánh chờ)

- `risk/engine.py`: `RiskEngine.evaluate(intent, view, ctx)` — **bên gọi đưa** `MarketView` và `SafetySupervisor`; hỏi `SafetySupervisor.allows_new_orders()` (chỉ xét ACTIVE, **không thấy lệnh cấm làn nhanh** DEC-20) → F-02 / KN-01. Khối lượng = rủi ro / (khoảng SL × `contract_size=100` hằng số); **không** cộng spread / trượt giá / phí; `max_spread=0,5` cố định; `max_risk_per_trade=0,005`, `max_total_reserved=0,02` là **số đặt sẵn trong code** (chưa phải số người dùng chốt) → KN-02. Tiền dùng `float`.
- `risk/ledger.py`: sổ reserve/release chỉ-thêm **trong bộ nhớ** (mất khi khởi động lại).
- `accounts/runtime.py:153` `AccountRegistry.allows_new_orders(tài khoản)`: Safety ACTIVE + chủ tài khoản không bị khóa + không còn lệnh cấm làn nhanh; đọc lỗi → `False`.
- `storage/market_views.py` `current(scope, at)`: MarketView mới nhất đã biết của đúng nguồn giá, còn hạn và chưa bị vô hiệu; không lùi bản cũ.
- `storage/broker_history.py` `spec_at(tài khoản, mã, lúc)`: thông số broker tại thời điểm (cỡ hợp đồng, point, digits, lot min/max/bước, stops/freeze level, swap, đòn bẩy, tiền lợi nhuận, tiền tài khoản). **Không có** giá trị tick (`trade_tick_value`) và **không có** phí hoa hồng (MT5 không báo phí trong thông số mã).
- `market/quote_minutes.py`: spread theo phút (trung vị, p95, lớn nhất — đơn vị point), giữ vĩnh viễn; đọc point-in-time.
- `strategy/`: trống. Risk Engine **chưa nằm trong luồng thật nào** (chỉ test).

## Ý tưởng chính

- **Risk là cổng cuối và tự đi hỏi**: lúc quyết, Risk tự đọc trạng thái thật (cổng tài khoản, MarketView hiện hành, thông số broker, equity, spread) — không tin dữ liệu do bên gọi đưa. Thiếu / cũ / lỗi đọc → `REJECTED` có lý do.
- **Rủi ro thật ≤ mức được duyệt**: rủi ro một lệnh = lỗ khi chạm SL **+ spread + trượt giá ước tính + phí** (+ swap nếu giữ qua đêm), theo thông số **thật** của broker tại lúc quyết. Lot làm tròn **xuống**; dưới lot tối thiểu → từ chối, nói rõ thiếu bao nhiêu (5-C01).
- **Không số nào tự bịa**: số rủi ro từ hồ sơ rủi ro người dùng duyệt (có phiên bản); số kỹ thuật chưa hiệu chỉnh (vd. hệ số trượt giá) ghi là "giá trị khởi đầu chưa hiệu chỉnh" + lý do trong thiết kế, sau đó vào sổ tham số (KN-08).
- **Tiền dùng `Decimal`** ở mọi phép tính tiền / rủi ro / PnL mới (CORE-05).
- **Ngoài phạm vi GĐ5:** gửi lệnh, Execution, Guardian EA (GĐ8/GĐ9); backtest (GĐ6); hiệu chỉnh xác suất (GĐ7). Cờ `UNVALIDATED_RULES` vẫn chặn SHADOW/LIVE (DEC-25) — GĐ5 chỉ chạy PAPER.

## Thứ tự làm (mỗi bước: thiết kế → code + test (gồm trường hợp xấu) + soát lại kịch bản riêng → tick → commit → push nhánh GĐ5 → kiểm CI)

### Bước 0 — Chuẩn bị (không đổi hành vi)
- [x] Tạo nhánh GĐ5 từ `claude/affectionate-einstein-8ypy59`; chạy test gốc (backend, mt5_gateway, frontend) + ruff, ghi số làm mốc. *(16/11: nhánh `claude/fervent-hypatia-n3uyfn` = nhánh chờ + gộp nhánh kế hoạch. Mốc: backend 2330 passed, 2 skipped; mt5_gateway 206; frontend 140 test, check + build đạt; ruff sạch.)*
- [x] Thiết kế `docs/thiet-ke/35-risk-engine.md` (khung): luồng quyết định, danh sách lý do từ chối, đơn vị (giá / point / tiền tài khoản), nguồn của từng số (thông số broker, hồ sơ rủi ro, giá trị khởi đầu chưa hiệu chỉnh). Viết **trước** khi code bước 1–2.

### Bước 1 — RSK-10 (KN-01, BẮT BUỘC, ĐẦU TIÊN): Risk tự đọc cổng thật lúc quyết; 5-C14, 5-C15
- [x] `RiskEngine` nhận **các cổng đọc** thay vì giá trị: `AccountRegistry` (gọi `allows_new_orders(account_id)` — Safety + khóa người dùng + lệnh cấm làn nhanh DEC-20) và `MarketViewStore` (gọi `current(nguồn giá của tài khoản, now)`). **Bỏ** tham số `SafetySupervisor` và `MarketView` do bên gọi đưa; intent chỉ mang `market_view_id` → Risk so với MarketView hiện hành (khác id / không có → `REJECTED`).
- [x] Đọc cổng ném lỗi → `REJECTED` (`GATE_READ_ERROR`), không ném lên người gọi, không cho qua.
- [x] Sửa ghi chú RSK-01 trong file giai đoạn (trước đây "Kiểm Safety" chưa gồm DEC-20).
- [x] **Ghi chú KN-14 (nguồn lịch hỏng mà không có bản ghi lịch mới → MarketView tạo lúc nguồn còn khỏe dùng được tới 15 phút):** **Q1 chốt 16/11: Risk tự kiểm** — Risk đọc sức khỏe nguồn lịch lúc quyết (lần nạp gần nhất lỗi hoặc quá hạn → `REJECTED` `CALENDAR_SOURCE_UNHEALTHY`), không chờ MarketView hết hạn. Ngưỡng "quá hạn" lấy theo chu kỳ nạp sẵn có của nguồn lịch (ghi thiết kế 35); test: nguồn lỗi + MarketView còn hạn → `REJECTED`.
- [x] Test: lệnh cấm làn nhanh còn hạn + Safety ACTIVE → `REJECTED` (5-C14); MarketView bị vô hiệu sau khi tạo intent, trước lúc duyệt → `REJECTED` (5-C15); chủ tài khoản bị khóa → `REJECTED`; nguồn giá khác → không thấy MarketView; cổng đọc lỗi → `REJECTED`; test cũ của RSK-01 / 4-C05 / 4-C06 chuyển sang API mới vẫn đúng.
- [x] Soát riêng: `create_app` thật (SQLite) + orchestrator + làn nhanh thật: tạo lệnh cấm qua đường thật (sự kiện HIGH / spread giãn) → Risk từ chối; vô hiệu MarketView qua Fusion thật → Risk từ chối. Đột biến: đổi Risk về hỏi `SafetySupervisor` → test 5-C14 phải đỏ.

### Bước 2 — RSK-11 (KN-02, BẮT BUỘC): khối lượng + rủi ro theo thông số thật; 5-C01, 5-C02, 5-C16 (+ RSK-08, CORE-05 phần Risk)
- [x] **2a — Thông số broker tại lúc quyết:** đọc `spec_at(tài khoản, mã broker, now)` (KN-05). Không có dòng / thiếu trường cần (cỡ hợp đồng, point, lot min/max/bước, tiền lợi nhuận, tiền tài khoản) → `REJECTED` `BROKER_SPEC_MISSING`. Thông số quá cũ so với nhịp tim (Gateway mất kết nối) → `REJECTED`. **Bỏ** `SymbolSpec` hằng số (`contract_size=100`). **Q2 chốt 16/11:** chỉ tài khoản USD + tiền lợi nhuận USD (giá trị 1 USD giá / lot = cỡ hợp đồng thật); khác (USC, EUR…) hoặc trường tiền `NULL` → `REJECTED` `CURRENCY_UNSUPPORTED`. Giá trị tick từ Gateway làm khi người dùng chọn sàn thật (ghi việc mới vào file giai đoạn lúc đó).
- [x] **2b — Equity thật:** equity lấy từ nhịp tim Gateway mới nhất của tài khoản (không do bên gọi đưa); quá cũ / không có → `REJECTED` `EQUITY_STALE`. Tuổi tối đa: giá trị khởi đầu chưa hiệu chỉnh, ghi thiết kế 35.
- [x] **2c — Chi phí vào rủi ro** (đúng công thức tài liệu QLV mục 5.2 + 3.5: *khoảng SL thực = |vào − SL| + spread + buffer trượt giá*; *lot = tiền rủi ro / (khoảng SL thực × cỡ hợp đồng)*, làm tròn xuống; phí hoa hồng / oz cộng thêm; test lại đúng hai ví dụ tính tay của mục 5.2 — 0,20 lot và 0,17 lot / 98,6 USD — và tình huống 11.2 — 0,02 lot / 37,6 USD): rủi ro / lot = (khoảng SL + spread hiện tại + trượt giá ước tính) × giá trị một đơn vị giá / lot **+ phí khứ hồi / lot**. Phí (**Q3 chốt 16/11**): người dùng nhập "phí / lot" cho từng tài khoản (có phiên bản + audit); chưa nhập → `REJECTED` `COMMISSION_UNKNOWN`; 0 chỉ khi người dùng nhập 0. Trượt giá ước tính (**Q4 chốt 16/11: theo spread xấu của chính sàn**): đệm = p95 của `spread_p95` theo phút (KN-03) của đúng nguồn giá trong 30 ngày trước lúc quyết, đọc point-in-time, chỉ phút thị trường mở (bỏ phút có cờ `CALENDAR_CLOSED`); ít hơn số phút tối thiểu (ghi thiết kế 35) → `REJECTED` `SLIPPAGE_BASELINE_MISSING`, không đoán. Ghi rõ "giá trị khởi đầu chưa hiệu chỉnh — proxy, không phải trượt giá đo được"; đo lại bằng deal thật ở GĐ9 (vào sổ tham số KN-08). Không che được trượt giá lúc ra tin → xử lý bằng chặn vào lệnh quanh tin (DEC-20) + H7. Khối lượng = rủi ro cho phép / rủi ro mỗi lot, làm tròn **xuống** theo bước lot; < lot tối thiểu → `REJECTED` `BELOW_MIN_VOLUME` + số tiền / vốn còn thiếu (5-C01); > lot tối đa → cắt về tối đa. Tính bằng `Decimal`.
- [x] **2d — Ngưỡng spread theo phân bố của chính sàn** thay `max_spread=0,5` (**Q5 chốt 16/11**): spread hiện tại > **cùng mốc p95 30 ngày của câu Q4** → `REJECTED` `SPREAD_TOO_WIDE` (ghi cả spread hiện tại và ngưỡng); băng chặn làn nhanh (> 3 × trung vị 60 phút, DEC-20) giữ nguyên, hai lớp độc lập; ngưỡng là "giá trị khởi đầu chưa hiệu chỉnh" (sổ tham số KN-08) (dùng spread theo phút KN-03 của đúng nguồn giá, đọc point-in-time; không đủ dữ liệu → `REJECTED` `SPREAD_BASELINE_MISSING`, không đoán).
- [x] **2e — RSK-08 (stops / freeze level, 5-C02):** SL gần hơn `max(stops_level × point, spread hiện tại)` → `REJECTED` `SL_TOO_CLOSE`; SL quá xa (rủi ro 1 lot tối thiểu đã vượt mức) → rơi vào 5-C01.
- [x] Test **tính tay** (bảng trong thiết kế 35): tài khoản USD + 1 lot = 100 oz; broker 1 lot ≠ 100 oz (vd. 10 oz, 1 oz); tài khoản khác tiền (theo Q2); spread + trượt + phí làm lot nhỏ đi đúng số (5-C16); lot làm tròn xuống, không bao giờ lên; thiếu thông số / equity cũ / thiếu nền spread → từ chối; `stops_level` `NULL` (Gateway không đọc được) → coi như chưa biết → từ chối (không coi là 0).
- [x] Soát riêng: viết lại công thức độc lập (bảng tra / phân số chính xác) so trên hàng nghìn tổ hợp ngẫu nhiên → lệch 0; bất biến "rủi ro thật (gồm chi phí) ≤ mức được duyệt" trên mọi tổ hợp; Postgres + TimescaleDB qua CI.

### Bước 3 — Hồ sơ rủi ro có phiên bản (DB-07, RPF-01; DEC-09 / KN-12) — CẤU TRÚC, CHƯA CÓ SỐ
- [x] Bảng `risk_profiles` chỉ-thêm (migration sau 0023), mỗi tài khoản một chuỗi phiên bản; ai tạo, lúc nào, lý do; trigger chặn sửa / xóa. Trường theo **mẫu kế hoạch cá nhân của tài liệu QLV (mục 10.1, 18 mục)** gộp với 9 câu hỏi KN-12 — xem bảng "Áp dụng tài liệu Quản lý vốn" (rủi ro / lệnh, ngưỡng lỗ ngày / tuần + mốc reset + múi giờ, chuỗi thua, drawdown dừng hẳn, số lệnh mở / tổng rủi ro mở, qua đêm / cuối tuần / qua tin, tăng rủi ro khi lãi, nạp / rút).
- [x] Kiểm hợp lệ cứng: rủi ro / lệnh **trong [0,25 %; 0,5 %]** (DEC-09) — ngoài khoảng → không lưu được. Mục tiêu 4–5 %/ngày nếu có chỉ lưu làm ghi chú, **không** đi vào phép tính nào.
- [x] `RiskPolicy` **bỏ số mặc định** (`0,005`, `0,02`): Risk đọc hồ sơ hiện hành của tài khoản; **chưa có hồ sơ → `REJECTED` `NO_RISK_PROFILE`**. Hồ sơ đổi giữa lúc tính và lúc duyệt → tính lại dưới khóa (5-C13).
- [x] Ai được tạo hồ sơ (**Q6 chốt 16/11: (B) USER chủ tài khoản tự quyết**): chỉ chủ tài khoản tạo / sửa hồ sơ của tài khoản mình, có hiệu lực ngay (kể cả nới); **ADMIN không tạo / sửa / duyệt** hồ sơ của USER (đúng DEC-16: ADMIN không giao dịch). Vẫn giữ: giới hạn cứng DEC-09 (0,25–0,5 %/lệnh) do hệ thống chặn, không ai vượt được; mọi lần đổi lưu phiên bản + ai / lúc nào / lý do; intent đang chờ duyệt dùng phiên bản hồ sơ lúc quyết (tính lại dưới khóa, 5-C13).
- [x] Số cụ thể: ~~chờ tài liệu~~ **người dùng chốt H1–H11 16/11** (KN-12). Test dùng số giả có nhãn rõ "chỉ để test"; hồ sơ v1 của người dùng có test hợp lệ (`USER_V1`). **Nhập lên máy người dùng:** qua trang Rủi ro (bước 8).

### Bước 4 — Hạn mức theo thời gian + danh mục (RSK-05, RSK-04, RSK-06; 5-C05, 5-C06, 5-C12, 5-C13)
- [x] RSK-05: lỗ ngày / tuần (mốc reset + múi giờ theo hồ sơ, test đổi giờ DST), drawdown từ đỉnh, chuỗi thua — tính từ equity thật (lịch sử equity theo giờ KN-05 + nhịp tim) **và** PnL paper của sổ cái. Chạm ngưỡng → chặn lệnh mới tới kỳ sau + đề nghị Safety `PAUSED` (Safety có quyền cao nhất; Risk không tự mở lại). Số ngưỡng: từ hồ sơ (bước 3).
- [x] Thêm theo tài liệu QLV: giới hạn lỗ **tháng** (mục 7.2), **số lệnh tối đa / ngày** (7.2), **bậc thang giảm rủi ro theo drawdown** (7.3 — bậc cao nhất không vượt mức rủi ro / lệnh trong hồ sơ, tức ≤ 0,5 % theo DEC-09; quay lại bậc cũ theo luật viết sẵn), **không tăng rủi ro sau chuỗi thắng** (7.4, mục 8 KN-12). Thay đổi hồ sơ: người dùng tự quyết, có hiệu lực ngay (Q6 = B; tài liệu QLV 10.3 khuyên tăng rủi ro chậm lại — người dùng đã cân nhắc và chọn tự quyết). Khối lượng **tự tăng / giảm theo equity** (tỷ lệ cố định, tài liệu 7.4) — người dùng đã xác nhận hợp lý 16/11. — 16/11: lỗ tháng + lệnh / ngày (4c), dừng hẳn theo sụt (H6, 6c); bậc thang **không áp dụng** khi H1 = 0,25 % (đã là sàn DEC-09).
- [x] RSK-04: exposure ròng / gộp theo mã, số lệnh mở tối đa, **trần tổng rủi ro mở ("heat", 7.1)** gồm reservation đang mở; **mọi lệnh vàng cùng chiều tính là một vị thế** (7.5, tình huống 11.5). **Chặn bình quân giá lỗ / martingale** (chương 8): không thêm lệnh cùng chiều khi lệnh đang mở còn lỗ — chi tiết theo câu hỏi. **Kiểm tra gap** (7.6): tổng lot mở × cỡ hợp đồng × khoảng gap kịch bản ≤ mức chịu được trong hồ sơ.
- [x] RSK-06: `REDUCED` có lý do cụ thể (hạn mức nào cắt), TTL quyết định, gắn phiên bản chính sách **và** phiên bản hồ sơ rủi ro.
- [x] Test: chạm ngưỡng ngày → chặn tới mốc reset kế tiếp (gồm ngày đổi DST); chuỗi thua; hai intent đồng thời (8 luồng) không vượt tổng; equity đổi giữa chừng.

### Bước 5 — Margin + chi phí qua đêm (RSK-03, RSK-09; 5-C07, 5-C08, 5-C09)
- [x] **Trần đòn bẩy thực tế** (tài liệu QLV 4.2: giá trị danh nghĩa mọi vị thế / equity ≤ trần trong hồ sơ — số do người dùng chọn), độc lập với đòn bẩy sàn cho.
- [x] RSK-03: margin cần ≈ khối lượng × cỡ hợp đồng × giá / đòn bẩy (đòn bẩy + margin trống từ thông số / nhịp tim thật); không đủ → giảm khối lượng hoặc `REJECTED` (5-C09); đòn bẩy bị broker đổi → dùng giá trị tại lúc quyết (KN-05).
- [x] RSK-09: swap theo `swap_mode` thật (chỉ hỗ trợ các kiểu đã kiểm; kiểu lạ → không cho giữ qua đêm), thứ Tư (hoặc ngày `swap_rollover3days`) ×3; cộng vào rủi ro khi chính sách cho giữ qua đêm.
- [x] 5-C07 qua cuối tuần: theo hồ sơ (cấm, hoặc cho kèm rủi ro gap — cách tính gap là giá trị khởi đầu chưa hiệu chỉnh, chỉ đặt khi người dùng chọn "cho"). — 16/11: H8 = cấm; chặn vào lệnh (5c) + đóng lệnh đang mở 30 phút trước (6d).
- [x] Test tính tay margin / swap với số broker giả có nhãn; `swap_mode` lạ → chặn qua đêm.

### Bước 6 — Sổ cái paper bền vững (DB-06, LED-02, LED-04, LED-05; CORE-05)
- [x] (6a, 16/11) Migration bảng reservation / ý định / quyết định / lệnh paper / vị thế paper (chỉ-thêm, sự kiện bù trừ có lý do + người làm + liên kết bản gốc). `RiskLedger` bản SQL + bản bộ nhớ, cùng giao diện; khóa ở DB (giao dịch + khóa hàng) để hai tiến trình không cùng vượt hạn mức.
- [x] (6b, 16/11) LED-04: "khớp" paper giả lập (giá ask/bid thật của nguồn giá lúc đó + trượt giá ước tính) → exposure + PnL `Decimal`; đóng lệnh khi chạm SL/TP theo giá thật (chỉ nến / giây đã có — không nhìn trước).
- [x] (6a + 6d, 16/11) LED-05: khởi động lại giữa reserve và "gửi" → khôi phục từ DB qua `idempotency_key`; reservation hết hạn mà không có lệnh → nhả (sự kiện bù trừ).
- [x] (16/11) Test: crash giả lập ở từng điểm; trùng `idempotency_key` → một luồng; 8 luồng tranh ngân sách trên Postgres; Postgres + TimescaleDB qua CI.
- [x] (6c, 16/11) Phần hoãn từ bước 4: **H6** dừng hẳn khi sụt 5 % từ đỉnh (mở lại cần `DRAWDOWN_RESET` có lý do), **H10** nạp / rút tách khỏi lãi lỗ + điều chỉnh đỉnh.
- [x] (6d, 16/11) Phần hoãn từ bước 5: **H8** đóng mọi lệnh 30 phút trước cuối tuần / lễ; **H7** qua tin HIGH chỉ giữ lệnh đã an toàn (`PaperMonitor.tick`).

### Bước 7 — Chiến lược v1 (STR-06 trước, rồi STR-02..05; 5-C03, 5-C04, 5-C11)
- [x] (17/11, người dùng duyệt cả bản) **STR-06 — Văn bản chiến lược v1** ở `docs/thiet-ke/36-chien-luoc-v1.md`, **người dùng duyệt trước khi code**: điều kiện vào (MarketView còn hạn, nghiêng LONG/SHORT, confidence đạt ngưỡng theo regime, không cờ cấm), phiên giao dịch, cửa sổ cấm (tin), SL theo ATR, TP theo R:R, BE, trailing, time-stop, số lệnh tối đa, tín hiệu ngược chiều khi đang có lệnh (5-C03). Mọi ngưỡng là giá trị khởi đầu chưa hiệu chỉnh (GĐ6 đo). Cách viết (**Q7 chốt 16/11: (A)**): người phát triển soạn nháp tiếng Việt đơn giản từ luật GĐ4 (MarketView + Technical / ATR), kèm ví dụ số; người dùng đọc, sửa, duyệt. **Chiến lược có phiên bản** (mỗi intent / quyết định gắn phiên bản chiến lược; bản cũ giữ lại, quay lại được); phiên bản mới — kể cả đổi một con số — là **chưa kiểm chứng** (DEC-25) cho tới khi backtest GĐ6 + người dùng duyệt; bản đã duyệt chạy thật không tự chuyển sang bản mới; đếm số lần sửa / số tham số (KN-07, KN-08) để tránh khớp quá mức.
- [x] (17/11) STR-02/03: `strategy/` sinh `TradeIntent` (entry, SL, TP, `risk_budget_requested` = mức của hồ sơ, `expiry` ngắn, `idempotency_key` xác định từ chiến lược + mã + khung + MarketView) — **không tự suy khối lượng**.
- [x] (17/11) STR-04 / 5-C04: chống trùng cho cùng chiến lược / mã / khung; giới hạn số intent.
- [x] (17/11) STR-05: audit (lưu intent + quyết định Risk + lý do từ chối), chạy mỗi khi có MarketView mới (sau Fusion trong nhịp orchestrator) → Risk → sổ cái paper. **Không** có đường nào tới Gateway gửi lệnh (test khẳng định).
- [x] (17/11) Soát riêng: chạy trên nến mẫu nhiều ngày qua orchestrator thật → không intent nào khi MarketView hết hạn / bị vô hiệu / NEUTRAL; SAMPLE luôn có nhãn; Risk từ chối hết khi chưa có hồ sơ rủi ro.

### Bước 8 — Kế hoạch khả thi + trang Rủi ro (RPF-02..05, DSH-05)
- [x] (17/11) RPF-02/03: báo cáo khả thi bằng số cụ thể: với vốn + thông số broker thật + ATR M15 **đo thật** + spread thật → SL đề xuất, lot, rủi ro thật gồm chi phí, vốn tối thiểu để lot nhỏ nhất nằm trong 0,25 % / 0,5 % (ví dụ tính tay trong đánh giá: SL ≈ 19,5 USD ở 0,01 lot → ≈ 3.900 / 7.800 USD — **phải tính lại bằng số thật**). Lệnh `cli kha-thi` (chỉ đọc) để chạy trên máy người dùng.
- [x] (17/11) RPF-04: SAMPLE → nhãn "chỉ minh họa", không bao giờ dẫn tới quyết định thật.
- [x] (17/11) RPF-05 / DSH-05: trang **Rủi ro** — hồ sơ hiện hành + lịch sử phiên bản, hạn mức đã dùng hôm nay / tuần này, reservation đang mở, quyết định Risk gần đây + lý do (tiếng Việt), báo cáo khả thi. OpenAPI + `npm run gen:api`; test API + giao diện.

### Bước 9 — Tài liệu cuối GĐ5 (KN-08, KN-07 — cân nhắc, người dùng duyệt)
- [x] (17/11, người dùng duyệt) KN-08 — **Sổ tham số** `docs/thiet-ke/so-tham-so.md`: mọi ngưỡng chưa hiệu chỉnh (GĐ2–GĐ5) với giá trị, phiên bản, lý do, có được tối ưu ở GĐ6 không.
- [x] (17/11, người dùng duyệt) KN-07 — **Giao thức đánh giá đăng ký trước** (bản nháp cho GĐ6): walk-forward, đoạn ngoài mẫu không đụng tới, số lệnh tối thiểu, chỉ số sau chi phí, so mốc ngẫu nhiên, Deflated Sharpe / PBO. Viết **trước** khi chạy backtest; tiêu chí (BT-04) người dùng duyệt.

### Bước 10 — Gate GĐ5
- [x] (17/11) Mọi case 5-C01..C16 có test (ghi tên test vào bảng case) — rà 17/11: 5-C11, 5-C12 thêm tên test; **5-C13 làm nốt** (Risk đọc lại nhịp tim MT5 dưới khóa: equity / ký quỹ / đòn bẩy mới nhất, thông số đổi → `BROKER_SPEC_CHANGED`; 6 test); 46 tên test trong bảng đều kiểm có thật bằng script
- [x] (16–17/11) Người dùng duyệt hồ sơ rủi ro (DEC-09 / KN-12 — chọn H1–H11 16/11) và văn bản chiến lược (STR-06 — duyệt 17/11). Lưu hồ sơ vào DB trên máy = bước C của mục kiểm trên máy
- [ ] Báo cáo khả thi trên dữ liệu thật của máy người dùng (`cli kha-thi`)
- [ ] **Gate GĐ1 → GĐ2 → GĐ3 → GĐ4 đã đóng** (DEC-28)
- [ ] Người dùng xác nhận

## Câu hỏi cần người dùng trả lời (hỏi lần lượt, mỗi lần một câu)

| Mã | Câu hỏi | Cần cho | Trả lời |
| --- | --- | --- | --- |
| Q1 | Nguồn lịch hỏng mà chưa có bản ghi mới → nhận định cũ còn dùng được tới 15 phút (ghi chú KN-14). Risk có tự kiểm sức khỏe nguồn lịch lúc quyết không? | Bước 1 | **Chốt 16/11: Risk tự kiểm.** Lúc duyệt, Risk tự xem sức khỏe nguồn lịch (lần nạp gần nhất lỗi / quá hạn) → lỗi thì `REJECTED` ngay, không chờ nhận định hết hạn 15 phút. Chấp nhận có thể từ chối nhầm vài lần khi trang lịch chập chờn |
| Q2 | Tiền lợi nhuận của mã vàng khác tiền tài khoản (vd. tài khoản cent, tài khoản EUR): quy đổi thế nào? | Bước 2a | **Chốt 16/11: USD trước, giá trị tick sau.** GĐ5 chỉ tính khi tài khoản USD **và** tiền lợi nhuận của mã = USD; khác → `REJECTED` `CURRENCY_UNSUPPORTED`. Khi người dùng chọn sàn thật: thêm `trade_tick_value` / `trade_tick_size` từ Gateway (cập nhật Gateway trên máy) để hỗ trợ tài khoản cent / tiền khác |
| Q3 | Phí hoa hồng / lot (MT5 không báo trong thông số mã): lấy từ đâu? | Bước 2c | **Chốt 16/11: nhập tay.** Mỗi tài khoản có trường "phí hoa hồng / lot (khứ hồi, tiền tài khoản)" do người dùng nhập theo trang của sàn, lưu có phiên bản + audit; **chưa nhập → `REJECTED` `COMMISSION_UNKNOWN`**; sàn không thu phí → người dùng phải chủ động nhập 0 (không tự hiểu là 0). Tài liệu QLV 3.5 xác nhận phải cộng phí vào rủi ro. Sau GĐ9: đối chiếu với phí thật trên deal MT5 |
| Q4 | Trượt giá ước tính khi chưa có lệnh thật để đo | Bước 2c | **Chốt 16/11: (A) theo spread xấu (p95, 30 ngày) của chính sàn**, ghi "chưa hiệu chỉnh", đo lại khi có lệnh thật |
| Q5 | Ngưỡng "spread quá rộng" của Risk theo phân bố spread của chính sàn | Bước 2d | **Chốt 16/11: (A)** từ chối khi spread lúc quyết vượt mức xấu p95 30 ngày của chính sàn (cùng mốc Q4); làn nhanh DEC-20 giữ nguyên |
| Q6 | Ai được tạo / đổi hồ sơ rủi ro (USER chủ tài khoản, ADMIN, hay USER tạo + ADMIN duyệt) | Bước 3 | **Chốt 16/11: (B) USER tự quyết**, có hiệu lực ngay; ADMIN không can dự. Giới hạn cứng DEC-09 vẫn do hệ thống chặn; mọi lần đổi có lịch sử |
| Q7 | Văn bản chiến lược v1: người phát triển soạn nháp từ luật GĐ4 để người dùng duyệt, hay người dùng có chiến lược riêng gửi vào | Bước 7 | **Chốt 16/11: (A)** người phát triển soạn nháp từ luật GĐ4, người dùng sửa + duyệt; chiến lược có phiên bản, sửa được về sau (bản mới = chưa kiểm chứng tới khi backtest + duyệt) |
| KN-12 | 9 câu về quản lý vốn (đánh giá độc lập mục 5.D) — **lấy từ tài liệu người dùng gửi**, không hỏi đoán | Bước 3–5 | **Xong 16/11** qua H1–H11 (khung tài liệu QLV + số người dùng chọn) |

## Áp dụng tài liệu Quản lý vốn (người dùng gửi 2026-11-16)

Tài liệu "Quản lý vốn khi giao dịch vàng (XAU/USD)" v1.0 là tài liệu giáo dục; **mọi con số trong đó là ví dụ** (tài liệu tự ghi). Hệ thống dùng **khung + công thức** của tài liệu; **con số** do người dùng chọn — hỏi lần lượt (H1, H2…) khi tới bước 3, mỗi câu kèm vùng tài liệu nêu + khuyến nghị thận trọng, luôn nằm trong DEC-09. Chưa chọn → Risk từ chối (`NO_RISK_PROFILE`).

| Mục mẫu 10.1 | Hệ thống dùng thế nào | Bước | Số |
| --- | --- | --- | --- |
| 1. Vốn rủi ro | Ghi chú hồ sơ; vốn thật đọc từ equity MT5. Báo cáo khả thi (RPF-03) so vốn với lot nhỏ nhất | 3, 8 | người dùng |
| 2. Mục tiêu giai đoạn | Chỉ ghi chú; **không** vào phép tính (DEC-09: 4–5 %/ngày chỉ tham khảo) | 3 | — |
| 3. Công cụ + khung + phiên | XAUUSD; khung / phiên thuộc văn bản chiến lược | 7 | STR-06 |
| 4. Rủi ro / lệnh | Luật cứng, chỉ nhận **0,25–0,5 %** (DEC-09; tài liệu bảng 5.1: "mới bắt đầu, chưa có thống kê" = 0,25–0,5 %) | 2–3 | **H1 chốt 16/11: 0,25 %** (rủi ro thật gồm spread + trượt giá + phí) |
| 5. Tính lot | Công thức 5.2 + 3.5, làm tròn xuống | 2 | đã có công thức |
| 6. Chuẩn SL | SL theo cấu trúc / ATR — văn bản chiến lược; Risk chặn SL quá gần (stops level) | 2e, 7 | STR-06 |
| 7. RR tối thiểu | Risk từ chối intent có TP / SL dưới mức tối thiểu (intent không có TP → theo chiến lược) | 4 | **H2 chốt 16/11: 1 : 1,5 sau chi phí** (lời = \|TP − vào\| × cỡ HĐ − spread − phí; lỗ = rủi ro / lot RSK-11) |
| 8. Trần heat (tổng rủi ro mở) | RSK-04, mọi lệnh vàng cùng chiều = một vị thế | 4 | **H3 chốt 16/11: 0,5 %** (gồm reservation đang mở; = tối đa 2 lệnh 0,25 %) |
| 9. Giới hạn lỗ ngày / tuần / tháng + chuỗi thua | RSK-05, mốc reset + múi giờ | 4 | **H4**: ngày **0,75 %**, tuần **1,5 %**, tháng **3 %**, chuỗi thua **5 lệnh liên tiếp → PAUSED chờ người mở**, mốc reset **17:00 `America/New_York`** (tuần: từ lúc mở cửa Chủ nhật; tháng: ngày giao dịch đầu tháng) — chốt 16/11 |
| 10. Số lệnh tối đa / ngày | RSK-05 | 4 | **H5 chốt 16/11: 4 lệnh mới / ngày** (ngày từ 17:00 NY; đủ → chặn tới ngày sau, không PAUSED) |
| 11. Bậc thang drawdown + dừng hẳn | RSK-05; dừng hẳn → Safety `PAUSED`, chỉ người mở lại | 4 | **H6 chốt 16/11: dừng hẳn khi sụt 5 % từ đỉnh equity**; mở lại cần xác nhận rõ (không chỉ bấm resume). Bậc thang: **không áp dụng** khi H1 = 0,25 % (đã là sàn DEC-09) — nâng H1 thì hỏi lại |
| 12. Quy tắc tin tức | Đã có làn nhanh DEC-20 (chặn quanh tin) + Risk Q1; thêm: có giữ lệnh qua tin không | 4–5 | **H7 chốt 16/11: chỉ giữ lệnh đã an toàn** — lệnh có SL đã dời tới ít nhất hòa vốn **sau chi phí** được giữ qua tin HIGH; lệnh khác đóng lúc cửa sổ chặn tin HIGH bắt đầu |
| 13. Cuối tuần | 5-C07: cấm / cho kèm kiểm tra gap (7.6) | 5 | **H8 chốt 16/11: cấm giữ qua cuối tuần** — đóng mọi lệnh 30 phút trước giờ đóng cửa thứ Sáu / trước ngày lễ đóng cửa dài, không mở lệnh mới trong 30 phút đó (không cần số gap) |
| 14. Trần đòn bẩy thực tế | Bước 5 | 5 | **H9 chốt 16/11: 3 lần equity** (giá trị danh nghĩa mọi lệnh mở + lệnh mới; vượt → giảm khối lượng, < lot min → từ chối) |
| 15. Chu kỳ rà soát / đổi tham số | Hồ sơ có phiên bản; USER tự đổi, hiệu lực ngay (Q6 = B) | 3 | Q6 ✓ |
| 16. Rút / nạp | Rủi ro tính theo equity lúc quyết; nạp / rút lớn → ghi sự kiện, đỉnh drawdown điều chỉnh theo luật viết sẵn (13.3–13.4: không nạp để gỡ) | 4 | **H10 chốt 16/11: tách riêng** — bộ đếm lỗ chỉ tính PnL giao dịch; nạp → đỉnh + số nạp; rút → đỉnh × (1 − rút / equity trước rút); nạp không tự mở lại khi đang dừng |
| 17. Ngắt "tilt" | Hệ thống tự động không có cảm xúc; thay bằng: người dùng **không** được nới hạn mức giữa phiên (chỉ ADMIN, có audit) | 3 | — |
| 18. Điều kiện dừng toàn bộ | Gộp vào mục 11 (drawdown dừng hẳn) | 4 | H6 |
| Chương 8 (bình quân giá lỗ, martingale) | Đề xuất **cấm cứng** thêm lệnh cùng chiều khi lệnh đang mở còn lỗ | 4 | **H11 chốt 16/11: chỉ thêm lệnh cùng chiều khi MỌI lệnh cùng chiều đang mở đang có lời sau chi phí** (theo giá đóng lệnh hiện tại: bid cho BUY, ask cho SELL, trừ phí); lỗ / hòa / không đọc được giá → chặn. Martingale không thể (lot luôn từ % equity) |

Không áp dụng: chương 9 (tâm lý — hệ thống tự động), 13.6 (quỹ / prop firm), 13.7 (thuế). Chương 12 (nhật ký, đo lường) → sổ cái + audit ở bước 6–7, chỉ số hiệu suất ở GĐ10. Phụ lục C (Monte Carlo) → tham khảo cho báo cáo khả thi / GĐ6. Phụ lục E (checklist trước lệnh, mục 5.5 "7 bước") → đối chiếu với thứ tự kiểm của Risk trong thiết kế 35.

Bước 0–2 chỉ cần Q1–Q5; bước 3 trở đi làm được phần cấu trúc trước khi có số (KN-12), Risk từ chối mọi intent tới khi có hồ sơ.

## Kiểm trên máy người dùng (Gate GĐ5)

> Soạn 17/11. **Chưa làm bây giờ.** Chỉ làm khi bạn chọn lịch, **sau khi Gate GĐ1 + GĐ2 đã đóng** (sớm nhất sau NFP 04/12) và sau khi nhánh chờ đã lên `develop`. Không làm trong đợt đếm 5 ngày, không làm trong khung công bố tin (băng đỏ), không làm tối thứ Sáu / cuối tuần. Việc trong [`lich-kiem-tren-may.md`](lich-kiem-tren-may.md) luôn làm trước.
>
> **Không có lệnh thật nào.** Code GĐ5 không có đường gửi lệnh: backend không gọi hàm đặt lệnh nào, Gateway chỉ đọc MT5 (thông tin tài khoản, giá, nến, thông số mã — kiểm 17/11 bằng tìm trong mã: không có `order_send`). "Paper" = hệ thống tự giả lập lệnh trong sổ riêng bằng giá thật.

**Lưu ý trước khi bắt đầu**

- Lần dựng này thêm bảng mới vào cơ sở dữ liệu. **Sau khi dựng, không tự quay về bản cũ** — có lỗi thì gửi người phát triển.
- Mở web bằng địa chỉ Tailscale (`https://…ts.net`), không dùng `localhost`.
- Trang **Rủi ro** chỉ hiện với tài khoản **USER** (chủ tài khoản giao dịch). ADMIN không vào được (đúng thiết kế, Q6). Mỗi tài khoản giao dịch làm riêng các bước B–D.
- Không dán mật khẩu, token, khóa API vào chat. Chỉ gửi nội dung lệnh in ra hoặc ảnh chụp màn hình.

**Bước A — dựng lại (GĐ5 đã ở `develop` từ 17/11; nếu đã dựng lại sau Gate GĐ1 + GĐ2 theo lịch kiểm thì bỏ qua 2 lệnh dưới, chỉ chụp MT5)**

Trong PowerShell, tại thư mục `C:\gold-trading`, gõ từng lệnh một:

```powershell
docker compose build --no-cache backend frontend
```

```powershell
docker compose up -d
```

Chờ 2 phút. Trước khi làm tiếp, ghi lại trong MT5 (cả hai cửa sổ MT5): mở **Hộp công cụ** (`Ctrl+T`) → thẻ **Giao dịch** (Trade): số lệnh đang mở; thẻ **Lịch sử** (History): lệnh cuối cùng là lúc nào. Chụp màn hình.

**Bước B — mở trang Rủi ro khi chưa nhập gì**

Đăng nhập bằng USER → thanh bên chọn **Rủi ro**. Mong đợi:
- Thẻ "Sẵn sàng chạy chiến lược paper": cả 3 việc (Hồ sơ rủi ro / Phí giao dịch / lot / Bắt đầu sổ paper) đều **"Chưa có"**.
- Thẻ Hồ sơ rủi ro: **"Chưa có hồ sơ rủi ro — mọi lệnh bị từ chối."**
- Thẻ Phí: **"Chưa nhập phí — mọi lệnh bị từ chối."**
- Chụp màn hình cả trang.

**Bước C — nhập hồ sơ rủi ro, phí, bắt đầu paper**

1. **Hồ sơ rủi ro** → "Tạo phiên bản mới". Biểu mẫu đã điền sẵn số bạn chốt (H1–H11): rủi ro mỗi lệnh 0,25 % · R:R 1,5 · tổng rủi ro mở 0,5 % · lỗ ngày 0,75 % / tuần 1,5 % / tháng 3 % · thua liên tiếp 5 · tối đa 4 lệnh / ngày · dừng hẳn khi sụt 5 % · đòn bẩy thực tế 3 · đóng trước cuối tuần 30 phút · tin quan trọng: "Chỉ giữ lệnh đã dời cắt lỗ về hòa vốn" · thêm lệnh cùng chiều: "Chỉ khi mọi lệnh cùng chiều đang lời" · mốc ngày 17:00 New York. Kiểm lại từng ô, ghi lý do (ví dụ "Gate GĐ5"), bấm **Lưu**. Mong đợi: "Phiên bản 1 · …".
2. **Phí giao dịch**: xem phí hoa hồng khứ hồi / 1 lot trên trang của sàn (tài khoản MetaQuotes-Demo thường không thu phí → nhập **0** — phải tự nhập 0, hệ thống không tự hiểu). Ghi lý do, bấm Lưu. Mong đợi: "Hiện tại: … USD / lot".
3. **Sổ paper** → **Bắt đầu sổ paper** (Gateway phải đang chạy). Vốn đầu = equity MT5 lúc bấm, không gõ tay. Nếu báo "Chưa bắt đầu được" → kiểm Gateway (`Get-Process python`) rồi bấm lại sau 1 phút.
4. Thẻ "Sẵn sàng": cả 3 việc **"Đã xong"**. Chụp màn hình.
5. **(14/12, người dùng chọn) Vốn giả định 2.000 $:** người dùng chỉ có ~100 $ tiền thật — với lệnh nhỏ nhất 0,01 lot (1 oz, giá đi 1 $ = 1 $) và cắt lỗ vài $, 100 $ không thể giữ rủi ro 0,25 % / lệnh (Risk từ chối mọi lệnh vì lot < min — đúng, không làm tròn lên); DEC-09 giữ nguyên. Cách làm **không đổi code**: sau khi "Bắt đầu sổ paper" (vốn đầu = equity MT5 demo), ghi một lần **Rút** (CASH_OUT, H10) = equity paper − 2.000 $, lý do "Vốn giả định 2.000 $ (người dùng chọn 14/12)" → equity paper 2.000 $; Risk tính lot theo min(equity MT5, equity paper) = 2.000 $. Rút tách khỏi lãi lỗ, đỉnh drawdown điều chỉnh theo tỉ lệ (H10). Cần equity MT5 demo ≥ 2.000 $. Chỉ là PAPER để đánh giá chiến lược; chạy tiền thật với ~100 $ cần quyết riêng (tài khoản cent / nạp thêm) ở GĐ9.

**Bước D — báo cáo khả thi (chỉ đọc)**

```powershell
docker compose exec backend python -m gold_trading.ingestion.cli kha-thi
```

Gửi **toàn bộ** nội dung in ra cho người phát triển. Mong đợi với mỗi tài khoản: equity, ATR M15 đo thật, spread, phí, rủi ro thật cho 1 lot, và kết luận **KHẢ THI** hoặc **KHÔNG KHẢ THI** (kèm số tiền thiếu) ở mức 0,25 %. Không được có chữ "CHỈ MINH HỌA" (nếu có = đang dùng nguồn giá mẫu → báo ngay). "Không đủ dữ liệu: …" → gửi nguyên văn, không tự sửa. Thẻ "Báo cáo khả thi" trên trang Rủi ro phải cùng kết luận.

**Bước E — để chạy 1–2 ngày giao dịch, rồi xác nhận không có lệnh trong MT5**

- Trang Rủi ro → "Hoạt động gần đây": có "Lần xét của chiến lược" (Bỏ qua / Có ý định) và có thể có "Quyết định của Risk" (Duyệt / Từ chối) kèm lý do tiếng Việt. Mã lý do hiện nguyên chữ tiếng Anh (chưa dịch) → chụp gửi.
- Nếu có lệnh paper: thẻ "Lệnh paper đang mở" / "Mức đã dùng" thay đổi — đó là lệnh **giả lập**.
- MT5 (cả hai cửa sổ): thẻ **Giao dịch** và **Lịch sử** giống hệt ảnh chụp ở bước A — **không có lệnh mới nào**. Có lệnh lạ → tắt backend (`docker compose stop backend`) và báo ngay.
- Gửi ảnh chụp trang Rủi ro + hai thẻ MT5.

**Kết quả cần để đóng Gate GĐ5:** bước B–E đạt; báo cáo khả thi bằng số thật (bước D); không có lệnh nào trong MT5 (bước E); Gate GĐ1 → GĐ4 đã đóng (DEC-28); bạn xác nhận.

## Nhật ký kế hoạch

- **2026-11-16** — Viết bản nháp kế hoạch (chưa code). RSK-10, RSK-11 đặt đầu tiên (bước 1–2) theo DEC-28; ghi chú KN-14 (15 phút) đưa vào bước 1 (Q1); số rủi ro chờ KN-12; KN-07, KN-08 cuối GĐ5 (bước 9). Phát hiện khi đọc code: thông số broker KN-05 **không có giá trị tick và phí hoa hồng** → Q2, Q3; `RiskPolicy` đang có số rủi ro đặt sẵn trong code (0,5 % / 2 %) → bước 3 bỏ số mặc định. Chốt Q1 (Risk tự kiểm nguồn lịch), Q2 (USD trước, giá trị tick sau). Người dùng gửi tài liệu Quản lý vốn → thêm mục "Áp dụng tài liệu Quản lý vốn" (mẫu 18 mục → hồ sơ rủi ro, H1–H11 hỏi khi tới bước 3), bổ sung bước 4 (lỗ tháng, số lệnh / ngày, bậc thang drawdown, heat, cấm bình quân giá lỗ, kiểm tra gap) và bước 5 (trần đòn bẩy thực tế). Chốt Q3 (phí / lot nhập tay; chưa nhập → từ chối), Q4 (đệm trượt giá = spread xấu p95 30 ngày của chính sàn), Q5 (từ chối khi spread > cùng mốc p95 đó), Q6 (USER tự quyết hồ sơ rủi ro, ADMIN không can dự; lot tự theo equity), Q7 (người phát triển soạn nháp chiến lược v1, có phiên bản). **Đủ Q1–Q7**; còn H1–H11 (số hồ sơ rủi ro) hỏi ở bước 3. **Người dùng duyệt kế hoạch 16/11**, chọn code bước 0–2 ở phiên chat mới. Kế hoạch nằm ở nhánh `claude/inspiring-euler-xn2a7r` (chưa có ở nhánh chờ) → nhánh code GĐ5 tách từ `claude/affectionate-einstein-8ypy59` rồi gộp nhánh kế hoạch vào.

- **2026-11-16 (phiên code)** — Bước 0–2 xong trên nhánh `claude/fervent-hypatia-n3uyfn`: thiết kế 35; RSK-10 (Risk tự đọc cổng thật, Q1); RSK-11 2a–2e (thông số `spec_at` phải trùng nhịp tim, equity từ nhịp tim, spread + đệm p95 30 ngày + phí nhập tay, ngưỡng spread p95, stops / freeze level; `Decimal`); bảng phí `account_commissions` (migration 0024 — cách nhập ở bước 8, tới lúc đó Risk từ chối `COMMISSION_UNKNOWN`). Chi tiết: nhật ký GĐ5.

- **2026-11-16** — Bắt đầu bước 3: **H1 chốt 0,25 %/lệnh** (mức thấp nhất của DEC-09; người dùng chọn theo khuyến nghị — hệ thống chưa kiểm chứng). Lưu vào hồ sơ rủi ro khi có bảng `risk_profiles`; người dùng đổi được sau, luôn trong 0,25–0,5 %. Tiếp: H2 (R:R tối thiểu).
- **2026-11-16** — **H2 chốt R:R tối thiểu 1 : 1,5, tính sau chi phí** (người dùng chọn 1,5 thay vì khuyến nghị 1 : 2 — chấp nhận cần tỷ lệ thắng ≈ 40 % để hòa vốn, đổi lấy nhiều lệnh hơn). Lời trừ spread + phí; lỗ = rủi ro / lot đã gồm spread + đệm trượt giá + phí. Tiếp: H3 (trần tổng rủi ro mở — heat).
- **2026-11-16** — **H3 chốt heat tối đa 0,5 %** (theo khuyến nghị): tổng rủi ro thật (gồm chi phí) của mọi lệnh đang mở + reservation ≤ 0,5 % equity → tối đa 2 lệnh 0,25 %. Thay `max_total_reserved` (2 % đặt sẵn trong code cũ). Tiếp: H4 (giới hạn lỗ ngày / tuần / tháng + chuỗi thua).
- **2026-11-16** — **H4 phần 1: lỗ ngày tối đa 0,75 %** (theo khuyến nghị; ≈ 3 lệnh thua 0,25 %). Tính lỗ đã đóng + lỗ đang chạy; chạm → chặn lệnh mới tới mốc reset + đề nghị Safety PAUSED (chỉ người mở lại). Tiếp: H4 phần 2 (lỗ tuần).
- **2026-11-16** — **H4 phần 2: lỗ tuần tối đa 1,5 %** (theo khuyến nghị; = 2 ngày chạm ngưỡng 0,75 %). Tiếp: H4 phần 3 (lỗ tháng).
- **2026-11-16** — **H4 phần 3: lỗ tháng tối đa 3 %** (theo khuyến nghị; = 2 tuần chạm ngưỡng). Tiếp: H4 phần 4 (chuỗi thua + mốc reset).
- **2026-11-16** — **H4 phần 4a: chuỗi thua 5 lệnh liên tiếp** (tính qua nhiều ngày; theo khuyến nghị) → Safety PAUSED, chờ người dùng xem và mở lại. Không có "giảm rủi ro" vì 0,25 % đã là sàn DEC-09. Tiếp: H4 phần 4b (mốc reset ngày / tuần / tháng + múi giờ).
- **2026-11-16** — **H4 phần 4b: mốc ngày mới = 17:00 New York** (`America/New_York`, tự theo DST; theo khuyến nghị) — trùng mốc sang ngày giao dịch vàng, không cắt đôi phiên. Tuần = từ lúc mở cửa tối Chủ nhật (NY); tháng = ngày giao dịch đầu tháng theo cùng mốc. **Xong H4.** Tiếp: H5 (số lệnh tối đa / ngày).
- **2026-11-16** — **H5 chốt tối đa 4 lệnh mới / ngày** (theo khuyến nghị). Đếm lệnh mở mới (thắng hay thua); đủ → chặn lệnh mới tới mốc 17:00 NY kế tiếp, không chuyển Safety. Tiếp: H6 (bậc thang giảm rủi ro theo drawdown + dừng hẳn).
- **2026-11-16** — **H6 chốt dừng hẳn khi drawdown 5 % từ đỉnh equity** (theo khuyến nghị; ≈ 20 lệnh thua ròng 0,25 %). Mở lại phải xác nhận rõ ràng (khác resume thường). Bậc thang giảm rủi ro không áp dụng (0,25 % là sàn); nâng H1 → hỏi lại. Tiếp: H7 (giữ lệnh qua tin).
- **2026-11-16** — **H7 chốt "chỉ giữ lệnh đã an toàn"** (người dùng chọn thay vì khuyến nghị "đóng hết"): khi cửa sổ chặn tin HIGH bắt đầu, lệnh có SL ≥ hòa vốn sau chi phí (BUY: SL ≥ giá vào + spread + phí quy ra giá; SELL ngược lại) được giữ, lệnh khác đóng. Chấp nhận: trượt giá lúc ra tin có thể làm mất phần lời / lỗ nhẹ ở lệnh được giữ. Tiếp: H8 (cuối tuần).
- **2026-11-16** — **H8 chốt cấm giữ lệnh qua cuối tuần / lễ đóng cửa dài** (theo khuyến nghị): đóng hết 30 phút trước giờ đóng cửa (theo lịch thị trường `market/hours` + bảng ngày lễ), chặn lệnh mới trong 30 phút đó. Không cần giá trị gap đoán trước. Tiếp: H9 (trần đòn bẩy thực tế).
- **2026-11-16** — **H9 chốt trần đòn bẩy thực tế 3 lần equity** (theo khuyến nghị). Tiếp: H10 (nạp / rút tiền).
- **2026-11-16** — **H10 chốt tách riêng nạp / rút** (theo khuyến nghị). Phát hiện nạp / rút cần nguồn thật (thay đổi balance không do deal — lịch sử deal MT5 từ Gateway); chưa có nguồn → balance đổi không giải thích được = "không rõ" → chặn lệnh mới + cảnh báo, không đoán. Tiếp: H11 (cấm bình quân giá lỗ).
- **2026-11-16** — **H11 chốt "chỉ thêm khi lệnh cũ đang có lời"** (người dùng chọn thay vì khuyến nghị "chỉ khi đã an toàn"): cấm nhồi lệnh khi lệnh cùng chiều đang lỗ; chấp nhận giá quay đầu có thể mất cả hai lệnh (≤ 0,5 % theo H3). **Đủ H1–H11.** Hồ sơ rủi ro v1: H1 0,25 % · H2 R:R 1,5 sau chi phí · H3 heat 0,5 % · H4 ngày 0,75 % / tuần 1,5 % / tháng 3 % / chuỗi 5 thua / mốc 17:00 NY · H5 4 lệnh/ngày · H6 dừng hẳn sụt 5 % · H7 qua tin chỉ giữ lệnh an toàn · H8 không qua cuối tuần (đóng trước 30 phút) · H9 đòn bẩy thực tế ≤ 3 · H10 nạp/rút tách riêng · H11 chỉ thêm cùng chiều khi lệnh cũ đang lời. Tiếp: code bước 3 (bảng `risk_profiles`, kiểm hợp lệ, bỏ số mặc định, `NO_RISK_PROFILE`).
- **2026-11-16** — **Bước 3 code xong**: `storage/risk_profiles.py` + migration 0025 (chỉ thêm, CHECK DEC-09 trong DB), `create_profile` chỉ chủ tài khoản (Q6), Risk đọc hồ sơ (đọc lại dưới khóa, 5-C13), `RiskPolicy` không còn số rủi ro. Tiếp: bước 4 (hạn mức theo thời gian + danh mục).
- **2026-11-16** — Bước 4 chia 4a (mốc kỳ) / 4b (R:R sau chi phí) / 4c (sổ lệnh: lỗ kỳ, chuỗi thua, lệnh / ngày, heat gồm lệnh mở, nhồi lệnh). **H6 + H10 hoãn sang bước 6** (cần đường equity sổ cái). 4a xong.
- **2026-11-16** — **Bước 4 xong (trừ phần hoãn)**: 4b R:R sau chi phí; 4c cổng sổ lệnh `TradeBook` + lỗ ngày / tuần / tháng (gồm lỗ đang chạy), chuỗi thua (đếm từ lần mở lại gần nhất), lệnh / ngày (gồm giữ chỗ), heat gồm lệnh mở, nhồi lệnh theo hồ sơ, đề nghị Safety PAUSED; REDUCED nói rõ hạn mức cắt. **Còn mở (`[~]`)**: H6 dừng hẳn theo drawdown + H10 nạp / rút → bước 6 (cần đường equity sổ cái). Kiểm tra gap (7.6) không cần vì H8 = đóng hết trước cuối tuần. Sổ lệnh thật chưa có → Risk từ chối `TRADE_BOOK_UNAVAILABLE` tới bước 6. Tiếp: bước 5 (margin, swap, đòn bẩy thực tế H9, đóng trước cuối tuần H8, qua tin H7).
- **2026-11-16** — **Bước 5 xong (phần vào lệnh mới):** 5a đòn bẩy thực tế ≤ 3 lần + ký quỹ (gồm lệnh paper), 5b swap một đêm (×3) vào rủi ro + R:R, 5c chặn vào lệnh 30 phút trước đóng cửa cuối tuần / lễ (H8). **Còn sang bước 6 (`[~]`):** đóng lệnh đang mở trước cuối tuần (H8) + giữ / đóng lệnh qua tin (H7) — là quản lý lệnh đang mở của sổ cái paper. Tiếp: bước 6 (sổ cái paper bền vững) — gồm cả H6, H10 đã hoãn. **Người dùng tạm dừng GĐ5 ở đây (16/11) để chuyển sang kiểm trên máy GĐ1/GĐ2 ở phiên chat mới.**
- **2026-11-16** — **Bước 6 bắt đầu** (thiết kế 35 mục 12; chia 6a sổ cái bền + idempotency, 6b khớp paper + `TradeBook`, 6c equity paper + H6 + H10, 6d H8 / H7 / nhả giữ chỗ hết hạn). **6a xong** (migration 0026; sửa lỗi giữ chỗ cộng chung mọi tài khoản). **6b xong** (khớp / đóng paper, sổ cái = sổ lệnh của Risk). **6c xong** (equity paper; Risk dùng min(MT5, paper); H6 dừng hẳn khi sụt 5 % từ đỉnh, mở lại cần xác nhận rõ; H10 nạp / rút điều chỉnh đỉnh). **6d xong** (H8 đóng trước cuối tuần, H7 qua tin HIGH, nhả giữ chỗ hết hạn) → **bước 6 xong**; các `[~]` hoãn từ bước 4–5 (H6, H10, H8 đóng lệnh, H7) đã làm. Chi tiết: nhật ký GĐ5. Tiếp: bước 7 (STR-06 văn bản chiến lược v1 — người dùng duyệt trước khi code).
- **2026-11-17** — Bước 7: nháp văn bản chiến lược v1 (`docs/thiet-ke/36-chien-luoc-v1.md`) chờ người dùng duyệt; chưa code. Chi tiết: nhật ký GĐ5.
- **2026-11-17** — **Bước 7 xong**: chiến lược v1 (người dùng duyệt cả bản STR-06), lõi luật + quản lý lệnh (hòa vốn, đóng 16:45 NY) + nối MarketView → chiến lược → Risk → sổ cái paper mỗi nhịp orchestrator (migration 0027 nhật ký chiến lược). Chỉ PAPER, không có đường tới Gateway. Chi tiết: nhật ký GĐ5. Tiếp: bước 8 (báo cáo khả thi + trang Rủi ro: nhập hồ sơ, phí / lot, bắt đầu paper).
- **2026-11-17** — **Bước 8 xong**: báo cáo khả thi (cùng công thức Risk, `cli kha-thi`) + API + trang Rủi ro (nhập hồ sơ, phí, bắt đầu sổ paper, nạp / rút, xác nhận sau khi dừng). Thiết kế 37. Tiếp: bước 9 (tài liệu cuối GĐ5: sổ tham số KN-08, giao thức đánh giá KN-07 — người dùng duyệt).
- **2026-11-17** — Bước 9: nháp sổ tham số (KN-08) + giao thức đánh giá (KN-07) chờ người dùng duyệt.
- **2026-11-17** — **Bước 9 xong**: người dùng duyệt sổ tham số + giao thức đánh giá (`protocol-1`). Còn bước 10 (Gate GĐ5) — cần kiểm trên máy người dùng.
- **2026-11-17** — **Bước 10 (phần sandbox) xong**: bảng case đủ tên test (5-C13 làm nốt: Risk đọc lại nhịp tim MT5 dưới khóa, `BROKER_SPEC_CHANGED`); hướng dẫn kiểm trên máy (bước A–E) ở mục "Kiểm trên máy người dùng (Gate GĐ5)". Còn: kiểm trên máy khi người dùng chọn lịch (sau Gate GĐ1 + GĐ2), Gate GĐ1 → GĐ4 đóng, người dùng xác nhận.
- **2026-11-17** — Rà thêm **bảng việc** GĐ5 (lần trước chỉ rà bảng case): RSK-07 còn `[ ]` → làm ngay (Risk tự chặn cờ spread giãn / biến động cao / thanh khoản lễ, `risk-policy-gd5-2`); RSK-05, DEC-09 sửa trạng thái (đã xong 16/11). Không còn mục GĐ5 nào chưa xong ngoài kiểm trên máy + Gate.
- **2026-11-17** — **Người dùng chọn gộp hết vào `develop` ngay** (nhánh chờ + GĐ5) nhưng **chưa dựng lại máy** tới khi Gate GĐ1 + GĐ2 đóng (giữ đợt đếm 5 ngày; máy dùng lại bản dựng 16/11). Gộp `develop` vào nhánh GĐ5 (vướng một chỗ nhật ký GD1 — giữ cả hai), test + CI rồi đẩy `develop`. Lịch kiểm: bỏ lần dựng 24/11, thay bằng một lần dựng sau Gate GĐ1 + GĐ2. Bước A (dựng lại) giờ không cần người phát triển gộp trước.

## Prompt cho phiên mới

**Bước 10 phần sandbox xong 17/11.** Còn kiểm trên máy (bước A–E) — chỉ khi người dùng chọn lịch, sau Gate GĐ1 + GĐ2. Khi tới, dán:

Làm tiếp GĐ5 bước 10 (Gate GĐ5) — kiểm trên máy. Nhánh GĐ5: `claude/fervent-hypatia-n3uyfn`. Đọc CLAUDE.md, PROGRESS.md, docs/ke-hoach/GD5-ke-hoach.md (bước 10 + mục "Kiểm trên máy người dùng (Gate GĐ5)"). Trước tiên kiểm Gate GĐ1 + GĐ2 đã đóng (GĐ5 + nhánh chờ đã ở `develop` từ 17/11), rồi hướng dẫn người dùng bước A–E, mỗi lần một bước. Gate GĐ5 chỉ đóng sau Gate GĐ1 → GĐ4 (DEC-28) + người dùng xác nhận. Không có lệnh thật. Người dùng không rành kỹ thuật: mỗi lần hỏi một câu kèm 2–3 lựa chọn + khuyến nghị; không bao giờ yêu cầu dán mật khẩu / token / khóa API.
