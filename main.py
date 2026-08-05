from fastapi import FastAPI
from pydantic import BaseModel
from agent_graph import app as agent_app

api = FastAPI()

class QuestionRequest(BaseModel):
    question: str

@api.post("/ask")
def ask_question(request: QuestionRequest):
    result = agent_app.invoke({"question":request.question})
    return {"answer": result["answer"], "route": result["route"]}