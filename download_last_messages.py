import requests
import json

API_KEY = "Add your API key"
APP_ID = "Add your application ID"
DEVICE_ID = "Add your end device ID"
REGION = "eu1"

url = (
    f"https://{REGION}.cloud.thethings.network/api/v3/as/applications/"
    f"{APP_ID}/packages/storage/uplink_message"
)

headers = {
    "Authorization": f"Bearer {API_KEY}",
}

params = {
    "limit": 100,            # number of messages
    "device_ids.device_id": DEVICE_ID
}

r = requests.get(url, headers=headers, params=params)
r.raise_for_status()
with open("out.jsonl", "w") as f:

  f.write(r.text)
