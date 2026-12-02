"""KN-17 / DEC-30: cảnh báo Telegram (container ``canh-bao``): chỉ đọc, chống lặp."""

import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from gold_trading.market.hours import MarketCalendar
from gold_trading.ops import canh_bao as cb
from gold_trading.storage.repository import SqlRepository
from gold_trading.storage.schema import candles, price_feeds, quote_seconds

CAL = MarketCalendar()          # lịch tham chiếu (có bảng ngày lễ)
VN = ZoneInfo("Asia/Ho_Chi_Minh")
TEN = timedelta(minutes=10)
TOKEN = "123456789:AAEXAMPLEexampleEXAMPLEexample_12345"
# Thứ Ba 01/12/2026 03:00 UTC = thứ Hai 22:00 New York (EST) → thị trường mở
OPEN = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
# Nghỉ hằng ngày 17:00–18:00 NY = 22:00–23:00 UTC (EST)
BREAK_START = datetime(2026, 12, 1, 22, 0, tzinfo=UTC)
SAT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
SUN_REOPEN = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)   # Chủ nhật 18:00 NY


def m(n: float) -> timedelta:
    return timedelta(minutes=n)


# --- giá sống ngừng ---------------------------------------------------------

def test_quotes_stale_threshold_in_open_market():
    assert not cb.quotes_stale(CAL, OPEN, OPEN - m(9), TEN)
    assert cb.quotes_stale(CAL, OPEN, OPEN - m(10), TEN)
    assert cb.quotes_stale(CAL, OPEN, None, TEN)          # chưa từng có giá → sự cố


def test_quotes_not_stale_on_weekend_or_daily_break():
    assert not cb.quotes_stale(CAL, SAT, SAT - timedelta(hours=20), TEN)
    assert not cb.quotes_stale(CAL, BREAK_START + m(30), BREAK_START - m(1), TEN)


def test_quotes_after_reopen_need_full_window_open():
    last_fri = SUN_REOPEN - timedelta(days=2)
    assert not cb.quotes_stale(CAL, SUN_REOPEN + m(5), last_fri, TEN)   # mới mở 5 phút
    assert not cb.quotes_stale(CAL, SUN_REOPEN + m(9), last_fri, TEN)
    assert cb.quotes_stale(CAL, SUN_REOPEN + m(10), last_fri, TEN)
    # vừa qua giờ nghỉ hằng ngày
    assert not cb.quotes_stale(CAL, BREAK_START + m(65), BREAK_START - m(1), TEN)
    assert cb.quotes_stale(CAL, BREAK_START + m(70), BREAK_START - m(1), TEN)


# --- nến M15 thiếu ----------------------------------------------------------

def test_expected_m15_close_and_stale():
    now = OPEN + m(12)                      # 03:12 → nến 02:45–03:00 đóng trước 12 phút
    assert cb.expected_m15_close(CAL, now, TEN) == OPEN
    assert not cb.candles_stale(CAL, now, OPEN, TEN)
    assert cb.candles_stale(CAL, now, OPEN - m(15), TEN)
    assert cb.candles_stale(CAL, now, None, TEN)
    # 03:09: nến 03:00 mới đóng 9 phút → chưa đòi, chỉ đòi tới 02:45
    assert cb.expected_m15_close(CAL, OPEN + m(9), TEN) == OPEN - m(15)
    assert not cb.candles_stale(CAL, OPEN + m(9), OPEN - m(15), TEN)


def test_candles_not_required_across_break_and_weekend():
    # trong giờ nghỉ: nến cuối hợp lệ là nến đóng 22:00
    assert cb.expected_m15_close(CAL, BREAK_START + m(30), TEN) == BREAK_START
    assert not cb.candles_stale(CAL, BREAK_START + m(55), BREAK_START, TEN)
    # thứ Bảy: nến cuối là nến đóng 22:00 UTC thứ Sáu 04/12
    fri_close = datetime(2026, 12, 4, 22, 0, tzinfo=UTC)
    assert cb.expected_m15_close(CAL, SAT, TEN) == fri_close
    assert not cb.candles_stale(CAL, SAT, fri_close, TEN)
    assert cb.candles_stale(CAL, SAT, fri_close - m(15), TEN)   # thiếu nến cuối tuần → báo


