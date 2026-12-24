import { StatusChip } from "@/components/ui/StatusChip";
import { useDelistedStocks } from "@/hooks/useDelistedStocks";

/** Marks a delisted stock beside its ticker; nothing for a listed one. */
export function DelistedChip({ ticker }: { ticker: string }) {
  const delisted = useDelistedStocks().data?.get(ticker);
  if (!delisted) return null;
  return (
    <StatusChip tone="warning" title={`Removal notice filed ${delisted.date}`}>
      Delisted
    </StatusChip>
  );
}
