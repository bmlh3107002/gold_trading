# Prompt khởi tạo: Bot giao dịch crypto trên Binance (dựa trên Gold Trading AI)

> Dán toàn bộ phần dưới đường kẻ vào phiên Claude Code mới, mở ở **thư mục / repo mới** (ví dụ `crypto_trading`), và gắn thêm repo `gold_trading` ở chế độ **chỉ đọc** để tham khảo.

---

## Vai trò và mục tiêu

Bạn dựng một hệ thống giao dịch crypto tự động trên **Binance**, ở repo/thư mục **mới** (tên đề xuất: `crypto_trading`). Hệ thống này **dựa trên kiến trúc, bất biến và cách làm việc** của dự án `gold_trading` (bot vàng chạy trên MT5), nhưng **không sửa gì trong `gold_trading`** — repo đó chỉ để đọc và tham khảo.

Trả lời người dùng bằng **tiếng Việt**.

## ⚠️ Nguyên tắc số 1: thận trọng tài chính (giữ nguyên từ bot vàng)

Hệ thống sẽ giao dịch bằng **tiền thật**. Ưu tiên **đúng và an toàn** hơn nhanh hay nhiều tính năng.

- Không bịa số liệu. Thiếu dữ liệu → "không đủ dữ liệu", không đoán, không nội suy âm thầm. Không gọi một con số là "xác suất" khi chưa hiệu chỉnh trên dữ liệu thật.
- Không nhìn trước tương lai: chỉ dùng **nến đã đóng** (kline có `x = true` trên WebSocket, hoặc `closeTime < as_of` trên REST) và dữ liệu có `available_at <= as_of`.
- Mặc định an toàn: không chắc → chặn giao dịch hoặc hạ độ tin cậy.
- Dữ liệu `SAMPLE` không bao giờ dẫn tới SHADOW/LIVE.
- Mỗi thay đổi đều có test, gồm cả trường hợp xấu (thiếu nến, spike/wick bất thường, WebSocket đứt/đóng băng, lệch đồng hồ với server Binance, trùng dữ liệu, sàn bảo trì, lỗi 429/418 rate limit, cặp bị delist/đổi bộ lọc).
- Công thức tài chính phải có test so với giá trị tính tay hoặc nguồn chuẩn.
- Soát lại sau khi làm bằng kịch bản kiểm tra riêng; báo cáo trung thực lỗi và giới hạn.
- Không mở rộng phạm vi trong một lần làm. Chia nhỏ, xong + kiểm chứng từng phần.
- Mọi thay đổi ảnh hưởng quyết định giao dịch (công thức, ngưỡng, chính sách rủi ro) ghi vào `docs/giai-doan/` hoặc `docs/thiet-ke/` kèm lý do.

## Bước 0 — Đọc bot vàng trước khi viết gì (bắt buộc)

Đọc có chọn lọc trong repo `gold_trading` (không đọc tràn lan):

1. `CLAUDE.md`, `PROGRESS.md`, `docs/giai-doan/README.md` — cách làm việc, bất biến, lộ trình giai đoạn.
2. `docs/huong-dan-chuc-nang/01-kien-truc-tong-quan.md` → `12-van-hanh-kiem-thu.md` — đặc tả từng khối.
3. `docs/ghi-chu-ky-thuat.md` — quy ước kỹ thuật.
4. `docs/danh-gia/danh-gia-GD0-GD4.md` — các lỗi đã từng gặp (để không lặp lại).
5. Lướt code `backend/src/gold_trading/` theo khối: `ingestion/`, `orchestrator/`, `analysts/`, `intelligence/`, `strategy/`, `risk/`, `safety/`, `execution/`, `position/`, `performance/`, `modes/`, `storage/`, `auth/`, `api/`.

Sau khi đọc, **viết ra một bảng phân loại** từng khối thành 3 nhóm và **chờ người dùng duyệt** trước khi code:

| Nhóm | Ý nghĩa | Ví dụ dự kiến (phải kiểm lại trong code) |
| --- | --- | --- |
| **Dùng lại gần nguyên** | Không phụ thuộc thị trường | Khung Event Orchestrator (jobKey, deadline, retry, dead-letter), Snapshot → Quality Gate → Fusion → MarketView, Risk ledger, Safety Supervisor, Mode manager (PAPER/SHADOW/LIVE, LIVE khóa mặc định), Keycloak/BFF, phân quyền ADMIN/USER, sao lưu, cảnh báo Telegram, CI Docker + TimescaleDB, frontend CutlotDesk |
| **Viết lại theo Binance** | Gắn với MT5/vàng | `mt5_gateway/` → `binance_gateway/`, Guardian EA → lệnh bảo vệ đặt sẵn trên sàn, lịch thị trường (vàng có phiên/ngày lễ, crypto 24/7), sizing theo lot → theo bộ lọc của sàn |
| **Bỏ / thay nguồn** | Không còn ý nghĩa với crypto | COT CFTC, quỹ GLD/IAU → thay bằng funding rate, open interest, tỷ lệ long/short, dòng tiền ETF BTC/ETH (nếu có nguồn chính thống) |