# --- chống báo lặp ----------------------------------------------------------

def P(key="x", text="sự cố x", immediate=False):
    return cb.Problem(key, text, immediate)


def test_monitor_alerts_once_after_threshold_then_recovers_once():
    mon = cb.Monitor(TEN)
    assert mon.step(OPEN, [P()]) == ([], [], [])
    assert mon.step(OPEN + m(9), [P()])[0] == []
    new, rec, _ = mon.step(OPEN + m(10), [P()])
    assert new == ["x"] and rec == []
    mon.mark_alerted(new)
    assert mon.step(OPEN + m(30), [P()]) == ([], [], [])        # không báo lặp
    new, rec, _ = mon.step(OPEN + m(40), [])
    assert new == [] and rec == ["x"]
    text = cb.recovered_text(mon, rec, OPEN + m(40), VN)
    assert "ĐÃ CHẠY LẠI" in text and "40 phút" in text
    mon.forget(rec)
    assert mon.step(OPEN + m(41), []) == ([], [], [])


def test_monitor_short_blip_is_silent():
    mon = cb.Monitor(TEN)
    mon.step(OPEN, [P()])
    new, rec, silent = mon.step(OPEN + m(5), [])
    assert new == [] and rec == [] and silent == ["x"] and mon.tracks == {}


def test_monitor_immediate_and_retry_when_send_failed():
    mon = cb.Monitor(TEN)
    assert mon.step(OPEN, [P("saoluu", immediate=True)])[0] == ["saoluu"]
    # không mark_alerted (gửi lỗi) → lần sau báo lại
    assert mon.step(OPEN + m(1), [P("saoluu", immediate=True)])[0] == ["saoluu"]


def test_alert_text_long_duration():
    mon = cb.Monitor(TEN)
    mon.step(OPEN, [P(text="Backend không phản hồi")])
    t = cb.alert_text(mon, ["x"], OPEN + m(75), VN)
    assert t.startswith("[Gold Trading] ⚠️ SỰ CỐ — 11:15 01/12") and "1 giờ 15 phút" in t


# --- sao lưu ---------------------------------------------------------------

def _status(tmp_path, **kw):
    raw = {"finished_at": "2026-12-01T00:00:00Z", "interval_hours": 24, "result": "OK"} | kw
    (tmp_path / "status.json").write_text(json.dumps(raw), encoding="utf-8")


def test_backup_problem_states(tmp_path):
    now = datetime(2026, 12, 1, 12, tzinfo=UTC)
    assert cb.backup_problem(None, now) is None                      # tắt
    assert cb.backup_problem(str(tmp_path), now).text.endswith("không đọc được trạng thái sao lưu")
    _status(tmp_path)
    assert cb.backup_problem(str(tmp_path), now) is None
    assert "quá hạn" in cb.backup_problem(str(tmp_path), now + timedelta(hours=27)).text
    _status(tmp_path, result="ERROR")
    p = cb.backup_problem(str(tmp_path), now)
    assert p.immediate and "báo lỗi" in p.text


# --- tin sáng --------------------------------------------------------------

def test_summary_due_window_in_vietnam_time():
    at = time(7, 30)
    d = datetime(2026, 12, 2, 0, 30, tzinfo=UTC)            # 07:30 VN
    assert not cb.summary_due(d - m(1), at, VN, None)
    assert cb.summary_due(d, at, VN, None)
    assert cb.summary_due(d + m(119), at, VN, None)          # máy vừa bật lúc 09:29 vẫn gửi
    assert not cb.summary_due(d + m(120), at, VN, None)
    assert not cb.summary_due(d, at, VN, date(2026, 12, 2))  # đã gửi hôm nay


# --- cấu hình --------------------------------------------------------------

