"""Cảnh báo ra ngoài qua Telegram (KN-17, làm sớm từ OPS-09 — DEC-30).

Chạy thành **container riêng** (``canh-bao``, cùng image backend) để vẫn báo được khi backend chết.
Chỉ ĐỌC: gọi ``/api/health`` của backend, đọc DB (giá sống, nến M15) và ``status.json`` của sao lưu.
Không bao giờ đặt lệnh, không đổi trạng thái hệ thống.

Kiểm (người dùng chốt 2026-12-02):

- ``backend``: ``/api/health`` không trả 200 liên tục ≥ ``GT_ALERT_AFTER_MINUTES`` (mặc định 10).
- ``db``: chính container này không đọc được DB liên tục ≥ 10 phút.
- ``gia:<nguồn>``: giá sống của một nguồn giá ngừng ≥ 10 phút **trong khi lịch nói thị trường mở
  suốt 10 phút đó** (cuối tuần / giờ nghỉ / ngày lễ không báo).
- ``nen:<nguồn>``: nến M15 đã đóng mới nhất mà lịch nói "lẽ ra phải có" (đóng trước ≥ 10 phút)
  chưa có trong DB.
- ``saoluu``: sao lưu báo lỗi / quá hạn / không có ``status.json`` → báo ngay (không chờ 10 phút).
- Hết sự cố → báo "đã chạy lại" kèm thời gian gián đoạn.
- 07:30 giờ VN mỗi ngày (cả thứ Bảy, Chủ nhật): tin "hệ thống vẫn sống". **Sáng không thấy tin**
  = máy tắt / mất điện / mất mạng — trường hợp duy nhất container này không tự báo được.

Mặc định an toàn: không đọc được thì coi là **lỗi** (báo), không coi là ổn. Thiếu / sai token
→ không gửi gì, ghi log và chờ (không làm hỏng các dịch vụ khác). Không ghi token ra log.
"""

from __future__ import annotations

import logging
import os
import re
import time as _time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from gold_trading.market.hours import MarketCalendar
from gold_trading.ops.storage_health import backup_info
from gold_trading.storage.schema import candles, price_feeds, quote_seconds

log = logging.getLogger("gold_trading.canh_bao")

BAR = timedelta(minutes=15)
ACTIVE_FEED_WINDOW = timedelta(days=7)    # nguồn giá không có giá 7 ngày = bỏ, không theo dõi
LOOKBACK_BARS = 4 * 24 * 5                # tìm nến "lẽ ra phải có" lùi tối đa 5 ngày
SUMMARY_WINDOW = timedelta(hours=2)       # 07:30–09:30: lỡ giờ (máy vừa bật) vẫn gửi tin sáng
TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
CHAT_RE = re.compile(r"^-?\d{1,20}$")
PREFIX = "[Gold Trading]"


def _utc(t: datetime | None) -> datetime | None:
    """SQLite trả datetime không múi giờ → coi là UTC (DB luôn lưu UTC)."""
    if t is None:
        return None
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def _floor_bar(t: datetime) -> datetime:
    t = t.astimezone(UTC)
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


# ---------------------------------------------------------------------------
# Quan sát (đọc) → danh sách sự cố đang có
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    key: str          # khóa ổn định của sự cố (vd. "gia:abc")
    text: str         # mô tả ngắn, tiếng Việt, không chứa bí mật
    immediate: bool = False   # True = báo ngay, không chờ ngưỡng


@dataclass(frozen=True)
class FeedState:
    feed_id: str
    label: str
    last_quote: datetime | None
    last_m15_close: datetime | None


def quotes_stale(cal: MarketCalendar, now: datetime, last: datetime | None,
                 after: timedelta) -> bool:
    """Giá ngừng ≥ ``after`` **và** lịch nói mở cửa suốt ``after`` vừa qua (mỗi phút đều mở)."""
    if last is not None and now - last < after:
        return False
    steps = max(1, int(after / timedelta(minutes=1)))
    return all(cal.is_open(now - timedelta(minutes=i)) for i in range(steps + 1))


def expected_m15_close(cal: MarketCalendar, now: datetime, after: timedelta) -> datetime | None:
    """close_time của nến M15 mới nhất lẽ ra phải có, đã đóng trước ``now`` ít nhất ``after``."""
    close = _floor_bar(now - after)
    for _ in range(LOOKBACK_BARS):
        if cal.bar_in_session(close - BAR, close):
            return close
        close -= BAR
    return None


