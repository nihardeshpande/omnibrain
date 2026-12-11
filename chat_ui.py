import streamlit as st
import requests
import os
import json

API_URL = os.getenv("OMNIBRAIN_API_URL", "http://127.0.0.1:8000").rstrip("/")

# ─── Custom CSS ──────────────────────────────────────────────────────
CUSTOM_CSS = """
<style>
/* Hide Streamlit chrome */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
header { visibility: hidden; }
.stDeployButton { display: none !important; }

/* Full-width container */
.block-container {
    padding-top: 0.5rem;
    padding-bottom: 0;
    max-width: 100%;
}

/* Custom scrollbar */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: #061018; }
::-webkit-scrollbar-thumb { background: #1E3A5F; border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: #00D4AA; }

/* Chat message containers */
.chat-message {
    padding: 8px 12px;
    margin: 4px 0;
    border-radius: 6px;
    line-height: 1.5;
    font-size: 0.875rem;
    animation: fadeIn 0.15s ease-out;
}

.user-message {
    background: linear-gradient(135deg, #112236 0%, #0B1A2A 100%);
    border: 1px solid #1E3A5F;
    border-left: 3px solid #3B82F6;
    margin-left: 10%;
}

.assistant-message {
    background: linear-gradient(135deg, #0B1A2A 0%, #061018 100%);
    border: 1px solid #1E3A5F;
    margin-right: 10%;
}

.assistant-message.search { border-left: 3px solid #00D4AA; }
.assistant-message.sql { border-left: 3px solid #3B82F6; }
.assistant-message.vision { border-left: 3px solid #FFB800; }
.assistant-message.refuse { border-left: 3px solid #FF5470; }

/* Route badge */
.route-badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 0.65rem;
    font-weight: 600;
    font-family: 'JetBrains Mono', monospace;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-top: 4px;
}
.route-badge.search { background: rgba(0, 212, 170, 0.15); color: #00D4AA; }
.route-badge.sql { background: rgba(59, 130, 246, 0.15); color: #3B82F6; }
.route-badge.vision { background: rgba(255, 184, 0, 0.15); color: #FFB800; }
.route-badge.refuse { background: rgba(255, 84, 112, 0.15); color: #FF5470; }

/* Code blocks */
.stCodeBlock {
    border: 1px solid #1E3A5F !important;
    border-radius: 6px !important;
    background: #061018 !important;
}
.stCodeBlock code {
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.75rem !important;
    line-height: 1.6 !important;
}

/* Images */
.stImage img {
    border-radius: 4px;
    border: 1px solid #1E3A5F;
    max-height: 300px;
    object-fit: contain;
}

/* Expander */
.streamlit-expanderHeader {
    background: #0B1A2A !important;
    border: 1px solid #1E3A5F !important;
    border-radius: 6px !important;
    font-size: 0.75rem !important;
    font-weight: 600 !important;
}
.streamlit-expanderContent {
    border: 1px solid #1E3A5F !important;
    border-top: none !important;
    border-radius: 0 0 6px 6px !important;
    background: #061018 !important;
    padding: 8px 12px !important;
}

/* Input area */
.stChatInputContainer {
    background: #0B1A2A !important;
    border-top: 1px solid #1E3A5F !important;
    padding: 8px 12px !important;
}
.stChatInput textarea {
    background: #061018 !important;
    border: 1px solid #1E3A5F !important;
    color: #E8F0FA !important;
    font-family: 'IBM Plex Sans', sans-serif !important;
}
.stChatInput textarea:focus {
    border-color: #00D4AA !important;
    box-shadow: 0 0 0 2px rgba(0, 212, 170, 0.2) !important;
}

/* Buttons */
.stButton > button {
    background: #112236 !important;
    border: 1px solid #1E3A5F !important;
    color: #E8F0FA !important;
    border-radius: 4px !important;
    font-size: 0.75rem !important;
    font-weight: 500 !important;
    padding: 4px 12px !important;
    transition: all 0.15s !important;
}
.stButton > button:hover {
    border-color: #00D4AA !important;
    background: #0B1A2A !important;
}
.stButton > button[kind="primary"] {
    background: #00D4AA !important;
    border-color: #00D4AA !important;
    color: #061018 !important;
}

/* Status */
.stStatusWidget {
    border: 1px solid #1E3A5F !important;
    border-radius: 6px !important;
    background: #0B1A2A !important;
}

/* Metrics */
.stMetric {
    background: #0B1A2A !important;
    border: 1px solid #1E3A5F !important;
    border-radius: 6px !important;
    padding: 8px 12px !important;
}

/* Suggestions */
.suggestion-btn {
    background: #112236 !important;
    border: 1px solid #1E3A5F !important;
    color: #8BA4C4 !important;
    border-radius: 4px !important;
    padding: 8px 12px !important;
    font-size: 0.75rem !important;
    transition: all 0.15s !important;
}
.suggestion-btn:hover {
    border-color: #00D4AA !important;
    color: #00D4AA !important;
}

/* Header */
.app-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 12px;
    border-bottom: 1px solid #1E3A5F;
    background: #061018;
    position: sticky;
    top: 0;
    z-index: 100;
}
.app-title {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1rem;
    font-weight: 700;
    color: #E8F0FA;
    letter-spacing: -0.02em;
}
.app-status {
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 0.65rem;
    color: #5A7A9A;
}
.status-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #00D4AA;
    animation: pulse 2s infinite;
}
@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}

/* Chat container */
.chat-scroll {
    height: calc(100vh - 160px);
    overflow-y: auto;
    padding: 12px;
    scroll-behavior: smooth;
}

@keyframes fadeIn {
    from { opacity: 0; transform: translateY(4px); }
    to { opacity: 1; transform: translateY(0); }
}

/* Mobile responsive */
@media (max-width: 640px) {
    .user-message, .assistant-message { margin-left: 0; margin-right: 0; }
    .chat-scroll { height: calc(100vh - 140px); padding: 8px; }
    .app-title { font-size: 0.875rem; }
}
</style>
"""