@pytest.mark.parametrize("env,why", [
    ({}, "chưa đặt"),
    ({"GT_TELEGRAM_BOT_TOKEN": "abc", "GT_TELEGRAM_CHAT_ID": "1"}, "sai dạng"),
    ({"GT_TELEGRAM_BOT_TOKEN": TOKEN, "GT_TELEGRAM_CHAT_ID": "@kenh"}, "CHAT_ID sai"),
    ({"GT_TELEGRAM_BOT_TOKEN": TOKEN, "GT_TELEGRAM_CHAT_ID": "1",
      "GT_ALERT_AFTER_MINUTES": "0"}, "2–120"),
    ({"GT_TELEGRAM_BOT_TOKEN": TOKEN, "GT_TELEGRAM_CHAT_ID": "1",
      "GT_ALERT_DAILY_AT": "7h30"}, "cấu hình cảnh báo sai"),
])
def test_config_rejects_missing_or_bad(env, why):
    cfg, reason = cb.config_from_env(env)
    assert cfg is None and why in reason and TOKEN not in reason


def test_config_defaults():
    cfg, why = cb.config_from_env({"GT_TELEGRAM_BOT_TOKEN": TOKEN,
                                   "GT_TELEGRAM_CHAT_ID": "-100123"})
    assert why is None and cfg.after == TEN and cfg.daily_at == time(7, 30)
    assert cfg.tz.key == "Asia/Ho_Chi_Minh" and cfg.backend_url.endswith("/api/health")


# --- đọc DB (SQLite) -------------------------------------------------------

def _db(tmp_path):
    repo = SqlRepository.from_url(f"sqlite:///{tmp_path / 'a.db'}")
    repo.create_all()
    return repo.engine


def _feed(c, fid, last_q=None, last_close=None):
    c.execute(price_feeds.insert().values(feed_id=fid, mt5_server="Demo-Server",
                                          broker_symbol="XAUUSD",
                                          created_at=OPEN - timedelta(days=30)))
    if last_q is not None:
        c.execute(quote_seconds.insert().values(
            feed_id=fid, t=last_q, bid=2000.0, ask=2000.2, bid_low=2000.0, ask_high=2000.2,
            spread_points=20, spread_max_points=20, ticks=1, flags={},
            ingested_at=last_q, available_at=last_q))
    if last_close is not None:
        c.execute(candles.insert().values(
            symbol="XAUUSD", timeframe="M15", source="MT5", feed_id=fid,
            open_time=last_close - m(15), revision=1, close_time=last_close, open=1, high=1,
            low=1, close=1, tick_volume=1, ingested_at=last_close, available_at=last_close,
            flags={}))


def test_read_feeds_skips_inactive_and_normalises_tz(tmp_path):
    eng = _db(tmp_path)
    with eng.begin() as c:
        _feed(c, "live", OPEN - m(1), OPEN)
        _feed(c, "old", OPEN - timedelta(days=8), OPEN - timedelta(days=8))
        _feed(c, "never")
    feeds = cb.read_feeds(eng, OPEN + m(1))
    assert [f.feed_id for f in feeds] == ["live"]
    f = feeds[0]
    assert f.last_quote == OPEN - m(1) and f.last_m15_close == OPEN and f.last_quote.tzinfo
    assert f.label == "XAUUSD @ Demo-Server"


# --- vòng kiểm đầy đủ: backend chết, Telegram, không lộ token ---------------

class Fake:
    def __init__(self):
        self.health = 200
        self.tg_ok = True
        self.sent: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/health":
            return httpx.Response(self.health, json={})
        assert req.url.host == "api.telegram.org" and req.url.path.endswith("/sendMessage")
        if not self.tg_ok:
            return httpx.Response(502)
        body = json.loads(req.content)
        assert body["chat_id"] == "1"
        self.sent.append(body["text"])
        return httpx.Response(200, json={"ok": True})


def _runner(tmp_path, fake, now_box):
    eng = _db(tmp_path)
    with eng.begin() as c:
        _feed(c, "live", OPEN - m(1), OPEN - m(15))
    _status(tmp_path, finished_at="2026-11-30T23:00:00Z")
    cfg, _ = cb.config_from_env({"GT_TELEGRAM_BOT_TOKEN": TOKEN, "GT_TELEGRAM_CHAT_ID": "1",
                                 "GT_BACKUP_DIR": str(tmp_path)})
    client = httpx.Client(transport=httpx.MockTransport(fake.handler))
    return cb.Runner(cfg, CAL, eng, client, cb.Telegram(TOKEN, "1", client),
                     clock=lambda: now_box[0]), eng