def candles_stale(cal: MarketCalendar, now: datetime, last_close: datetime | None,
                  after: timedelta) -> bool:
    exp = expected_m15_close(cal, now, after)
    if exp is None:
        return False
    return last_close is None or last_close < exp


def _vn(t: datetime | None, tz: ZoneInfo) -> str:
    return "chưa từng có" if t is None else t.astimezone(tz).strftime("%H:%M %d/%m")


def feed_problems(cal: MarketCalendar, now: datetime, feeds: Iterable[FeedState],
                  after: timedelta, tz: ZoneInfo) -> list[Problem]:
    """Ngưỡng ``after`` đã nằm trong điều kiện → ``immediate`` (không chờ thêm lần nữa)."""
    out: list[Problem] = []
    for f in feeds:
        if quotes_stale(cal, now, f.last_quote, after):
            out.append(Problem(f"gia:{f.feed_id}",
                               f"Giá sống {f.label} ngừng từ {_vn(f.last_quote, tz)} "
                               f"(Gateway / MT5 không gửi giá trong giờ thị trường mở)",
                               immediate=True))
        if candles_stale(cal, now, f.last_m15_close, after):
            out.append(Problem(f"nen:{f.feed_id}",
                               f"Nến M15 {f.label} thiếu: nến cuối đóng lúc "
                               f"{_vn(f.last_m15_close, tz)}", immediate=True))
    return out


def backup_problem(backup_dir: str | None, now: datetime) -> Problem | None:
    b = backup_info(backup_dir, now)
    if b.state in ("OK", "DISABLED"):
        return None
    why = {"FAILED": "lần sao lưu gần nhất báo lỗi", "STALE": "quá hạn, không có bản mới",
           "MISSING": "không đọc được trạng thái sao lưu"}[b.state]
    return Problem("saoluu", f"Sao lưu: {why}", immediate=True)


# ---------------------------------------------------------------------------
# Trạng thái báo (chống báo lặp) — thuần, không I/O, để test
# ---------------------------------------------------------------------------


@dataclass
class _Track:
    since: datetime
    text: str
    immediate: bool
    alerted: bool = False


@dataclass
class Monitor:
    after: timedelta
    tracks: dict[str, _Track] = field(default_factory=dict)

    def step(self, now: datetime,
             problems: Iterable[Problem]) -> tuple[list[str], list[str], list[str]]:
        """Cập nhật trạng thái. Trả (khóa cần báo mới, khóa đã hồi phục cần báo, khóa vừa hết
        mà chưa từng báo). Chỉ đánh dấu "đã báo" khi gọi ``mark_alerted`` (gửi được)."""
        seen = {p.key: p for p in problems}
        for k, p in seen.items():
            t = self.tracks.get(k)
            if t is None:
                self.tracks[k] = _Track(now, p.text, p.immediate)
            else:
                t.text = p.text
        new = [k for k, t in self.tracks.items()
               if k in seen and not t.alerted and (t.immediate or now - t.since >= self.after)]
        recovered = [k for k, t in self.tracks.items() if k not in seen and t.alerted]
        silent = [k for k, t in self.tracks.items() if k not in seen and not t.alerted]
        for k in silent:
            del self.tracks[k]
        return new, recovered, silent

    def mark_alerted(self, keys: Iterable[str]) -> None:
        for k in keys:
            self.tracks[k].alerted = True

    def forget(self, keys: Iterable[str]) -> None:
        for k in keys:
            self.tracks.pop(k, None)