# ─── Inject CSS ──────────────────────────────────────────────────────
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ─── Page Config ─────────────────────────────────────────────────────
st.set_page_config(
    page_title="OmniBrain",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ─── Session State ───────────────────────────────────────────────────
if "messages" not in st.session_state:
    st.session_state.messages = []

# ─── Header ──────────────────────────────────────────────────────────
st.markdown("""
<div class="app-header">
    <div class="app-title">OMNIBRAIN</div>
    <div class="app-status">
        <span>search</span>
        <span>sql</span>
        <span>vision</span>
        <span>refuse</span>
        <span class="status-dot"></span>
        <span>connected</span>
    </div>
</div>
""", unsafe_allow_html=True)

# ─── Suggestions (empty state) ──────────────────────────────────────
SUGGESTIONS = [
    ("🔍 SEC Filings", "What did United Airlines request from the SEC?"),
    ("📈 Stock Price", "What was UAL's closing price yesterday?"),
    ("📊 Charts", "What does the fleet composition chart show?"),
    ("✈️ Metrics", "How many aircraft does United operate?"),
]

if not st.session_state.messages:
    st.markdown("<div style='padding: 12px;'>", unsafe_allow_html=True)
    cols = st.columns(2)
    for i, (label, prompt) in enumerate(SUGGESTIONS):
        with cols[i % 2]:
            if st.button(label, key=f"sugg_{i}", use_container_width=True):
                st.session_state.messages.append({"role": "user", "content": prompt})
                st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# ─── Chat History ────────────────────────────────────────────────────
st.markdown('<div class="chat-scroll" id="chat-scroll">', unsafe_allow_html=True)

for msg in st.session_state.messages:
    if msg["role"] == "user":
        st.markdown(f"""
        <div class="chat-message user-message">
            <strong>USER</strong><br>{msg["content"]}
        </div>
        """, unsafe_allow_html=True)
    else:
        route = msg.get("route", "search")
        st.markdown(f"""
        <div class="chat-message assistant-message {route}">
            {msg["content"]}
            <div class="route-badge {route}">[{route}]</div>
        </div>
        """, unsafe_allow_html=True)

        # Expandable details
        if msg.get("sql_query"):
            with st.expander("💻 SQL Query", expanded=False):
                st.code(msg["sql_query"], language="sql")
        if msg.get("image_used"):
            with st.expander("📊 Chart Reference", expanded=False):
                st.image(msg["image_used"], caption=msg["image_used"])
        if msg.get("source_pages"):
            with st.expander("📄 Source Pages", expanded=False):
                for p in msg["source_pages"]:
                    st.image(f"sec_page_{p}.png", caption=f"Page {p}", width=250)

st.markdown('</div>', unsafe_allow_html=True)

# Auto-scroll script
st.markdown("""
<script>
    const chatScroll = document.getElementById('chat-scroll');
    if (chatScroll) {
        chatScroll.scrollTop = chatScroll.scrollHeight;
    }
</script>
""", unsafe_allow_html=True)

# ─── Chat Input ──────────────────────────────────────────────────────
prompt = st.chat_input("Ask about United Airlines...", accept_file=True, file_type=["jpg", "jpeg", "png", "pdf"])

if prompt:
    user_text = prompt.text if prompt.text else ""
    files = prompt.files if prompt.files else []

    # Add user message
    st.session_state.messages.append({"role": "user", "content": user_text})

    # Display user message immediately
    st.markdown(f"""
    <div class="chat-message user-message">
        <strong>USER</strong><br>{user_text}
    </div>
    """, unsafe_allow_html=True)

    # Stream response from API
    with st.status("🔍 Routing to agent...", expanded=True) as status:
        try:
            response = requests.post(
                f"{API_URL}/ask/stream",
                json={"question": user_text},
                stream=True,
                timeout=120
            )

            # Create placeholder for streaming answer
            answer_placeholder = st.empty()
            full_answer = ""
            route = "search"
            sql_query = None
            image_used = None
            source_pages = None

            for line in response.iter_lines():
                if line:
                    line = line.decode('utf-8')
                    if line.startswith('data: '):
                        data = json.loads(line[6:])
                        if data.get("type") == "token":
                            full_answer += data["content"]
                            # Update placeholder with streaming text
                            answer_placeholder.markdown(f"""
                            <div class="chat-message assistant-message {route}">
                                {full_answer}▌
                            </div>
                            """, unsafe_allow_html=True)
                        elif data.get("type") == "complete":
                            route = data.get("route", "search")
                            sql_query = data.get("sql_query")
                            image_used = data.get("image_used")
                            source_pages = data.get("source_pages")

            status.update(label=f"✅ Done — {route}", state="complete", expanded=False)

            # Final render without cursor
            answer_placeholder.markdown(f"""
            <div class="chat-message assistant-message {route}">
                {full_answer}
                <div class="route-badge {route}">[{route}]</div>
            </div>
            """, unsafe_allow_html=True)

            # Save assistant message with metadata
            st.session_state.messages.append({
                "role": "assistant",
                "content": full_answer,
                "route": route,
                "sql_query": sql_query,
                "image_used": image_used,
                "source_pages": source_pages
            })

            # Show expandable details
            if sql_query:
                with st.expander("💻 SQL Query", expanded=False):
                    st.code(sql_query, language="sql")
            if image_used:
                with st.expander("📊 Chart Reference", expanded=False):
                    st.image(image_used, caption=image_used)
            if source_pages:
                with st.expander("📄 Source Pages", expanded=False):
                    for p in source_pages:
                        st.image(f"sec_page_{p}.png", caption=f"Page {p}", width=250)

            st.rerun()

        except Exception as e:
            status.update(label="❌ Error", state="error")
            st.error(f"Failed: {e}")