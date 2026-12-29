"""The web page: upload, ask, work the queue, read the audit log. It only talks to the API.

uv run streamlit run ui/app.py      (FINLENS_API points at the API, default http://localhost:8000)"""
import os

import requests
import streamlit as st

API = os.environ.get("FINLENS_API", "http://localhost:8000")

st.set_page_config(page_title="FinLens", layout="wide")
st.title("FinLens")
st.caption("Invoice checking on synthetic data. Do not upload real documents.")


def call(method: str, path: str, **kwargs):
    """The reply, or None after showing why not."""
    try:
        # The API limits wrong logins by visitor, so it needs to know who is asking.
        visitor = st.context.headers.get("X-Forwarded-For") or st.context.ip_address or "local"
        response = requests.request(method, API + path, auth=st.session_state.auth, timeout=300,
                                    headers={"X-Forwarded-For": visitor}, **kwargs)
    except requests.RequestException:
        st.error("The API is not reachable.")
        return None
    if response.ok:
        return response.json()
    detail = response.json().get("detail") if "json" in response.headers.get("content-type", "") else None
    st.error(f"Error {response.status_code}")
    if detail:
        st.text(detail)  # it can quote a document, so it is not shown as Markdown
    return None


with st.sidebar:
    name = st.text_input("Name")
    password = st.text_input("Password", type="password")
st.session_state.auth = (name, password)
if not (name and password):
    st.info("Log in on the left.")
    st.stop()

upload, questions, queue, log = st.tabs(["Upload", "Ask", "Queue", "Audit log"])

with upload:
    file = st.file_uploader("Invoice or purchase order (PDF)", type="pdf")
    if file and st.button("Check it"):
        with st.spinner("Reading and checking"):
            outcome = call("POST", "/documents", files={"file": (file.name, file.getvalue(), "application/pdf")})
        if outcome:
            if outcome["decision"] == "queued":
                st.warning("Sent to the queue: " + ", ".join(outcome["reasons"]))
            else:
                st.success("Approved")

with questions:
    text = st.text_input("Question", placeholder="What did Monsoon Cloud Services bill in April 2026?")
    if st.button("Ask") and text:
        with st.spinner("Looking"):
            answer = call("POST", "/ask", json={"question": text})
        if answer:
            value = answer["value"]
            if value is None:
                st.info("Not found.")
            else:
                # st.text, never Markdown: these words come from documents.
                st.text(", ".join(value) if isinstance(value, list) else value)
                st.text("Sources: " + ", ".join(f"{s['file']} page {s['page']}" for s in answer["sources"]))
            if answer["query"]:
                st.code(answer["query"], language="sql")

with queue:
    waiting = call("GET", "/reviews")
    if waiting == []:
        st.write("Nothing is waiting.")
    for review in waiting or []:
        left, approve, reject = st.columns([6, 1, 1])
        order = review["payload"] or {}
        left.text(f"{review['filename']}: {', '.join(review['reasons'])}  (from {review['uploader']})")
        if order:
            left.text(f"Order {order['number']}, {order['vendor']}, {order['total']}")
        for column, label, ok in ((approve, "Approve", True), (reject, "Reject", False)):
            pressed = column.button(label, key=f"{label}{review['id']}")
            if pressed and call("POST", f"/reviews/{review['id']}", json={"approve": ok}):
                st.rerun()

with log:
    if st.button("Load the log"):
        st.dataframe(call("GET", "/audit") or [], width="stretch")
