"""Tahmin aralığı ve tahmin açıklaması.

- Aralık: doğrulama+test kalıntılarının (gerçek − tahmin) bölge × kategori × tahmin-düzeyi kovasına göre
  kantilleri (app/data/residual_quantiles.parquet). P10–P90 test kapsaması %80,3.
- Açıklama: LightGBM `pred_contrib=True` — Tweedie amaç fonksiyonunda katkılar log-uzayındadır;
  exp(katkı) çarpan etkisi olarak gösterilir (ör. ×1,12 = +%12).
"""
from __future__ import annotations

import math
from typing import Dict, List

import numpy as np
import pandas as pd
import plotly.graph_objects as go

BUCKETS = [(-1, 1, "0-1"), (1, 3, "1-3"), (3, 6, "3-6"), (6, 12, "6-12"), (12, 25, "12-25"), (25, 60, "25-60"), (60, 1e12, "60+")]

FEATURE_TR = {
    "roll_mean_4w": "Son 4 hafta ortalaması", "lag_1w": "1 hafta önceki satış", "roll_max_4w": "Son 4 hafta maksimumu",
    "roll_mean_13w": "Son 13 hafta ortalaması", "roll_zero_days_4w": "Son 4 haftada sıfır gün", "roll_std_13w": "13 hafta oynaklığı",
    "sell_price": "Satış fiyatı", "price_change_pct": "Fiyat değişimi", "dept_id": "Departman", "roll_zero_weeks_13w": "13 haftada sıfır hafta",
    "lag_2w": "2 hafta önceki satış", "lag_3w": "3 hafta önceki satış", "lag_4w": "4 hafta önceki satış", "lag_8w": "8 hafta önceki satış",
    "lag_13w": "13 hafta önceki satış", "roll_std_4w": "4 hafta oynaklığı", "trend_4w_vs_13w": "Kısa/orta dönem trend", "cv_13w": "Değişkenlik (CV)",
    "price_rel_13w": "Fiyat / 13 hafta ort.", "snap_days": "SNAP günü sayısı", "event_days": "Etkinlik günü sayısı", "has_sporting": "Spor etkinliği",
    "has_cultural": "Kültürel etkinlik", "has_national": "Ulusal bayram", "has_religious": "Dinî bayram", "month_sin": "Mevsimsellik (ay)",
    "month_cos": "Mevsimsellik (ay)", "week_sin": "Mevsimsellik (hafta)", "week_cos": "Mevsimsellik (hafta)", "avg_temp_c": "Ortalama sıcaklık",
    "total_precip_mm": "Toplam yağış", "rainy_days": "Yağışlı gün sayısı", "store_id": "Mağaza", "cat_id": "Kategori", "dc_id": "Dağıtım merkezi",
}


def bucket_of(pred: float) -> str:
    for lo, hi, name in BUCKETS:
        if lo < pred <= hi:
            return name
    return "60+"


def interval(pred: float, zone: str, cat: str, quantiles: pd.DataFrame) -> Dict[str, float]:
    """Nokta tahmin etrafında P10/P25/P50/P75/P90 (adet, ≥0)."""
    b = bucket_of(pred)
    q = quantiles[(quantiles.warehouse_zone == zone) & (quantiles.cat_id == cat) & (quantiles.pred_bucket == b)]
    if q.empty:
        q = quantiles[(quantiles.cat_id == cat) & (quantiles.pred_bucket == b)]
    if q.empty:
        sd = max(1.0, 0.5 * pred)
        return {"p10": max(0.0, pred - 1.28 * sd), "p25": max(0.0, pred - 0.67 * sd), "p50": pred, "p75": pred + 0.67 * sd, "p90": pred + 1.28 * sd, "n": 0}
    r = q.iloc[0]
    return {f"p{k}": max(0.0, pred + float(r[f"q{k}"])) for k in ("10", "25", "50", "75", "90")} | {"n": int(r["n"])}


def explain(bundle: dict, X_one: pd.DataFrame, top: int = 8) -> pd.DataFrame:
    """Özellik katkıları (log-uzayı) → çarpan ve yüzde etkisi; ilk `top` + 'diğer'."""
    X = X_one[bundle["feature_cols"]].copy()
    for c in bundle["cat_cols"]:
        X[c] = pd.Categorical(X[c].astype(str), categories=bundle["cat_categories"][c])
    for c in bundle["num_cols"]:
        X[c] = X[c].astype("float32")
    contrib = np.asarray(bundle["model"].predict(X, pred_contrib=True))[0]
    feats = list(bundle["feature_cols"])
    base_log, fc = float(contrib[-1]), contrib[:-1]
    df = pd.DataFrame({"feature": feats, "contrib_log": fc})
    df["abs"] = df.contrib_log.abs()
    df = df.sort_values("abs", ascending=False)
    head, tail = df.head(top).copy(), df.iloc[top:]
    if len(tail):
        head = pd.concat([head, pd.DataFrame([{"feature": "diğer (%d özellik)" % len(tail), "contrib_log": float(tail.contrib_log.sum()), "abs": 0}])])
    head["label"] = head.feature.map(lambda f: FEATURE_TR.get(f, f))
    head["factor"] = np.exp(head.contrib_log)
    head["effect_pct"] = (head.factor - 1.0) * 100.0
    head.attrs["base_units"] = math.exp(base_log)
    head.attrs["pred_units"] = math.exp(base_log + float(fc.sum()))
    return head.reset_index(drop=True)


def waterfall_figure(exp_df: pd.DataFrame, title: str = "Bu tahmin nasıl oluştu?") -> go.Figure:
    base, pred = exp_df.attrs["base_units"], exp_df.attrs["pred_units"]
    fig = go.Figure(go.Waterfall(
        orientation="v", measure=["absolute"] + ["relative"] * len(exp_df) + ["total"],
        x=["Taban (ortalama SKU)"] + exp_df.label.tolist() + ["Tahmin"],
        y=[math.log(max(base, 1e-6))] + exp_df.contrib_log.tolist() + [0],
        text=[f"{base:.1f}"] + [f"×{f:.2f}" for f in exp_df.factor] + [f"{pred:.1f}"], textposition="outside",
        connector={"line": {"color": "#B8D0E8"}}, increasing={"marker": {"color": "#1b7f3b"}}, decreasing={"marker": {"color": "#b42318"}},
        totals={"marker": {"color": "#1F4E79"}},
    ))
    fig.update_layout(title=title, height=380, margin=dict(l=10, r=10, t=50, b=10), yaxis_title="log(adet) — çarpanlar toplanır",
                      xaxis_tickangle=-30, showlegend=False, plot_bgcolor="white")
    return fig


def interval_band_trace(x_label: str, iv: Dict[str, float]) -> List[go.Scatter]:
    """Geçmiş grafiğine eklenecek P10–P90 ve P25–P75 dikey bant izleri."""
    return [
        go.Scatter(x=[x_label, x_label], y=[iv["p10"], iv["p90"]], mode="lines", line=dict(color="#B8D0E8", width=14), name="P10–P90", hoverinfo="skip"),
        go.Scatter(x=[x_label, x_label], y=[iv["p25"], iv["p75"]], mode="lines", line=dict(color="#7FA6CF", width=14), name="P25–P75", hoverinfo="skip"),
    ]