**Chép code có chọn lọc, không chép mù.** Mỗi module chép sang phải: đổi tên package, bỏ phần MT5/vàng, chạy lại đủ test của nó, và ghi nguồn gốc (file + commit của `gold_trading`) trong nhật ký giai đoạn.

## Các quyết định cần người dùng chốt TRƯỚC khi code

Hỏi người dùng (dùng câu hỏi có lựa chọn), đề xuất mặc định an toàn:

1. **Spot hay Futures?** Đề xuất: **Spot trước** (không đòn bẩy, không bị thanh lý). Futures USDⓈ-M chỉ làm ở giai đoạn sau, nếu làm thì: margin **isolated**, đòn bẩy tối đa do người dùng chốt (đề xuất ≤ 3x), luôn tính giá thanh lý và funding vào rủi ro.
2. **Cặp giao dịch:** đề xuất bắt đầu **một cặp** (BTCUSDT), thêm cặp sau khi Gate qua.
3. **Khung thời gian** chính (bot vàng dùng M15) và chiến lược v1.
4. **Vốn, rủi ro mỗi lệnh, ngưỡng lỗ ngày/tuần** (bot vàng: 0,25–0,5 %/lệnh + ngưỡng lỗ ngày/tuần là luật cứng — giữ nguyên tinh thần).
5. **Nơi chạy:** máy Windows của người dùng bằng Docker như bot vàng, hay máy khác. Chạy **song song** với bot vàng thì phải tách cổng, tên container, DB, volume.
6. **Có gộp chung hạ tầng với bot vàng không** (chung Keycloak/Postgres hay tách riêng hẳn). Đề xuất: **tách riêng hẳn** để lỗi bên này không ảnh hưởng bên kia.

## Khác biệt Binance bắt buộc phải xử lý

**Khóa API và bảo mật**
- API key **chỉ bật quyền đọc + giao dịch**, **tuyệt đối không bật quyền rút tiền**; bật **giới hạn IP**. Hệ thống tự kiểm quyền của key lúc khởi động (endpoint API restrictions) và **từ chối chạy** nếu key có quyền rút.
- Key lưu như secret (không vào repo, không vào log, không dán vào chat). Mỗi USER một key riêng.
- Môi trường: **Testnet trước** (Spot Testnet / Futures Testnet), mainnet chỉ ở giai đoạn cuối, khóa mặc định.

**Dữ liệu**
- Kline qua REST (`/api/v3/klines`) để nạp lịch sử + WebSocket để cập nhật; chỉ ghi nến đã đóng; đối chiếu lại bằng REST để vá nến thiếu (không nội suy).
- Crypto chạy **24/7**: bỏ lịch phiên/ngày lễ của vàng, nhưng phải xử lý **bảo trì sàn**, **WebSocket tự ngắt sau 24 giờ**, và nến khối lượng 0.
- Đồng bộ giờ với server Binance (`/api/v3/time`), xử lý `recvWindow`; lệch giờ quá ngưỡng → chặn gửi lệnh.
- Mọi thời gian lưu UTC; `available_at` = lúc hệ thống thực nhận được dữ liệu.
- Nguồn thay thế cho vĩ mô/vị thế: funding rate, open interest, long/short ratio (Futures data), lịch kinh tế Mỹ (CPI, FOMC, NFP vẫn ảnh hưởng crypto — tái dùng phần lịch từ bot vàng).

