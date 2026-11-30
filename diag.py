import inspect
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

client = AIProjectClient(
    endpoint="https://sachithk-3318-resource.services.ai.azure.com/api/projects/sachithk-3318",
    credential=DefaultAzureCredential()
)

print("=== create_session signature ===")
print(inspect.signature(client.agents.create_session))

print("\n=== SDK api_version ===")
try:
    import azure.ai.projects._client as cl
    src = inspect.getsource(cl)
    lines = [l.strip() for l in src.split('\n') if 'api_version' in l.lower() or ('202' in l and 'preview' in l)]
    print('\n'.join(lines[:15]))
except Exception as e:
    print(f"Error: {e}")
