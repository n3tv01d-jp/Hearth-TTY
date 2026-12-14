import time

import pytest

from hearth_tty import fmt, kagari
from hearth_tty.link import normalise, resolve_hub, ws_url
from hearth_tty.look import BUILTIN, Pack


def test_formatting():
    assert fmt.bytes_(512) == "512B"
    assert fmt.bytes_(1536) == "1.5K"
    assert fmt.bytes_(31 * 1024**3) == "31.0G"
    assert fmt.bits(125_000) == "1.0 Mb/s"
    assert fmt.dur(90061) == "1d 1h"
    assert fmt.dur(3700) == "1h 1m"
    assert fmt.dur(40) == "40s"
    now = time.time() * 1000
    assert fmt.when(now) == time.strftime("%H:%M:%S")
    assert fmt.when(now - 3 * 86_400_000).count(":") == 1  # an earlier day: weekday and minutes
    assert fmt.level(81) == "warn" and fmt.level(96) == "crit" and fmt.level(None) == "ok"
    assert fmt.bar(50, 10, "red", "blue").plain == "━" * 5 + "─" * 5
    assert fmt.spark([0, 50, 100], 3, 100) == "▁▅█"
    assert fmt.spark([1], 4) == "   █"


def test_hub_address():
    assert normalise("nas:8088/") == "http://nas:8088"
    assert normalise("HTTPS://h.lan/hearth/") == "https://h.lan/hearth"
    with pytest.raises(ValueError):
        normalise("http://")
    assert ws_url("https://h.lan/hearth", "my node") == "wss://h.lan/hearth/ws?node=my%20node"
    assert ws_url("http://10.0.0.2:8088", None) == "ws://10.0.0.2:8088/ws"


def test_hub_from_neosh(tmp_path, monkeypatch):
    for k in ("HEARTH_TTY_HUB", "HEARTH_HUB"):
        monkeypatch.delenv(k, raising=False)
    cfg = tmp_path / "neosh.conf"
    cfg.write_text("theme=sakura\nhub=http://192.168.1.10:8088   # linked\n")
    monkeypatch.setenv("NEOSH_CONFIG", str(cfg))
    assert resolve_hub(None) == ("http://192.168.1.10:8088", "neosh")
    monkeypatch.setenv("HEARTH_HUB", "pi:8088")
    assert resolve_hub(None) == ("http://pi:8088", "$HEARTH_HUB")
    assert resolve_hub("x:1") == ("http://x:1", "--hub")
    cfg.write_text("hub=off\n")
    monkeypatch.delenv("HEARTH_HUB")
    assert resolve_hub(None)[1] == "default"


def test_pack_validation():
    good = dict(BUILTIN[0], id="neon", name="NEON\x1b[31m")
    p = Pack.parse({"theme": "neon", "rev": "r1", "palettes": [good, {"id": "BAD!", "a1": "#fff"}, dict(good, a1="red")],
                    "kagari": {"greetings": [{"kao": "x", "en": "hi {time}", "jp": "や", "until": 12}, {"kao": "x"}],
                               "idle": [{"kao": "(・ω・)", "en": "idle", "jp": "待機"}]}})
    assert [x["id"] for x in p.palettes] == ["neon"]
    assert p.palettes[0]["name"] == "NEON[31m"  # control characters stripped
    assert p.theme == "neon" and len(p.greetings) == 1 and len(p.idle) == 1
    assert Pack.parse({"theme": "nope"}).theme == "hearth"  # unknown theme falls back; built-ins kept


def snap(**over):
    d = {"host": {"name": "nas", "uptime": 100}, "cpu": {"total": 10}, "mem": {"pct": 20, "used": 1, "total": 2},
         "temps": [], "disks": [], "docker": {"online": True, "running": 2}, "net": {"ifaces": []}}
    d.update(over)
    return d


