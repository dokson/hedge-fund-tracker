/** The attribute `DIALOG_AUTOFOCUS` writes; `DialogContent` reads it before `showModal()`. */
export const DIALOG_AUTOFOCUS_ATTR = "data-autofocus";

/**
 * Spread on the control a native `<dialog>` should focus when it opens. `DialogContent` turns
 * the mark into the real `autofocus` attribute just before `showModal()`: React's `autoFocus`
 * prop does not reach the DOM (React calls `focus()` itself on mount, while the dialog is still
 * closed, so it does nothing), a lowercase `autofocus` prop draws a React warning, and without
 * the attribute `showModal()` focuses the first focusable element instead. Per Modern Web
 * Guidance `dialog`: the primary field, or the safe action of a destructive confirmation.
 */
export const DIALOG_AUTOFOCUS = { [DIALOG_AUTOFOCUS_ATTR]: "" } as Record<string, string>;
