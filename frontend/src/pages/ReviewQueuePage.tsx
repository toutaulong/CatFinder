// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { Badge, Button, Card, EmptyState, ErrorBanner, Spinner } from "../components/ui";

export interface ReviewQueuePageProps {
  taskId: number;
}

type Resolution = "attached_file" | "confirmed_identity" | "acknowledged_unavailable";

export function ReviewQueuePage({ taskId }: ReviewQueuePageProps) {
  const [items, setItems] = useState<Schemas["ReviewItem"][]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attachingId, setAttachingId] = useState<number | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [sourceUrl, setSourceUrl] = useState("");
  const [urlFor, setUrlFor] = useState<number | null>(null);

  const loadReviews = useCallback(() => {
    api
      .listReview(taskId, { page_size: 100 })
      .then((d) => {
        setItems(d.items);
        setTotal(d.meta.total_items);
      })
      .catch((e: Error) => setError(e instanceof ApiError ? e.message : String(e)))
      .finally(() => setLoading(false));
  }, [taskId]);

  function reload() {
    setLoading(true);
    loadReviews();
  }

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  async function resolve(articleId: number, resolution: Exclude<Resolution, "attached_file">) {
    setError(null);
    try {
      await api.resolveReview(articleId, { resolution });
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function attachAndResolve(articleId: number, file: File) {
    setError(null);
    try {
      // Two-step: match the dropped file before attaching; ambiguous -> no auto-attach.
      const match = await api.matchFile(taskId, file);
      const matchedThis =
        match.matched &&
        match.candidates.length === 1 &&
        match.candidates[0].article_id === articleId;
      if (!matchedThis) {
        setError("The file did not unambiguously match this article; attach it to the confirmed article.");
        return;
      }
      await api.attachArticle(articleId, "main", file);
      await api.resolveReview(articleId, { resolution: "attached_file" });
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setAttachingId(null);
    }
  }

  async function attachByUrl(articleId: number, url: string) {
    setError(null);
    try {
      await api.attachArticleUrl(articleId, "main", url);
      await api.resolveReview(articleId, { resolution: "attached_file" });
      reload();
      setUrlFor(null);
      setSourceUrl("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function skip(articleId: number) {
    setError(null);
    try {
      await api.skipReview(articleId, { reason: null });
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  if (loading) return <Spinner label="Loading review queue…" />;
  if (error) return <ErrorBanner message={error} />;
  if (items.length === 0) return <EmptyState message="Review queue is empty." />;

  const groups = new Map<string, Schemas["ReviewItem"][]>();
  for (const item of items) {
    const key = item.article.publisher ?? "Unknown publisher";
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }

  return (
    <Card title={`Review queue (${total})`}>
      <input
        ref={fileInput}
        type="file"
        accept="application/pdf"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file && attachingId !== null) void attachAndResolve(attachingId, file);
          e.target.value = "";
        }}
      />
      {total > items.length ? (
        <p className="mb-2 text-sm text-gold-text">
          Showing first {items.length} of {total} items.
        </p>
      ) : null}
      {[...groups.entries()].map(([publisher, groupItems]) => (
        <section key={publisher} className="mb-4" aria-label={`Group ${publisher}`}>
          <h3 className="mb-2 text-sm font-semibold text-gold-text">
            {publisher}{" "}
            <Badge tone="amber" aria-label={`${groupItems.length} unread`}>
              {groupItems.length}
            </Badge>
          </h3>
          <ul className="space-y-3">
            {groupItems.map((item) => (
              <li key={item.article.id} className="rounded border border-rule p-3">
                <div className="mb-1 flex items-center gap-2">
                  <span className="font-mono text-xs text-gold-text">
                    {item.article.doi ?? "no DOI"}
                  </span>
                  <Badge tone="amber">{item.group}</Badge>
                </div>
                <p className="mb-1 text-sm">{item.article.title ?? "Untitled"}</p>
                {item.routes.length > 0 ? (
                  <p className="mb-2 text-xs text-gold-text">
                    Routes tried: {item.routes.join(", ")}
                  </p>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  {item.group !== "identity needs review" ? (
                    <>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setAttachingId(item.article.id);
                          fileInput.current?.click();
                        }}
                      >
                        Attached file
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setUrlFor(item.article.id);
                          setSourceUrl("");
                        }}
                      >
                        Paste URL
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => void resolve(item.article.id, "acknowledged_unavailable")}
                      >
                        Acknowledged unavailable
                      </Button>
                    </>
                  ) : (
                    <Button
                      variant="secondary"
                      onClick={() => void resolve(item.article.id, "confirmed_identity")}
                    >
                      Confirmed identity
                    </Button>
                  )}
                  <Button variant="danger" onClick={() => void skip(item.article.id)}>
                    Skip
                  </Button>
                </div>
                {urlFor === item.article.id ? (
                  <div className="mt-2 flex gap-2">
                    <input
                      className="flex-1 rounded border border-functional-gold bg-panel px-2 py-1 text-sm"
                      aria-label="Source URL"
                      placeholder="https://example.org/article.pdf"
                      value={sourceUrl}
                      onChange={(e) => setSourceUrl(e.target.value)}
                    />
                    <Button
                      variant="secondary"
                      disabled={!sourceUrl.trim()}
                      onClick={() => void attachByUrl(item.article.id, sourceUrl.trim())}
                    >
                      Attach
                    </Button>
                    <Button
                      variant="danger"
                      onClick={() => {
                        setUrlFor(null);
                        setSourceUrl("");
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Card>
  );
}

