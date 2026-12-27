import os
import time

import httpx
import pandas as pd
import streamlit as st

BASE = os.getenv("GATEWAY_URL", "http://localhost:8000")

st.set_page_config(page_title="LLM Gateway Control Room", layout="wide")
st.title("🧠 AcmeCorp AI — LLM Gateway Control Room")
st.caption("Live simulator: budgets, rate limits, provider failover, chaos mode")


def get(path):
    try:
        return httpx.get(f"{BASE}{path}", timeout=2.0).json()
    except Exception as e:
        st.error(f"Cannot reach gateway: {e}")
        return None


def post(path, json=None, params=None, headers=None):
    try:
        return httpx.post(f"{BASE}{path}", json=json, params=params, headers=headers, timeout=5.0)
    except Exception:
        return None


auto_refresh = st.sidebar.toggle("Auto-refresh (1.5s)", value=True)
st.sidebar.caption(f"Gateway: `{BASE}`")


def render_dashboard():
    data = get("/stats")
    events = get("/events")

    if not data:
        st.stop()

    stats = data["stats"]
    teams = data["teams"]
    providers = data["providers"]

    # ============ TOP METRICS ============
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Requests", stats["total_requests"])
    c2.metric("Errors", stats["total_errors"])
    c3.metric("Fallbacks", stats["total_fallbacks"])
    c4.metric("Total Cost", f"${stats['total_cost']:.2f}")
    c5.metric("Rate Limited", stats["rate_limited"])

    st.divider()

    # ============ TWO COLUMNS: controls + alerts ============
    left, right = st.columns([2, 1])

    with left:
        st.subheader("🎮 Controls")

        cc1, cc2, cc3 = st.columns(3)
        for col, p in zip([cc1, cc2, cc3], providers):
            status = "🔴 CRASHED" if p["crashed"] else "🟢 OK"
            with col:
                st.write(f"**{p['name']}** {status}")
                btn_label = "Recover" if p["crashed"] else "Crash"
                if st.button(btn_label, key=f"btn_{p['name']}"):
                    post(f"/control/provider/{p['name']}", json={"crashed": not p["crashed"]})
                    st.rerun()

        st.write("")
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            if st.button("🚀 Send 50 mixed requests"):
                keys = ["sk-team-marketing", "sk-team-support", "sk-team-research"]
                for i in range(50):
                    post("/v1/chat", params={"prompt": "hello"}, headers={"X-Api-Key": keys[i % 3]})
                st.success("Sent 50 requests")
                st.rerun()
        with sc2:
            if st.button("💥 Chaos Mode (crash A + burst)"):
                post("/control/provider/ProviderA", json={"crashed": True})
                keys = ["sk-team-marketing", "sk-team-support", "sk-team-research"]
                for i in range(80):
                    post("/v1/chat", params={"prompt": "chaos"}, headers={"X-Api-Key": keys[i % 3]})
                st.success("Chaos fired")
                st.rerun()
        with sc3:
            if st.button("🔄 Reset Everything"):
                post("/control/reset")
                st.success("Reset done")
                st.rerun()

    with right:
        st.subheader("📰 Live Alerts")
        evs = events["events"] if events else []
        if evs:
            df = pd.DataFrame(evs)
            df["time"] = df["ts"].apply(lambda t: time.strftime("%H:%M:%S", time.localtime(t)))
            for _, row in df.head(15).iterrows():
                icon = {"ok": "✅", "warn": "⚠️", "error": "❌"}.get(row["kind"], "•")
                st.write(f"`{row['time']}` {icon} {row['message']}")
        else:
            st.write("No events yet. Click a button to fire traffic.")

    st.divider()

    # ============ TEAM SPEND BARS ============
    st.subheader("💰 Team Budgets")
    team_df = pd.DataFrame([
        {
            "Team": t["name"],
            "Spent": t["spent"],
            "Budget": t["budget"],
            "Remaining": round(t["budget"] - t["spent"], 4),
            "Utilization %": round((t["spent"] / t["budget"]) * 100, 1),
        }
        for t in teams.values()
    ])
    st.dataframe(team_df, width="stretch")
    st.bar_chart(team_df.set_index("Team")[["Spent", "Budget"]])

    # ============ COST PROPHET (unique feature) ============
    st.subheader("🔮 Cost Prophet")
    if stats["total_requests"] > 0:
        avg_cost_per_req = stats["total_cost"] / stats["total_requests"]
        st.write(f"Avg cost per request: **${avg_cost_per_req:.4f}**")
        for t in teams.values():
            remaining = t["budget"] - t["spent"]
            if remaining <= 0:
                st.write(f"🚫 **{t['name']}** is OVER budget")
            elif avg_cost_per_req > 0:
                reqs_left = int(remaining / avg_cost_per_req)
                st.write(f"**{t['name']}** can handle ~{reqs_left} more requests before hitting budget")
    else:
        st.write("Fire some traffic to see predictions.")


if auto_refresh:
    st.fragment(run_every=1.5)(render_dashboard)()
else:
    render_dashboard()
