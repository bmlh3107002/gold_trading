# GĐ8 — Paper trading (đặc tả 08, 09, 10): khớp lệnh giả lập bằng giá sống, chưa gửi MT5

> Một phần của bản đồ việc theo giai đoạn (tách từ `CHECKLIST.md` 2026-11-06). Chỉ mục, nguyên tắc và bất biến: [`README.md`](README.md). Trạng thái chung: `PROGRESS.md`. Ghi chú kỹ thuật: `docs/ghi-chu-ky-thuat.md`.


| Mã | Việc | TT | Vị trí / ghi chú |
| --- | --- | --- | --- |
| EXE-01 | Order FSM | `[x]` | `execution/order_fsm.py` |
| EXE-02 | Execution Orchestrator: chỉ nhận intent đã Risk duyệt + Safety cho phép | `[ ]` | Adapter khớp lệnh **giả lập** |
| EXE-03 | Kiểm tra trước gửi: hạn approval, Safety, quote mới, spread, volume step, SL/TP, độ lệch giá so với lúc nến đóng | `[ ]` | ← ING-08 |
| EXE-04 | Command riêng cho sửa SL/TP, hủy, đóng (idempotency key, precondition, audit) | `[ ]` | |
| SAF-04 | Trigger tự động: dữ liệu STALE / mất Gateway | `[ ]` | |
| SAF-05 | Trigger tự động: tin nóng, sự kiện cấp cao | `[ ]` | ← FAST-03, EVT-02 |
| SAF-06 | Trigger tự động: spread bất thường, equity/drawdown | `[ ]` | |
| PSM-01 | Position Manager đề xuất BE, trailing, time-stop, chốt/giảm (qua Risk/Execution/Safety) | `[ ]` | `position/` |
| PSM-02 | Không nới rủi ro; time-stop theo giờ khớp thật; restart không lặp command | `[ ]` | |
| PRF-01 | Performance: PnL, drawdown, hit rate, expectancy, MAE/MFE, chi phí, slippage | `[ ]` | `performance/` |
| PRF-02 | Tách paper/shadow/live, theo strategy/regime; so với backtest | `[ ]` | |
| DSH-04 | Trang Lệnh & vị thế | `[ ]` | |
| DSH-06 | Trang Nhật ký (audit, incident) | `[ ]` | |
| OPS-09 | Thông báo sự cố (mất MT5, giá cũ, Safety tự dừng) | `[~]` | **Phần KN-17 làm sớm (DEC-30, 02/12):** container `canh-bao` (`ops/canh_bao.py`) báo Telegram backend / DB / giá sống / nến M15 / sao lưu + tin sáng 07:30. Còn: Safety tự dừng (người dùng chưa chọn), sự cố khớp lệnh paper |
| OPS-08 | Runbook sự cố bản đầu | `[ ]` | |

| Mã | Tình huống | Hành vi bắt buộc | TT |
| --- | --- | --- | --- |
| 8-C01 | Safety chuyển PAUSED/HALTED khi đang có lệnh | Không lệnh mới; vị thế chỉ thao tác bảo vệ | `[ ]` |
| 8-C02 | Mất Gateway khi đang có vị thế paper | STALE → PAUSED; vị thế giữ, đánh dấu chưa định giá được | `[ ]` |
| 8-C03 | Restart khi đang có vị thế | Khôi phục đúng, không lặp command | `[ ]` |
| 8-C04 | Gap qua SL (cuối tuần/tin) | Khớp ở giá mở cửa thật, không ở giá SL | `[ ]` |
| 8-C05 | Time-stop, trailing, BE | Đúng quy tắc chiến lược | `[ ]` |
| 8-C06 | Command trùng | Idempotent | `[ ]` |

**Gate GĐ8:** paper chạy ≥ 4 tuần (người dùng có thể đổi số tuần) trên dữ liệu thật; chênh lệch so backtest trong ngưỡng đã đặt; không có sự cố chưa xử lý. Bao gồm MT-16 (paper theo tài khoản, không lệnh khi thiếu liên kết, MT-C09).

## Quyết định

- **DEC-30 (người dùng 2026-12-02): làm sớm KN-17 — cảnh báo Telegram** (phần của OPS-09), trước Gate GĐ1 + GĐ2, để giữ chuỗi "≥ 5 ngày chạy liên tục" (biết ngay khi hở dữ liệu ban đêm). Người dùng chọn: báo sau **10 phút**; tin "vẫn sống" **07:30 giờ VN mỗi ngày** (cả cuối tuần); báo thêm **sao lưu lỗi / quá hạn** và **báo khi đã chạy lại**; không báo ổ đĩa, không báo Safety (để sau). Code vào `develop` 02/12 (người dùng chọn), **lên máy cùng lần dựng chung sau Gate** (đang cấm dựng lại). Không ảnh hưởng quyết định giao dịch (chỉ đọc, không đặt lệnh).

## Nhật ký

- **2026-12-02** — **OPS-09 phần KN-17 (DEC-30).** `backend/src/gold_trading/ops/canh_bao.py` + dịch vụ `canh-bao` trong `deploy/docker-compose.yml` (cùng image backend, healthcheck tắt, chỉ đọc). Kiểm mỗi 60 giây: `/api/health` (lỗi liên tục ≥ 10 phút), đọc DB (≥ 10 phút), giá sống từng nguồn giá MT5 có giá trong 7 ngày (ngừng ≥ 10 phút **và** lịch — cùng `calendar_from_env` với backend — mở suốt 10 phút đó), nến M15 "lẽ ra phải có" đã đóng ≥ 10 phút mà chưa có, sao lưu (`backup_info`: FAILED / STALE / MISSING → báo ngay). Chống báo lặp: mỗi sự cố báo một lần, hết → "ĐÃ CHẠY LẠI" kèm thời gian gián đoạn; gửi lỗi → thử lại vòng sau; sự cố ngắn hơn ngưỡng → im. Tin sáng 07:30–09:30 VN, một lần / ngày. Thiếu / sai token → tự tắt, ghi log, không ảnh hưởng dịch vụ khác. **Không lộ token:** test bắt được httpx ghi URL có token ở mức INFO → hạ httpx / httpcore xuống WARNING ngay trong `Telegram` + `register_secret`. Test `tests/test_canh_bao.py` (21). **Soát riêng** (kịch bản quét từng phút, nguồn giá giả lập đều đặn): tuần DST 08/03 và 01/11/2026, Lễ Tạ ơn, Giáng sinh → **0 cảnh báo nhầm**; mất giá giữa phiên 03:00 → báo 03:09 (giá) / 03:10 (nến); mất qua giờ nghỉ → không báo trong giờ nghỉ, báo nến cuối thiếu 22:10, giá 23:10 (sau mở lại 10 phút). Soát bắt được lỗi **tính ngưỡng hai lần** (báo sau ~20 phút) → sửa: giá / nến đã có ngưỡng trong điều kiện nên báo ngay. **Giới hạn:** máy tắt / mất điện / mất mạng thì không tự báo được (→ dựa vào tin sáng); giá thưa vài phút đầu sau mở cửa có thể báo nhầm (chưa đo trên dữ liệu thật); lịch dựa bảng ngày lễ — bảng sai (như 27/11) chỉ làm thiếu báo / báo nhầm, không đổi giao dịch.