def test_runner_backend_down_alert_once_and_recover(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    fake, now = Fake(), [OPEN + m(1)]
    r, eng = _runner(tmp_path, fake, now)
    r.tick()
    assert fake.sent == []                                  # mọi thứ ổn, chưa tới giờ tin sáng
    fake.health = 503
    r.tick()
    now[0] += m(5)
    r.tick()
    assert fake.sent == []                                  # mới 5 phút
    fake.tg_ok = False
    now[0] += m(5)
    r.tick()                                                # tới ngưỡng nhưng Telegram lỗi
    assert fake.sent == [] and "Telegram trả 502" in caplog.text
    fake.tg_ok = True
    now[0] += m(1)
    with eng.begin() as c:                                  # giá vẫn chạy để chỉ backend lỗi
        c.execute(quote_seconds.insert().values(
            feed_id="live", t=now[0], bid=1.0, ask=1.0, bid_low=1.0, ask_high=1.0,
            spread_points=0, spread_max_points=0, ticks=1, flags={},
            ingested_at=now[0], available_at=now[0]))
        c.execute(candles.insert().values(
            symbol="XAUUSD", timeframe="M15", source="MT5", feed_id="live",
            open_time=OPEN, revision=1, close_time=OPEN + m(15), open=1, high=1, low=1, close=1,
            tick_volume=1, ingested_at=now[0], available_at=now[0], flags={}))
    r.tick()
    assert len(fake.sent) == 1 and "Backend không phản hồi" in fake.sent[0]
    now[0] += m(1)
    r.tick()
    assert len(fake.sent) == 1                              # không lặp
    fake.health = 200
    now[0] += m(1)
    r.tick()
    assert len(fake.sent) == 2 and "ĐÃ CHẠY LẠI" in fake.sent[1]
    assert TOKEN not in caplog.text


def test_runner_feed_stale_and_daily_summary(tmp_path):
    # giá cuối 02:59, nến cuối đóng 02:45 (thiếu nến đóng 03:00)
    fake, now = Fake(), [OPEN + m(8)]                       # 03:08: giá mới ngừng 9 phút
    r, _ = _runner(tmp_path, fake, now)
    r.tick()
    assert fake.sent == []
    now[0] = OPEN + m(9)                                    # 03:09: đủ 10 phút → báo giá ngay
    r.tick()
    assert len(fake.sent) == 1 and "Giá sống" in fake.sent[0] and "Nến" not in fake.sent[0]
    now[0] = OPEN + m(10)                                   # 03:10: nến 03:00 trễ 10 phút
    r.tick()
    assert len(fake.sent) == 2
    assert "Giá sống XAUUSD @ Demo-Server ngừng từ 09:59 01/12" in fake.sent[0]
    assert "Nến M15 XAUUSD @ Demo-Server thiếu: nến cuối đóng lúc 09:45 01/12" in fake.sent[1]
    # tin sáng 07:30 VN = 00:30 UTC hôm sau; chỉ một lần trong ngày
    now[0] = datetime(2026, 12, 2, 0, 31, tzinfo=UTC)
    r.tick()
    r.tick()
    morning = [t for t in fake.sent if "Hệ thống vẫn chạy" in t]
    assert len(morning) == 1 and "Đang có sự cố" in morning[0]
    assert "Sáng mai không thấy tin này" in morning[0]


def test_db_unreadable_is_a_problem(tmp_path):
    cfg, _ = cb.config_from_env({"GT_TELEGRAM_BOT_TOKEN": TOKEN, "GT_TELEGRAM_CHAT_ID": "1"})
    eng = SqlRepository.from_url(f"sqlite:///{tmp_path / 'empty.db'}").engine   # chưa có bảng
    client = httpx.Client(transport=httpx.MockTransport(Fake().handler))
    problems, feeds = cb.collect(cfg, CAL, eng, client, OPEN)
    assert [p.key for p in problems] == ["db"] and feeds == []
