# Search API for team 1-B (from team 1-A)

Answers to your six questions and four field questions. Numbers below were measured through the live tunnel on 2026-10-28.

## Endpoint and access
- `SEARCH_API_URL` = `https://<words>.trycloudflare.com/api/v1`, sent to you each time we start the tunnel. Your client's `POST {SEARCH_API_URL}/search` is our route.
- **Staging:** a Cloudflare quick tunnel to our machine. The URL **changes whenever we restart it**, and we'll tell you each time. It has no uptime SLA, allows at most 200 requests in flight, and is meant for integration and testing. A stable URL would need a domain on Cloudflare. It is a config change on our side and nothing changes for you except the URL.
- **Auth:** send header `X-API-Key: <key>`. This is not a bearer token, so please use this header. We issue one key per team by hand and send it separately, never in this document.
- **Health:** `GET {base}/health` returns `{"status": "healthy"}`. Nothing else is reachable through the tunnel.
- **Test data:** a small corporate corpus (email, Slack, tickets, wiki, some with images). Sample queries: "re-ingestion did not clean up old vectors", "Qdrant outage", "password reset not working", "invoice tax wrong".

## 1. Request
```json
POST {SEARCH_API_URL}/search
{
  "query": "how long is backup data retained",
  "context": "optional workflow summary, up to 4000 characters",
  "top_k": 5,
  "filters": {
    "source_type": "wiki",
    "modality": "text",
    "document_id": "…",
    "date_from": "2026-01-01T00:00:00Z",
    "date_to": "2026-12-31T23:59:59Z"
  }
}
```
- `query`: required, not blank (whitespace only is a 422).
- `context`: optional, at most 4000 characters (your ~2,000 fits). We **accept it but don't use it for ranking**. Our retrieval is evaluated on the query alone, and a 2,000-character summary would push the query out of the embedding model's 512-token window. Put whatever must influence the results into `query`.
- `top_k`: 1-100, default 10.
- `filters`: optional, and every key in it is optional. Filters combine with AND.
  - `source_type`: `email` | `messaging` | `ticketing` | `wiki`
  - `modality`: `text` | `image_derived`
  - `document_id`: our document UUID, as returned in results
  - `date_from` / `date_to`: ISO 8601, inclusive, applied to the document's own date (`source_metadata.timestamp`). Documents with no date never match a date filter.
- **Unknown fields return 422.** This applies at the top level and inside `filters`, so a misspelled filter fails loudly instead of returning unfiltered results.

## 2. Response
```json
{
  "results": [
    {
      "chunk_text": "…",
      "relevance_score": 0.93,
      "document_id": "3f1c…",
      "chunk_index": 0,
      "total_chunks": 2,
      "modality": "text",
      "source_metadata": {"source_type": "wiki", "source_document_id": "…", "title": "…", "author": null,
                          "timestamp": "2026-03-01T00:00:00Z", "extra": {}}
    }
  ],
  "total_count": 1
}
```
- `total_count` is the number of results in this response (≤ `top_k`). Hybrid vector + keyword search has no finite "number of matches", so this is the honest count.
- `total_chunks` is per document: how many chunks that document has. It is not related to `total_count`.

## 3. Size
- `top_k` is your limit (1-100). Each result is one chunk of at most 512 tokens (cl100k), plus about 50-100 tokens of metadata. Short emails and messages are much smaller. Measured: `chunk_text` averages ~240 tokens (max 506); a whole `top_k=5` response is at most ~8.8 KB, about 2.2k tokens.
- Budget guide: `top_k` 5-10 costs roughly 3-6k tokens. `top_k` 100 can reach about 60k, which is half of your 128k ceiling. We suggest 5-10.

## 4. Errors and retries
| Status | Meaning | Body | Retry? |
|---|---|---|---|
| 200 | OK | JSON | — |
| 401 | Missing or wrong `X-API-Key` | `{"detail": "Invalid or missing API Key"}` | No |
| 404 | Wrong path | `{"detail": "Not Found"}` | No |
| 413 | Body over 64 KB (a search body is a few KB) | text, or JSON `detail` | No |
| 422 | Invalid body (empty query, `top_k` out of range, unknown field or filter, context too long) | `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}` | No |
| 500 | Unexpected server error | text `Internal Server Error` | Yes |
| 503 | Our vector store is down | `{"detail": "Vector store unavailable, retry shortly"}` + header `Retry-After: 30` | Yes |
| 502 / 530 | Cloudflare: our tunnel or machine is down (Cloudflare error 1033) | Cloudflare **HTML** page | Yes |
| 524 | Cloudflare: no answer from us within 100 s | Cloudflare HTML | Yes |
| timeout / connection error | — | — | Yes |

- **Temporary:** 5xx (500, 502, 503, 504, 524, 530), 429, timeouts, connection errors. **Permanent:** 400, 401, 403, 404, 413, 422.
- **Rate limits:** we set none and never send 429. Cloudflare's edge could, so keep treating 429 as temporary.
- **Retry-After:** sent only with our 503, set to 30 s. That is far longer than your 1/2/4 s waits and would use a quarter of your 120 s, so treat it as a hint and keep your own 1/2/4 s backoff. A 503 means the store is down, and it usually takes longer than a few seconds to come back.

## 5. Latency
- Measured on our machine (no tunnel): p50 0.35-0.56 s, p95 0.74-0.90 s.
- Through the tunnel (30 queries with a 2,000-character `context`, mixed filters): p50 233 ms, p95 312 ms, max 2.0 s (the first query after a start).
- Capacity (local, CPU-bound by the reranker): about 8 searches/s in total. p95 stays under 1.1 s up to 8 concurrent callers; at 32 concurrent callers it rises to ~5 s. Calls from one workflow are sequential, so this matters only if you fan out many in parallel.
- **Suggested per-attempt timeout: 10 s.** Worst case is 4 × 10 + 1 + 2 + 4 = **47 s**, well inside your 120 s.

## Field meanings
1. **`relevance_score`:** 0 to 1, higher is better. It comes from a cross-encoder reranker (sigmoid), not cosine similarity. Results arrive sorted by it, highest first. Only the top 10 candidates are reranked; any further results come back with 0.0, still in our ranking order. **Don't filter on a threshold:** correct answers have scored as low as 0.0005 on our evaluation set. Use the order.
2. **`chunk_index`:** 0-based position of the chunk in its document. `(document_id, chunk_index)` uniquely identifies a chunk. `document_id` is our internal UUID; the id the source system gave the document is `source_metadata.source_document_id`.
3. **`modality`:** `text` or `image_derived`. `image_derived` means text read from an image by OCR, plus its alt text and caption.
4. **`source_metadata`:**
   - Always present with a value: `source_type`, `source_document_id`.
   - Always present but may be `null`: `title`, `author`, `timestamp`. `timestamp` is the document's own date (e.g. when the email was sent), not when we indexed it.
   - `extra`: other fields the source sent, which vary by source (never the raw HTML or image data, which are kept out of results).
   - **There is no guaranteed URL or last-updated field.**
