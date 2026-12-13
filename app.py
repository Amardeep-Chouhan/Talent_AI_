from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from scout.model import create_model
from scout.render import markdown
from scout.workflow import build_graph

st.set_page_config(page_title="Talent Market Scout", page_icon="◈")
state = st.session_state

st.title("Talent Market Scout")
st.caption("Research hiring demand, advertised pay and requested skills.")
result = state.get("result", {})
try:
    if not result:
        with st.form("request"):
            request = st.text_input("Who are you hiring and where?", max_chars=800)
            submitted = st.form_submit_button("Research market", type="primary")
        if submitted and not request.strip():
            st.info("Enter a role or location to start.")
        elif submitted:
            state.graph = build_graph(create_model())
            state.config = {"configurable": {"thread_id": uuid4().hex}}
            with st.spinner("Reviewing the request and searching for relevant ads…"):
                state.result = state.graph.invoke({"request": request.strip()}, state.config)
            st.rerun()
    elif result.get("__interrupt__"):
        questions = result["__interrupt__"][0].value
        with st.form("clarify"):
            st.subheader("A little more detail")
            answers = [
                st.text_input(q, key=f"{len(result['dialogue'])}-{i}", max_chars=300)
                for i, q in enumerate(questions)
            ]
            submit = st.form_submit_button("Continue", type="primary")
        if submit and all(a.strip() for a in answers):
            with st.spinner("Continuing your search…"):
                state.result = state.graph.invoke(Command(resume=answers), state.config)
            st.rerun()
        elif submit:
            st.info("Answer each question to continue.")
    else:
        brief = result["brief"]
        report = markdown(brief)
        left, right = st.columns(2)
        left.download_button("Download Markdown", report, "brief.md", "text/markdown")
        right.download_button(
            "Download JSON", brief.model_dump_json(indent=2), "brief.json", "application/json"
        )
        st.markdown(report.removeprefix("# Talent market brief\n\n"))
except RuntimeError as error:
    state.pop("result", None)
    st.error(str(error))
if "graph" in state:
    st.button("New search", on_click=state.clear)
