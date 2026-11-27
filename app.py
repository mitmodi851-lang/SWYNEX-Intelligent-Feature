"""Streamlit demo:  streamlit run app.py"""
import json
import os

import streamlit as st

from analyzer import analyze_safe, get_client, FeedbackError

st.set_page_config(page_title="Feedback Analyzer", page_icon="💬")
st.title("💬 Customer Feedback Analyzer")
st.caption("Claude API with confidence scoring, error handling and human-review flags")

EXAMPLES = {"(write your own)": ""}
with open(os.path.join("eval", "failure_cases.jsonl"), encoding="utf-8") as f:
    for line in f:
        c = json.loads(line)
        if c["input"] != "__LONG__":
            EXAMPLES[f"Edge case: {c['type']}"] = c["input"]
with open(os.path.join("eval", "dataset.jsonl"), encoding="utf-8") as f:
    for line in list(f)[:4]:
        c = json.loads(line)
        EXAMPLES[f"Sample #{c['id']}: {c['category']}"] = c["input"]

with st.sidebar:
    mock = st.toggle("Offline mock mode (no API key)", value=not os.getenv("ANTHROPIC_API_KEY"))
    prompt_version = st.radio("Prompt version", ["v2", "v1"], help="v2 = detailed rules + example")

choice = st.selectbox("Load an example", list(EXAMPLES))
text = st.text_area("Customer feedback", value=EXAMPLES[choice], height=140)

if st.button("Analyze", type="primary"):
    client = None
    if not mock:
        try:
            client = get_client()
        except FeedbackError as e:
            st.error(str(e))
            st.stop()
    with st.spinner("Analyzing..."):
        r = analyze_safe(text, client=client, mock=mock, prompt_version=prompt_version)

    if not r["ok"]:
        st.error(f"{r['error_type']}: {r['error']}")
    else:
        if r["needs_human_review"]:
            st.warning("Needs human review: " + ", ".join(r["review_reasons"]))
        else:
            st.success("Confident result")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Sentiment", r["sentiment"])
        c2.metric("Category", r["category"])
        c3.metric("Urgency", r["urgency"])
        c4.metric("Confidence", f"{r['confidence']:.0%}")
        st.write("**Summary:**", r["summary"])
        st.write("**Suggested reply:**", r["suggested_reply"])
        st.caption(f"language={r['language']} | source={r['source']} | attempts={r['attempts']}")
        with st.expander("Raw JSON"):
            st.json(r)
