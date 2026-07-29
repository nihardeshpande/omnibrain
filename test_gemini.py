import os
from dotenv import load_dotenv
from google import genai

load_dotenv()
client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))

MODEL_NAME = "models/gemini-3.5-flash"

response = client.models.generate_content(
    model=MODEL_NAME,
    contents="In one sentence, what is Retrieval-Augmented Generation?"
)

print(response.text)