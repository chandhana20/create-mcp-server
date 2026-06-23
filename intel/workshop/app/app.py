import os

import streamlit as st
from databricks.sdk import WorkspaceClient

st.set_page_config(page_title="Intel Corp-Planning Copilot", page_icon="🧠")
st.title("Intel Products — Corp-Planning Copilot")
st.caption("Supervisor over your Genie space + the Supply Chain golden space.")

ENDPOINT = os.environ.get("SUPERVISOR_ENDPOINT", "")
if not ENDPOINT:
    st.error("Set the SUPERVISOR_ENDPOINT env var (see app.yaml) to your MAS serving endpoint.")
    st.stop()

w = WorkspaceClient()

if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.subheader("Try the storyline question")
    if st.button("Connect the DCAI demand spike to the gross-margin miss"):
        st.session_state.pending = (
            "Connect the DCAI demand spike to the gross-margin miss. "
            "Where are we capacity-constrained and what's the margin impact?"
        )

for m in st.session_state.messages:
    st.chat_message(m["role"]).write(m["content"])

prompt = st.chat_input("Ask across Sales/Finance and Supply Chain…")
prompt = prompt or st.session_state.pop("pending", None)

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.chat_message("user").write(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Routing across Genie spaces…"):
            resp = w.serving_endpoints.query(
                name=ENDPOINT,
                messages=[{"role": m["role"], "content": m["content"]}
                          for m in st.session_state.messages],
            )
            answer = resp.choices[0].message.content if resp.choices else str(resp.as_dict())
        st.write(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})
