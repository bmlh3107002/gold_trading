"""Gate GĐ2 — chạy lại nhật ký sự kiện từ dữ liệu đã lưu cho kết quả giống hệt (replay).

"Chạy thật" giả lập: nến dữ liệu mẫu tới dần, số liệu CPI + DOL + thông cáo Fed ngoài lịch tới
giữa chừng, nhịp bộ điều phối **không đều** (2–9 giây), có một lần backend **tắt 40 phút**, job
Technical + FAST_LANE chạy thật. Rồi chạy lại (chỉ đọc) → sự kiện, kết quả làn nhanh, lệnh cấm,
kết quả phân tích kỹ thuật trùng hết; không job nào thành công hai lần. Sửa lén nhật ký / lệnh
cấm / kết quả → công cụ phát hiện.
"""

import random
from datetime import UTC, datetime, timedelta

import pytest

from gold_trading.analysts.runner import TechnicalRunner
from gold_trading.contracts.candle import DataSource
from gold_trading.ingestion.point_in_time import PointInTimeStore
from gold_trading.ingestion.sample_feed import SampleFeed
from gold_trading.market.hours import REFERENCE
from gold_trading.market.service import MarketDataService
from gold_trading.orchestrator import replay as RP
from gold_trading.orchestrator import runner as R
from gold_trading.orchestrator.model import Event, EventType, OrchestratorStore
from gold_trading.risk import fast_lane as FL
from gold_trading.risk.blocks import ALL, Block, BlockKind, BlockStore
from gold_trading.storage.analyst_outputs import InMemoryAnalystOutputStore, SqlAnalystOutputStore
from gold_trading.storage.candles import InMemoryCandleStore, SqlCandleStore
from gold_trading.storage.external_records import SqlExternalRecordStore
from gold_trading.storage.orchestrator import SqlOrchestratorStore
from gold_trading.storage.repository import SqlRepository
from gold_trading.storage.risk_blocks import SqlBlockStore

from .test_fast_lane import CPI_AT, dol_value, load_calendars, news, value

S = timedelta(seconds=1)
M = timedelta(minutes=1)
START = CPI_AT - 50 * M          # thứ Năm 10/12, 12:40 UTC — thị trường mở


@pytest.fixture(params=["memory", "sqlite"])
def stores(request, tmp_path):
    if request.param == "memory":
        return (InMemoryCandleStore(), InMemoryAnalystOutputStore(),
                load_calendars(PointInTimeStore()), OrchestratorStore(), BlockStore())
    repo = SqlRepository.from_url(f"sqlite:///{tmp_path / 'rp.db'}")
    repo.create_all()
    e = repo.engine
    return (SqlCandleStore(e), SqlAnalystOutputStore(e),
            load_calendars(SqlExternalRecordStore(e)), SqlOrchestratorStore(e), SqlBlockStore(e))


def _append_once(rs, items, t, done):
    for at, r in items:
        if at <= t and r.record_id not in done:
            rs.append(r)
            done.add(r.record_id)


def live_run_clean(stores, seed=1):
    cs, ast, rs, orch, bs = stores
    market = MarketDataService(cs, source=DataSource.SAMPLE, calendar=REFERENCE)
    tech = TechnicalRunner(market, ast)
    feed = SampleFeed(cs, history_days=3)
    clock = {"t": START}
    handlers = {"TECHNICAL": R.technical_handler(tech, lambda: [""]),
                "FAST_LANE": FL.fast_lane_handler(bs, rs, REFERENCE, clock=lambda: clock["t"])}
    arrivals = [
        (CPI_AT + 50 * S, dol_value(CPI_AT + 50 * S)),
        (CPI_AT + 80 * S, value("CUUR0000SA0", "CPI:2026-11", CPI_AT + 80 * S)),
        (CPI_AT + 95 * S, value("CUUR0000SA0L1E", "CPI:2026-11", CPI_AT + 95 * S)),
        (CPI_AT + 30 * M, news("n:emerg", CPI_AT + 22 * M, CPI_AT + 30 * M)),
        (CPI_AT + 31 * M, news("n:speech", CPI_AT + 25 * M, CPI_AT + 31 * M,
                               source="fed_rss_speeches")),
    ]
    done: set[str] = set()
    rng = random.Random(seed)
    runner = R.OrchestratorRunner(orch=orch, candle_store=cs, record_store=rs,
                                  analyst_store=ast, handlers=handlers)
    t, end = START, START + 100 * M
    down = (START + 35 * M, START + 75 * M)
    restarted = False
    while t < end:
        clock["t"] = t
        feed.tick(t)
        _append_once(rs, arrivals, t, done)
        if down[0] <= t < down[1]:
            pass                                      # backend tắt: không quét, không chạy job
        else:
            if t >= down[1] and not restarted:
                runner = R.OrchestratorRunner(orch=orch, candle_store=cs, record_store=rs,
                                              analyst_store=ast, handlers=handlers)
                restarted = True
            runner.tick(t)
        t += rng.randint(2, 9) * S
    return market, rs, t


