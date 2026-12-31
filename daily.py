"""Daily maintenance for main/jx.json. Run with --write to persist results."""
import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from core.http_text import fetch
from core.subscription import refresh, streak
from core.verified_plugins import maintain

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
STATE = OUT / "jx-state.json"
PUBLIC = ROOT / "jx.json"
NAMES = {"vod": "原生点播接口", "live": "外部直播列表", "hls": "内置直播线路"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def report(summary):
    rows = [f"# 嘉兴订阅每日检查 · {summary['date']}（北京时间）", "",
            "本轮配置" + ("有更新。" if summary["changed"] else "保持不变。"), "",
            "| 类型 | 在用通过 / 检查 | 待选通过 / 检查 | 加入 | 移除 | 发布 |",
            "|---|---:|---:|---:|---:|---:|"]
    notes = ["- 每周复检已执行，两轮结果不一致时保留原配置。"] if summary["deep"] else []
    for kind, label in NAMES.items():
        r = summary[kind]
        rows.append(f"| {label} | {r['healthy']} / {r['checked']} | {r['passed_candidates']} / {r['candidates']} "
                    f"| {len(r['added'])} | {len(r['removed'])} | {r['published']} |")
        if r["frozen"]:
            notes.append(f"- {label}通过比例过低，本轮暂停变更并重置连续计数。")
        for key, text in (("added", "新增"), ("removed", "移除"), ("failed", "本次未通过"), ("uncertain", "限流、地区限制或两轮结果不一致，暂时保留")):
            if r[key]:
                notes.append(f"- {label}{text}　" + "、".join(r[key]))
    if summary.get("plugin_status"):
        notes.append("- 5.1.6 插件文件校验（本轮未实播）　" + "、".join(summary["plugin_status"]))
    feeds = [f + (" ✓" if ok else " 未读取") for f, ok in summary["feeds"].items()]
    return "\n".join(rows + [""] + notes + ["", "候选清单　" + " · ".join(feeds), "",
        "外部直播列表按入口计数，内置频道同台多条线路分别计数。只验证接口和清单，未在嘉兴移动实播。", ""])


def save(path, text):
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def run(write=False, deep=False):
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    current = read(PUBLIC)
    seed = read(ROOT / "config/jx-seed.json")
    policy = read(ROOT / "config/daily.json")
    old = read(STATE) if STATE.exists() else {}
    # Recover a missed Monday on the first successful run of this calendar week.
    monday = today.fromordinal(today.toordinal() - today.weekday()).isoformat()
    deep = deep or old.get("last_deep", "") < monday
    updated, state, result = refresh(current, seed, policy, old, today, fetch, deep=deep)
    state["plugin_streaks"], result["plugin_status"] = maintain(
        updated, today, old.get("plugin_streaks", {}), streak, deep=deep)
    result["changed"] = updated != current
    state["last_deep"] = today.isoformat() if deep else old["last_deep"]
    if old.get("follow_up", "") > today.isoformat():
        state.setdefault("follow_up", old["follow_up"])
    text = report(result)
    print(text)
    # A total outage must never publish a new config or mark a clean run.
    if all(result[k]["frozen"] for k in NAMES if result[k]["checked"]):
        raise SystemExit("所有类型均暂停更新，已保留上次订阅及状态。")
    if write:
        OUT.mkdir(exist_ok=True)
        if updated != current:
            save(PUBLIC, encode(updated))
        save(STATE, encode(state))
        save(OUT / "jx-report.md", text)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true", help="update subscription, report and streaks")
    cli.add_argument("--deep", action="store_true", help="force a second round of checks")
    options = cli.parse_args()
    run(options.write, options.deep)
