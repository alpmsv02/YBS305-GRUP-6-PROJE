"""Model değerlendirme görselleri: test penceresi gerçek-vs-tahmin, hata zaman serisi, zamansal CV, özellik önemi."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from .forecast import FEATURE_TR

C_ACT, C_ML, C_BASE = "#1e2a36", "#1F4E79", "#F18F01"


def actual_vs_pred_figure(test_agg: pd.DataFrame, store: str, cat: str) -> go.Figure:
    d = test_agg[(test_agg.store_id == store) & (test_agg.cat_id == cat)].groupby("week_start", as_index=False)[["actual_units", "baseline_units", "champion_units"]].sum()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d.week_start, y=d.actual_units, name="Gerçekleşen", mode="lines+markers", line=dict(color=C_ACT, width=2.5)))
    fig.add_trace(go.Scatter(x=d.week_start, y=d.champion_units, name="LightGBM tahmini", mode="lines+markers", line=dict(color=C_ML, width=2)))
    fig.add_trace(go.Scatter(x=d.week_start, y=d.baseline_units, name="Bölüm 1 (13 hf ort.)", mode="lines+markers", line=dict(color=C_BASE, width=2, dash="dash")))
    wape_ml = (d.actual_units - d.champion_units).abs().sum() / max(d.actual_units.sum(), 1) * 100
    wape_b = (d.actual_units - d.baseline_units).abs().sum() / max(d.actual_units.sum(), 1) * 100
    fig.update_layout(title=f"{store} · {cat} — 8 haftalık hold-out: WAPE LightGBM %{wape_ml:.1f} vs Bölüm 1 %{wape_b:.1f}",
                      height=360, margin=dict(l=10, r=10, t=50, b=10), yaxis_title="Haftalık adet", legend_orientation="h", legend_y=1.12, plot_bgcolor="white")
    return fig


def weekly_error_figure(test_agg: pd.DataFrame) -> go.Figure:
    d = test_agg.groupby("week_start", as_index=False)[["actual_units", "abs_err_baseline", "abs_err_champion"]].sum()
    d["wape_b"] = d.abs_err_baseline / d.actual_units * 100
    d["wape_ml"] = d.abs_err_champion / d.actual_units * 100
    fig = go.Figure()
    fig.add_trace(go.Bar(x=d.week_start, y=d.wape_b, name="Bölüm 1 WAPE %", marker_color=C_BASE))
    fig.add_trace(go.Bar(x=d.week_start, y=d.wape_ml, name="LightGBM WAPE %", marker_color=C_ML))
    fig.update_layout(title="Test haftalarına göre ağ geneli WAPE (mağaza × kategori toplamları)", barmode="group", height=320,
                      margin=dict(l=10, r=10, t=50, b=10), yaxis_title="%", legend_orientation="h", legend_y=1.12, plot_bgcolor="white")
    return fig


def cv_figure(temporal_cv: dict) -> go.Figure:
    f = pd.DataFrame(temporal_cv["folds"])
    fig = go.Figure()
    fig.add_trace(go.Bar(x=[f"Kat {r.fold}<br>hafta {r.val_weeks}" for r in f.itertuples()], y=f.wape_pct, name="WAPE %", marker_color=C_ML,
                         text=[f"%{v:.1f}" for v in f.wape_pct], textposition="outside"))
    fig.add_hline(y=f.wape_pct.mean(), line_dash="dot", line_color=C_BASE, annotation_text=f"ortalama %{f.wape_pct.mean():.1f} ± {f.wape_pct.std():.1f}")
    fig.update_layout(title="3 katlı genişleyen pencere zamansal çapraz doğrulama", height=320, margin=dict(l=10, r=10, t=50, b=10),
                      yaxis_title="WAPE %", plot_bgcolor="white", showlegend=False)
    return fig


def importance_figure(feature_importance: list, top: int = 12) -> go.Figure:
    d = pd.DataFrame(feature_importance).head(top).iloc[::-1]
    d["label"] = d.feature.map(lambda x: FEATURE_TR.get(x, x))
    fig = go.Figure(go.Bar(x=d.importance_pct, y=d.label, orientation="h", marker_color=C_ML, text=[f"%{v:.1f}" for v in d.importance_pct], textposition="outside"))
    fig.update_layout(title=f"Özellik önemi (LightGBM gain, ilk {top})", height=380, margin=dict(l=10, r=40, t=50, b=10), xaxis_title="Toplam kazanç payı (%)", plot_bgcolor="white")
    return fig
