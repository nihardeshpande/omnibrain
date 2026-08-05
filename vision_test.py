import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
client = genai.Client(api_key = os.getenv("GOOGLE_API_KEY"))

with open("page_8.png", "rb") as f:
    image_bytes = f.read()

prompt = """Look at  this chart image carefully. It contains two bar charts.
for each chart report:
    - The chart title
    - The bar values shown(with year labels)
    - The percentage change annotation shown
    
    be precise with the numbers - read them exactly as shown, 
    dont round or estimate. """

response = client.models.generate_content(
    model="models/gemini-3.5-flash",
    contents = [
        types.Part.from_bytes(data = image_bytes, mime_type = "image/png"),
        prompt
    ]
)

print(response.text)