def do_replay(stores, market, now, **kw):
    cs, ast, rs, orch, bs = stores
    return RP.run(live=orch, live_blocks=bs, candle_store=cs, record_store=rs,
                  analyst_store=ast, market=market,
                  handler_factory=lambda b: FL.fast_lane_handler(b, rs, REFERENCE),
                  now=now + RP.SETTLE, **kw)


def test_replay_identical_after_irregular_ticks_and_restart(stores):
    market, rs, now = live_run_clean(stores)
    rep = do_replay(stores, market, now)
    txt = RP.report_text(rep)
    assert rep.ok, txt
    assert rep.live_events["CANDLE_CLOSED"] > 0 and rep.live_events["ACTUAL_RELEASED"] == 3
    assert rep.live_events["NEWS_PUBLISHED"] == 2
    assert rep.fast_lane_compared == 5 and rep.blocks_compared >= 2
    assert rep.technical_compared >= 5
    assert "KẾT LUẬN: ĐẠT" in txt
    # bước quét khác (1 phút / 15 phút) → vẫn cùng kết quả
    for step in (M, 15 * M):
        assert do_replay(stores, market, now, step=step).ok


def test_replay_detects_tampering(stores):
    cs, ast, rs, orch, bs = stores
    market, rs, now = live_run_clean(stores, seed=2)
    # 1) sự kiện giả trong nhật ký (không suy ra được từ dữ liệu)
    orch.record_event(Event(EventType.NEWS_PUBLISHED, "fake:x", "r0", occurred_at=now - M,
                            known_at=now - M, payload={"source": "fake"}), recorded_at=now)
    # 2) lệnh cấm sai giờ hết (như do code cũ / lỗi tính)
    bs.add(Block(BlockKind.RELEASE, ALL, "RELEASE_HIGH_RECEIVED", CPI_AT + 80 * S,
                 CPI_AT + 80 * S + 5 * M, "release:bls_schedule:CPI:2026-11:x", CPI_AT + 2 * M,
                 FL.POLICY_VERSION))
    rep = do_replay(stores, market, now, technical_check=False)
    assert not rep.ok
    assert [e.subject for e in rep.only_live] == ["fake:x"]
    assert len(rep.blocks_diff) == 1 and rep.blocks_diff[0][1] is None
    assert "KHÔNG ĐẠT" in RP.report_text(rep)


def test_replay_detects_missing_event_and_wrong_technical():
    stores = (InMemoryCandleStore(), InMemoryAnalystOutputStore(),
              load_calendars(PointInTimeStore()), OrchestratorStore(), BlockStore())
    market, rs, now = live_run_clean(stores, seed=3)
    cs, ast, rs, orch, bs = stores
    # Sự kiện có trong dữ liệu nhưng nhật ký thật thiếu → "chỉ có khi chạy lại"
    rs.append(news("n:late", now - 3 * M, now - 2 * M))
    rep = do_replay(stores, market, now, technical_check=False)
    assert [e.subject for e in rep.only_replay] == ["fed_rss_monetary:n:late"]
    # Kết quả kỹ thuật thật khác kết quả tính lại → phát hiện
    first = ast.computed_between(START - M, now)[0]
    orig = ast.computed_between
    ast.computed_between = lambda lo, hi: [(*first[:5], first[5][:-4] + "beef", first[6])] \
        + orig(lo, hi)[1:]
    rep = do_replay(stores, market, now)
    assert len(rep.technical_diff) == 1


