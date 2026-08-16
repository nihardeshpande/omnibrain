from fastapi import FastAPI
from pydantic import BaseModel
from agent_graph import app as agent_app

api = FastAPI()

class QuestionRequest(BaseModel):
    question: str

class AnswerResponse(BaseModel):
    answer: str
    route: str
    sql_query: str | None = None
    image_used: str | None = None
    source_pages: list | None = None

@api.post("/ask", response_model=AnswerResponse)
def ask_question(request: QuestionRequest):
    result = agent_app.invoke({"question": request.question})
    return AnswerResponse(
        answer=result["answer"],
        route=result["route"],
        sql_query=result.get("sql_query"),
        image_used=result.get("image_used"),
        source_pages=result.get("source_pages")
    )