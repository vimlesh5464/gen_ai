# apps/streamlit_rag_ai.py
import os
import tempfile
from dotenv import load_dotenv
load_dotenv()

import streamlit as st
from langchain_community.document_loaders import PyPDFDirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_groq import ChatGroq
from langchain_community.vectorstores import InMemoryVectorStore
from langchain.agents import create_agent
from langchain.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from fpdf import FPDF

# ----------------------
# Session state defaults
# ----------------------
if "document_uploaded" not in st.session_state:
    st.session_state.document_uploaded = False

if "agent" not in st.session_state:
    st.session_state.agent = None

if "vector_store" not in st.session_state:
    st.session_state.vector_store = None

if "messages" not in st.session_state:
    st.session_state.messages = []

if "uploaded_files" not in st.session_state:
    st.session_state.uploaded_files = []

# ----------------------
# Helper functions
# ----------------------
def process_document(temp_dir):
    """Load PDFs, split into chunks, create embeddings, and agent."""
    loader = PyPDFDirectoryLoader(temp_dir)
    docs = loader.load()

    if not docs:
        st.error("No documents found in upload.")
        return

    # Split into chunks
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    docs = splitter.split_documents(documents=docs)

    # Create vector store
    embeddings = OpenAIEmbeddings(model="text-embedding-3-large")
    vector_db = InMemoryVectorStore.from_documents(documents=docs, embedding=embeddings)
    st.session_state.vector_store = vector_db

    # LLM and tool
    llm = ChatGroq(model="openai/gpt-oss-20b")

    @tool
    def retrieve_context(query: str):
        """Retrieve relevant context from vector store."""
        context = ""
        docs = vector_db.similarity_search(query=query, k=3)
        for doc in docs:
            context += doc.page_content + "\n\n"
        return context

    # System prompt
    system_prompt = """You are a helpful assistant that answers questions using retrieved context.
    ALWAYS use the `retrieve_context` tool for questions that require knowledge from uploaded documents."""

    # Memory
    memory = InMemorySaver()

    # Create agent
    agent = create_agent(
        model=llm,
        tools=[retrieve_context],
        system_prompt=system_prompt,
        checkpointer=memory
    )

    st.session_state.agent = agent
    st.session_state.document_uploaded = True

# ----------------------
# Export chat to PDF
# ----------------------
def export_chat_to_pdf(messages, filename="chat_history.pdf"):
    pdf = FPDF()
    pdf.add_page()
    # Use a TTF font for Unicode support (download NotoSans-Regular.ttf or similar)
    font_path = "NotoSans-Regular.ttf"
    if not os.path.exists(font_path):
        st.warning("NotoSans-Regular.ttf not found. Please download it for proper Unicode support.")
        font_path = None
    if font_path:
        pdf.add_font("NotoSans", "", font_path, uni=True)
        pdf.set_font("NotoSans", size=12)
    else:
        pdf.set_font("Helvetica", size=12)  # fallback

    for msg in messages:
        role = msg["role"].upper()
        content = msg["content"]
        # Replace problematic characters if font fails
        content = content.replace("\u2013", "-").replace("\u201c", '"').replace("\u201d", '"')
        pdf.multi_cell(0, 8, txt=f"{role}: {content}\n")

    pdf.output(filename)
    return filename

# ----------------------
# Streamlit UI
# ----------------------
st.title("📄 AI Document Assistant (Improved)")

# Upload UI
if not st.session_state.document_uploaded:
    uploaded_files = st.file_uploader(
        "Upload PDF files",
        type=["pdf"],
        accept_multiple_files=True
    )

    if uploaded_files:
        st.session_state.uploaded_files = [file.name for file in uploaded_files]
        with st.spinner("Processing documents..."):
            with tempfile.TemporaryDirectory() as tmpdirname:
                for file in uploaded_files:
                    file_path = os.path.join(tmpdirname, file.name)
                    with open(file_path, "wb") as f:
                        f.write(file.getvalue())
                process_document(tmpdirname)
                st.success("Documents processed successfully!")

# Chat UI
if st.session_state.document_uploaded and st.session_state.agent:
    st.subheader("💬 Chat with your documents")

    # Display uploaded files
    st.info(f"Uploaded Documents: {', '.join(st.session_state.uploaded_files)}")

    # Display previous messages
    for message in st.session_state.messages:
        role = message.get("role")
        content = message.get("content")
        st.chat_message(role).markdown(content)

    # Input
    query = st.chat_input("Ask anything about the uploaded documents...")
    if query:
        st.session_state.messages.append({"role": "user", "content": query})
        st.chat_message("user").markdown(query)

        try:
            response = st.session_state.agent.invoke(
                {"messages": [{"role": "user", "content": query}]},
                {"configurable": {"thread_id": 1}}
            )
            answer = response["messages"][-1].content
            st.chat_message("ai").markdown(answer)
            st.session_state.messages.append({"role": "ai", "content": answer})
        except Exception as e:
            st.error(f"Error generating response: {e}")

    # Summarization / Key points extraction
    if st.button("📌 Generate Summary / Key Points"):
        try:
            summary_prompt = "Summarize the uploaded documents and provide key points."
            summary_resp = st.session_state.agent.invoke(
                {"messages": [{"role": "user", "content": summary_prompt}]},
                {"configurable": {"thread_id": 2}}
            )
            summary = summary_resp["messages"][-1].content
            st.markdown(f"### 📝 Summary / Key Points\n{summary}")
        except Exception as e:
            st.error(f"Error generating summary: {e}")

    # Export chat
    if st.button("💾 Export Chat History as PDF"):
        pdf_file = export_chat_to_pdf(st.session_state.messages)
        with open(pdf_file, "rb") as f:
            st.download_button(
                label="Download PDF",
                data=f,
                file_name="chat_history.pdf",
                mime="application/pdf"
            )