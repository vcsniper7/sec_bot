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
import time
import pandas as pd
import requests
from requests.adapters import HTTPAdapter, Retry
from bs4 import BeautifulSoup, SoupStrainer
from dotenv import load_dotenv

# this list holds valid purchase data
cluster_buy_list = []

# form type -> list of filing titles, for market moving regulatory paperwork
regulatory_watch = {}

# ticker -> company financials pulled from SEC XBRL data
fin_by_ticker = {}

# loading variables from local .env file along with email string
load_dotenv()
sec_email = os.getenv("SEC_EMAIL")
sec_name = os.getenv("SEC_NAME")

# identification header for SEC.gov along with executing the verification handshake
headers = {
    'User-Agent': f'{sec_name} ({sec_email})',
    'Accept-Encoding': 'gzip, deflate',
}

FEED_URL = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent"
            "&type={form}&company=&dateb=&owner=include&start=0&count={count}&output=atom")

form4_url = FEED_URL.format(form='4', count=100)


def build_session():
    # retries with backoff so a throttled request never hangs the runner forever
    s = requests.Session()
    retries = Retry(total=3,
                    backoff_factor=1.5,
                    status_forcelist=(429, 500, 502, 503, 504),
                    allowed_methods=("GET",))
    s.mount('https://', HTTPAdapter(max_retries=retries))
    return s


session = build_session()

_last_call = 0.0


def polite_get(url):
    # sec.gov fair access limit is 10 req/sec; stay under it or they stall us
    global _last_call
    wait = 0.15 - (time.time() - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.time()
    return session.get(url, headers=headers, timeout=20)


def fetch_feed(form_type, count):
    response = polite_get(FEED_URL.format(form=form_type, count=count))
    return BeautifulSoup(response.content, 'lxml-xml')


# ---------------- financials (XBRL company concept API) ----------------

REVENUE_TAGS = ['Revenues',
                'RevenueFromContractWithCustomerExcludingAssessedTax',
                'SalesRevenueNet']
NET_INCOME_TAGS = ['NetIncomeLoss']


def fmt_money(value):
    if value is None:
        return 'n/a'
    if abs(value) >= 1e9:
        return f"${value / 1e9:.1f}B"
    if abs(value) >= 1e6:
        return f"${value / 1e6:.0f}M"
    return f"${value:,.0f}"


def latest_concept(cik_padded, tag):
    url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik_padded}/us-gaap/{tag}.json"
    r = polite_get(url)
    if r.status_code != 200:
        return None
    vals = r.json().get('units', {}).get('USD')
    if not vals:
        return None
    # most recently filed annual/quarterly figure wins
    latest = max(vals, key=lambda x: x.get('filed', ''))
    return latest.get('val')


def get_financials(cik):
    """key financials for a company CIK: revenue + net income, cached per ticker."""
    cik_padded = str(cik).zfill(10)
    fins = {'revenue': None, 'net income': None}
    try:
        for tag in REVENUE_TAGS:
            fins['revenue'] = latest_concept(cik_padded, tag)
            if fins['revenue'] is not None:
                break
        for tag in NET_INCOME_TAGS:
            fins['net income'] = latest_concept(cik_padded, tag)
            if fins['net income'] is not None:
                break
    except Exception as e:
        print(f"financials lookup failed for CIK {cik_padded}: {e}")
    return fins


# ---------------- regulatory filings that move markets ----------------

# 8-K = material events, S-1 = upcoming IPO registrations,
# 13D = activist stakes over 5%, 13G = passive institutional stakes over 5%
REGULATORY_FORMS = {
    '8-K': 15,
    'S-1': 10,
    'SCHEDULE 13D': 10,
    'SCHEDULE 13G': 10,
}

REGULATORY_LABELS = {
    '8-K': 'Material events (8-K)',
    'S-1': 'Upcoming listings / IPO registrations (S-1)',
    'SCHEDULE 13D': 'Activist stakes >5% (SC 13D)',
    'SCHEDULE 13G': 'Institutional stakes >5% (SC 13G)',
}


def scan_regulatory():
    print("\nscanning market-moving regulatory filings...")
    for form, count in REGULATORY_FORMS.items():
        soup = fetch_feed(form, count)
        titles = []
        for entry in soup.find_all('entry'):
            title = entry.title.text.strip() if entry.title else ''
            filed = entry.updated.text[:10] if entry.updated else ''
            if title:
                titles.append(f"{title} ({filed})")
        regulatory_watch[form] = titles[:8]
        print(f"{REGULATORY_LABELS[form]}: {len(titles)} recent filings found")


# ---------------- form 4 cluster buy scan ----------------

soup = fetch_feed('4', 100)

# isolating all individual filing nodes
entries = soup.find_all('entry')
print(f"handshake success. retrieved {len(entries)} live Form 4 entries.\n")
print("-" * 50)

