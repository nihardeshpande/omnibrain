import streamlit as st
import requests

st.title("OmniBrain")
st.caption("Agentic Multi-Modal RAG Orchestrator")

question = st.text_input("Ask a question about United Airlines:")

if question:
    with st.spinner("Thinking..."):
        response = requests.post(
            "http://127.0.0.1:8000/ask",
            json={"question": question}
        )
        result = response.json()

    st.write(f"**Answer:** {result['answer']}")

    with st.expander("🧠 Agent's thought process"):
        st.write(f"**Routed to:** `{result['route']}`")

        if result.get("sql_query"):
            st.write("**Generated SQL query:**")
            st.code(result["sql_query"], language="sql")

        if result.get("image_used"):
            st.write("**Referenced chart:**")
            st.image(result["image_used"], caption=result["image_used"])