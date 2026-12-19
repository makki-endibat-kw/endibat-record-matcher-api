ENDIBAT Record Matcher API

Exact SQL joins miss minor naming differences when merging CRM exports or vendor lists ("Acme Corp Intl." vs "ACME Corporation International"). Sending thousands of rows to an LLM solves that, but it gets slow, costs tokens on every run, and can return slightly different scores each time.

This repository holds the source and OpenAPI spec for a small REST service (POST /v1/match-records) that compares source_records against target_records using fixed deterministic rules instead of probabilistic models.

The same input returns the same match score across repeated runs, with an average response time around ~12.5 ms. Every response also includes a SHA-256 hash so outputs can be verified later. You can adjust match_threshold and review_threshold directly in the request options.

Live endpoint (free tier: 100 requests/month on RapidAPI): [https://rapidapi.com/endibat-rd-endibat-rd-default/api/endibat-record-matcher-api](https://rapidapi.com/endibat-rd-endibat-rd-default/api/endibat-record-matcher-api)

Python example:

```python
import requests

url = "https://endibat-record-matcher-api.p.rapidapi.com/v1/match-records"
headers = {
    "X-RapidAPI-Key": "YOUR_RAPIDAPI_KEY",
    "X-RapidAPI-Host": "endibat-record-matcher-api.p.rapidapi.com",
    "Content-Type": "application/json",
}

payload = {
    "source_records": [
        {
            "id": "1",
            "name": "Acme Corp Intl.",
            "email": "billing@acmecorp.com",
            "domain": "acmecorp.com",
        }
    ],
    "target_records": [
        {
            "id": "101",
            "name": "ACME Corporation International",
            "email": "billing@acmecorp.com",
            "domain": "acmecorp.com",
        }
    ],
    "options": {
        "match_threshold": 0.85,
        "review_threshold": 0.65,
        "max_candidates": 3,
    },
}

res = requests.post(url, json=payload, headers=headers)
print(res.json())
