from datetime import datetime, timedelta, timezone

from pipeline.collectors.base import RawItem
from pipeline.steps import entities
from pipeline.steps.embed import cosine, embed
from pipeline.steps.extract import canonical_url, detect_language, extract, parse_time
from pipeline.steps.normalize import content_hash, norm_text

NOW = datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)
BODY = "وصلت قافلة مساعدات إلى مدينة الفاشر " * 10


def test_norm_text_spec_rules():
    assert norm_text("أَعْلَنَتْ الأمم المتحدة") == "اعلنت الامم المتحده"
    assert norm_text("مدينةٌ إلى ٢٠٢٦") == "مدينه الي 2026"
    assert norm_text("Khartoum NEWS") == "khartoum news"
    assert len(content_hash("x")) == 64


def test_canonical_url_strips_tracking():
    assert canonical_url("https://www.Site.com/a/?utm_source=x&id=3&fbclid=9#top") == "https://site.com/a?id=3"
    assert canonical_url("https://x.com/a", rel_canonical="https://x.com/b/") == "https://x.com/b"


def test_parse_time_formats():
    assert parse_time("2026-12-10T08:00:00Z") == datetime(2026, 12, 10, 8, tzinfo=timezone.utc)
    assert parse_time("Thu, 10 Dec 2026 08:00:00 GMT") == datetime(2026, 12, 10, 8, tzinfo=timezone.utc)
    assert parse_time("١٠ ديسمبر ٢٠٢٦ - ١٠:٣٠") == datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc)   # Khartoum UTC+2
    assert parse_time("not a date") is None


def test_detect_language():
    assert detect_language("الخرطوم اليوم") == "ar" and detect_language("Khartoum today") == "en"


def test_extract_rules():
    item = RawItem(source_id=1, url="https://a.sd/x?utm_medium=y", title="قافلة", body=BODY, published_at=NOW - timedelta(hours=2))
    row = extract(item, NOW, fetch_pages=False)
    assert row and row["canonical_url"] == "https://a.sd/x" and row["raw"]["time_missing"] is False
    assert extract(RawItem(1, "https://a.sd/s", "t", "قصير"), NOW, fetch_pages=False) is None              # < 200 chars
    assert extract(RawItem(1, "https://a.sd/o", "t", BODY, NOW - timedelta(hours=40)), NOW, False) is None  # > 36 h
    missing = extract(RawItem(1, "https://a.sd/m", "t", BODY, None), NOW, False)
    assert missing and missing["raw"]["time_missing"] is True and missing["published_at"] is None


def test_entities_and_ambiguous_words():
    assert {"place:el_fasher", "actor:rsf"} <= entities.tag("هجوم لقوات الدعم السريع على الفاشر")
    assert entities.tag("Rapid Support Forces attacked El Fasher") >= {"place:el_fasher", "actor:rsf"}
    assert entities.tag("مفاوضات طويلة في قناة الجزيرة") == set()
    assert "place:el_fasher" in entities.tag("وبالفاشر")                  # proclitic handling


def test_hash_embedding_properties():
    a, b, c = embed(["قافلة مساعدات تصل الفاشر", "قافلة مساعدات أممية تصل إلى الفاشر", "ارتفاع أسعار الوقود"], "hash")
    assert len(a) == 768 and abs(cosine(a, a) - 1) < 1e-9
    assert cosine(a, b) > cosine(a, c)
