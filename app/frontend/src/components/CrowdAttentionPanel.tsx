import { useQuery } from "@tanstack/react-query";
import { Panel } from "@/components/ui/Panel";
import { API_BASE } from "@/lib/config";

interface AttentionDay {
  date: string;
  mentions: number | null;
  /** null: too few posts to tell. Absent: AssetFeed sent no value for the day. */
  sentiment?: number | null;
}

interface Attention {
  configured: boolean;
  days: AttentionDay[];
}

async function fetchAttention(ticker: string): Promise<Attention> {
  const res = await fetch(`${API_BASE}/api/stocks/${encodeURIComponent(ticker)}/attention`);
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}`);
  }
  return (await res.json()) as Attention;
}

// The dates are UTC days: formatting them in local time would shift them west of Greenwich.
const formatDay = (iso: string) =>
  new Date(iso).toLocaleDateString("en-US", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });

/** A null day is one AssetFeed could not tell, which is not the same as zero. */
const Unknown = ({ label }: { label: string }) => (
  <span className="text-muted-foreground">{label}</span>
);

/**
 * What the public wrote about a stock in the last days, beside the much older filings.
 * Renders nothing when the server has no AssetFeed key.
 */
export function CrowdAttentionPanel({ ticker }: { ticker: string }) {
  const { data, error } = useQuery({
    queryKey: ["crowdAttention", ticker],
    queryFn: () => fetchAttention(ticker),
    staleTime: 60 * 60 * 1000,
    retry: false,
  });

  if (!error && !data?.configured) return null;
  const days = data?.days.toReversed() ?? [];

  return (
    <Panel title="Crowd attention" aside="AssetFeed" spaced>
      <p className="px-3 pb-2 text-xs text-muted-foreground">
        Public posts mentioning {ticker} and their sentiment (0 very bearish, 100 very bullish). Not
        filings, not tied to the selected quarter, and delayed. Not a trading signal.
      </p>
      {error ? (
        <p className="px-3 pb-4 text-sm">Could not load: {error.message}</p>
      ) : days.length === 0 ? (
        <p className="px-3 pb-4 text-sm">No AssetFeed data for {ticker}.</p>
      ) : (
        // A long window scrolls inside the panel.
        <div className="max-h-96 overflow-y-auto">
          <table className="w-full text-sm" aria-label={`Crowd attention for ${ticker}`}>
            <thead>
              <tr>
                <th scope="col" className="text-left p-3">
                  Day (UTC)
                </th>
                <th scope="col" className="text-right p-3">
                  Mentions
                </th>
                <th scope="col" className="text-right p-3">
                  Sentiment
                </th>
              </tr>
            </thead>
            <tbody>
              {days.map((d) => (
                <tr key={d.date} className="data-table-row">
                  <td className="p-3">{formatDay(d.date)}</td>
                  <td className="p-3 text-right font-mono">
                    {d.mentions === null ? (
                      <Unknown label="no data" />
                    ) : (
                      d.mentions.toLocaleString("en-US")
                    )}
                  </td>
                  <td className="p-3 text-right font-mono">
                    {d.sentiment === undefined ? (
                      <Unknown label="—" />
                    ) : d.sentiment === null ? (
                      <Unknown label="too few posts" />
                    ) : (
                      d.sentiment
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