def test_no_double_success_detected():
    orch = OrchestratorStore()
    from gold_trading.orchestrator.model import Attempt, Job, JobState, job_key_for
    t = datetime(2026, 12, 10, tzinfo=UTC)
    e = Event(EventType.NEWS_PUBLISHED, "x", "r0", occurred_at=t, known_at=t)
    orch.record_event(e, recorded_at=t)
    j = Job(job_key_for(e, "FAST_LANE", "v"), e.event_id, "FAST_LANE", "v", e.event_id, t)
    orch.create_job(j)
    orch.append_attempt(Attempt(j.job_key, JobState.SUCCEEDED, 1, t))
    assert orch.multi_success_jobs() == []
    orch.append_attempt(Attempt(j.job_key, JobState.SUCCEEDED, 2, t + S))
    assert orch.multi_success_jobs() == [j.job_key]


def test_empty_log_returns_none():
    assert RP.run(live=OrchestratorStore(), live_blocks=BlockStore(), candle_store=None,
                  record_store=None, analyst_store=None, market=None,
                  handler_factory=lambda b: None, now=START) is None


# ================================================== DEC-31: so từ mốc dựng bản sửa (--since)

def _legacy_expired(t):
    """Sự kiện hết hạn ghi bằng khóa cũ (``output_id[:64]``) — như nhật ký thật trước 04/12."""
    oid = "macro:macro-1.1.0:MT5:pf_8280d72c9c5de2190d17e511:XAUUSD:M15:2026-11-16T16:02:01"
    return Event(EventType.OUTPUT_EXPIRED, "macro:MT5:pf_8280d72c9c5de2190d17e511:XAUUSD:M15",
                 oid[:64], occurred_at=t, known_at=t,
                 payload={"analyst_id": "macro", "output_id": oid})


def test_replay_since_skips_legacy_part_but_still_checks_after(stores):
    cs, ast, rs, orch, bs = stores
    market, rs, now = live_run_clean(stores, seed=4)
    orch.record_event(_legacy_expired(START + 5 * M), recorded_at=START + 5 * M)
    full = do_replay(stores, market, now, technical_check=False)
    assert not full.ok and len(full.only_live) == 1        # phần cũ: khóa khác → không so được
    since = START + 10 * M                                 # trước CPI (START + 50 phút)
    rep = do_replay(stores, market, now, since=since)
    txt = RP.report_text(rep)
    assert rep.ok, txt
    assert rep.start == since and "Chỉ so phần sau" in txt
    assert rep.live_events["ACTUAL_RELEASED"] == 3 and rep.fast_lane_compared == 5
    assert rep.blocks_compared >= 2 and rep.technical_compared >= 1
    # sửa lén SAU mốc vẫn bị bắt
    orch.record_event(Event(EventType.NEWS_PUBLISHED, "fake:y", "r0", occurred_at=now - M,
                            known_at=now - M, payload={"source": "fake"}), recorded_at=now)
    rep = do_replay(stores, market, now, since=since, technical_check=False)
    assert [e.subject for e in rep.only_live] == ["fake:y"]


def test_replay_since_bounds():
    stores = (InMemoryCandleStore(), InMemoryAnalystOutputStore(),
              load_calendars(PointInTimeStore()), OrchestratorStore(), BlockStore())
    market, rs, now = live_run_clean(stores, seed=5)
    # mốc trước lần chạy đầu → so toàn bộ (như không có --since)
    rep = do_replay(stores, market, now, since=START - 10 * 24 * 60 * M, technical_check=False)
    assert rep.since is None and rep.ok
    with pytest.raises(ValueError):
        do_replay(stores, market, now, since=now + M, technical_check=False)


