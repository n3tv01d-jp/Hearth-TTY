"""KAGARI 篝, the kaomoji navigator: the same priorities as on the HEARTH dashboard."""

from __future__ import annotations

import time

from . import fmt

NO_LINK = {"kao": "(・・?)", "mood": "warn", "label": "NO LINK",
           "en": "I can't reach the hub… is HEARTH running? I'll keep trying.", "jp": "ハブに接続できません。"}
WAITING = {"kao": "(・ω・)…", "mood": "info", "label": "STANDBY",
           "en": "Linked! Waiting for the first readings from this machine.", "jp": "データ待機中。"}


def greeting(pack, now: float | None = None) -> dict:
    h = time.localtime(now).tm_hour
    for g in pack.greetings:
        if h < g.get("until", 24):
            return {"kao": g["kao"], "en": g["en"].replace("{time}", time.strftime("%H:%M")).replace("{where}", "shell"),
                    "jp": g["jp"]}
    if h < 5:
        return {"kao": "(￣o￣) zzz", "en": f"Still up at {time.strftime('%H:%M')}, commander? I'll keep the hearth warm.",
                "jp": "夜更かしですね…"}
    if h < 11:
        return {"kao": "(｡•̀ᴗ-)✧", "en": "Good morning, commander! Systems warmed up and ready.", "jp": "おはようございます！"}
    if h < 18:
        return {"kao": "(・ω・)ノ", "en": "Good afternoon! Everything is humming along nicely.", "jp": "こんにちは！"}
    return {"kao": "(´｡• ᵕ •｡`)", "en": "Good evening, commander. Quiet night on the network so far.", "jp": "こんばんは。"}


def alert(d: dict, node: str, fleet: list[dict], events: list[dict], now_ms: float) -> dict | None:
    """The most important thing to say right now, or None when all is calm."""
    host = (d.get("host") or {}).get("name", node)
    temps = d.get("temps") or []
    crit = max((t for t in temps if t.get("lvl") == "crit"), key=lambda t: t["c"], default=None)
    if crit:
        return {"mood": "crit", "kao": "(×﹏×)", "label": "MELTDOWN RISK",
                "en": f"Commander!! {crit['label']} on {host} is at {crit['c']:.0f}°C — the hearth is overheating!",
                "jp": "熱暴走の危険！冷却を急いで！"}
    lost = [n for n in fleet if not n.get("online")]
    if lost:
        names = " & ".join(str(n.get("name") or n.get("id")) for n in lost)
        return {"mood": "crit", "kao": "(⊙_⊙;)", "label": "NODE SILENT",
                "en": f"{names} went silent {fmt.dur(lost[0].get('age'))} ago! I can't hear {'them' if len(lost) > 1 else 'it'} on the LAN anymore…",
                "jp": "ノード応答なし！"}
    recent = sorted(events, key=lambda e: -e.get("id", 0))
    rec = next((e for e in recent if e.get("rec") and now_ms - e.get("t", 0) < 45_000), None)
    if rec:
        where = f"{rec.get('node')}: " if rec.get("node") and len(fleet) > 1 else ""
        return {"mood": "happy", "kao": "٩(◕‿◕｡)۶", "label": "RECOVERED",
                "en": f"Yay! {where}{rec.get('msg')}! Everything's okay again~", "jp": "復旧しました！やったね！"}
    dock = d.get("docker") or {}
    if not dock.get("online"):
        return {"mood": "warn", "kao": "(；一_一)", "label": "ENGINE LOST",
                "en": f"I can't reach the Docker engine on {host}… is the socket mounted into HEARTH's container?",
                "jp": "ドッカーと通信できません。"}
    bad = next((e for e in recent if e.get("node") == node and e.get("src") == "docker" and e.get("lvl") in ("warn", "crit")
                and now_ms - e.get("t", 0) < 90_000), None)
    if bad:
        return {"mood": "warn", "kao": "(╥﹏╥)", "label": "UNIT DOWN", "en": f"Uh-oh. {bad.get('msg')}. Should I be worried?",
                "jp": "コンテナに異常発生…"}
    drives = [x for x in (d.get("smart") or {}).get("drives") or [] if x.get("lvl") in ("warn", "crit")]
    if drives:
        drv = min(drives, key=lambda x: x["lvl"] != "crit")
        return {"mood": drv["lvl"], "kao": "(｡•́︿•̀｡)", "label": "DRIVE HEALTH",
                "en": f"{drv.get('model') or drv.get('dev')} is reporting {drv.get('issue') or 'problems'}. Please back up anything precious!",
                "jp": "ディスクの健康状態に注意。"}
    disks = d.get("disks") or []
    full = max((k for k in disks if k.get("pct", 0) >= 95), key=lambda k: k["pct"], default=None)
    if full:
        return {"mood": "warn", "kao": "(・・;)ゞ", "label": "DISK FULL",
                "en": f"{full['mount']} is {full['pct']:.0f}% full — only {fmt.bytes_(full.get('free'))} left! Time for some spring cleaning~",
                "jp": "空き容量がほとんどありません。"}
    soon = [k for k in disks if ((k.get("forecast") or {}).get("eta_days") is not None) and k["forecast"]["eta_days"] < 14]
    if soon:
        k = min(soon, key=lambda k: k["forecast"]["eta_days"])
        days = max(1, round(k["forecast"]["eta_days"]))
        return {"mood": "warn", "kao": "(°ー°〃)", "label": "FILLING UP",
                "en": f"At this rate {k['mount']} fills up in about {days} day{'' if days == 1 else 's'}.", "jp": "ディスクがもうすぐ満杯に。"}
    warn = max((t for t in temps if t.get("lvl") == "warn"), key=lambda t: t["c"], default=None)
    if warn:
        return {"mood": "warn", "kao": "(°ロ°;)", "label": "RUNNING HOT",
                "en": f"{warn['label']} is running toasty at {warn['c']:.0f}°C. I'll keep watch~", "jp": "温度上昇中、監視を続けます。"}
    cpu = (d.get("cpu") or {}).get("total") or 0
    if cpu >= 90:
        return {"mood": "warn", "kao": "(ﾟДﾟ;)", "label": "FULL BURN",
                "en": f"CPU at {cpu:.0f}% on {host}! Every core is giving it everything!", "jp": "全コア全力稼働中！"}
    mem = d.get("mem") or {}
    if (mem.get("pct") or 0) >= 90:
        return {"mood": "warn", "kao": "(・_・;)", "label": "MEMORY TIGHT",
                "en": f"Memory's nearly full — {fmt.bytes_(mem.get('used'))} of {fmt.bytes_(mem.get('total'))}. Squeezy!",
                "jp": "メモリ残量わずか。"}
    net = d.get("net") or {}
    prim = next((i for i in net.get("ifaces") or [] if i.get("name") == net.get("primary")), None)
    if prim and prim.get("rx", 0) * 8 > 100e6:
        return {"mood": "happy", "kao": "ヽ(°〇°)ﾉ", "label": "HEAVY TRAFFIC",
                "en": f"Whoa, {fmt.bits(prim['rx'])} pouring in on {prim['name']}! Big download, commander?", "jp": "大量のデータを受信中！"}
    return None