# extracting XML document links
for entry in entries:
    # use .get_text() to avoid errors if missing title
    company_title = entry.title.text if entry.title else "unknown company"
    if not company_title.startswith(('4 - ', '4/A - ')):
        continue
    print(f"processing: {company_title}")

    # safe tag to avoid 'NoneType' crashes
    link_tag = entry.find('link')
    if not link_tag or not link_tag.get('href'):
        print("skipping: no valid index link found in this entry.")
        print("-" * 50)
        continue

    index_url = str(link_tag['href'])

    # request the specific filing index page
    index_response = polite_get(index_url)

    # fast regex extraction avoids parsing full HTML for a single link
    content_str = index_response.content.decode('utf-8', errors='ignore')
    match = re.search(r'href=[\'"]([^\'"]+\.xml)[\'"]', content_str)

    if match:
        # constructing absolute URL path
        full_xml_url = f"https://www.sec.gov{match.group(1)}"

        # fetching individual form 4 XML
        xml_response = polite_get(full_xml_url)

        # only parse the tags we need (faster + less memory)
        strainer = SoupStrainer(['issuerTradingSymbol', 'rptOwnerName', 'issuerCik',
                                 'nonDerivativeTransaction'])
        xml_soup = BeautifulSoup(xml_response.content, 'lxml-xml', parse_only=strainer)

        # extracting ticker symbol, insiders name and the issuer CIK
        ticker_tag = xml_soup.find('issuerTradingSymbol')
        ticker = ticker_tag.text if ticker_tag else "UNKNOWN TICKER"

        owner_tag = xml_soup.find('rptOwnerName')
        insider_name = owner_tag.text if owner_tag else "UNKNOWN"

        cik_tag = xml_soup.find('issuerCik')
        issuer_cik = cik_tag.text if cik_tag else None

        # one financials lookup per unique company, reused across filings
        if issuer_cik and ticker not in fin_by_ticker:
            fin_by_ticker[ticker] = get_financials(issuer_cik)

        # isolating the insider purchases, non-derivative transactions
        transactions = xml_soup.find_all('nonDerivativeTransaction')

        for trade in transactions:
            code_tag = trade.find('transactionCode')
            code = code_tag.text if code_tag else ""

            # we only want open market trades, not private ones like us gov buying anthropic
            if code == 'P':
                shares_tag = trade.find('transactionShares')
                value_tag = shares_tag.find('value') if shares_tag else None
                price_tag = trade.find('transactionPricePerShare')
                amount_tag = price_tag.find('value') if price_tag else None

                try:
                    shares = float(value_tag.text) if value_tag else 0.0
                    price = float(amount_tag.text) if amount_tag else None
                except (TypeError, ValueError):
                    continue

                total = shares * price if price is not None else None
                fins = fin_by_ticker.get(ticker, {})

                print(f"purchase found: {insider_name} bought {shares:g} shares of {ticker}"
                      f"{' @ $' + format(price, '.2f') if price else ''}")

                # dropping our clean data into the hopper for Pandas
                cluster_buy_list.append({
                    'ticker': ticker,
                    'insider': insider_name,
                    'shares': shares,
                    'price': price,
                    'total': total,
                    'revenue': fmt_money(fins.get('revenue')),
                    'net income': fmt_money(fins.get('net income')),
                })

    else:
        print('No raw XML file layout found on this index directory.')

    print("-" * 50)

scan_regulatory()

# telegram integration/Pandas formatting

TELEGRAM_LIMIT = 4096


def html_escape(text):
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def split_message(text):
    # telegram hard caps a single message at 4096 chars
    chunks = []
    while len(text) > TELEGRAM_LIMIT - 100:
        cut = text.rfind('\n', 0, TELEGRAM_LIMIT - 100)
        if cut == -1:
            cut = TELEGRAM_LIMIT - 100
        chunks.append(text[:cut])
        text = text[cut:]
    chunks.append(text)
    return chunks


def compose_message(buy_list, reg_watch):
    parts = []
    df = pd.DataFrame(buy_list)

    if buy_list:
        table = df.to_markdown(index=False)
        parts.append("<b>SEC Form 4 cluster buy detected</b>\n"
                     "<pre>" + html_escape(table) + "</pre>")
    else:
        parts.append("No SEC form 4 cluster buys this batch — script ran clean.")

    for form, titles in reg_watch.items():
        if not titles:
            continue
        lines = "\n".join(f"• {html_escape(t)}" for t in titles)
        parts.append(f"<b>{html_escape(REGULATORY_LABELS[form])}</b>\n{lines}")

    if len(parts) == 1:
        parts.append("No notable regulatory filings either.")
    return "\n\n".join(parts)


def send_telegram_alert(message):
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    telegram_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    sent_ok = True
    for chunk in split_message(message):
        payload = {
            'chat_id': chat_id,
            'text': chunk,
            'parse_mode': 'HTML'
        }

        # POST request to your phone
        telegram_response = session.post(telegram_url, json=payload, timeout=20)

        # printing server response to verify successful delivery
        if telegram_response.status_code == 200:
            print("telegram alert sent successfully.")
        else:
            sent_ok = False
            print(f"telegram alert failed to send. Error Code: {telegram_response.status_code}")
            print(telegram_response.text)
    return sent_ok


send_telegram_alert(compose_message(cluster_buy_list, regulatory_watch))
