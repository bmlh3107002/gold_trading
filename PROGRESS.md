# Tiến độ dự án — Gold Trading AI

> File này **ngắn** và được nạp tự động mỗi lượt (qua `CLAUDE.md`). Chỉ giữ trạng thái hiện tại. Chi tiết nằm theo giai đoạn ở `docs/giai-doan/` — mỗi phiên chỉ mở **file của giai đoạn đang làm**.
> Đặc tả gốc: `docs/huong-dan-chuc-nang/` (01–12). Sơ đồ: `docs/mo-hinh/`. Ghi chú kỹ thuật (bảng thành phần, quy ước code): `docs/ghi-chu-ky-thuat.md` — chỉ đọc mục liên quan.

**Cập nhật lần cuối:** 2026-12-14 · **Nhánh làm việc:** `develop`

## Trạng thái hiện tại

- **Đang làm: Gate GĐ4** (GĐ1 đóng 06/12, **GĐ2 + GĐ3 đóng 14/12**, người dùng xác nhận). 14/12: sửa replay nhìn trước (dựng lại `backend`, chạy thật không đổi) → replay ĐẠT; 6 analyst chạy 07–11/12, truy được đầu vào; ngưỡng R3/R5 giữ nguyên. Chưa nhận `docker compose ps` / `Get-Process python` sau chuyến công tác. **Gate GĐ4 14/12:** `kiem-mv` khớp 100 %, phủ 96,9 %, nhưng 12 khoảng hụt 9–12 phút = lỗi thật (job vô hiệu tự tính MarketView giữa nhịp, bản cũ thắng hòa) → sửa `fusion-job-2` → dựng lại `backend`, kiểm lại sau vài ngày. **Paper vốn giả định 2.000 $** (rút phần dư, GĐ5 bước C). **DOL đọc lỗi từ bản tin 10/12** (DOL đổi cách viết) → sửa bộ đọc, đã lên máy 14/12 (`dol_claims khỏe`, ICSA 193.000 khớp).
- **GĐ1: ĐÓNG 06/12** (ING-29 hoãn). NFP 04/12 khớp BLS bảng A + B. Chuyển tiếp: giờ broker đêm Giáng sinh 24/12, ổ đĩa 81 %, trang Nguồn dữ liệu nên liếc lại (không gửi ảnh khi đóng). `cli lich` in kỳ / rev / đơn vị + bảng sửa số có BLS (06/12, chỉ hiển thị).
- **GĐ2: ĐÓNG 14/12** — replay `--since 2026-12-06T14:52` ĐẠT (7.797 sự kiện); ORC-02/07, 2-C04/06 xong qua GĐ4 bước 3 + 5b. Lịch sử: code xong (DEC-19). **04/12 NFP:** độ trễ ~6 giây (đạt), băng đỏ 20:15 → 20:45 (đạt); **replay KHÔNG ĐẠT** — lỗi thật khóa `OUTPUT_EXPIRED` cắt 64 ký tự (macro hết hạn sau lần đầu bị bỏ; không lọt dữ liệu quá hạn vì Risk kiểm hạn) → **DEC-31** sửa ở `develop` 04/12 + `replay --since`; Gate GĐ2: sau lần dựng chung, vài ngày giao dịch → `replay --since <giờ dựng>` ĐẠT. 06/12: replay in tiến độ (stderr), lên máy cùng lần dựng chung.
- **GĐ3: ĐÓNG 14/12** (trọng số regime → GĐ6). **GĐ4:** code xong (DEC-23); GĐ3 trước đó code xong (DEC-22); `nguong` ~20/11, `kiem-mv` 18/11 + 24/11; đóng sau GĐ1 → GĐ2 (→ GĐ3 → GĐ4).
- **Đánh giá độc lập GĐ0–GĐ4** ([file](docs/danh-gia/danh-gia-GD0-GD4.md)), Pha 2: KN-01/02/04 vào GĐ5; KN-16 hoãn. **17/11: gộp hết vào `develop`** (người dùng chọn): nhánh chờ (KN-03 0021, KN-05 0023, KN-13/14/15, KN-20 0022, KN-21, KN-26) + GĐ5. **Đã dựng chung 06/12** (người dùng chọn dựng trước Gate GĐ2).
- **GĐ5 song song (DEC-28)** — code ở `develop` từ 17/11 (migration 0024–0027; máy chưa dựng lại): bước 0–9 xong 16–17/11 (Risk thật RSK-10/11, hồ sơ rủi ro H1–H11, hạn mức, sổ cái paper, chiến lược v1, `cli kha-thi` + trang Rủi ro, sổ tham số + `protocol-1`). **Bước 10 (Gate GĐ5) phần sandbox xong 17/11**: case 5-C01..C16 đủ tên test (5-C13 làm nốt: đọc lại nhịp tim MT5 dưới khóa); RSK-07 xong (Risk tự chặn cờ spread giãn / biến động cao); bảng việc GĐ5 không còn mục dở; hướng dẫn kiểm trên máy bước A–E ở [`GD5-ke-hoach.md`](docs/ke-hoach/GD5-ke-hoach.md). Còn: kiểm trên máy (sau Gate GĐ1 + GĐ2, người dùng chọn lịch), Gate GĐ1→GĐ4 đóng, người dùng xác nhận. Chưa có lệnh thật.
- **GĐ6 song song (DEC-29):** kế hoạch duyệt 17/11; code trên nhánh **`gd6-backtest`** (chưa vào `develop` tới sau Gate GĐ1 + GĐ2; migration **0028**). 23/11 xong phần không cần dữ liệu thật: bước 1, 2 (DB `gold_backtest` riêng + chốt chặn — CI tạo thử trên TimescaleDB; nạp CSV gồm H4 / D1; báo cáo dữ liệu; ngày lễ 2020–2023 **bản nháp** chờ đối chiếu dữ liệu sàn), 5, 6, 7, 8 (còn HTML), 9. **Q8 = A:** xuất nến từ 2020. Bước 0 (xuất nến MT5 ra `C:\gold-backtest`, chỉ đọc thử) **chưa làm** → bước 3–4 + đối chiếu ngày lễ / spread chờ. Không đóng trước GĐ5.
- **KN-17 làm sớm (DEC-30, 02/12):** cảnh báo Telegram — container `canh-bao` (chỉ đọc; 10 phút; tin sáng 07:30; sao lưu; báo hồi phục). Đã vào `develop` 02/12 (người dùng chọn), lên máy cùng lần dựng chung sau Gate; người dùng tạo bot theo `deploy/README.md`.
- **Quản lý vốn (DEC-09):** rủi ro 0,25–0,5 %/lệnh + ngưỡng lỗ ngày/tuần là luật cứng; tài liệu "Quản lý vốn khi giao dịch vàng" **đã nhận 16/11** (số trong đó chỉ là ví dụ) → khung đưa vào kế hoạch GĐ5; số hồ sơ rủi ro người dùng đã chọn đủ H1–H11 (16/11).
- Bài học: kiểm nguồn mới từ máy người dùng trước khi code; PowerShell không `\"` / `$`; đổi compose → tải lại file; **sau mỗi push kiểm CI** (migration 0009); chuỗi lệnh commit phải dừng khi ruff lỗi.
- Bản đồ giai đoạn + bất biến: [`docs/giai-doan/README.md`](docs/giai-doan/README.md).

