"""Nạp nến từ CSV vào database.

    python -m gold_trading.ingestion.cli import-csv FILE --server-tz Europe/Athens

Trong Docker:

    docker compose cp XAUUSD_M15.csv backend:/tmp/data.csv
    docker compose exec backend python -m gold_trading.ingestion.cli import-csv /tmp/data.csv \\
        --server-tz Europe/Athens

Dữ liệu nạp có nguồn CSV; muốn Dashboard dùng nó thì đặt GT_DATA_SOURCE=CSV.

Tải lịch FOMC của Fed một lần (bước 8b, ING-09) và in các mốc sắp tới:

    docker compose exec backend python -m gold_trading.ingestion.cli fomc

Tải lịch BEA (GDP, PCE) + số actual qua API BEA (bước 8c, ING-09/ING-17; số actual cần
GT_BEA_API_KEY trong .env):

    docker compose exec backend python -m gold_trading.ingestion.cli bea

Tải lịch + số actual doanh số bán lẻ của Census (bước 8d; số cần GT_CENSUS_API_KEY):

    docker compose exec backend python -m gold_trading.ingestion.cli census

Lịch (theo quy tắc) + số trợ cấp thất nghiệp tuần của DOL (bước 8f, không cần khóa):

    docker compose exec backend python -m gold_trading.ingestion.cli dol

Lịch (chép tay) + số CPI, việc làm (NFP), PPI của BLS (bước 8e; số cần GT_BLS_API_KEY):

    docker compose exec backend python -m gold_trading.ingestion.cli bls --dry-run

Tải lãi suất H.15 của Fed một lần (bước 9b: EFFR, lợi suất 2 năm, 10 năm, thực 10 năm):

    docker compose exec backend python -m gold_trading.ingestion.cli h15 --dry-run

Vị thế COT vàng của CFTC (bước 9e):

    docker compose exec backend python -m gold_trading.ingestion.cli cot --dry-run

Chỉ số USD tự tính từ giá 6 cặp trên MT5 của từng broker (bước 9d, chỉ đọc DB):

    docker compose exec backend python -m gold_trading.ingestion.cli usd

Tin chính thức qua RSS (bước 10b: thông cáo chính sách tiền tệ + phát biểu Fed; danh sách nguồn
trong file cấu hình nguồn tin), tải một lần rồi in tin mới trong N giờ:

    docker compose exec backend python -m gold_trading.ingestion.cli tin --dry-run --hours 72

Dung lượng từng bảng + ước tính 1 năm (bước 10f, ING-33; chỉ đọc DB):

    docker compose exec backend python -m gold_trading.ingestion.cli dung-luong

Xem bảng lịch kinh tế hợp nhất đã lưu (bước 8g, chỉ đọc DB, không gọi mạng):

    docker compose exec backend python -m gold_trading.ingestion.cli lich --days 14
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from gold_trading.common.time import utcnow
from gold_trading.contracts.candle import DataSource
from gold_trading.ingestion.candles import CandleIngestor
from gold_trading.ingestion.sources import csv_file
from gold_trading.market.timeframes import Timeframe
from gold_trading.storage.candles import SqlCandleStore
from gold_trading.storage.repository import SqlRepository


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gold_trading.ingestion.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import-csv", help="Nạp nến từ file CSV (thường xuất từ MT5)")
    imp.add_argument("file", type=Path)
    imp.add_argument(
        "--server-tz",
        help="Múi giờ server của broker (IANA), ví dụ Europe/Athens. Bắt buộc nếu file không "
        "ghi múi giờ — MT5 xuất theo giờ server, không phải UTC.",
    )
    imp.add_argument("--symbol", default="XAUUSD")
    # H4 trở lên được broker căn theo giờ server (ví dụ 00:00 GMT+2 = 22:00 UTC), chưa hỗ trợ.
    imp.add_argument("--timeframe", default="M15", choices=["M1", "M5", "M15", "M30", "H1"])
    imp.add_argument("--dry-run", action="store_true", help="Chỉ đọc và kiểm tra, không ghi DB")
    fomc = sub.add_parser("fomc", help="Tải lịch FOMC từ trang Fed một lần (ING-09)")
    fomc.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    bea = sub.add_parser("bea", help="Tải lịch BEA + số actual GDP, PCE một lần (ING-09/17)")
    bea.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    cen = sub.add_parser("census", help="Tải lịch + số actual bán lẻ Census một lần (ING-09/17)")
    cen.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    dol = sub.add_parser("dol", help="Lịch + số trợ cấp thất nghiệp tuần DOL một lần (ING-09/17)")
    dol.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    bls = sub.add_parser("bls", help="Lịch + số CPI / NFP / PPI của BLS một lần (ING-09/17)")
    bls.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    h15 = sub.add_parser("h15", help="Tải lãi suất H.15 của Fed một lần (ING-25/26)")
    h15.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    ng = sub.add_parser("nguong", help="Báo cáo ngưỡng R3/R5 trên nến M15 thật (TEC-05, chỉ đọc)")
    ng.add_argument("--days", type=int, default=10, help="Số ngày gần nhất (mặc định 10)")
    hb = sub.add_parser("h15-bu", help="Nạp bù lịch sử lãi suất H.15 một lần (Macro, GĐ3)")
    hb.add_argument("--dry-run", action="store_true", help="Đọc DB + tải, so sánh, không ghi")
    hb.add_argument("--days", type=int, default=400, help="Số ngày lịch sử (mặc định 400)")
    cb = sub.add_parser("cot-bu", help="Nạp bù lịch sử COT vàng từ file năm CFTC (Positioning)")
    cb.add_argument("--dry-run", action="store_true", help="Đọc DB + tải, đối chiếu, không ghi")
    cb.add_argument("--years", type=int, default=4, help="Số năm gần nhất (mặc định 4)")
    cb.add_argument("--file", type=Path, action="append",
                    help="Dùng file .zip / annual.txt đã tải sẵn thay vì tải (lặp được)")
    cot = sub.add_parser("cot", help="Tải báo cáo COT vàng của CFTC một lần (ING-12)")
    cot.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    usd = sub.add_parser("usd", help="Chỉ số USD tự tính từ 6 cặp MT5 (ING-24, chỉ đọc)")
    usd.add_argument("--server", help="Server MT5 (mặc định: mọi server có nến cặp tiền)")
    tin = sub.add_parser("tin", help="Tải tin RSS chính thức một lần + in tin mới (ING-10/21)")
    tin.add_argument("--dry-run", action="store_true", help="Chỉ tải và in, không ghi DB")
    tin.add_argument("--hours", type=int, default=72, help="In tin mới trong N giờ (mặc định 72)")
    kmv = sub.add_parser("kiem-mv", help="Kiểm MarketView: tái dựng + độ phủ (Gate GĐ4, chỉ đọc)")
    kmv.add_argument("--hours", type=int, default=24, help="Số giờ gần nhất (mặc định 24, ≤ 168)")
    kmv.add_argument("--den", default=None,
                     help="Kiểm tới mốc này (UTC, vd. 2026-11-24T05:41) thay vì bây giờ — xem lại "
                          "một tuần đã qua; chỉ dùng dữ liệu đã có tới mốc đó")
    kt = sub.add_parser("kha-thi", help="Báo cáo khả thi chiến lược v1, số thật (RPF-03, chỉ đọc)")
    kt.add_argument("--account", default=None, help="Mã tài khoản (mặc định: mọi tài khoản)")
    sub.add_parser("dung-luong", help="Dung lượng từng bảng + ước tính 1 năm (ING-33, chỉ đọc)")
    sub.add_parser("spread-phut", help="Spread theo phút đã giữ lâu dài (ING-35, chỉ đọc)")
    lich = sub.add_parser("lich", help="In bảng lịch kinh tế hợp nhất đã lưu (chỉ đọc)")
    lich.add_argument("--days", type=int, default=14, help="Số ngày tới (mặc định 14)")
    args = p.parse_args(argv)
    if args.cmd == "bls":
        return _bls(args.dry_run)
    if args.cmd == "h15":
        return _h15(args.dry_run)
    if args.cmd == "nguong":
        return _nguong(args.days)
    if args.cmd == "kha-thi":
        return _kha_thi(args.account)
    if args.cmd == "kiem-mv":
        if args.den is None:
            return _kiem_mv(args.hours)
        until = _parse_utc(args.den)
        if until is None or until > utcnow():
            print("--den phải là thời điểm UTC đã qua, dạng 2026-11-24T05:41", file=sys.stderr)
            return 2
        return _kiem_mv(args.hours, now=until)
    if args.cmd == "h15-bu":
        return _h15_backfill(args.dry_run, args.days)
    if args.cmd == "cot-bu":
        return _cot_backfill(args.dry_run, args.years, args.file or [])
    if args.cmd == "cot":
        return _cot(args.dry_run)
    if args.cmd == "usd":
        return _usd(args.server)
    if args.cmd == "lich":
        return _lich(args.days)
    if args.cmd == "spread-phut":
        return _spread_phut()
    if args.cmd == "dung-luong":
        return _dung_luong()
    if args.cmd == "tin":
        return _tin(args.dry_run, args.hours)
    if args.cmd == "dol":
        return _dol(args.dry_run)
    if args.cmd == "census":
        return _census(args.dry_run)
    if args.cmd == "fomc":
        return _fomc(args.dry_run)
    if args.cmd == "bea":
        return _bea(args.dry_run)

    try:
        text = args.file.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = args.file.read_text(encoding="utf-16")  # MT5 đôi khi xuất UTF-16
    try:
        bars, rejects = csv_file.parse(text, server_tz=args.server_tz)
    except (csv_file.CsvFormatError, KeyError) as e:
        print(f"Lỗi định dạng: {e}", file=sys.stderr)
        return 2

    print(f"Đọc được {len(bars)} nến, {len(rejects)} dòng lỗi.")
    if bars:
        print(f"Khoảng thời gian (UTC): {bars[0].open_time} → {bars[-1].open_time}")

    # R1: khai báo sai múi giờ làm mọi nến lệch giờ mà không có lỗi định dạng nào -> chặn cả file
    tf = Timeframe(args.timeframe)
    chk = csv_file.check_sessions(bars, int(tf.delta.total_seconds() // 60))
    if not chk.ok:
        print(
            f"TỪ CHỐI: {chk.outside_fraction:.1%} số nến rơi vào giờ thị trường đóng cửa "
            f"(cho phép tối đa {csv_file.SESSION_MISMATCH_MAX:.0%}). Nhiều khả năng múi giờ "
            f"--server-tz chưa đúng.",
            file=sys.stderr,
        )
        if chk.best_shift_hours != 0 and chk.best_outside_fraction <= csv_file.SESSION_MISMATCH_MAX:
            print(
                f"Gợi ý: dữ liệu khớp lịch nhất khi lệch thêm {chk.best_shift_hours:+d} giờ "
                f"(còn {chk.best_outside_fraction:.1%} nến ngoài giờ). Kiểm tra lại múi giờ server "
                "của broker.",
                file=sys.stderr,
            )
        return 3
    if args.dry_run:
        for r in rejects[:20]:
            print(f"  dòng {r.line}: {r.reason}")
        return 0

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("Chưa đặt DATABASE_URL", file=sys.stderr)
        return 2
    store = SqlCandleStore(SqlRepository.from_url(url).engine)
    result = CandleIngestor(store).ingest(
        bars,
        symbol=args.symbol,
        timeframe=tf,
        source=DataSource.CSV,
        ingested_at=utcnow(),
        backfill=True,
        rejected=[(r.reason, r.raw | {"line": r.line}) for r in rejects],
    )
    print(
        f"Kết quả: thêm {result.accepted}, trùng {result.duplicates}, "
        f"sửa đổi {result.revised}, cách ly {result.quarantined} {result.reasons or ''}"
    )
    return 0



def _fomc(dry_run: bool) -> int:
    import httpx

    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog, SourceRegistry
    from gold_trading.ingestion.sources import fed_fomc
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    now = utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = os.environ.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    with httpx.Client(headers={"User-Agent": "gold-trading-personal/0.1"}) as client:
        check = fed_fomc.run_once(store=store, log=log, get=fed_fomc.http_getter(client),
                                  now=now, registry=SourceRegistry([fed_fomc.fomc_spec()]))
    print(f"Kết quả: {check.outcome.value} {check.error_code or ''} — thêm {check.inserted}, "
          f"trùng/không đổi {check.duplicate}")
    for r in store.as_of(now, source=fed_fomc.SOURCE):
        if r.event_time < now or r.payload.get("status") == "REMOVED":
            continue
        p = r.payload
        when = r.event_time.strftime("%Y-%m-%d %H:%M UTC") if p["time_confirmed"] \
            else r.event_time.strftime("%Y-%m-%d (chưa có giờ)")
        print(f"  {when}  {p['event']}{'  [dự kiến]' if p.get('tentative') else ''}"
              f"{'  [' + p['note'] + ']' if p.get('note') else ''}")
    return 0 if check.outcome.value == "OK" else 1


def _bea(dry_run: bool, env=None, client_factory=None, now=None) -> int:
    import httpx

    from gold_trading.ingestion.api_keys import load_api_key
    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog, SourceRegistry
    from gold_trading.ingestion.sources import bea
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = now or utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    registry = SourceRegistry([bea.schedule_spec(), bea.values_spec()])
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    with make() as client:
        get = bea.http_getter(client)
        sched = bea.run_schedule_once(store=store, log=log, get=get, now=now, registry=registry)
        print(f"Lịch BEA: {sched.outcome.value} {sched.error_code or ''} — thêm {sched.inserted}")
        vals = bea.run_values_once(store=store, log=log, get=get, now=now, registry=registry,
                                   key_lookup=load_api_key("bea", env))
        print(f"Số actual BEA: {vals.outcome.value} {vals.error_code or ''} — thêm "
              f"{vals.inserted}")
    upcoming = [r for r in store.as_of(now, source=bea.SCHEDULE_SOURCE)
                if r.event_time >= now and r.payload.get("status") != "REMOVED"]
    for r in sorted(upcoming, key=lambda r: r.event_time)[:12]:
        p = r.payload
        when = r.event_time.strftime("%Y-%m-%d %H:%M UTC") if p["time_confirmed"] \
            else r.event_time.strftime("%Y-%m-%d (chưa chắc giờ)")
        print(f"  {when}  {r.logical_key}{'  ' + str(p['flags']) if p['flags'] else ''}")
    latest: dict[str, object] = {}
    for r in store.as_of(now, source=bea.VALUES_SOURCE):
        cur = latest.get(r.payload["series"])
        if cur is None or r.event_time > cur.event_time:
            latest[r.payload["series"]] = r
    for code, r in sorted(latest.items()):
        p = r.payload
        print(f"  {code} {p['period']}: {p['value'] if p['value'] is not None else 'không có số'}"
              f"  ({p['label']})")
    print("This product uses the Bureau of Economic Analysis (BEA) Data API but is not "
          "endorsed or certified by BEA.")
    ok = sched.outcome.value == "OK" and vals.outcome.value == "OK"
    return 0 if ok else 1


def _census(dry_run: bool, env=None, client_factory=None) -> int:
    import httpx

    from gold_trading.ingestion.api_keys import load_api_key
    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog, SourceRegistry
    from gold_trading.ingestion.sources import census
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    registry = SourceRegistry([census.schedule_spec(), census.values_spec()])
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    with make() as client:
        get = census.http_getter(client)
        sched = census.run_schedule_once(store=store, log=log, get=get, now=now,
                                         registry=registry)
        print(f"Lịch Census: {sched.outcome.value} {sched.error_code or ''} — thêm "
              f"{sched.inserted}")
        vals = census.run_values_once(store=store, log=log, get=get, now=now,
                                      registry=registry,
                                      key_lookup=load_api_key("census", env))
        print(f"Số actual Census: {vals.outcome.value} {vals.error_code or ''} — thêm "
              f"{vals.inserted}")
    upcoming = [r for r in store.as_of(now, source=census.SCHEDULE_SOURCE)
                if r.event_time >= now and r.payload.get("status") != "REMOVED"]
    for r in sorted(upcoming, key=lambda r: r.event_time)[:6]:
        p = r.payload
        when = r.event_time.strftime("%Y-%m-%d %H:%M UTC") if p["time_confirmed"] \
            else r.event_time.strftime("%Y-%m-%d (chưa chắc giờ)")
        print(f"  {when}  {r.logical_key}{'  ' + str(p['flags']) if p['flags'] else ''}")
    latest: dict[str, object] = {}
    for r in store.as_of(now, source=census.VALUES_SOURCE):
        k = f"{r.payload['category']}:{r.payload['data_type']}"
        if k not in latest or r.event_time > latest[k].event_time:
            latest[k] = r
    for k, r in sorted(latest.items()):
        p = r.payload
        print(f"  {k} {p['period']}: {p['value'] if p['value'] is not None else 'không có số'}"
              f"  ({p['label']})")
    print("This product uses the Census Bureau Data API but is not endorsed or certified by "
          "the Census Bureau.")
    return 0 if sched.outcome.value == "OK" and vals.outcome.value == "OK" else 1


def _dol(dry_run: bool, env=None, client_factory=None) -> int:
    import httpx

    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog, SourceRegistry
    from gold_trading.ingestion.sources import dol
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    registry = SourceRegistry([dol.schedule_spec(), dol.values_spec()])
    sched = dol.run_schedule_once(store=store, log=log, now=now, registry=registry)
    print(f"Lịch DOL (theo quy tắc): {sched.outcome.value} {sched.error_code or ''} — thêm "
          f"{sched.inserted}")
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    with make() as client:
        vals = dol.run_values_once(store=store, log=log, get=dol.http_getter(client), now=now,
                                   registry=registry)
    print(f"Số trợ cấp thất nghiệp DOL: {vals.outcome.value} {vals.error_code or ''} — thêm "
          f"{vals.inserted}")
    upcoming = [r for r in store.as_of(now, source=dol.SCHEDULE_SOURCE)
                if r.event_time >= now and r.payload.get("status") != "REMOVED"]
    for r in sorted(upcoming, key=lambda r: r.event_time)[:6]:
        p = r.payload
        when = (r.event_time.strftime("%Y-%m-%d (cả ngày, tuần lễ)") if p["all_day"]
                else r.event_time.strftime("%Y-%m-%d %H:%M UTC (theo quy tắc)"))
        print(f"  {when}  {r.logical_key}")
    latest: dict[str, object] = {}
    for r in store.as_of(now, source=dol.VALUES_SOURCE):
        k = r.payload["series"]
        if k not in latest or r.event_time > latest[k].event_time:
            latest[k] = r
    for k, r in sorted(latest.items()):
        p = r.payload
        print(f"  {k} tuần đến {p['week_ending']}: {p['value']}  ({p['label']})"
              f"{'  ' + str(p['flags']) if p['flags'] else ''}")
    print("Nguồn: U.S. Department of Labor (dol.gov).")
    return 0 if sched.outcome.value == "OK" and vals.outcome.value == "OK" else 1


def _bls(dry_run: bool, env=None, client_factory=None, now=None) -> int:
    import httpx

    from gold_trading.ingestion.api_keys import load_api_key
    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog
    from gold_trading.ingestion.sources import bls
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = now or utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    vn = ZoneInfo("Asia/Ho_Chi_Minh")
    sched = bls.run_schedule_once(store=store, log=log, now=now)
    print(f"Lịch BLS ({bls.SCHEDULE_VERSION}, chép tay): {sched.outcome.value} "
          f"{sched.error_code or ''} — thêm {sched.inserted}")
    for r in sorted(store.as_of(now, source=bls.SCHEDULE_SOURCE, kind="calendar",
                                event_from=now), key=lambda r: r.event_time)[:6]:
        print(f"  {r.event_time.astimezone(vn):%d/%m/%Y %H:%M} giờ VN  {r.payload['title']}")
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    with make() as client:
        check = bls.run_values_once(store=store, log=log, post=bls.http_poster(client),
                                    key_lookup=load_api_key("bls", env), now=now)
    print(f"Số BLS: {check.outcome.value} {check.error_code or ''} — thêm {check.inserted}")
    latest: dict[str, object] = {}
    for r in store.as_of(now, source=bls.VALUES_SOURCE, kind="macro"):
        s = r.payload["series"]
        if s not in latest or r.event_time > latest[s].event_time:
            latest[s] = r
    for code in (s.code for s in bls.SERIES):
        if (r := latest.get(code)) is not None:
            p = r.payload
            print(f"  {code:16} {p['period']}: {p['value'] or 'không có số'}"
                  f"{' (sơ bộ)' if 'PRELIMINARY' in p['flags'] else ''}  — {p['label']}")
    print("Nguồn: U.S. Bureau of Labor Statistics (bls.gov). BLS.gov cannot vouch for the data "
          "or analyses derived from these data after the data have been retrieved from BLS.gov.")
    return 0 if sched.outcome.value == "OK" and check.outcome.value == "OK" else 1


def _h15(dry_run: bool, env=None, client_factory=None) -> int:
    import httpx

    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog
    from gold_trading.ingestion.sources import fed_h15
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    with make() as client:
        check = fed_h15.run_once(store=store, log=log, get=fed_h15.http_getter(client), now=now)
    print(f"Lãi suất H.15: {check.outcome.value} {check.error_code or ''} — thêm "
          f"{check.inserted}, trùng {check.duplicate}")
    rows: dict[str, list] = {}
    for r in store.as_of(now, source=fed_h15.SOURCE):
        rows.setdefault(r.payload["series"], []).append(r)
    for code in sorted(rows):
        last = sorted(rows[code], key=lambda r: r.event_time)[-3:]
        vals = ", ".join(f"{r.payload['date']}: {r.payload['value'] or r.payload['value_status']}"
                         for r in last)
        print(f"  {code:<13} {vals}  ({last[-1].payload['label']})")
    from gold_trading.ingestion.macro_view import fed_expectation_proxy
    px = fed_expectation_proxy(store, now)
    if px.status == "OK":
        print(f"Proxy kỳ vọng Fed ({px.observation_date}): 2 năm {px.two_year} − EFFR {px.effr}"
              f" = {px.spread_bp:+d} điểm cơ bản → {px.lean} (proxy, không phải xác suất)")
    else:
        print(f"Proxy kỳ vọng Fed: không đủ dữ liệu ({px.reason})")
    print("Nguồn: Federal Reserve Board H.15; lợi suất trái phiếu: U.S. Treasury.")
    return 0 if check.outcome.value == "OK" else 1


def _nguong(days: int, env=None, repo=None, candle_store=None, record_store=None,
            now=None) -> int:
    from sqlalchemy import select

    from gold_trading.ingestion.economic_calendar import economic_calendar
    from gold_trading.market.timeframes import Timeframe
    from gold_trading.ops import quality_report as QR
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.schema import price_feeds

    env = os.environ if env is None else env
    if repo is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        repo = SqlRepository.from_url(url)
        candle_store = SqlCandleStore(repo.engine)
        record_store = SqlExternalRecordStore(repo.engine)
    now = now or utcnow()
    days = max(1, min(days, 60))
    lim = days * 96 + QR.WINDOW
    with repo.engine.connect() as conn:
        feeds = sorted((f, srv, sym) for f, srv, sym in conn.execute(
            select(price_feeds.c.feed_id, price_feeds.c.mt5_server, price_feeds.c.broker_symbol))
            if "XAU" in sym.upper())
    if not feeds:
        print("Chưa có nguồn giá vàng MT5 nào.")
        return 1
    windows = None
    if record_store is not None:
        items = economic_calendar(record_store, now, start=now - timedelta(days=days + 4),
                                  end=now)
        windows = [(i.window_start, i.window_end) for i in items
                   if i.window_start is not None and not i.all_day]
    print(f"Ngưỡng hiện hành: R3 {QR.SPIKE_MULTIPLE:g}× trung vị biên độ, R5 "
          f"{QR.WIDE_SPREAD_MULTIPLE:g}× trung vị spread (cửa sổ {QR.WINDOW} nến). Chỉ đọc.")
    for f, srv, sym in feeds:
        rows = candle_store.query("XAUUSD", Timeframe.M15, DataSource.MT5, as_of=now, end=now,
                                  limit=lim, feed=f)
        rows = [c for c in rows if c.close_time <= now]
        rep = QR.analyze(rows, windows, since=now - timedelta(days=days))
        print("\n".join(QR.render(rep, f"{srv} / {sym}")))
    print("Gửi toàn bộ nội dung này cho người phát triển để quyết có đổi ngưỡng hay không.")
    return 0


EQUITY_ROW_MAX_AGE = timedelta(hours=2)   # bản equity theo giờ cũ hơn → coi như chưa có


def _kha_thi(account: str | None, env=None, repo=None, now=None) -> int:
    """GĐ5 bước 8a (RPF-02..04): báo cáo khả thi từ số **thật** trong DB. Chỉ đọc.

    Tiến trình riêng không thấy nhịp tim (bộ nhớ của backend) → equity lấy bản ghi theo giờ mới
    nhất của Gateway (KN-05), ≤ 2 giờ; cũ hơn → thiếu (không đoán)."""
    from decimal import Decimal

    from gold_trading.accounts.mt5_link import account_feed, held_link
    from gold_trading.analysts.framework import Scope
    from gold_trading.risk.feasibility import compute, gather, render
    from gold_trading.risk.ledger import SqlLedger
    from gold_trading.storage.analyst_outputs import SqlAnalystOutputStore
    from gold_trading.storage.broker_history import SqlBrokerHistoryStore
    from gold_trading.storage.commissions import SqlCommissionStore
    from gold_trading.storage.quotes import SqlQuoteMinuteStore, SqlQuoteStore
    from gold_trading.storage.risk_profiles import SqlRiskProfileStore

    env = os.environ if env is None else env
    if repo is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        repo = SqlRepository.from_url(url)
    eng = repo.engine
    now = now or utcnow()
    hist, outs = SqlBrokerHistoryStore(eng), SqlAnalystOutputStore(eng)
    quotes, minutes = SqlQuoteStore(eng), SqlQuoteMinuteStore(eng)
    comm, profs, led = SqlCommissionStore(eng), SqlRiskProfileStore(eng), SqlLedger(eng)
    ids = [account] if account else [a.account_id for a in repo.accounts()]
    for acc in ids:
        print(f"=== Tài khoản {acc} ===")
        feed = account_feed(repo, acc)
        link = held_link(repo, acc)
        if not feed or link is None or link.broker_symbol is None:
            print("Chưa có nguồn giá MT5 đã liên kết → không tính được (cần Gateway + liên kết)")
            continue
        row = hist.spec_at(acc, link.broker_symbol, now)
        eqs = [r for r in hist.equity_rows(acc)
               if r.get("equity") is not None and r["observed_at"] <= now]
        last = max(eqs, key=lambda r: r["observed_at"]) if eqs else None
        fresh = last is not None and now - last["observed_at"] <= EQUITY_ROW_MAX_AGE
        inp = gather(
            now=now, is_sample=False,
            equity=Decimal(str(last["equity"])) if fresh else None,
            equity_note=(f"bản ghi theo giờ của Gateway lúc {last['observed_at']:%H:%M} UTC"
                         if fresh else ""),
            spec=dict(row.spec) if row is not None else None,
            technical=outs.latest_scoped("technical", Scope.of_feed("XAUUSD", "M15", "MT5", feed),
                                         known_by=now),
            quote=quotes.latest(feed, now),
            minute_rows=minutes.query(feed, now - timedelta(days=30), now, as_of=now),
            commission=comm.at(acc, now), profile=profs.at(acc, now),
            paper_state=led.equity_state(acc, now))
        print("\n".join(render(compute(inp))))
    return 0


def _parse_utc(text: str):
    """``2026-11-24T05:41`` (không múi giờ = UTC) hoặc có múi giờ → giờ UTC; sai dạng → None."""
    from datetime import UTC, datetime

    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return None
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def _kiem_mv(hours: int, env=None, engine=None, now=None, calendar=None) -> int:
    """GĐ4 bước 7 (Gate): tái dựng mọi MarketView trong ``hours`` giờ + độ phủ. Chỉ đọc."""
    from gold_trading.intelligence.audit import audit, render
    from gold_trading.storage.analyst_outputs import SqlAnalystOutputStore
    from gold_trading.storage.market_views import SqlMarketViewStore
    from gold_trading.storage.snapshots import SqlQualityReportStore, SqlSnapshotStore

    env = os.environ if env is None else env
    if engine is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
    if calendar is None:
        from gold_trading.api.app import calendar_from_env
        calendar = calendar_from_env(DataSource.MT5)   # giờ báo giá của broker (như backend)
    now = now or utcnow()
    hours = max(1, min(hours, 168))
    res = audit(SqlMarketViewStore(engine), SqlSnapshotStore(engine),
                SqlQualityReportStore(engine), SqlAnalystOutputStore(engine),
                since=now - timedelta(hours=hours), now=now, calendar=calendar)
    print("\n".join(render(res)))
    return 0 if res.ok else 1


class _ReadOnly:
    """Bọc kho: đọc thật, ghi giả (chạy thử không đổi DB)."""

    def __init__(self, store) -> None:
        self.store = store

    def as_of(self, *a, **k):
        return self.store.as_of(*a, **k)

    def append(self, *a, **k):
        from gold_trading.ingestion.point_in_time import AppendOutcome, AppendResult
        return AppendResult(AppendOutcome.INSERTED)


def _h15_backfill(dry_run: bool, days: int, env=None, client_factory=None, now=None) -> int:
    import httpx

    from gold_trading.ingestion.sources import h15_backfill as HB
    from gold_trading.storage.external_records import SqlExternalRecordStore

    env = os.environ if env is None else env
    now = now or utcnow()
    url = env.get("DATABASE_URL")
    if not url:
        print("Thiếu DATABASE_URL", file=sys.stderr)
        return 2
    store = SqlExternalRecordStore(SqlRepository.from_url(url).engine)
    target = _ReadOnly(store) if dry_run else store
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    since = HB.default_since(now, days)
    try:
        with make() as client:
            obs = HB.parse_ddp(HB.http_text(client, HB.DDP_URL, "www.federalreserve.gov"))
            for y in range(since.year, now.year + 1):
                obs += HB.parse_treasury_real(HB.http_text(
                    client, HB.TREASURY_URL.format(year=y), "home.treasury.gov"))
    except (HB.BackfillFormatError, httpx.HTTPError) as e:
        print(f"Không nạp bù được: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    c = HB.backfill(target, obs, now, since=since)
    print(f"Nạp bù H.15 {'(CHẠY THỬ — không ghi)' if dry_run else ''} từ {since}: "
          f"thêm {c.added}, trùng số đã có {c.same}, KHÁC số đã có {len(c.conflict)}, "
          f"bị từ chối {len(c.rejected)}")
    for series in ("UST_TIPS_10Y", "UST_CMT_10Y", "UST_CMT_2Y"):
        got = sorted((o for o in obs if o.series == series and o.day >= since),
                     key=lambda o: o.day)
        if got:
            tail = ", ".join(f"{o.day:%d/%m} {o.value}" for o in got[-3:])
            print(f"  {series}: {len(got)} ngày ({got[0].day} → {got[-1].day}); cuối: {tail}")
    for s_, d_, old, new in c.conflict[:10]:
        print(f"  KHÁC: {s_} {d_} đã có {old}, nguồn bù {new} (giữ số đã có)")
    print("Nguồn: Board of Governors of the Federal Reserve System (H.15, Data Download "
          "Program); U.S. Department of the Treasury (Daily Treasury Par Real Yield Curve).")
    return 0 if not c.conflict and not c.rejected else 1


def _cot_backfill(dry_run: bool, years: int, files, env=None, client_factory=None,
                  now=None) -> int:
    import httpx

    from gold_trading.ingestion.sources import cot_backfill as CB
    from gold_trading.storage.external_records import SqlExternalRecordStore

    env = os.environ if env is None else env
    now = now or utcnow()
    url = env.get("DATABASE_URL")
    if not url:
        print("Thiếu DATABASE_URL", file=sys.stderr)
        return 2
    store = SqlExternalRecordStore(SqlRepository.from_url(url).engine)
    reports = []
    try:
        if files:
            for f in files:
                raw = f.read_bytes()
                text = CB.read_zip(raw) if f.suffix.lower() == ".zip" else raw.decode("utf-8-sig")
                reports += CB.parse_annual(text)
        else:
            make = client_factory or (lambda: httpx.Client(
                headers={"User-Agent": "gold-trading-personal/0.1"}))
            with make() as client:
                for y in range(now.year - years + 1, now.year + 1):
                    r = client.get(CB.HISTORY_URL.format(year=y), timeout=120,
                                   follow_redirects=True)
                    if r.url.host != "www.cftc.gov" or r.status_code != 200:
                        raise CB.CotBackfillError(f"tải năm {y}: HTTP {r.status_code} "
                                                  f"({r.url.host})")
                    reports += CB.parse_annual(CB.read_zip(r.content))
    except (CB.CotBackfillError, OSError, UnicodeDecodeError, httpx.HTTPError) as e:
        print(f"Không nạp bù được: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    seen = {}
    for x in reports:
        if x.as_of in seen and seen[x.as_of] != x:
            print(f"Hai file cho số khác nhau cùng ngày {x.as_of} → dừng", file=sys.stderr)
            return 1
        seen[x.as_of] = x
    reports = sorted(seen.values(), key=lambda x: x.as_of)
    if not reports:
        print("Không tìm thấy dòng GOLD 088691 nào trong file", file=sys.stderr)
        return 1
    n, bad = CB.cross_check(store, reports, now)
    print(f"Đọc {len(reports)} tuần GOLD 088691 ({reports[0].as_of} → {reports[-1].as_of}).")
    print(f"Đối chiếu với báo cáo đã lưu từ trang CFTC: {n} tuần trùng, {len(bad)} tuần lệch"
          + (f" ({', '.join(bad[:5])})" if bad else ""))
    for x in reports[-3:]:
        net = x.positions["noncomm_long"] - x.positions["noncomm_short"]
        print(f"  chốt {x.as_of}: OI {x.open_interest:,}, không thương mại long "
              f"{x.positions['noncomm_long']:,} / short {x.positions['noncomm_short']:,} "
              f"(ròng {net:+,})")
    if n == 0 or bad:
        print("DỪNG: cần ít nhất 1 tuần trùng và khớp 100 % với báo cáo đã lưu (để chắc đọc đúng "
              "cột). Không ghi gì. Gửi toàn bộ nội dung này cho người phát triển.",
              file=sys.stderr)
        return 1
    if dry_run:
        print("CHẠY THỬ: đọc đúng — chưa ghi. Chạy lại không có --dry-run để ghi.")
        return 0
    c = CB.backfill(store, reports, now)
    print(f"Đã ghi: thêm {c.added} tuần, trùng {c.same}, khác (giữ số đã có) {len(c.conflict)}, "
          f"bị từ chối {len(c.rejected)}")
    print("Nguồn: U.S. Commodity Futures Trading Commission (cftc.gov), Commitments of Traders "
          "— historical compressed files.")
    return 0 if not c.conflict and not c.rejected else 1


def _cot(dry_run: bool, env=None, client_factory=None) -> int:
    import httpx

    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog
    from gold_trading.ingestion.sources import cftc_cot
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = utcnow()
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    with make() as client:
        check = cftc_cot.run_once(store=store, log=log, get=cftc_cot.http_getter(client),
                                  now=now)
    print(f"COT vàng: {check.outcome.value} {check.error_code or ''} — thêm {check.inserted}")
    # Bản đã ghi, kể cả bản chưa tới giờ công bố (để kiểm); ghi rõ lúc được dùng
    rows = store.as_of(now + timedelta(days=30), source=cftc_cot.SOURCE)
    for r in sorted(rows, key=lambda r: r.event_time)[-2:]:
        p = r.payload
        pos = p["positions"]
        print(f"  chốt {p['as_of']}: OI {p['open_interest']:,}, không thương mại long "
              f"{pos['noncomm_long']:,} / short {pos['noncomm_short']:,} (ròng "
              f"{p['noncomm_net']:+,}), thương mại long {pos['comm_long']:,} / short "
              f"{pos['comm_short']:,}; công bố {p['release_at'] or 'không rõ (ngoài lịch)'}"
              f"{'  ' + str(p['flags']) if p['flags'] else ''}")
    print("Nguồn: U.S. Commodity Futures Trading Commission (cftc.gov), báo cáo Commitments of "
          "Traders.")
    return 0 if check.outcome.value == "OK" else 1


def _spread_phut(env=None, engine=None) -> int:
    """ING-35: mỗi nguồn giá — số phút đã giữ, phút đầu / cuối (UTC). Chỉ đọc."""
    from gold_trading.storage.quotes import SqlQuoteMinuteStore

    env = os.environ if env is None else env
    if engine is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
    rows = SqlQuoteMinuteStore(engine).summary()
    if not rows:
        print("Chưa có dòng spread theo phút nào (bộ tổng hợp chạy 5 phút / lần sau khi backend "
              "khởi động; cần có giá theo giây từ Gateway).")
        return 0
    print(f"{'Nguồn giá':28}{'Số phút':>10}  {'Phút đầu (UTC)':17}  {'Phút cuối (UTC)':17}")
    for feed, n, first, last in rows:
        print(f"{feed:28}{n:>10,}  {first:%Y-%m-%d %H:%M}  {last:%Y-%m-%d %H:%M}")
    return 0


def _dung_luong(env=None, engine=None, now=None) -> int:
    from gold_trading.ops.storage_report import human, report

    env = os.environ if env is None else env
    if engine is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
    raw = (env.get("GT_QUOTE_RETENTION_DAYS") or "30").strip()
    retention = int(raw) if raw.isdigit() else 30
    rows, db = report(engine, now or utcnow(), quote_retention_days=retention)
    print(f"Dung lượng cả DB: {human(db)}")
    print(f"{'Bảng':24}{'Số dòng':>12}{'Dung lượng':>12}{'B/dòng':>9}{'Dòng/ngày':>11}"
          f"{'Sau 1 năm':>12}")
    total = 0.0
    for u in rows:
        rpd, bpr, proj = u.rows_per_day, u.bytes_per_row, u.projected_bytes()
        total += proj or 0
        bpr_s = f"{bpr:,.0f}" if bpr else "—"
        rpd_s = f"{rpd:,.0f}" if rpd is not None else "—"
        print(f"{u.table:24}{u.rows:>12,}{human(u.bytes):>12}{bpr_s:>9}{rpd_s:>11}"
              f"{human(proj):>12}"
              + (f"  (giữ {u.retention_days} ngày)" if u.retention_days else "")
              + ("  (chưa đủ 1 ngày dữ liệu)" if rpd is None and u.rows else ""))
    print(f"Ước tính các bảng trên sau 1 năm: {human(total)} (chưa tính nén, chỉ mục tăng thêm)")
    return 0


def _tin(dry_run: bool, hours: int, env=None, client_factory=None, now=None) -> int:
    import httpx

    from gold_trading.ingestion import news, news_tags
    from gold_trading.ingestion.point_in_time import PointInTimeStore
    from gold_trading.ingestion.source_status import SourceCheckLog
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    env = os.environ if env is None else env
    now = now or utcnow()
    if not 1 <= hours <= 24 * 90:
        print("--hours phải trong 1..2160", file=sys.stderr)
        return 2
    try:
        cfgs, registry = news.load_news_config(env=env)
    except news.NewsConfigError as e:
        print(f"Cấu hình nguồn tin sai: {e}", file=sys.stderr)
        return 2
    enabled = [c for c in cfgs if c.enabled]
    if not enabled:
        print("Không có nguồn tin nào đang bật.")
        return 0
    if dry_run:
        store, log = PointInTimeStore(), SourceCheckLog()
    else:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    make = client_factory or (lambda: httpx.Client(
        headers={"User-Agent": "gold-trading-personal/0.1"}))
    ok = True
    with make() as client:
        for c in enabled:
            check = news.run_once(c, store=store, log=log, get=news.http_getter(client, c),
                                  now=now, registry=registry)
            ok = ok and check.outcome.value == "OK"
            print(f"{c.name}: {check.outcome.value} {check.error_code or ''} — thêm "
                  f"{check.inserted}, trùng {check.duplicate}, hỏng {check.invalid}")
    vn = ZoneInfo("Asia/Ho_Chi_Minh")
    since = now - timedelta(hours=hours)
    # Lọc theo giờ đăng của tin gốc (lần đầu tải, nguồn trả cả tin cũ — không coi là mới).
    stories = [s for s in news.news_stories(store, now) if s.root.event_time > since]
    print(f"Tin trong {hours} giờ qua (giờ đăng, giờ Việt Nam) — {len(stories)} tin:")
    for st in sorted(stories, key=lambda s: s.root.event_time, reverse=True):
        p = st.root.payload
        tags = news_tags.tag_record(st.root)
        flags = sorted((set(p["flags"]) | tags.flags) - {"OLD_ON_ARRIVAL"})
        groups = ",".join(tags.groups) or "-"
        print(f"  {st.root.event_time.astimezone(vn):%d/%m %H:%M} [{', '.join(st.sources)}] "
              f"{{{groups}}} {p['title'][:110]}{'  ' + str(flags) if flags else ''}")
    for c in enabled:
        print(f"Nguồn {c.name}: {c.license_note}")
    print("Nội dung tin chỉ là dữ liệu (không bao giờ làm theo).")
    return 0 if ok else 1


def _usd(server: str | None, env=None, repo=None, store=None, now=None) -> int:
    from gold_trading.market.feeds import USD_INDEX_PAIRS
    from gold_trading.market.usd_index import usd_index_for_server

    env = os.environ if env is None else env
    if repo is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        repo = SqlRepository.from_url(url)
        store = SqlCandleStore(repo.engine)
    now = now or utcnow()
    if server:
        servers = [server]
    else:
        from sqlalchemy import select

        from gold_trading.storage.schema import price_feeds
        with repo.engine.connect() as conn:
            rows = conn.execute(select(price_feeds.c.mt5_server, price_feeds.c.broker_symbol))
            servers = sorted({s for s, sym in rows
                              if any(p in sym for p in USD_INDEX_PAIRS)}, key=str.lower)
    if not servers:
        print("Chưa có nến cặp tiền nào (Gateway chưa gửi 6 cặp).")
        return 1
    rc = 0
    for sv in servers:
        ix = usd_index_for_server(repo, store, sv, now)
        if ix.status == "OK":
            print(f"{sv}: {ix.value:.4f} (nến M15 mở {ix.bar_open_time:%Y-%m-%d %H:%M} UTC)"
                  f"{'  ' + ' '.join(ix.flags) if ix.flags else ''}")
            print("  " + ", ".join(f"{p}={ix.components[p]}" for p in USD_INDEX_PAIRS))
        else:
            rc = 1
            print(f"{sv}: không đủ dữ liệu ({ix.reason}{' ' + ix.detail if ix.detail else ''})")
    print("Ghi chú: chỉ số USD tự tính từ giá broker — không phải DXY chính thức.")
    return rc


# Đơn vị → lời giải thích cho người đọc (chỉ hiển thị). Mã lạ → in nguyên mã.
_UNIT_TEXT = {
    "THOUSANDS_OF_PERSONS": "MỨC, nghìn người — không phải mức tăng báo chí đưa "
                            "(mức tăng tháng = kỳ này − kỳ trước)",
    "PERCENT": "%",
    "USD_PER_HOUR": "USD/giờ",
    "INDEX_1982_84": "chỉ số, 1982–84 = 100",
    "INDEX_2009_11": "chỉ số, 11/2009 = 100",
    "PERSONS": "người",
}


def format_actuals(details) -> str:
    """``series[kỳ]=giá trị``; ``rev N`` khi là lần sửa thứ N hệ thống ghi nhận, ``P`` khi sơ bộ.
    Chỉ hiển thị — không đổi dữ liệu hay quyết định."""
    out = []
    for d in details:
        tags = [d.period or "kỳ ?"]
        if d.revision > 0:
            tags.append(f"rev {d.revision}")
        if d.preliminary:
            tags.append("P")
        out.append(f"{d.series}[{' '.join(tags)}]={d.value}")
    return ", ".join(out)


def format_units(details) -> list[str]:
    """Mỗi mã chuỗi một dòng: tên + đơn vị / ý nghĩa (theo thứ tự xuất hiện, không lặp)."""
    lines, seen = [], set()
    for d in details:
        if d.series in seen:
            continue
        seen.add(d.series)
        unit = _UNIT_TEXT.get(d.unit, d.unit) if d.unit else "đơn vị ?"
        lines.append(f"{d.series}: {d.label or '?'} — {unit}")
    return lines


def _lich(days: int, env=None, store=None, now=None, check_log=None) -> int:

    from gold_trading.ingestion.economic_calendar import ET, economic_calendar, health_map
    from gold_trading.ingestion.event_importance import POLICY_VERSION
    from gold_trading.ingestion.revisions import revisions
    from gold_trading.storage.external_records import SqlExternalRecordStore
    from gold_trading.storage.source_checks import SqlSourceCheckLog

    if not 1 <= days <= 120:
        print("--days phải từ 1 tới 120", file=sys.stderr)
        return 2
    env = os.environ if env is None else env
    if store is None:
        url = env.get("DATABASE_URL")
        if not url:
            print("Thiếu DATABASE_URL", file=sys.stderr)
            return 2
        engine = SqlRepository.from_url(url).engine
        store, check_log = SqlExternalRecordStore(engine), SqlSourceCheckLog(engine)
    now = now or utcnow()
    health = health_map(check_log, store, now) if check_log is not None else None
    if health is not None:
        print("Trạng thái nguồn: " + ", ".join(
            f"{k} {'khỏe' if v else 'KHÔNG KHỎE'}" for k, v in sorted(health.items())))
    items = economic_calendar(store, now, start=now - timedelta(days=1),
                              end=now + timedelta(days=days), health=health)
    print(f"Lịch kinh tế {days} ngày tới (giờ Việt Nam = UTC+7), chính sách {POLICY_VERSION}:")
    if not items:
        print("  (chưa có sự kiện nào — nguồn chưa nạp hoặc không có lịch)")
    vn = ZoneInfo("Asia/Ho_Chi_Minh")
    for i in items:
        if i.all_day:
            when = f"{i.release_date_local.isoformat()} cả ngày (New York)"
        else:
            when = i.release_at.astimezone(vn).strftime("%Y-%m-%d %H:%M")
            when += f" (NY {i.release_at.astimezone(ET).strftime('%H:%M')})"
        extra = " ".join(list(i.flags) + list(i.notes))
        act = ""
        if i.actual_status != "NOT_APPLICABLE":
            act = f"  số: {i.actual_status}"
            if i.actual_details:
                act += " " + format_actuals(i.actual_details)
        print(f"  {when:<34} {i.importance:<6} {i.event:<22} {i.logical_key}"
              f"{act}{'  ' + extra if extra else ''}")
        for line in format_units(i.actual_details):
            print(f"      {line}")
    print("Dự báo (forecast): không đủ dữ liệu — chỉ dùng nguồn chính thức (DEC-01).")
    print("Số actual: mã[kỳ]=giá trị; 'rev N' = lần sửa thứ N hệ thống ghi nhận cho kỳ đó,"
          " 'P' = sơ bộ.")
    revs = revisions(store, now)
    if revs:
        print("Sửa số kỳ trước (60 ngày qua):")
        for r in revs:
            print(f"  {r.logical_key} rev {r.revision}: {r.previous_value} → {r.value}"
                  f" ({r.delta if r.delta is not None else '?'}) {r.flag}"
                  f"{f'  chú thích {r.footnote_change}' if r.footnote_change else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
