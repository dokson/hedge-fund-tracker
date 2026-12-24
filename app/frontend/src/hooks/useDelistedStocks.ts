import { useQuery } from "@tanstack/react-query";
import { getDelistedStocks } from "@/lib/dataService";

/** The stocks that no longer trade, by ticker. */
export function useDelistedStocks() {
  return useQuery({
    queryKey: ["delistedStocks"],
    queryFn: getDelistedStocks,
    staleTime: Infinity,
  });
}
