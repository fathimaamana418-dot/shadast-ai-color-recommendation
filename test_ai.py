
import os
from openai import OpenAI

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    print("ERROR: API key not found.")
else:
    try:
        client = OpenAI(
            api_key=api_key,
            max_retries=0,
            timeout=30.0
        )

        response = client.responses.create(
            model="gpt-4o-mini",
            input="Reply with exactly: Shadast AI connected."
        )

        print("SUCCESS:", response.output_text)

    except Exception as error:
        print("Error type:", type(error).__name__)
        print("Message:", str(error))

        response = getattr(error, "response", None)

        if response is not None:
            print("Status:", response.status_code)
            print("Content type:", response.headers.get("content-type"))
            print("Server:", response.headers.get("server"))
            print("Cloudflare Ray ID:", response.headers.get("cf-ray"))
            print("Request ID:", response.headers.get("x-request-id"))
            print("Response body:", repr(response.text))