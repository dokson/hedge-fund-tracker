import { useQuery } from "@tanstack/react-query";
import { getFiledPrices } from "@/lib/dataService";

/** The quarter-end prices the 13Fs imply for the delisted stocks, by ticker (static build only). */
export function useFiledPrices(enabled = true) {
  return useQuery({ queryKey: ["filedPrices"], queryFn: getFiledPrices, enabled });
}
