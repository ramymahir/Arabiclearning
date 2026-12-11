"""CLI:  python -m sna {news|sports|all|check-sources} [options]"""
from __future__ import annotations

import argparse
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from .collect import Registry, fetch_source
from .llm import Editor
from .pipeline import RunContext, load_scoring

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="sna", description="Sudan daily news + football digest agents")
    p.add_argument("command", choices=["news", "sports", "all", "check-sources"])
    p.add_argument("--sources", default=str(ROOT / "config" / "sources.yaml"))
    p.add_argument("--scoring", default=str(ROOT / "config" / "scoring.yaml"))
    p.add_argument("--out", default=str(ROOT / "output"))
    p.add_argument("--hours", type=int, default=24, help="look-back window")
    p.add_argument("--now", help="ISO timestamp to treat as 'now' (replays / tests)")
    p.add_argument("--no-llm", action="store_true", help="skip Claude; deterministic output only")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    reg = Registry(a.sources)
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    if a.command == "check-sources":
        bad = 0
        for s in reg.sources.values():
            try:
                n = len(fetch_source(reg, s, now))
                print(f"OK    {s.id:24} {n:4} items")
                bad += n == 0
            except Exception as e:
                bad += 1
                print(f"FAIL  {s.id:24} {type(e).__name__}: {str(e)[:90]}")
        return 1 if bad else 0

    use_llm = not a.no_llm and os.environ.get("SNA_NO_LLM") != "1"
    ctx = RunContext(registry=reg, scoring=load_scoring(a.scoring), editor=Editor(enabled=use_llm),
                     out_dir=Path(a.out), date=now.date().isoformat(), now=now, hours=a.hours)

    if a.command in ("news", "all"):
        from .news import run_news
        r = run_news(ctx)
        print(f"news   : {len(r['headlines'])} headlines ({r['editor']}) -> {ctx.out_dir / ctx.date / 'news'}")
    if a.command in ("sports", "all"):
        from .sports import run_sports
        d = run_sports(ctx)
        print(f"sports : {len(d['segments'])} segments, {d['total_duration_sec']}s ({d['editor']}) "
              f"-> {ctx.out_dir / ctx.date / 'sports'}")
    u = ctx.editor.usage
    if u["calls"]:
        print(f"claude : {u['calls']} calls, {u['input_tokens']} in / {u['output_tokens']} out tokens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