def test_parse_since_utc():
    assert RP._parse_since("2026-12-05T03:00") == datetime(2026, 12, 5, 3, 0, tzinfo=UTC)
    assert RP._parse_since("2026-12-05T10:00+07:00") == datetime(2026, 12, 5, 3, 0, tzinfo=UTC)


# ================================================== tiến độ ra stderr (04/12: lệnh chạy > 10 phút)

def test_progress_printed_and_report_unchanged(stores):
    market, rs, now = live_run_clean(stores, seed=6)
    quiet = do_replay(stores, market, now)
    lines: list[str] = []
    loud = do_replay(stores, market, now, say=lines.append)
    assert RP.report_text(loud) == RP.report_text(quiet) and loud.ok == quiet.ok
    assert lines[0].startswith(f"Chạy lại {loud.start:%d/%m/%Y %H:%M} → "
                               f"{loud.end:%d/%m/%Y %H:%M} UTC")
    n = RP.scan_steps(loud.start, loud.end, RP.STEP)
    assert f"{n} lần quét sự kiện" in lines[0]
    ev = [x for x in lines if x.startswith("1. Sự kiện:")]
    assert ev[-1].startswith(f"1. Sự kiện: {n}/{n} (100 %)") and "còn ~" not in ev[-1]
    assert 1 <= len(ev) <= RP.PROGRESS_PARTS + 1
    assert any(x.startswith("2. Làn nhanh: xong") for x in lines)
    te = [x for x in lines if x.startswith("3. Phân tích kỹ thuật:")]
    k = loud.technical_compared
    assert k >= 1 and te[-1].startswith(f"3. Phân tích kỹ thuật: {k}/{k} (100 %)")
    assert lines[-1].startswith("Xong sau")
    # không phần báo cáo nào lọt sang tiến độ
    assert not any("KẾT LUẬN" in x for x in lines)


def test_scan_steps_matches_replay_loop():
    t = START
    for minutes, step in ((0, 5), (1, 5), (5, 5), (6, 5), (61, 15), (100, 1)):
        n = RP.scan_steps(t, t + minutes * M, step * M)
        lines: list[str] = []
        RP.replay_events(candle_store=InMemoryCandleStore(), record_store=PointInTimeStore(),
                         analyst_store=InMemoryAnalystOutputStore(), start=t,
                         end=t + minutes * M, step=step * M, say=lines.append)
        assert lines[-1].startswith(f"1. Sự kiện: {n}/{n} (100 %)"), (minutes, step, lines)


def test_progress_throttle_and_eta():
    clock = {"t": 0.0}
    out: list[str] = []
    pg = RP.Progress(out.append, "X", 1000, clock=lambda: clock["t"])
    for i in range(1, 1001):
        clock["t"] = i * 0.5
        pg.update(i)
    assert len(out) == RP.PROGRESS_PARTS                  # mỗi 50 bước, bước cuối trùng mốc
    assert out[0] == "X: 50/1000 (5 %) — đã 0:25, còn ~7:55"
    assert out[-1] == "X: 1000/1000 (100 %) — đã 8:20"
    assert RP._mmss(3725) == "1:02:05"
    silent = RP.Progress(None, "X", 3)
    silent.update(3)                                     # không lỗi, không in


def test_main_progress_on_stderr_report_on_stdout(tmp_path, monkeypatch, capsys):
    repo = SqlRepository.from_url(f"sqlite:///{tmp_path / 'cli.db'}")
    repo.create_all()
    e = repo.engine
    stores = (SqlCandleStore(e), SqlAnalystOutputStore(e),
              load_calendars(SqlExternalRecordStore(e)), SqlOrchestratorStore(e), SqlBlockStore(e))
    market, rs, now = live_run_clean(stores, seed=7)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cli.db'}")
    monkeypatch.setenv("GT_DATA_SOURCE", "SAMPLE")
    monkeypatch.setattr(RP, "utcnow", lambda: now + RP.SETTLE)
    code = RP.main([])
    out, err = capsys.readouterr()
    rep = do_replay(stores, market, now)
    assert code == (0 if rep.ok else 1) == 0
    assert out == RP.report_text(rep) + "\n"            # stdout: đúng báo cáo, không thêm gì
    assert err.startswith("Chạy lại ") and "1. Sự kiện:" in err and "Xong sau" in err


