import os
from dotenv import load_dotenv

import weaviate
from weaviate.classes.init import Auth

load_dotenv()

client = weaviate.connect_to_weaviate_cloud(
    cluster_url=os.environ["WEAVIATE_URL"],
    auth_credentials=Auth.api_key(os.environ["WEAVIATE_API_KEY"]),
    headers={
        "X-Cohere-Api-Key": os.environ["COHERE_APIKEY"],
    },
)

try:
    collections = client.collections.list_all()
    print("Existing collections on this cluster:")
    for name in collections:
        print(" -", name)
finally:
    client.close()
