from trimlight_safety import open_http, read_credentials, require_live

require_live()

from pathlib import Path
import base64
import hashlib
import hmac
import json
import time
import urllib.request
from getpass import getpass

import json

credentials_path = Path.home() / ".config/trimlight/credentials.json"
credentials = read_credentials(credentials_path)

client_id = credentials["client_id"]
client_secret = credentials["client_secret"]

timestamp = str(int(time.time() * 1000))
message = f"Trimlight|{client_id}|{timestamp}"

signature = base64.b64encode(
    hmac.new(
        client_secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256
    ).digest()
).decode("ascii")

url = "https://trimlight.ledhue.com/trimlight/v1/oauth/resources/devices"

headers = {
    "Authorization": signature,
    "S-ClientId": client_id,
    "S-Timestamp": timestamp
}

request = urllib.request.Request(url, headers=headers)

try:
    with open_http(request) as response:
        data = json.load(response)

    if data.get("code") == 0:
        payload = data.get("payload") or {}
        print("\nAPI authenticated successfully!")
        print("Controllers found:", payload.get("total", 0))

        for device in payload.get("data") or []:
            print("\nController:", device.get("name"))
            print("Online:", device.get("connectivity") == 1)
            print("Firmware:", device.get("fwVersionName"))
    else:
        print("API response:", data.get("code"), data.get("desc"))

except Exception as error:
    print("Connection error:", error)