def test_main_empty_log_still_exit_2(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'empty.db'}"
    SqlRepository.from_url(url).create_all()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("GT_DATA_SOURCE", raising=False)
    assert RP.main([]) == 2
    out, err = capsys.readouterr()
    assert out == "Nhật ký sự kiện trống — bộ điều phối chưa chạy lần nào.\n" and err == ""


@pytest.fixture(params=["memory", "sqlite"])
def out_store(request, tmp_path):
    if request.param == "memory":
        return InMemoryAnalystOutputStore()
    repo = SqlRepository.from_url(f"sqlite:///{tmp_path / 'late.db'}")
    repo.create_all()
    return SqlAnalystOutputStore(repo.engine)


def test_replay_ignores_outputs_not_yet_computed_born_expired_late(out_store):
    """Tình huống thật 08/12/2026 (Gate GĐ2): kết quả cùng ``as_of`` được tính lại lúc thị trường
    mở lại (23:00 UTC) khi **đã hết hạn** từ 21:17 — trễ hơn ``OVERLAP`` 15 phút nên lần quét thật
    không sinh ``OUTPUT_EXPIRED``. Replay trước đây đọc cả kết quả **chưa được tính** ở mốc 21:17
    (nhìn trước tương lai) → sinh thêm 2 sự kiện → KHÔNG ĐẠT. Replay phải trùng chạy thật."""
    from gold_trading.analysts.framework import GLOBAL_SCOPE
    from gold_trading.orchestrator import scanner

    from .test_analyst_framework import T0, good, toy
    o1 = toy(good(), T0)                                   # hết hạn T0 + 1h
    o2 = toy(good(), T0 + 70 * M)                          # chuỗi tiếp, hết hạn T0 + 2h10
    late = toy(good(), T0, version="toy-1.0.1")            # cùng as_of, tính lại khi đã hết hạn
    assert late.output_id != o1.output_id and late.expires_at == o1.expires_at
    writes = [(T0 + 5 * S, o1), (T0 + 70 * M, o2), (T0 + 140 * M, late)]

    live, done, t, end = OrchestratorStore(), set(), T0, T0 + 180 * M
    while t <= end:                                         # quét thật mỗi phút, ghi dần
        for at, o in writes:
            if at <= t and o.output_id not in done:
                out_store.append_scoped(o, GLOBAL_SCOPE, computed_at=at)
                done.add(o.output_id)
        scanner.scan(orch=live, candle_store=None, record_store=None,
                     analyst_store=out_store, now=t)
        t += M
    live_ids = sorted(e.event_version for e in live.events(until=end))
    assert live_ids == sorted(scanner.expired_version(o.output_id) for o in (o1, o2))

    mem = RP.replay_events(candle_store=None, record_store=None, analyst_store=out_store,
                           start=T0, end=end)
    assert sorted(e.event_version for e in mem.events(until=end)) == live_ids


def test_expired_unreplaced_skips_outputs_computed_after_hi(out_store):
    """Kết quả ``computed_at`` sau mốc quét chưa tồn tại ở mốc đó → không được coi là đã hết hạn
    (point-in-time). Chạy thật không đổi: mọi kết quả đã ghi đều có ``computed_at <= now``."""
    from gold_trading.analysts.framework import GLOBAL_SCOPE

    from .test_analyst_framework import T0, good, toy
    o = toy(good(), T0)                                    # hết hạn T0 + 1h
    out_store.append_scoped(o, GLOBAL_SCOPE, computed_at=T0 + 3 * 60 * M)
    assert out_store.expired_unreplaced(T0, T0 + 60 * M) == []         # chưa tính ở mốc này
    assert out_store.expired_unreplaced(T0, T0 + 3 * 60 * M - S) == []
    got = out_store.expired_unreplaced(T0, T0 + 3 * 60 * M)            # đã tính (computed = hi)
    assert [x.output_id for x in got] == [o.output_id]
