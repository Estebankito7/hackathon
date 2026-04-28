from langchain_google_genai import GoogleGenerativeAI

llm = GoogleGenerativeAI(
    model="gemini-2.5-flash",
    google_api_key="AIzaSyBa0xw2h0AbyOhrBWlT5qX6FG7jmjW4x6Y"
)

print(llm.invoke("Hola"))