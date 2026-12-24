/**
 * Props for a field that holds an identifier, not prose (ticker, CUSIP, CIK, URL, API key,
 * a search query): no browser autofill, no autocorrect, no auto-capitalisation, no spell
 * check, so a phone keyboard never rewrites "nvda" or flags "CUSIP" as a typo.
 */
export const IDENTIFIER_INPUT = {
  autoComplete: "off",
  autoCorrect: "off",
  autoCapitalize: "none",
  spellCheck: false,
} as const;

/**
 * Whether this keydown only confirms an IME candidate (Japanese, Chinese, Korean input), so
 * Enter must neither pick nor submit. Safari has already cleared `isComposing` by then and
 * tells it by key code 229 alone.
 */
export function isImeKey(event: React.KeyboardEvent): boolean {
  return event.nativeEvent.isComposing || event.keyCode === 229;
}

/** A search box: the identifier props plus a "search" Enter key on phone keyboards. */
export const SEARCH_INPUT = { ...IDENTIFIER_INPUT, enterKeyHint: "search" } as const;
