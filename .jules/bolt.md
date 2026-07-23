## 2024-05-24 - Connection Pooling for API Scraping
**Learning:** Sequential scraping requests to a single host (like SEC EDGAR, via `sec.gov`) suffer heavy overhead from repeated TCP handshakes and SSL negotiation when using individual `requests.get()` calls. Implementing connection pooling drastically reduces request latency by reusing a single connection across multiple requests to the same host.
**Action:** Always use `requests.Session()` instead of individual `requests.get()` or `requests.post()` when making multiple requests to the same API or host in a scraping context.
