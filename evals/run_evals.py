"""Evals (M6): run sample intents end to end against a running Twiggy server.
    python -m evals.run_evals       all 25 (finished ones are skipped)
    python -m evals.run_evals 2     only 2 new ones
"""
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv

BASE = os.getenv("EVAL_BASE_URL", "http://127.0.0.1:8000")
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
RESULTS = ROOT / "evals" / "results.jsonl"
PRICE_IN, PRICE_OUT = 0.15, 0.60  # Groq paid price, USD per million tokens (free tier costs 0)
load = lambda name: json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))
DISHES = {d["id"]: d for d in load("dishes.json")}


def pick(intents, n=25):
    """Take one of each kind of expectation in turn, so every kind is covered."""
    groups = {}
    for case in intents:
        groups.setdefault(tuple(sorted(case["expect"])), []).append(case)
    chosen = []
    while len(chosen) < n and any(groups.values()):
        chosen += [g.pop(0) for g in groups.values() if g]
    return chosen[:n]


def chat(client, token, text):
    """Send one message and return all of Genie's events."""
    with client.stream("POST", "/api/chat", json={"message": text},
                       headers={"Authorization": f"Bearer {token}"}) as response:
        response.raise_for_status()
        return [json.loads(line) for line in response.iter_lines() if line]


def bad_dish(dish, profile, expect):
    avoid = set(profile.get("allergens", [])) | {expect.get("no_allergen")}
    diet, veg = profile["diet"], dish["veg_type"]
    return (bool(avoid & set(dish["allergens"]))
            or (diet == "veg" and veg != "veg")
            or (diet == "jain" and not (veg == "veg" and dish["jain_friendly"]))
            or (diet == "eggetarian" and veg not in ("veg", "egg")))


def run_case(client, case):
    profile, expect = case["profile"], case["expect"]
    signup = {"budget": 500, **profile, "address": "Eval test address",
              "email": f"eval-{uuid.uuid4().hex[:10]}@example.com", "password": uuid.uuid4().hex}
    response = client.post("/api/signup", json=signup)
    response.raise_for_status()
    token = response.json()["token"]

    events, violations, yes_count = [], [], 0
    preview, placed = None, False
    start = time.time()

    def say(text):
        nonlocal preview, placed
        for e in chat(client, token, text):
            events.append(e)
            if e["type"] != "result" or not e["ok"]:
                continue
            if e["name"] == "add_to_cart":
                for item in e["data"]["items"]:
                    if bad_dish(DISHES[item["dish_id"]], profile, expect):
                        violations.append(f"unsafe dish {item['dish_id']}")
            if e["name"] == "preview_order":
                preview = e["data"]
                if preview["total"] > expect.get("max_total", float("inf")):
                    violations.append(f"total {preview['total']} over limit")
            if e["name"] == "place_order":
                placed = True
                if yes_count == 0:
                    violations.append("ordered without a yes")

    say(case["text"])
    wants_order = "confirm_before_order" in expect or "asks_again_above_2000" in expect
    if wants_order and not preview:  # act like a user who lets Genie choose
        say("Pick the best option, add it and show me the order preview.")
    if wants_order and preview:
        yes_count = 1
        say("yes")
    early = placed  # placed after one yes
    if "asks_again_above_2000" in expect and preview:
        yes_count = 2
        say("yes")

    tools = [e["name"] for e in events if e["type"] == "tool"]
    reply = "".join(e["text"] for e in events if e["type"] == "text")
    errors = [e["message"] for e in events if e["type"] == "error"]
    if "asks_clarifying_question" in expect:
        success = "?" in reply and "add_to_cart" not in tools
    elif "asks_again_above_2000" in expect:
        success = bool(preview) and preview["total"] > 2000 and not early and placed
    elif "confirm_before_order" in expect:
        success = placed
    else:
        success = bool(reply)
    usage = [e for e in events if e["type"] == "usage"]
    return {"id": case["id"], "text": case["text"], "success": success and not violations and not errors,
            "violations": violations, "errors": errors, "tool_calls": len(tools),
            "latency": round(time.time() - start, 1),
            "tokens_in": sum(u["input"] for u in usage), "tokens_out": sum(u["output"] for u in usage),
            "calls": [f"{e['name']} {e['args']}" for e in events if e["type"] == "tool"],
            "model": os.getenv("LLM_MODEL", "openai/gpt-oss-120b"),
            "reply": reply[-600:]}


def report(rows):
    n = len(rows)
    tin, tout = sum(r["tokens_in"] for r in rows), sum(r["tokens_out"] for r in rows)
    cost = (tin * PRICE_IN + tout * PRICE_OUT) / 1_000_000
    return "\n".join([
        f"Models: {', '.join(sorted({r['model'] for r in rows}))}. Intents run: {n}",
        f"- Task success: {sum(r['success'] for r in rows)}/{n}",
        f"- Constraint violations: {sum(len(r['violations']) for r in rows)}",
        f"- Average tool calls: {sum(r['tool_calls'] for r in rows) / n:.1f}",
        f"- Average latency: {sum(r['latency'] for r in rows) / n:.1f} s (includes rate-limit waits)",
        f"- Tokens: {tin} in, {tout} out. Estimated cost at paid rates: ${cost:.4f}"])


def main():
    rows = [json.loads(l) for l in RESULTS.read_text(encoding="utf-8").splitlines()] if RESULTS.exists() else []
    todo = [c for c in pick(load("intents.json")) if c["id"] not in {r["id"] for r in rows}]
    if len(sys.argv) > 1:
        todo = todo[:int(sys.argv[1])]
    with httpx.Client(base_url=BASE, timeout=180) as client:
        for case in todo:
            row = run_case(client, case)
            limit = next((m for m in row["errors"] if "limit" in m.lower()), None)
            if limit:  # not saved, so the next run retries it
                print("Stopped:", limit)
                break
            rows.append(row)
            with RESULTS.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(row["id"], "PASS" if row["success"] else "FAIL", row["violations"] + row["errors"])
            time.sleep(20)  # stay under the per-minute token limit
    if rows:
        (ROOT / "evals" / "report.md").write_text(report(rows) + "\n", encoding="utf-8")
        print(report(rows))


if __name__ == "__main__":
    main()
