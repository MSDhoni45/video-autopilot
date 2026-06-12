"""
Credits tracker — logs Higgsfield credit spend per job.

Creator plan: 6000 credits/month. Resets on plan anniversary.
Stored in ~/video-autopilot/.credits.json as:
  {
    "month": "2026-04",
    "used":  1234,
    "cap":   6000,
    "log":   [ {"ts": 1713..., "model": "kling-2.5", "kind": "video", "cost": 150}, ... ]
  }

Costs below are BEST GUESS. Calibrate against your Higgsfield dashboard after a
few real jobs and edit COSTS dict.
"""
import json
import os
import time
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
CREDITS_FILE = os.path.join(_HERE, ".credits.json")

DEFAULT_CAP = 6000

# Approximate cost per job — update after calibration.
# key = model slug (matches higgsfield_client.MODELS values + image models below)
COSTS = {
    # video
    "dop-turbo":    50,
    "dop":          100,
    "kling-2.5":    150,
    "kling-2.6":    200,
    "kling-3.0":    8,   # actual ~6-10 credits per job
    "seedance-2.0": 120,
    "hailuo":       80,
    "veo-3":        300,
    "wan-2.2":      150,
    # image
    "soul":              10,
    "nano-banana":                0,   # FREE unlimited tier — 0 credits
    "nano-banana-pro-unlimited":  0,   # alias for free unlimited tier
    "nano-banana-pro-2":          2,   # paid tier — 2 credits confirmed
    "gpt-2.0":                    2,   # Higgsfield gpt-2.0 — 2 credits
    "gpt-2.0":            2,   # Higgsfield gpt-2.0 model, ~1.5-2 credits
    "flux-dev":          15,
    "flux-schnell":       5,
    "flux-pro":          25,
}


def _now_month() -> str:
    return datetime.utcnow().strftime("%Y-%m")


def _load() -> dict:
    if not os.path.exists(CREDITS_FILE):
        return {"month": _now_month(), "used": 0, "cap": DEFAULT_CAP, "log": []}
    with open(CREDITS_FILE) as f:
        data = json.load(f)
    # Monthly reset
    if data.get("month") != _now_month():
        data = {"month": _now_month(), "used": 0, "cap": data.get("cap", DEFAULT_CAP), "log": []}
        _save(data)
    return data


def _save(data: dict):
    with open(CREDITS_FILE, "w") as f:
        json.dump(data, f, indent=2)


def cost_for(model: str) -> int:
    """Lookup cost by model slug. Falls back to 100 if unknown."""
    return COSTS.get(model, 100)


def charge(model: str, kind: str = "video", override_cost: int = None) -> tuple[bool, dict]:
    """
    Charge for a generation. Returns (ok, summary).
    ok=False if this would exceed the monthly cap — caller should refuse the job.
    """
    data = _load()
    cost = override_cost if override_cost is not None else cost_for(model)
    if data["used"] + cost > data["cap"]:
        return False, {**data, "attempted_cost": cost}
    data["used"] += cost
    data["log"].append({"ts": int(time.time()), "model": model, "kind": kind, "cost": cost})
    _save(data)
    return True, data


def charge_bulk(
    model: str,
    kind: str,
    count: int,
    max_per_image: int = 2,          # HARD CAP — never exceed this per image
    override_cost: int = None,
) -> tuple[bool, dict]:
    """
    Pre-flight charge for `count` images.
    Cost per image = min(actual_cost, max_per_image) — hard cap enforced here.
    Returns (ok, summary). ok=False blocks the run.
    """
    actual = override_cost if override_cost is not None else cost_for(model)
    capped = min(actual, max_per_image)
    total  = capped * count
    data   = _load()
    if data["used"] + total > data["cap"]:
        return False, {**data, "attempted_cost": total}
    data["used"] += total
    for _ in range(count):
        data["log"].append({"ts": int(time.time()), "model": model, "kind": kind, "cost": capped})
    _save(data)
    return True, data


def refund(model: str, kind: str = "video") -> dict:
    """Refund latest matching charge (use when Higgsfield job fails post-charge)."""
    data = _load()
    for entry in reversed(data["log"]):
        if entry.get("model") == model and entry.get("kind") == kind:
            data["used"] = max(0, data["used"] - entry.get("cost", 0))
            data["log"].remove(entry)
            _save(data)
            return data
    return data


def status() -> dict:
    data = _load()
    return {
        "month":     data["month"],
        "used":      data["used"],
        "cap":       data["cap"],
        "remaining": data["cap"] - data["used"],
        "pct_used":  round(100 * data["used"] / data["cap"], 1) if data["cap"] else 0,
        "jobs":      len(data["log"]),
    }


def set_cap(new_cap: int):
    data = _load()
    data["cap"] = new_cap
    _save(data)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "status":
        print(json.dumps(status(), indent=2))
    elif len(sys.argv) > 2 and sys.argv[1] == "charge":
        ok, d = charge(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "video")
        print(f"ok={ok}  used={d['used']}/{d['cap']}")
    else:
        print("Usage: credits.py status | charge <model> [kind]")