def _dur(d: timedelta) -> str:
    m = int(d.total_seconds() // 60)
    return f"{m // 60} giờ {m % 60} phút" if m >= 60 else f"{m} phút"


def alert_text(mon: Monitor, keys: list[str], now: datetime, tz: ZoneInfo) -> str:
    lines = [f"{PREFIX} ⚠️ SỰ CỐ — {now.astimezone(tz):%H:%M %d/%m}"]
    for k in sorted(keys):
        t = mon.tracks[k]
        lines.append(f"• {t.text} (đã {_dur(now - t.since)})")
    return "\n".join(lines)


def recovered_text(mon: Monitor, keys: list[str], now: datetime, tz: ZoneInfo) -> str:
    lines = [f"{PREFIX} ✅ ĐÃ CHẠY LẠI — {now.astimezone(tz):%H:%M %d/%m}"]
    for k in sorted(keys):
        t = mon.tracks[k]
        lines.append(f"• {t.text} — gián đoạn khoảng {_dur(now - t.since)}")
    return "\n".join(lines)


def summary_text(now: datetime, tz: ZoneInfo, problems: list[Problem], feeds: list[FeedState],
                 cal: MarketCalendar) -> str:
    state = "mở cửa" if cal.is_open(now) else "đóng cửa / nghỉ"
    lines = [f"{PREFIX} Hệ thống vẫn chạy — {now.astimezone(tz):%H:%M %d/%m}",
             f"Thị trường đang {state}."]
    for f in feeds:
        lines.append(f"• {f.label}: giá cuối {_vn(f.last_quote, tz)}, "
                     f"nến M15 cuối {_vn(f.last_m15_close, tz)}")
    if not feeds:
        lines.append("• Chưa có nguồn giá MT5 nào gửi giá trong 7 ngày.")
    if problems:
        lines.append("Đang có sự cố:")
        lines += [f"• {p.text}" for p in problems]
    else:
        lines.append("Không có sự cố.")
    lines.append("Sáng mai không thấy tin này = máy tắt / mất điện / mất mạng.")
    return "\n".join(lines)


def summary_due(now: datetime, at: time, tz: ZoneInfo, last_sent_date) -> bool:
    local = now.astimezone(tz)
    start = datetime.combine(local.date(), at, tzinfo=tz)
    return last_sent_date != local.date() and start <= local < start + SUMMARY_WINDOW


# ---------------------------------------------------------------------------
# Đọc thật (DB, backend, Telegram)
# ---------------------------------------------------------------------------


def read_feeds(engine: Engine, now: datetime) -> list[FeedState]:
    """Nguồn giá MT5 có giá trong 7 ngày gần đây, kèm giây giá cuối + close_time M15 cuối."""
    out: list[FeedState] = []
    with engine.connect() as c:
        for fid, server, sym in c.execute(
                select(price_feeds.c.feed_id, price_feeds.c.mt5_server,
                       price_feeds.c.broker_symbol)).all():
            last_q = _utc(c.execute(select(func.max(quote_seconds.c.t))
                                    .where(quote_seconds.c.feed_id == fid)).scalar())
            if last_q is None or now - last_q > ACTIVE_FEED_WINDOW:
                continue
            last_c = _utc(c.execute(
                select(func.max(candles.c.close_time))
                .where(candles.c.feed_id == fid, candles.c.timeframe == "M15",
                       candles.c.source == "MT5")).scalar())
            out.append(FeedState(fid, f"{sym} @ {server}", last_q, last_c))
    return out


def backend_ok(url: str, client: httpx.Client) -> bool:
    try:
        return client.get(url, timeout=5).status_code == 200
    except httpx.HTTPError:
        return False


@dataclass(frozen=True)
class Telegram:
    token: str
    chat_id: str
    client: httpx.Client

    def __post_init__(self) -> None:
        # httpx ghi URL (có token) ở mức INFO → luôn hạ xuống WARNING khi có Telegram
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)

    def send(self, text: str) -> bool:
        try:
            r = self.client.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                                 json={"chat_id": self.chat_id, "text": text[:4000],
                                       "disable_web_page_preview": True}, timeout=15)
        except httpx.HTTPError as e:
            log.warning("Gửi Telegram lỗi mạng: %s", type(e).__name__)
            return False
        if r.status_code != 200:
            log.warning("Telegram trả %s (kiểm token / chat id)", r.status_code)
            return False
        return True


@dataclass(frozen=True)
class Config:
    token: str
    chat_id: str
    after: timedelta
    daily_at: time
    tz: ZoneInfo
    backend_url: str
    backup_dir: str | None
    interval_s: float


