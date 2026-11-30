"""
Terminal client for hotel-chatbot-scienter hosted agent.
Calls the deployed Foundry agent via OpenAI Responses protocol.
"""
import json
import httpx
from azure.identity import DefaultAzureCredential

RESPONSES_ENDPOINT = (
    "https://sachithk-3318-resource.services.ai.azure.com"
    "/api/projects/sachithk-3318"
    "/agents/hotel-chatbot-scienter"
    "/endpoint/protocols/openai/responses"
)

API_VERSION = "v1"

credential = DefaultAzureCredential()


def get_token() -> str:
    return credential.get_token("https://ai.azure.com/.default").token


def call_agent(user_message: str, previous_response_id: str = None) -> dict:
    token = get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {"input": user_message}
    if previous_response_id:
        payload["previous_response_id"] = previous_response_id

    response = httpx.post(
        RESPONSES_ENDPOINT,
        headers=headers,
        json=payload,
        params={"api-version": API_VERSION},
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()


def extract_text(result: dict) -> str:
    for item in result.get("output", []):
        if item.get("type") == "message":
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    return content.get("text", "")
    return json.dumps(result, indent=2)


def main():
    print("hotel-chatbot-scienter — Type 'exit' to quit\n")
    previous_response_id = None

    while True:
        try:
            user_input = input("Guest: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() == "exit":
            print("Goodbye!")
            break

        try:
            result = call_agent(user_input, previous_response_id)
            previous_response_id = result.get("id")
            text = extract_text(result)
            print(f"\nvButler: {text}\n")
        except httpx.HTTPStatusError as e:
            print(f"\nHTTP {e.response.status_code}: {e.response.text}\n")
        except Exception as e:
            print(f"\nError: {type(e).__name__}: {e}\n")


if __name__ == "__main__":
    main()
