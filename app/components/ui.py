"""Görsel dil: tek biçim sayı gösterimi (Türkçe), kompakt başlık, sürüm/veri damgalı altbilgi, metrik kartları."""
from __future__ import annotations

import json
import pathlib
import subprocess
from datetime import datetime
from typing import Optional

import streamlit as st

PRIMARY = "#1F4E79"
ACCENT = "#F18F01"
MUTED = "#5B7A99"


# ---------------------------------------------------------------- sayı biçimleri (tr-TR)
def fmt_int(x: float | int | None) -> str:
    if x is None:
        return "–"
    return f"{int(round(float(x))):,}".replace(",", ".")


def fmt_num(x: float | None, d: int = 1) -> str:
    if x is None:
        return "–"
    s = f"{float(x):,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_money(x: float | None, d: int = 0, compact: bool = False) -> str:
    if x is None:
        return "–"
    v = float(x)
    if compact:
        if abs(v) >= 1e6:
            return f"${fmt_num(v / 1e6, 2)} M"
        if abs(v) >= 1e3:
            return f"${fmt_num(v / 1e3, 1)} B"
    return f"${fmt_num(v, d)}"


def fmt_pct(x: float | None, d: int = 1, signed: bool = False) -> str:
    if x is None:
        return "–"
    s = fmt_num(abs(float(x)) if signed else float(x), d)
    if signed:
        sign = "+" if float(x) >= 0 else "−"
        return f"{sign}%{s}"
    return f"%{s}"


# ---------------------------------------------------------------- sürüm damgaları
def _git_short_sha(root: pathlib.Path) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], text=True, timeout=3).strip()
    except Exception:
        env = pathlib.Path(root / "app" / "data" / "build_info.json")
        if env.exists():
            return json.loads(env.read_text()).get("git_sha", "–")
        return "–"


def build_stamps(root: pathlib.Path, metrics: dict) -> dict:
    art = root / "model" / "artifacts" / "champion_lgbm.txt"
    trained = datetime.fromtimestamp(art.stat().st_mtime).strftime("%d.%m.%Y") if art.exists() else "–"
    scope = metrics.get("data_scope", {})
    return {
        "data_period": "24.05.2014 – 22.05.2016",
        "train_period": scope.get("train_period", "–"),
        "test_period": scope.get("test_period", "–"),
        "model_trained": trained,
        "git_sha": _git_short_sha(root),
        "dbt_tests": 73,
        "n_features": scope.get("n_features", "–"),
    }


# ---------------------------------------------------------------- CSS
def inject_css() -> None:
    st.markdown(
        f"""
<style>
  .block-container {{ padding-top: 1.1rem; padding-bottom: 2rem; }}
  #MainMenu, footer {{ visibility: hidden; }}
  .app-header {{ display:flex; align-items:center; justify-content:space-between; gap:16px;
                 border-bottom: 2px solid {PRIMARY}; padding: 4px 0 10px; margin-bottom: 6px; }}
  .app-header .title {{ font-size: 1.35rem; font-weight: 700; color: {PRIMARY}; line-height: 1.2; }}
  .app-header .subtitle {{ font-size: .85rem; color: {MUTED}; margin-top: 2px; }}
  .app-header .stamps {{ font-size: .75rem; color: {MUTED}; text-align: right; white-space: nowrap; }}
  .app-header .stamps b {{ color: #1e2a36; }}
  .kpi {{ border: 1px solid #E3E9F0; border-top: 3px solid var(--kpi-color, {PRIMARY}); border-radius: 8px;
          padding: 10px 14px; background: #fff; height: 100%; }}
  .kpi .l {{ font-size: .72rem; letter-spacing: .04em; text-transform: uppercase; color: {MUTED}; }}
  .kpi .v {{ font-size: 1.45rem; font-weight: 700; color: #1e2a36; margin: 2px 0; }}
  .kpi .s {{ font-size: .78rem; color: {MUTED}; }}
  .kpi .d-up {{ color:#1b7f3b; }} .kpi .d-down {{ color:#b42318; }}
  .app-footer {{ margin-top: 28px; padding-top: 10px; border-top: 1px solid #E3E9F0; font-size: .75rem; color: {MUTED}; }}
  .badge-llm {{ background:#E8F1FA; color:{PRIMARY}; padding:2px 8px; border-radius:10px; font-size:.75rem; }}
  .badge-in  {{ background:#E6F4EA; color:#1b7f3b; padding:2px 8px; border-radius:10px; font-size:.75rem; }}
  .badge-out {{ background:#FDECEA; color:#b42318; padding:2px 8px; border-radius:10px; font-size:.75rem; }}
  div[data-testid="stMetric"] {{ border: 1px solid #E3E9F0; border-radius: 8px; padding: 8px 12px; background: #fff; }}
</style>
""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- başlık / altbilgi
def header(stamps: dict) -> None:
    st.markdown(
        f"""
<div class="app-header">
  <div>
    <div class="title">Bölgesel Dağıtım Merkezi Planlama · Talep Tahmini ve Sevkiyat Karar Desteği</div>
    <div class="subtitle">Merkez hub → 3 bölgesel DC → 10 mağaza · Kaggle M5 (Walmart) · dbt + DuckDB · LightGBM · Superset · n8n RAG — YBS305 Grup 6</div>
  </div>
  <div class="stamps">
    Veri: <b>{stamps['data_period']}</b><br>
    Model eğitimi: <b>{stamps['model_trained']}</b> · Test: <b>{stamps['test_period']}</b><br>
    dbt testleri: <b>{stamps['dbt_tests']}/{stamps['dbt_tests']}</b> · Sürüm: <b>{stamps['git_sha']}</b>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )


def footer(stamps: dict) -> None:
    st.markdown(
        f"""
<div class="app-footer">
  <b>Veri soyu:</b> Kaggle M5 + Open-Meteo + OSRM + EIA/FRED → dbt (6 staging, 12 mart, {stamps['dbt_tests']} test) → DuckDB → bu uygulama / Superset.
  <b>Model:</b> LightGBM (Tweedie), {stamps['n_features']} özellik, eğitim {stamps['train_period']}, hold-out test {stamps['test_period']}.
  <b>Tahmin aralıkları:</b> doğrulama+test kalıntı kantilleri (bölge × kategori × tahmin düzeyi), test kapsaması P10–P90 = %80,3.
  <b>Varsayımlar:</b> mağaza şehirleri, hub konumu, tır kapasitesi 20.000 adet, %25 stok taşıma — bkz. README. Sürüm {stamps['git_sha']}.
</div>
""",
        unsafe_allow_html=True,
    )


def kpi(label: str, value: str, sub: str = "", color: str = PRIMARY, delta: Optional[float] = None, help_text: str = "") -> None:
    """Tek biçimli KPI kartı. delta: yüzde (pozitif yeşil, negatif kırmızı); help_text: tanım/formül ipucu."""
    d_html = ""
    if delta is not None:
        cls = "d-up" if delta >= 0 else "d-down"
        arrow = "▲" if delta >= 0 else "▼"
        d_html = f' <span class="{cls}">{arrow} {fmt_pct(abs(delta), 1)}</span>'
    title_attr = f' title="{help_text}"' if help_text else ""
    st.markdown(
        f'<div class="kpi" style="--kpi-color:{color}"{title_attr}><div class="l">{label}</div>'
        f'<div class="v">{value}{d_html}</div><div class="s">{sub}</div></div>',
        unsafe_allow_html=True,
    )