def idle_lines(d: dict, fleet: list[dict], pack) -> list[dict]:
    host = (d.get("host") or {}).get("name", "?")
    dock = d.get("docker") or {}
    run = dock.get("running") or 0
    hot = d.get("hot")
    cpu = (d.get("cpu") or {}).get("total") or 0
    mem = (d.get("mem") or {}).get("pct") or 0
    lines = [
        greeting(pack),
        {"kao": "(｀・ω・´)ゞ", "en": f"All systems nominal on {host}. {run} container{'' if run == 1 else 's'} standing by!",
         "jp": "全システム正常です。"},
        {"kao": "(￣▽￣)ノ", "en": f"Uptime {fmt.dur((d.get('host') or {}).get('uptime'))}. The hearth burns steady.",
         "jp": "炉心、安定稼働中。"},
        {"kao": "( ´ ▽ ` )", "en": f"Hottest CPU sensor is a comfy {hot['c']:.0f}°C." if hot else
         "I can't see any temperature sensors here, but I'm sure it's cozy!", "jp": "温度は快適です。"},
        {"kao": "(・ω・)", "en": f"CPU {cpu:.0f}% · RAM {mem:.0f}%. Plenty of headroom left.", "jp": "余裕あり、問題なし。"},
        {"kao": "(⌐■_■)", "en": "Watching from the terminal today. No browser needed!", "jp": "端末から監視中。"},
    ]
    if len(fleet) > 1:
        lines.append({"kao": "(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧", "en": f"{len(fleet)} nodes reporting in across the LAN. The whole fleet is green!",
                      "jp": "艦隊、全機正常。"})
    lines += [dict(x) for x in pack.idle]
    for x in lines:
        x.setdefault("mood", "info")
    return lines
