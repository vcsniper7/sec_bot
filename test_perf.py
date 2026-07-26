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

# --- XML Parsing Performance ---
# Benchmark early return optimization on a form 4 that doesn't have a 'P' (purchase) code
xml_url = "https://www.sec.gov/Archives/edgar/data/1516513/000186332826000002/wk-form4_1784944775.xml"
xml_res = session.get(xml_url)
content = xml_res.content

from bs4 import BeautifulSoup, SoupStrainer

# Without early return (parsing full DOM)
start = time.time()
for _ in range(100):
    strainer = SoupStrainer(
        ["issuerTradingSymbol", "rptOwnerName", "nonDerivativeTransaction"]
    )
    xml_soup = BeautifulSoup(content, "lxml-xml", parse_only=strainer)
    transactions = xml_soup.find_all("nonDerivativeTransaction")
    for trade in transactions:
        code_tag = trade.find("transactionCode")
        if code_tag and code_tag.text == "P":
            pass
end = time.time()
print(f"XML parse without early return (100 runs): {end - start:.4f} seconds")

# With early return (fast string matching)
start = time.time()
for _ in range(100):
    if b"<transactionCode>P</transactionCode>" not in content:
        continue
    strainer = SoupStrainer(
        ["issuerTradingSymbol", "rptOwnerName", "nonDerivativeTransaction"]
    )
    xml_soup = BeautifulSoup(content, "lxml-xml", parse_only=strainer)
    transactions = xml_soup.find_all("nonDerivativeTransaction")
    for trade in transactions:
        code_tag = trade.find("transactionCode")
        if code_tag and code_tag.text == "P":
            pass
end = time.time()
print(f"XML parse with early return (100 runs): {end - start:.4f} seconds")
