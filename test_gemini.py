
import os
from google import genai

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("API key not found.")
    print("We need to set GEMINI_API_KEY in the terminal.")
else:
    try:
        client = genai.Client(api_key=api_key)

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                "You are Shadast, an AI colour recommendation assistant. "
                "For the base colour #608040, recommend one aesthetically "
                "harmonious contrast colour. Return a HEX code and a "
                "short explanation."
            )
        )

        print("SUCCESS: Gemini AI connected!")
        print(response.text)

    except Exception as error:
        print("Gemini request failed.")
        print("Error type:", type(error).__name__)
        print("Error details:", str(error))