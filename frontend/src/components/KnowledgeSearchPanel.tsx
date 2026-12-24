import React, { useState } from "react";
import { Search, BookOpen, AlertCircle, Sparkles } from "lucide-react";
import { apiClient } from "../lib/api-client";
import { parseApiError } from "../lib/error-handler";
import { Card, CardContent, CardHeader, CardTitle } from "./ui/Card";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";

export interface SearchSourceMetadata {
  title?: string;
  source_type?: string;
  source_document_id?: string;
  author?: string;
  timestamp?: string;
  [key: string]: unknown;
}

export interface SearchResultItem {
  chunk_text?: string;
  relevance_score?: number;
  document_id?: string;
  source_metadata?: SearchSourceMetadata;
  chunk_index?: number;
  total_chunks?: number;
  modality?: string;
  // Legacy fallback fields
  chunk_id?: string;
  title?: string;
  source?: string;
  source_type?: string;
  score?: number;
  content?: string;
  text?: string;
  metadata?: Record<string, unknown>;
}

export interface SearchApiResponse {
  results?: SearchResultItem[];
  total_count?: number;
  query?: string;
  total?: number;
}

export interface KnowledgeSearchPanelProps {
  initialResponse?: SearchApiResponse;
}

export const KnowledgeSearchPanel: React.FC<KnowledgeSearchPanelProps> = ({ initialResponse }) => {
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [sourceType, setSourceType] = useState("");
  const [modality, setModality] = useState("");
  const [isSearching, setIsSearching] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResultItem[] | null>(
    initialResponse?.results ?? null
  );
  const [totalCount, setTotalCount] = useState<number | null>(
    typeof initialResponse?.total_count === "number"
      ? initialResponse.total_count
      : typeof initialResponse?.total === "number"
        ? initialResponse.total
        : Array.isArray(initialResponse?.results)
          ? initialResponse.results.length
          : null
  );

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setErrorMsg("Enter a non-empty search query.");
      return;
    }

    setErrorMsg(null);
    setIsSearching(true);
    try {
      const filters: Record<string, string> = {};
      if (sourceType) filters.source_type = sourceType;
      if (modality) filters.modality = modality;

      const resp = await apiClient.post<SearchApiResponse>("/search", {
        query: trimmed,
        top_k: topK,
        filters: Object.keys(filters).length > 0 ? filters : undefined,
      });
      const items = Array.isArray(resp.data?.results) ? resp.data.results : [];
      setResults(items);
      setTotalCount(
        typeof resp.data?.total_count === "number"
          ? resp.data.total_count
          : typeof resp.data?.total === "number"
            ? resp.data.total
            : items.length
      );
    } catch (err) {
      const parsed = parseApiError(err);
      setErrorMsg(`HTTP ${parsed.statusCode}: ${parsed.message}`);
      setResults(null);
      setTotalCount(null);
    } finally {
      setIsSearching(false);
    }
  };

  return (
    <Card>
      <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-primary" aria-hidden="true" />
          <div>
            <CardTitle>Company Brain Knowledge Search (Team 1a RAG)</CardTitle>
            <p className="text-xs text-text-secondary mt-0.5">
              Query hybrid semantic &amp; BM25 corporate knowledge documents via POST /api/v1/search.
            </p>
          </div>
        </div>
        <Badge variant="cyan" size="sm">
          Hybrid RAG
        </Badge>
      </CardHeader>

      <CardContent className="space-y-4">
        <form onSubmit={handleSearch} className="grid grid-cols-1 md:grid-cols-12 gap-2.5 text-xs">
          <div className="relative md:col-span-6">
            <label htmlFor="knowledge-search-query" className="sr-only">
              Knowledge search query
            </label>
            <Search
              className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-2.5"
              aria-hidden="true"
            />
            <input
              id="knowledge-search-query"
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search approved vendors, compliance policies, invoices..."
              className="w-full pl-8 pr-3 py-2 bg-background border border-border rounded-lg text-xs text-foreground placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            />
          </div>

          <div className="md:col-span-2">
            <label htmlFor="knowledge-search-source" className="sr-only">
              Filter by source type
            </label>
            <select
              id="knowledge-search-source"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value)}
              className="w-full px-2.5 py-2 bg-background border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            >
              <option value="">All Sources</option>
              <option value="email">Email</option>
              <option value="messaging">Messaging</option>
              <option value="ticketing">Ticketing</option>
              <option value="wiki">Wiki</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <label htmlFor="knowledge-search-modality" className="sr-only">
              Filter by modality
            </label>
            <select
              id="knowledge-search-modality"
              value={modality}
              onChange={(e) => setModality(e.target.value)}
              className="w-full px-2.5 py-2 bg-background border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            >
              <option value="">All Modalities</option>
              <option value="text">Text</option>
              <option value="image_derived">Image Derived</option>
            </select>
          </div>

          <div className="md:col-span-2 flex items-center gap-2">
            <label htmlFor="knowledge-search-topk" className="sr-only">
              Top results
            </label>
            <select
              id="knowledge-search-topk"
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="w-20 px-2 py-2 bg-background border border-border rounded-lg text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary font-mono"
            >
              <option value={3}>Top 3</option>
              <option value={5}>Top 5</option>
              <option value={10}>Top 10</option>
            </select>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={isSearching}
              icon={<Sparkles className="w-3.5 h-3.5" aria-hidden="true" />}
              className="flex-1"
            >
              {isSearching ? "..." : "Search"}
            </Button>
          </div>
        </form>

        {errorMsg && (
          <div
            role="alert"
            className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2"
          >
            <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
        )}

        {results !== null && (
          <div className="space-y-2.5">
            <div className="text-[11px] text-text-secondary font-mono">
              {(() => {
                const displayCount = totalCount ?? results.length;
                return `${displayCount} knowledge chunk${displayCount === 1 ? "" : "s"} returned`;
              })()}
            </div>
            {results.length === 0 ? (
              <div className="p-6 text-center rounded-lg border border-dashed border-border text-xs text-muted-foreground">
                No matching corporate knowledge passages found for &ldquo;{query.trim()}&rdquo;.
              </div>
            ) : (
              <ul className="space-y-2">
                {results.map((item, idx) => {
                  const meta =
                    item.source_metadata ||
                    (item.metadata as SearchSourceMetadata | undefined) ||
                    {};
                  const title =
                    meta.title ||
                    item.title ||
                    meta.source_document_id ||
                    item.source ||
                    item.document_id ||
                    `Result #${idx + 1}`;
                  const resolvedSourceType = meta.source_type || item.source_type;
                  const resolvedScore =
                    typeof item.relevance_score === "number"
                      ? item.relevance_score
                      : item.score;
                  const bodyText =
                    item.chunk_text ||
                    item.content ||
                    item.text ||
                    JSON.stringify(meta);

                  return (
                    <li
                      key={
                        item.chunk_id ||
                        `${item.document_id || "doc"}-${item.chunk_index ?? idx}`
                      }
                      className="p-3 rounded-lg border border-border bg-surface-elevated/40 space-y-1.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">{title}</span>
                        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-text-secondary">
                          {resolvedSourceType && (
                            <Badge variant="neutral" size="sm">
                              {resolvedSourceType}
                            </Badge>
                          )}
                          {item.modality && (
                            <Badge variant="cyan" size="sm">
                              {item.modality}
                            </Badge>
                          )}
                          {typeof item.chunk_index === "number" && (
                            <span>
                              chunk {item.chunk_index + 1}
                              {typeof item.total_chunks === "number"
                                ? `/${item.total_chunks}`
                                : ""}
                            </span>
                          )}
                          {typeof resolvedScore === "number" && (
                            <span>score: {resolvedScore.toFixed(3)}</span>
                          )}
                        </div>
                      </div>
                      <p className="text-text-secondary leading-relaxed line-clamp-3">
                        {bodyText}
                      </p>
                      {(meta.author || meta.source_document_id || meta.timestamp || item.document_id) && (
                        <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted-foreground font-mono">
                          {item.document_id && <span>doc: {item.document_id}</span>}
                          {meta.source_document_id && (
                            <span>ref: {meta.source_document_id}</span>
                          )}
                          {meta.author && <span>author: {meta.author}</span>}
                          {meta.timestamp && <span>{meta.timestamp}</span>}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
};
