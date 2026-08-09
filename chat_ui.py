import streamlit as st
import requests


st.title("OmniBrain")
st.caption("Agentic Multi-Modal RAG  Orchestrator")

question = st.text_input("Ask a question about United Airlines: ")

if question:
    with st.spinner("Thinking..."):
        response = requests.post(
            "http://127.0.0.1:8000/ask",
            json = {"question":question}
        )
        result = response.json(
        )
    st.write(f"**Answer:**{result['answer']}")
    st.caption(f"Routed to: {result['route']}")