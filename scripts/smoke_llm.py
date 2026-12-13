from langchain_google_genai import ChatGoogleGenerativeAI
from app import config
from app.tools import search_jobs

llm = ChatGoogleGenerativeAI(model=config.GEMINI_MODEL, temperature=0)
msg = llm.bind_tools([search_jobs]).invoke(
    "Get postings for Python backend engineers in Bangalore, India. Use the tool.")
print("tool_calls:", msg.tool_calls)