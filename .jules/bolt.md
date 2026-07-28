## 2024-05-24 - Connection Pooling for API Scraping
**Learning:** Sequential scraping requests to a single host (like SEC EDGAR, via `sec.gov`) suffer heavy overhead from repeated TCP handshakes and SSL negotiation when using individual `requests.get()` calls. Implementing connection pooling drastically reduces request latency by reusing a single connection across multiple requests to the same host.
**Action:** Always use `requests.Session()` instead of individual `requests.get()` or `requests.post()` when making multiple requests to the same API or host in a scraping context.

## 2026-07-24 - Avoid parsing full HTML/XML documents for single attribute extraction
**Learning:** Using BeautifulSoup `html.parser` to parse an entire HTML document just to extract a single `href` attribute (which is highly structured) takes ~400ms per 100 pages, whereas a targeted Regular Expression (`re.search`) extracts the identical value in ~1ms (a 400x speedup). Additionally, when processing large XML documents, using BeautifulSoup's `SoupStrainer` feature allows the underlying C parser (`lxml`) to discard unused nodes immediately, improving parsing speed by ~25-40% and saving memory.
**Action:** Default to `re.search` for simple, predictable string extractions from raw network responses rather than spinning up full DOM parsers, and always utilize `SoupStrainer` when only a subset of XML/HTML nodes are actually needed.

## 2026-07-28 - Regex matching on byte payloads avoids UTF-8 decode overhead
**Learning:** When using Regular Expressions to extract specific fields from large network responses (like HTML or XML documents), decoding the entire `response.content` to a UTF-8 string first (`response.content.decode('utf-8')`) incurs a substantial and unnecessary performance penalty. Running the regex directly on the raw byte string (e.g., `re.compile(b'href=[\'"]([^\'"]+\\.xml)[\'"]')`) avoids this completely.
**Action:** Always prefer regex searches on raw byte strings (`b'...'`) rather than UTF-8 decoded strings when parsing large payloads, decoding only the matched groups later if necessary.
