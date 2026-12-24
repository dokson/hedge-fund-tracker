import { Panel } from "@/components/ui/Panel";
import { TextLink } from "@/components/ui/TextLink";
import type { DelistedStock } from "@/lib/data/types";

function whatHappened(ticker: string, { reason, exchange }: DelistedStock): string {
  switch (reason) {
    case "converted":
      return `${ticker} was exchanged for cash or other securities, as happens when a company is acquired or merged.`;
    case "exchange":
      return `${exchange || "The exchange"} removed ${ticker} because it no longer met the listing rules.`;
    case "withdrawn":
      return `The company itself withdrew ${ticker} from ${exchange || "its exchange"}.`;
    case "redeemed":
      return `${ticker} was redeemed, matured or expired.`;
    default:
      return `${ticker} was removed from ${exchange || "its exchange"}.`;
  }
}

/** Why and when a stock stopped trading, as told by the notice filed with the SEC. */
export function DelistingPanel({ ticker, delisted }: { ticker: string; delisted: DelistedStock }) {
  const facts = [
    ["Exchange", delisted.exchange],
    ["Security removed", delisted.security],
    ["Notice filed", delisted.date],
    ["Removed on", delisted.effective],
  ].filter(([, value]) => value);
  return (
    <Panel
      title="Delisted"
      aside={
        <TextLink href={delisted.filing} arrow>
          Official SEC notice
        </TextLink>
      }
    >
      <div className="space-y-3 p-3 text-sm">
        <p className="font-semibold text-warning">{whatHappened(ticker, delisted)}</p>
        {delisted.details && <blockquote cite={delisted.filing}>{delisted.details}</blockquote>}
        <dl className="flex flex-wrap gap-x-8 gap-y-2">
          {facts.map(([label, value]) => (
            <div key={label}>
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd className="font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Panel>
  );
}
