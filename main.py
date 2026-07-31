# dependencies = [
#   "requests",
#   "beautifulsoup4",
#   "pandas",
#   "tabulate",
#   "python-dotenv",
#   "lxml"
# ]

import os
import re

import pandas as pd
import requests
from bs4 import BeautifulSoup, SoupStrainer
from dotenv import load_dotenv

# this list holds valid purchase data
cluster_buy_list = []

# loading variables from local .env file along with email string
load_dotenv()
sec_email = os.getenv("SEC_EMAIL")
sec_name = os.getenv("SEC_NAME")

# identification header for SEC.gov along with executing the verification handshake
headers = {"User-Agent": f"{sec_name} ({sec_email})"}

# ⚡ Bolt: Using requests.Session() for connection pooling.
# This reduces TCP handshakes and SSL negotiation overhead on repeated
# requests to the same host (sec.gov), making the script significantly faster.
session = requests.Session()
session.headers.update(headers)

url = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=4&company=&dateb=&owner=include&start=0&count=100&output=atom"

# fetch and parse main ATOM feed
response = session.get(url)

# ⚡ Bolt: Use Regex for parsing the ATOM feed to avoid the high overhead of building a full DOM.
# This makes iterating through feed entries nearly instantaneous compared to BeautifulSoup parsing.
content_str = response.content.decode("utf-8", errors="ignore")

# Using re.finditer to isolate individual entry text blocks without creating large arrays
entries = list(re.finditer(r"<entry>(.*?)</entry>", content_str, re.DOTALL))
print(f"handshake success. retrieved {len(entries)} live Form 4 entries.\n")
print("-" * 50)

# extracting XML document links
for entry_match in entries:
    entry_text = entry_match.group(1)

    # ⚡ Bolt: Fast Regex extraction to get the title and index link
    title_match = re.search(r"<title[^>]*>(.*?)</title>", entry_text)
    company_title = title_match.group(1) if title_match else "unknown company"

    if not company_title.startswith(("4 - ", "4/A - ")):
        continue
    print(f"processing: {company_title}")

    link_match = re.search(r'<link[^>]*href="([^"]+)"', entry_text)
    if not link_match:
        print("skipping: no valid index link found in this entry.")
        print("-" * 50)
        continue

    index_url = link_match.group(1)

    # request the specific filing index page
    index_response = session.get(index_url)

    # ⚡ Bolt: Fast Regex extraction avoids parsing full HTML for a single link
    content_str = index_response.content.decode("utf-8", errors="ignore")
    match = re.search(r'href=[\'"]([^\'"]+\.xml)[\'"]', content_str)

    if match:
        # constructing absolute URL path
        full_xml_url = f"https://www.sec.gov{match.group(1)}"
        print(f"true XML URL found: {full_xml_url}")

        # fetching individual form 4 XML
        xml_response = session.get(full_xml_url)

        # ⚡ Bolt: Use SoupStrainer to only parse the tags we need (faster + less memory)
        strainer = SoupStrainer(
            ["issuerTradingSymbol", "rptOwnerName", "nonDerivativeTransaction"]
        )
        xml_soup = BeautifulSoup(xml_response.content, "lxml-xml", parse_only=strainer)

        # extracting ticker symbol and insiders name
        ticker_tag = xml_soup.find("issuerTradingSymbol")
        ticker = ticker_tag.text if ticker_tag else "UNKNOWN TICKER"

        owner_tag = xml_soup.find("rptOwnerName")
        insider_name = owner_tag.text if owner_tag else "UNKNOWN"

        # isolating the insider purchases, non-derivative transactions
        transactions = xml_soup.find_all("nonDerivativeTransaction")

        for trade in transactions:
            code_tag = trade.find("transactionCode")
            code = code_tag.text if code_tag else ""

            # we only want open market trades, not private ones like us gov buying anthropic
            if code == "P":
                shares_tag = trade.find("transactionShares")
                value_tag = shares_tag.find("value") if shares_tag else None
                shares = value_tag.text if value_tag else "0"

                print(
                    f"purchase found: {insider_name} bought {shares} shares of {ticker}"
                )

                # dropping our clean data into the hopper for Pandas
                cluster_buy_list.append(
                    {"ticker": ticker, "insider": insider_name, "shares": float(shares)}
                )

    else:
        print("No raw XML file layout found on this index directory.")

    print("-" * 50)

# telegram integration/Pandas formatting


def send_telegram_alert(buy_list):
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    telegram_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    # halt if the list is empty(no cluster buys today)
    if not buy_list:
        print(
            "no cluster buys in this batch, sending a telegram message to let user know the script ran."
        )
        payload = {
            "chat_id": chat_id,
            "text": "No SEC form 4 filings as of now",
            "parse_mode": "MarkdownV2",
        }
        session.post(telegram_url, json=payload)
        return
    # making the cluster_buy_list into a Pandas dataframe plus formatting into .md
    df = pd.DataFrame(buy_list)

    message_text = df.to_markdown(index=False)
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    # constructing telegram api endpoint, wrapping the payload in triple backticks, since that is how .md formats codeblocks

    telegram_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": f"**SEC form 4 cluster buy detected** \n```text\n{message_text}\n```",
        "parse_mode": "MarkdownV2",
    }

    # POST request to your phone
    telegram_response = session.post(telegram_url, json=payload)

    # printing server response to verify successful delivery
    if telegram_response.status_code == 200:
        print("telegram alert sent successfully.")
    else:
        print(
            "telegram alert failed to send. Error Code: {telegram_response.status_code}"
        )
        print(telegram_response.text)


send_telegram_alert(cluster_buy_list)