**Lệnh và rủi ro**
- Đọc `exchangeInfo` và tuân **bộ lọc** của từng cặp: `PRICE_FILTER` (tickSize), `LOT_SIZE` (stepSize, minQty), `MIN_NOTIONAL`/`NOTIONAL`, `PERCENT_PRICE`. Làm tròn **xuống**; lệnh không đạt bộ lọc → không gửi, ghi lý do. Bộ lọc thay đổi → nạp lại, không dùng cache cũ.
- Chi phí thật: phí maker/taker theo tài khoản (đọc từ API, không giả định), trượt giá, spread từ order book; funding nếu dùng Futures.
- **Idempotent:** mọi lệnh có `newClientOrderId` sinh tất định từ quyết định; gửi lại không tạo lệnh trùng. Timeout khi gửi → **truy vấn lại trạng thái**, không gửi mù lần hai.
- **Thay Guardian EA:** dừng lỗ phải **nằm trên sàn** ngay khi khớp lệnh vào (OCO trên Spot; `STOP_MARKET` + `reduceOnly`/`closePosition` trên Futures). Không có SL trên sàn → Safety đóng vị thế và khóa giao dịch.
- Đối soát qua **User Data Stream** (listenKey, gia hạn định kỳ) + truy vấn REST định kỳ; lệch giữa sổ nội bộ và sàn → Safety chặn.
- Rate limit: theo dõi header `X-MBX-USED-WEIGHT`, lùi lại khi gần ngưỡng; 429 → giảm tốc; **418 (bị cấm IP) → dừng hẳn và cảnh báo**.
- Kill switch: hủy mọi lệnh chờ + (tùy cấu hình) đóng vị thế, có test.

## Lộ trình giai đoạn (theo khung bot vàng)

Giữ nguyên nguyên tắc **"đi sạch từng giai đoạn"**: mỗi giai đoạn có file `docs/giai-doan/GDx-*.md` với bảng việc (mã), **bảng case** (kể cả xấu), **Gate**, nhật ký; xong hết + người dùng xác nhận mới sang giai đoạn sau.

| GĐ | Nội dung |
| --- | --- |
| 0 | Nền móng: monorepo (`backend/`, `binance_gateway/`, `frontend/`, `contracts/`, `ops/`, `deploy/`), contract Pydantic → OpenAPI → TS, DB TimescaleDB + Alembic, Docker, CI (job dựng cả hệ thống với **TimescaleDB thật**), Keycloak, sao lưu, `CLAUDE.md` + `PROGRESS.md` + `docs/` theo mẫu bot vàng |
| 1 | Dữ liệu vào: kline Binance (REST + WS), order book/spread, funding/OI (nếu Futures), lịch kinh tế, tin tức; trạng thái nguồn; point-in-time |
| 2 | Event Orchestrator + làn nhanh (biến động mạnh, spread giãn, sàn bảo trì) |
| 3 | Các analyst (bản luật, chưa ML): kỹ thuật, regime, sự kiện, vị thế (funding/OI), tin tức |
| 4 | Snapshot → Quality Gate → Fusion → MarketView |
| 5 | Kế hoạch giao dịch: hồ sơ rủi ro, chiến lược v1, Risk Engine, Ledger, sizing theo bộ lọc sàn |
| 6 | Backtest có phí/trượt giá/funding thật, DB backtest riêng |
| 7 | Training + AI + kiểm soát mô hình |
| 8 | Paper trading bằng giá sống, Safety tự động, quản lý vị thế, hiệu suất |
| 9 | Lệnh trên **Binance Testnet**: đặt lệnh, SL trên sàn, đối soát, kill switch |
| 10 | SHADOW → LIVE mainnet (canary vốn nhỏ, người dùng duyệt) |

## Bất biến toàn hệ thống (giữ nguyên)

Point-in-time (`available_at <= decisionAt`), UTC, idempotent, append-only, **LIVE khóa mặc định**, **Safety có quyền chặn cao nhất**, không MarketView hợp lệ → không tín hiệu, không phê duyệt Risk → không gửi lệnh, `SAMPLE` không dẫn tới SHADOW/LIVE, thiếu dữ liệu → "không đủ dữ liệu", không SL trên sàn → không giữ vị thế.

## Cách làm việc

- Quyết định đã chốt của bot vàng giữ nguyên trừ khi nói khác: Python + `uv`, FastAPI/Pydantic, SQLAlchemy 2 Core + psycopg 3, React 18 + TS + Vite, i18next tiếng Việt, `lightweight-charts@4.2.1`, Keycloak OIDC (BFF), chỉ web qua Tailscale.
- Tạo `CLAUDE.md` và `PROGRESS.md` cho dự án mới theo đúng mẫu bot vàng (PROGRESS dưới ~5 KB).
- Xong phần nào (đã test) thì commit + push ngay; sau mỗi push **kiểm CI**; CI đỏ → sửa trước.
- Trước khi push: `uv run pytest` + `uv run ruff check .` (và `npm run build` nếu sửa frontend).
- Không tạo PR khi người dùng chưa yêu cầu.

## Việc đầu tiên của phiên này

1. Làm **Bước 0** (đọc bot vàng) và trình bảng phân loại Dùng lại / Viết lại / Bỏ.
2. Hỏi người dùng 6 quyết định ở trên.
3. Sau khi được duyệt: viết `docs/giai-doan/GD0-nen-mong.md` (bảng việc + case + Gate) cho dự án mới, rồi mới bắt đầu code GĐ0.
