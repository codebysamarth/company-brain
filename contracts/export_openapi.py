import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.main import app

def export_spec():
    os.makedirs("contracts", exist_ok=True)
    openapi_schema = app.openapi()
    with open("contracts/openapi.json", "w", encoding="utf-8") as f:
        json.dump(openapi_schema, f, indent=2)
    print("OpenAPI schema successfully exported to contracts/openapi.json")

if __name__ == "__main__":
    export_spec()
