"""Bots ratio_nv (TP/SL por modo) y ratio_dir (TP/SL por modo y dirección) + defaults de producción."""
import time

import pytest

import app as st  # noqa: E402
from test_strategy import _bot_sin_red  # noqa: E402


def _bot(tmp_path, monkeypatch, zonas=True, solo=None):
    bot = _bot_sin_red(tmp_path, monkeypatch)
    for n in st.RATIO_ENGINES:
        bot.engines[n].paused = n not in (solo or (st.ENGINE_RATIO_NV, st.ENGINE_RATIO_DIR))
    for n in (st.ENGINE_RATIO_NV, st.ENGINE_RATIO_DIR):
        bot.zone_cfg[n]["filtro_ratio_activo"] = zonas
    bot._price = lambda sym: 1.0
    bot._tick = {"AUSDT": (25.0, 1.0, time.time()), "BUSDT": (-25.0, 1.0, time.time())}
    bot.filters["BUSDT"] = dict(bot.filters["AUSDT"])
    return bot


def _senal(bot, sym, prev, last):
    ts = int(time.time() * 1000)
    bot._on_ratio_points(sym, [(ts - 300_000, prev), (ts, last)])


def _pos(bot, n):
    (p,) = bot.engines[n].positions.values()
    return p


def test_defaults_de_produccion(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "SETTINGS_FILE", str(tmp_path / "s.json"))
    bot = st.KlineBot()
    assert bot.nv_cfg == {"tp_normal": 10.0, "sl_normal": 2.7, "tp_invertido": 4.9, "sl_invertido": 6.9,
                          "ratio_exit": True}
    assert bot.dir_cfg["tp_sl"] == {"NORMAL_LONG": {"tp": 10.0, "sl": 2.7}, "NORMAL_SHORT": {"tp": 10.0, "sl": 2.9},
                                    "INVERTIDA_LONG": {"tp": 4.9, "sl": 4.1}, "INVERTIDA_SHORT": {"tp": 4.9, "sl": 8.0}}
    assert (bot.ratio_cfg["tp_pct"], bot.ratio_cfg["sl_pct"]) == (10.0, 5.0)
    assert (bot.rev_cfg["rev_mult"], bot.rev_cfg["rev_recover_pct"], bot.rev_cfg["rev_sl_pct"]) == (16.0, 100.0, 150.0)
    assert bot.zone_cfg["ratio"]["limite_invertir"] == 1.31 and bot.zone_cfg["ratio_rev"]["limite_invertir"] == 1.3
    assert bot.zone_cfg["ratio_nv"]["limite_invertir"] == 1.31
    assert bot.ind_cfg["enabled"] == {"ratio": True, "ratio_tp": False, "ratio_rev": True, "ratio_nv": True,
                                      "ratio_dir": True}
    assert bot.engines[st.ENGINE_RATIO_TP].paused and bot.engines[st.ENGINE_FUNDING].paused
    assert bot.engines["close"].paused and bot.engines["live"].paused
    assert not bot.engines[st.ENGINE_RATIO].paused and not bot.engines[st.ENGINE_RATIO_NV].paused
    assert (bot.watch_live, bot.fast_prices, bot.min_hold_s, bot.send_tp) == (False, False, 2.0, True)
    assert st.EXECUTOR_URL == "https://executor-1-mjlp.onrender.com"


def test_normal_short_usa_sus_tp_sl(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch)
    _senal(bot, "AUSDT", 3.0, 2.0)                   # cae el ratio en un ganador → SHORT, ratio 2.0 → NORMAL
    nv, dr = _pos(bot, st.ENGINE_RATIO_NV), _pos(bot, st.ENGINE_RATIO_DIR)
    assert not nv.inverted and nv.direction == st.SHORT
    assert (nv.tp_price, nv.sl_price) == (pytest.approx(0.9), pytest.approx(1.027))
    assert (dr.tp_price, dr.sl_price) == (pytest.approx(0.9), pytest.approx(1.029))    # NORMAL_SHORT sl 2.9


def test_normal_long_usa_su_sl(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch)
    _senal(bot, "BUSDT", 1.0, 1.5)                   # sube el ratio en un perdedor → LONG, ratio 1.5 → NORMAL
    nv, dr = _pos(bot, st.ENGINE_RATIO_NV), _pos(bot, st.ENGINE_RATIO_DIR)
    assert nv.direction == dr.direction == st.LONG and not nv.inverted
    assert nv.sl_price == pytest.approx(0.973) and dr.sl_price == pytest.approx(0.973)
    assert nv.tp_price == pytest.approx(1.1)


