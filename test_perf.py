import time

import requests

headers = {"User-Agent": "BoltPerformanceTest bolt@example.com"}

url = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=4&company=&dateb=&owner=include&start=0&count=10&output=atom"

# Without session
start = time.time()
for _ in range(5):
    requests.get(url, headers=headers)
end = time.time()
print(f"Without session: {end - start:.2f} seconds")

# With session
session = requests.Session()
session.headers.update(headers)
start = time.time()
for _ in range(5):
    session.get(url)
end = time.time()
print(f"With session: {end - start:.2f} seconds")