def test_kagari_priorities():
    now = time.time() * 1000
    fleet = [{"id": "nas", "online": True}]
    assert kagari.alert(snap(), "nas", fleet, [], now) is None
    assert kagari.alert(snap(cpu={"total": 95}), "nas", fleet, [], now)["label"] == "FULL BURN"
    hot = [{"id": "t", "label": "Tctl", "c": 99.0, "lvl": "crit"}]
    # an overheating CPU outranks a busy one and a lost node
    lost = fleet + [{"id": "pi", "name": "pi", "online": False, "age": 30}]
    assert kagari.alert(snap(cpu={"total": 95}, temps=hot), "nas", lost, [], now)["label"] == "MELTDOWN RISK"
    assert kagari.alert(snap(), "nas", lost, [], now)["label"] == "NODE SILENT"
    rec = [{"id": 1, "t": now - 1000, "rec": True, "msg": "pi back online", "node": "pi"}]
    assert kagari.alert(snap(), "nas", fleet, rec, now)["label"] == "RECOVERED"
    assert kagari.alert(snap(), "nas", fleet, [dict(rec[0], t=now - 60_000)], now) is None
    assert kagari.alert(snap(docker={"online": False}), "nas", fleet, [], now)["label"] == "ENGINE LOST"
    full = [{"mount": "/", "pct": 97.0, "free": 10}]
    assert kagari.alert(snap(disks=full), "nas", fleet, [], now)["label"] == "DISK FULL"
    eta = [{"mount": "/srv", "pct": 70, "forecast": {"eta_days": 3.2}}]
    assert "3 days" in kagari.alert(snap(disks=eta), "nas", fleet, [], now)["en"]


def test_kagari_idle_uses_pack():
    p = Pack.parse({"kagari": {"idle": [{"kao": "k", "en": "from the hub", "jp": "j"}]}})
    lines = kagari.idle_lines(snap(), [{"id": "a"}, {"id": "b"}], p)
    assert any(x["en"] == "from the hub" for x in lines)
    assert any("2 nodes" in x["en"] for x in lines)


def test_config_roundtrip_and_priority(tmp_path, monkeypatch):
    from hearth_tty import config

    for k in ("HEARTH_TTY_HUB", "HEARTH_HUB", "NEOSH_CONFIG"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.path() == tmp_path / "hearth-tty" / "config"
    assert config.load() == {}
    config.save({"hub": "http://nas:8088", "theme": "sakura", "junk": "x"})
    text = config.path().read_text()
    assert "hub = http://nas:8088" in text and "junk" not in text
    assert config.load() == {"hub": "http://nas:8088", "theme": "sakura"}
    assert resolve_hub(None, "nas:8088") == ("http://nas:8088", "config")
    monkeypatch.setenv("HEARTH_HUB", "pi:8088")  # the environment beats the saved file, --hub beats both
    assert resolve_hub(None, "nas:8088")[1] == "$HEARTH_HUB"
    assert resolve_hub("x:1", "nas:8088")[1] == "--hub"


def test_configure_non_interactive(tmp_path, monkeypatch, capsys):
    from hearth_tty import cli, config

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(config, "probe", lambda hub, timeout=4.0: ([{"id": "nas", "name": "nas"}], ["hearth", "sakura"]))
    assert cli.main(["--configure", "nas:8088", "--theme", "sakura"]) == 0
    assert config.load() == {"hub": "http://nas:8088", "theme": "sakura"}
    assert "1 machine (nas)" in capsys.readouterr().out
    assert cli.main(["--configure", "--hub", "pi:8088", "--theme", "fleet"]) == 0
    assert config.load() == {"hub": "http://pi:8088"}

    def down(hub, timeout=4.0):
        raise OSError("connection refused")

    monkeypatch.setattr(config, "probe", down)
    assert cli.main(["--configure", "gone:8088"]) == 1  # saved, but the exit code says the hub didn't answer
    assert config.load()["hub"] == "http://gone:8088"
