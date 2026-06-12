"""
Video Autopilot — Scheduler

Posts AI-generated videos to Instagram + LinkedIn on a cron schedule.
Configure POST_HOURS in .env to set UTC hours for posting.

Usage:
  python main.py              # run scheduler (blocking)
  python main.py --once       # run one cycle immediately and exit
  python main.py --topic "X"  # run once with a specific topic
"""
import os
import sys
from dotenv import load_dotenv

load_dotenv()

from apscheduler.schedulers.blocking import BlockingScheduler
from pipeline import run

scheduler = BlockingScheduler(timezone="UTC")


def _scheduled_job():
    try:
        run()
    except Exception as e:
        print(f"[Scheduler] Unhandled error in run(): {e}")


def main():
    # Parse simple CLI flags
    args = sys.argv[1:]
    if "--once" in args or "--topic" in args:
        topic = None
        if "--topic" in args:
            idx = args.index("--topic")
            topic = args[idx + 1] if idx + 1 < len(args) else None
        run(topic=topic)
        return

    # Schedule recurring posts
    post_hours_raw = os.getenv("POST_HOURS", "3,11")
    post_hours = [int(h.strip()) for h in post_hours_raw.split(",") if h.strip().isdigit()]
    print(f"[Autopilot] Scheduling posts at UTC hours: {post_hours}")

    for hour in post_hours:
        scheduler.add_job(
            _scheduled_job,
            "cron",
            hour=hour,
            minute=0,
            id=f"post_job_{hour}",
        )

    print("[Autopilot] Starting... (Ctrl+C to stop)")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("[Autopilot] Stopped.")


if __name__ == "__main__":
    main()
