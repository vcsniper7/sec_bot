## 2024-05-24 - Connection Pooling for API Scraping
**Learning:** Sequential scraping requests to a single host (like SEC EDGAR, via `sec.gov`) suffer heavy overhead from repeated TCP handshakes and SSL negotiation when using individual `requests.get()` calls. Implementing connection pooling drastically reduces request latency by reusing a single connection across multiple requests to the same host.
**Action:** Always use `requests.Session()` instead of individual `requests.get()` or `requests.post()` when making multiple requests to the same API or host in a scraping context.

## 2026-07-24 - Avoid parsing full HTML/XML documents for single attribute extraction
**Learning:** Using BeautifulSoup `html.parser` to parse an entire HTML document just to extract a single `href` attribute (which is highly structured) takes ~400ms per 100 pages, whereas a targeted Regular Expression (`re.search`) extracts the identical value in ~1ms (a 400x speedup). Additionally, when processing large XML documents, using BeautifulSoup's `SoupStrainer` feature allows the underlying C parser (`lxml`) to discard unused nodes immediately, improving parsing speed by ~25-40% and saving memory.
**Action:** Default to `re.search` for simple, predictable string extractions from raw network responses rather than spinning up full DOM parsers, and always utilize `SoupStrainer` when only a subset of XML/HTML nodes are actually needed.

## 2024-07-29 - Avoid Index HTML Requests for SEC EDGAR Filings
**Learning:** For SEC EDGAR filings, it is not necessary to fetch the intermediate `-index.htm` page and parse it via regex to find the underlying `.xml` data file URL. The `-index.htm` URL can be predictably transformed into a `.txt` URL which points to the raw SGML submission (containing the embedded XML). This embedded XML can still be cleanly parsed by `BeautifulSoup(content, 'lxml-xml')` and `SoupStrainer`. This avoids one whole HTTP roundtrip per filing without changing the parsing logic.
**Action:** When scraping SEC EDGAR filing data, convert `-index.htm` URLs directly to `.txt` URLs to request the complete raw submission directly, halving the number of network requests needed.