## Quyết định đã chốt

| Chủ đề | Quyết định |
| --- | --- |
| Ngôn ngữ | Python cho backend, AI, MT5 Gateway và backtest (không dùng Java) |
| Giao diện | React 18 + TypeScript + Vite (`frontend/`). Theme **CutlotDesk** (terminal tối), i18next tiếng Việt, icon Lucide, font Inter tự host |
| Truy cập | Chỉ web (responsive, điện thoại qua Tailscale Serve HTTPS). Không app mobile/PWA |
| Người dùng | Keycloak (OIDC, BFF). Dùng **nội bộ**, không giới hạn số người (DEC-12, `GT_MULTI_USER_ENABLED=1`). **Chỉ ADMIN / USER** (DEC-16): ADMIN quản lý người dùng (thêm/sửa/xóa/khóa) + duyệt LIVE, không giao dịch; mỗi USER một tài khoản giao dịch; USER xin token Gateway, ADMIN cấp (DEC-17) |
| Guardian EA | MQL5 |
| Cấu trúc | Monorepo: `backend/`, `mt5_gateway/`, `guardian_ea/`, `frontend/`, `contracts/`, `ops/` |
| Contract | Pydantic ở backend là nguồn sự thật → `contracts/openapi.json` → type TS (`npm run gen:api`) |
| Database | PostgreSQL/TimescaleDB, SQLAlchemy 2 Core + psycopg 3, Alembic |
| Quản lý Python | `uv` (mỗi package có `uv.lock` riêng) |
| Git | Push `develop` (nhánh mặc định). Không tạo PR nếu chưa được yêu cầu |
| Dữ liệu giá | Một cửa nạp `CandleIngestor` cho mọi nguồn (`SAMPLE`/`CSV`/`MT5`); máy người dùng dùng `MT5` (MetaQuotes-Demo) |
| Biểu đồ | `lightweight-charts@4.2.1` (Apache-2.0), có dòng ghi nguồn tradingview.com |
| Chạy trên máy cá nhân | Docker, `deploy/docker-compose.yml` build thẳng từ GitHub. Máy Windows của người dùng: `C:\gold-trading` |
| Sao lưu thủ công | Người dùng chốt 2026-11-07: **không** sao lưu thủ công trước mỗi lần cập nhật trong lúc phát triển (đang dùng tài khoản demo). Chỉ làm khi chạy thật, sau khi xong các giai đoạn. Container `backup` tự động vẫn chạy như cũ |

## Lệnh kiểm tra nhanh

```bash
cd backend && uv sync && uv run pytest -q && uv run ruff check .
```

```bash
cd mt5_gateway && uv sync && uv run pytest -q
```

```bash
cd frontend && npm install && npm run check && npm run build
```

Cả hệ thống bằng Docker: `ops/scripts/ci_stack.sh` (chạy trong CI).

Kết quả lần cuối: **`develop` (14/12, DOL dạng mới) backend 2919 passed (3 skipped)**; `develop` (06/12) 2901; `develop` (04/12, DEC-31) 2871; `develop` (15/11) backend 2261 passed, frontend 123; nhánh chờ (16/11) backend 2330 passed (2 skipped), frontend 140; **nhánh GĐ5 (17/11, bước 10) backend 2826 passed (3 skipped), frontend 150**; ruff sạch, build đạt; mt5_gateway 206 passed (0.10.3).