def test_invertida_no_intercambia_tp_sl(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch)
    _senal(bot, "AUSDT", 1.5, 1.0)                   # señal SHORT con ratio 1.0 ≤ 1.31 → invertida: se abre LONG
    nv, dr = _pos(bot, st.ENGINE_RATIO_NV), _pos(bot, st.ENGINE_RATIO_DIR)
    assert nv.inverted and nv.direction == st.LONG and nv.direccion_senal == st.SHORT
    assert (nv.tp_price, nv.sl_price) == (pytest.approx(1.049), pytest.approx(0.931))    # 4.9 / 6.9
    assert (dr.tp_price, dr.sl_price) == (pytest.approx(1.049), pytest.approx(0.959))    # INVERTIDA_LONG 4.9 / 4.1
    assert (dr.tp_pct_aplicado, dr.sl_pct_aplicado) == (4.9, 4.1)


def test_invertida_short(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch)
    _senal(bot, "BUSDT", 0.5, 1.0)                   # señal LONG con ratio 1.0 → invertida: se abre SHORT
    nv, dr = _pos(bot, st.ENGINE_RATIO_NV), _pos(bot, st.ENGINE_RATIO_DIR)
    assert nv.inverted and nv.direction == st.SHORT
    assert (nv.tp_price, nv.sl_price) == (pytest.approx(0.951), pytest.approx(1.069))
    assert (dr.tp_price, dr.sl_price) == (pytest.approx(0.951), pytest.approx(1.08))    # INVERTIDA_SHORT 4.9 / 8.0


def test_el_bot_ratio_clasico_sigue_intercambiando(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch, solo=(st.ENGINE_RATIO,))
    bot.zone_cfg[st.ENGINE_RATIO]["filtro_ratio_activo"] = True
    _senal(bot, "AUSDT", 1.5, 1.0)
    p = _pos(bot, st.ENGINE_RATIO)
    assert p.inverted and (p.tp_pct_aplicado, p.sl_pct_aplicado) == (5.0, 10.0)        # TP y SL del bot, intercambiados


def test_cambio_en_caliente_llega_a_las_abiertas_y_se_guarda(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch)
    _senal(bot, "AUSDT", 1.5, 1.0)
    bot.set_nv_config(sl_invertido=5.0)
    bot.set_dir_config(tp_sl={"INVERTIDA_LONG": {"sl": 3.0}})
    assert _pos(bot, st.ENGINE_RATIO_NV).sl_price == pytest.approx(0.95)
    assert _pos(bot, st.ENGINE_RATIO_DIR).sl_price == pytest.approx(0.97)
    otra = st.KlineBot()                                  # persistido en disco
    assert otra.nv_cfg["sl_invertido"] == 5.0 and otra.dir_cfg["tp_sl"]["INVERTIDA_LONG"]["sl"] == 3.0
    with pytest.raises(ValueError):
        bot.set_nv_config(sl_normal=100)
    with pytest.raises(ValueError):
        bot.set_dir_config(tp_sl={"NORMAL_ARRIBA": {"tp": 1}})


def test_rutas_http(tmp_path, monkeypatch):
    bot = _bot(tmp_path, monkeypatch)
    monkeypatch.setattr(st, "bot", bot)
    c = st.app.test_client()
    r = c.post("/api/ratio", json={"engine": "ratio_nv", "tp_normal": 9, "sl_invertido": 7.5}).get_json()
    assert r["ok"] and r["tp_normal"] == 9 and r["sl_invertido"] == 7.5
    r = c.post("/api/ratio", json={"engine": "ratio_dir", "tp_sl": {"NORMAL_SHORT": {"tp": 8, "sl": 3.1}}}).get_json()
    assert r["ok"] and r["tp_sl"]["NORMAL_SHORT"] == {"tp": 8.0, "sl": 3.1}
    assert not c.post("/api/ratio", json={"engine": "ratio_dir", "tp_sl": {"X": {"tp": 1}}}).get_json()["ok"]
    snap = c.get("/api/ratio").get_json()
    assert snap["nv"]["tp_normal"] == 9 and snap["dir"]["tp_sl"]["NORMAL_SHORT"]["sl"] == 3.1
    assert c.get("/api/status").get_json()["engines"]["ratio_nv"]["label"] == "Bot ratio normal/invertido"
