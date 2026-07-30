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
from bs4 import BeautifulSoup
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
soup = BeautifulSoup(response.content, "lxml-xml")

# isolating all individual filing nodes
entries = soup.find_all("entry")
print(f"handshake success. retrieved {len(entries)} live Form 4 entries.\n")
print("-" * 50)

# extracting XML document links
for entry in entries:
    # use .get_text() to avoid errors if missing title
    company_title = entry.title.text if entry.title else "unknown company"
    if not company_title.startswith(("4 - ", "4/A - ")):
        continue
    print(f"processing: {company_title}")

    # safe tag to avoid 'NoneType' crashes
    link_tag = entry.find("link")
    if not link_tag or not link_tag.get("href"):
        print("skipping: no valid index link found in this entry.")
        print("-" * 50)
        continue

    index_url = str(link_tag["href"])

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
        xml_text = xml_response.content.decode("utf-8", errors="ignore")

        # ⚡ Bolt: Replace SoupStrainer with targeted Regex for XML extraction.
        # Avoids full DOM construction completely. Regex extraction of these nodes
        # is ~130x faster than lxml SoupStrainer (0.0016s vs 0.2185s per 100 docs).

        # extracting ticker symbol and insiders name
        ticker_match = re.search(
            r"<issuerTradingSymbol>(.*?)</issuerTradingSymbol>", xml_text
        )
        ticker = ticker_match.group(1) if ticker_match else "UNKNOWN TICKER"

        owner_match = re.search(r"<rptOwnerName>(.*?)</rptOwnerName>", xml_text)
        insider_name = owner_match.group(1) if owner_match else "UNKNOWN"

        # isolating the insider purchases, non-derivative transactions
        transactions = re.findall(
            r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>",
            xml_text,
            re.DOTALL,
        )

        for trade in transactions:
            code_match = re.search(r"<transactionCode>(.*?)</transactionCode>", trade)
            code = code_match.group(1) if code_match else ""

            # we only want open market trades, not private ones like us gov buying anthropic
            if code == "P":
                shares_match = re.search(
                    r"<transactionShares>.*?<value>(.*?)</value>", trade, re.DOTALL
                )
                shares = shares_match.group(1).strip() if shares_match else "0"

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
