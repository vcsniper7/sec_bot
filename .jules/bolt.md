## 2026-08-01 - SEC Scraping Bottleneck (HTTP Requests)
**Learning:** The biggest performance bottleneck in SEC EDGAR scraping is HTTP latency and rate limits. The current implementation fetches the `index.htm` file to find the URL of the `.xml` file, requiring two HTTP requests per filing.
**Action:** By fetching the full SEC submission `.txt` file instead, which aggregates the headers and XML into a single file, we can extract the XML locally. This cuts HTTP requests in half (avoiding an extra round trip per filing), bypassing network latency and providing a massive speedup.
