"""Streamlit question console for the offline knowledge base."""

import streamlit as st

from common import DATA, read_rows
from guards import guard
from mock_llm import FALLBACK, REFUSAL
from rag import KnowledgeBase, answer, load_choice

@st.cache_resource
def load_index(strategy):
    return KnowledgeBase(read_rows(DATA / "kb_articles.csv"), strategy)


st.set_page_config(page_title="Airtel Care Assistant", page_icon="☎")
st.title("Airtel Care Assistant")
choice = load_choice()
kb = load_index(choice["strategy"])
if "history" not in st.session_state:
    st.session_state.history = []

question = st.text_input("Ask the care desk", key="question")
if st.button("Ask", key="ask"):
    decision = guard(question)
    if decision != "allow":
        response = f"Blocked: {decision}"
        st.warning(response)
    else:
        retrieved = kb.retrieve(question, choice["k"])
        response = answer(question, retrieved, choice["threshold"])
        if response in (FALLBACK, REFUSAL):
            st.error(response)
        else:
            st.success(response)
            sources = list(dict.fromkeys(chunk.article_id for chunk, _ in retrieved if response in chunk.text))
            st.caption("Source " + ", ".join(sources))
    st.session_state.history.append((question, response))

st.sidebar.header("History")
for original, result in reversed(st.session_state.history):
    st.sidebar.markdown(f"**Question**  \n{original}")
    st.sidebar.markdown(f"**Outcome**  \n{result}")
    st.sidebar.divider()