def config_from_env(env: dict[str, str] | None = None) -> tuple[Config | None, str | None]:
    """(cấu hình, lý do tắt). Sai / thiếu → (None, lý do) — không đoán."""
    e = os.environ if env is None else env
    token = e.get("GT_TELEGRAM_BOT_TOKEN", "").strip()
    chat = e.get("GT_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        return None, "chưa đặt GT_TELEGRAM_BOT_TOKEN / GT_TELEGRAM_CHAT_ID trong .env"
    if not TOKEN_RE.match(token):
        return None, "GT_TELEGRAM_BOT_TOKEN sai dạng (dạng đúng: <số>:<chuỗi> từ BotFather)"
    if not CHAT_RE.match(chat):
        return None, "GT_TELEGRAM_CHAT_ID sai dạng (phải là số, có thể có dấu -)"
    try:
        minutes = int(e.get("GT_ALERT_AFTER_MINUTES", "10"))
        hh, mm = (int(x) for x in e.get("GT_ALERT_DAILY_AT", "07:30").split(":"))
        daily = time(hh, mm)
        tz = ZoneInfo(e.get("GT_ALERT_TZ", "Asia/Ho_Chi_Minh"))
    except (ValueError, KeyError) as ex:
        return None, f"cấu hình cảnh báo sai: {type(ex).__name__}"
    if not 2 <= minutes <= 120:
        return None, "GT_ALERT_AFTER_MINUTES phải trong 2–120"
    return Config(token, chat, timedelta(minutes=minutes), daily, tz,
                  e.get("GT_ALERT_BACKEND_URL", "http://backend:8000/api/health"),
                  e.get("GT_BACKUP_DIR") or None, 60.0), None


def collect(cfg: Config, cal: MarketCalendar, engine: Engine, client: httpx.Client,
            now: datetime) -> tuple[list[Problem], list[FeedState]]:
    problems: list[Problem] = []
    feeds: list[FeedState] = []
    if not backend_ok(cfg.backend_url, client):
        problems.append(Problem("backend", "Backend không phản hồi (/api/health)"))
    try:
        feeds = read_feeds(engine, now)
    except Exception as ex:  # noqa: BLE001 — không đọc được DB = sự cố, không coi là ổn
        log.warning("Không đọc được DB: %s", type(ex).__name__)
        problems.append(Problem("db", "Không đọc được database"))
    else:
        problems += feed_problems(cal, now, feeds, cfg.after, cfg.tz)
    bp = backup_problem(cfg.backup_dir, now)
    if bp:
        problems.append(bp)
    return problems, feeds


@dataclass
class Runner:
    cfg: Config
    cal: MarketCalendar
    engine: Engine
    client: httpx.Client
    tg: Telegram
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    mon: Monitor = field(init=False)
    last_summary: object = None

    def __post_init__(self) -> None:
        self.mon = Monitor(self.cfg.after)

    def tick(self) -> None:
        now = self.clock()
        problems, feeds = collect(self.cfg, self.cal, self.engine, self.client, now)
        new, recovered, _ = self.mon.step(now, problems)
        if recovered and self.tg.send(recovered_text(self.mon, recovered, now, self.cfg.tz)):
            self.mon.forget(recovered)
        if new and self.tg.send(alert_text(self.mon, new, now, self.cfg.tz)):
            self.mon.mark_alerted(new)
        if summary_due(now, self.cfg.daily_at, self.cfg.tz, self.last_summary) and self.tg.send(
                summary_text(now, self.cfg.tz, problems, feeds, self.cal)):
            self.last_summary = now.astimezone(self.cfg.tz).date()


def main() -> int:  # pragma: no cover — vòng lặp container; logic đã test qua Runner.tick
    from gold_trading.api.app import calendar_from_env
    from gold_trading.contracts.candle import DataSource
    from gold_trading.ops.logging import configure_logging, register_secret
    from gold_trading.storage.repository import SqlRepository

    configure_logging()
    logging.getLogger("httpx").setLevel(logging.WARNING)   # URL có token — không ghi ra log
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    cfg, why = config_from_env()
    if cfg is None:
        log.warning("Cảnh báo Telegram TẮT: %s", why)
        while True:
            _time.sleep(3600)
    register_secret(cfg.token)
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        log.error("Thiếu DATABASE_URL")
        return 1
    try:
        source: DataSource | None = DataSource(os.environ.get("GT_DATA_SOURCE", "MT5"))
    except ValueError:
        source = None                                   # NONE / lạ → lịch tham chiếu
    cal = calendar_from_env(source)
    engine = SqlRepository.from_url(url).engine
    client = httpx.Client()
    tg = Telegram(cfg.token, cfg.chat_id, client)
    runner = Runner(cfg, cal, engine, client, tg)
    tg.send(f"{PREFIX} Dịch vụ cảnh báo đã khởi động "
            f"(báo sau {int(cfg.after.total_seconds() // 60)} phút, tin sáng "
            f"{cfg.daily_at:%H:%M}).")
    log.info("Cảnh báo Telegram BẬT")
    while True:
        try:
            runner.tick()
        except Exception:  # noqa: BLE001 — vòng lặp không được chết
            log.exception("Lỗi vòng kiểm cảnh báo")
        _time.sleep(cfg.interval_s)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
