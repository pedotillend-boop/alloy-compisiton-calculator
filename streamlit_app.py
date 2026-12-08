"""Streamlit design of the melt charge calculator. Uses the maths in app.py."""
import pandas as pd
import streamlit as st
from werkzeug.datastructures import MultiDict

from app import calculate, number, read_masters, read_targets, suggest

st.set_page_config(page_title="Alloy charge sheet", page_icon="🔥", layout="wide")
st.title("🔥 Alloy charge sheet")

with st.sidebar:
    st.header("Melt setup")
    base = st.text_input("Base metal symbol", "Al").strip().capitalize()
    purity = st.number_input("Base metal purity (%)", 50.0, 100.0, 99.99, format="%.3f")
    weight = st.number_input("Casting weight (g)", 1.0, value=1000.0, step=100.0)

if "masters" not in st.session_state:
    st.session_state.masters = pd.DataFrame([["", ""]], columns=["Name", "Composition"])
    st.session_state.version = 0

left, right = st.columns(2)
with left:
    st.subheader("Required composition")
    wanted_table = st.data_editor(
        pd.DataFrame([["Cu", "4.5", "100"], ["Mg", "1.5", "100"]],
                     columns=["Element", "wt%", "Recovery %"]),
        num_rows="dynamic", hide_index=True, key="targets")


def get_targets():
    pairs = []
    for el, pct, rec in wanted_table.fillna("").values.tolist():
        pairs += [("el", el), ("pct", pct), ("rec", rec)]
    return read_targets(MultiDict(pairs), base)


with right:
    st.subheader("Master alloys")
    if st.button("Suggest master alloys"):
        try:
            st.session_state.masters = pd.DataFrame(
                suggest(base, get_targets()), columns=["Name", "Composition"])
            st.session_state.version += 1
        except ValueError as e:
            st.error(str(e))
    master_table = st.data_editor(
        st.session_state.masters, num_rows="dynamic", hide_index=True,
        key=f"masters_{st.session_state.version}")
    st.caption("Composition example: Cu=50 or Ti=5, B=1")

if st.button("Calculate charge", type="primary"):
    try:
        weights, final, off = calculate(
            base, number(purity, "Purity", 50, 100) / 100, get_targets(),
            read_masters(master_table.fillna("").values.tolist()))
    except ValueError as e:
        st.error(str(e))
    else:
        for column, (name, grams) in zip(st.columns(len(weights)), weights):
            column.metric(name, f"{grams * weight / 1000:.2f} g")
        st.subheader("Charge weights")
        st.dataframe(pd.DataFrame(
            [(n, round(g, 2), round(g * weight / 1000, 2)) for n, g in weights],
            columns=["Material", "For 1000 g", "For your casting (g)"]), hide_index=True)
        st.subheader("Expected composition")
        st.dataframe(pd.DataFrame(
            [(el, round(pct, 3), target) for el, pct, target in final],
            columns=["Element", "Expected wt%", "Required wt%"]), hide_index=True)
        if off:
            st.warning("Off target by more than 2%: " + ", ".join(off))
