"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner } from "../../../lib/ui";
import { Page } from "../../../lib/page";
import { SourceBadge } from "../hyperlocal-ui";

type Rec = { location: string | null; evidence: string; recommendation: string; source: string };

export default function LocationRecommendationsPage() {
  const [recs, setRecs] = useState<{ items: Rec[]; note: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const res = await api<{ items: Rec[]; note: string }>("/hyperlocal/recommendations");
        setRecs(res);
      } catch (e) {
        setError(e instanceof ApiError ? e.detail : "Failed to load recommendations");
      }
      setLoaded(true);
    })();
  }, []);

  return (
    <Page active="recommendations" title="Location Recommendations">
      <ErrorNote message={error} />
      {!loaded && <Spinner />}
      {recs && (
        <>
          {recs.items.length === 0 ? (
            <Card className="border-warning/20 bg-warningsoft">
              <p className="text-sm text-warning">{recs.note}</p>
            </Card>
          ) : (
            <div className="space-y-3">
              <p className="text-xs text-muted">{recs.note}</p>
              {recs.items.map((r, i) => (
                <Card key={i}>
                  <div className="flex items-start justify-between">
                    <div>
                      <p className="font-semibold text-fg">{r.location ?? "Overall lead process"}</p>
                      <p className="mt-1 text-sm text-muted">{r.recommendation}</p>
                      <p className="mt-2 rounded bg-bg p-2 text-xs text-muted">Evidence: {r.evidence}</p>
                    </div>
                    <SourceBadge source={r.source} />
                  </div>
                </Card>
              ))}
            </div>
          )}
        </>
      )}
    </Page>
  );
}
