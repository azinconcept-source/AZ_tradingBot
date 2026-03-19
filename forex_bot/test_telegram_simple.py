import requests
TOKEN = "8547121735:AAGOWtllrHKHaw_Doj2P4rXQizPEn7yEGZ4"
CHAT_ID = "6034291580"

print(f"Sending simple text alert to CHAT_ID: {CHAT_ID}...")
url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
payload = {
    "chat_id": CHAT_ID,
    "text": "Forex Bot Test: Plain Text Connection Check",
}
resp = requests.post(url, json=payload, timeout=10)
print(f"Status: {resp.status_code}")
print(f"Response: {resp.text}")
if resp.status_code == 200:
    print("Success!")
else:
    print("Failed.")
