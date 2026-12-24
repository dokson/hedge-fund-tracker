import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { useSortState } from "./useSortState";

type Key = "a" | "b";

describe("useSortState", () => {
  it("starts from the given key and direction", () => {
    const { result } = renderHook(() => useSortState<Key>("a", "asc"));
    expect(result.current.sortKey).toBe("a");
    expect(result.current.sortDir).toBe("asc");
  });

  it("flips the direction when the active key is toggled again", () => {
    const { result } = renderHook(() => useSortState<Key>("a"));
    act(() => void result.current.toggleSort("a"));
    expect(result.current.sortDir).toBe("asc");
    act(() => void result.current.toggleSort("a"));
    expect(result.current.sortDir).toBe("desc");
  });

  it("answers two quick clicks with both directions, before the first one is drawn", () => {
    const { result } = renderHook(() => useSortState<Key>("a"));
    act(() => {
      const { toggleSort } = result.current;
      expect([toggleSort("b"), toggleSort("b")]).toEqual(["desc", "asc"]);
    });
    expect(result.current.sortDir).toBe("asc");
  });

  it("switches to a new key in descending order", () => {
    const { result } = renderHook(() => useSortState<Key>("a", "asc"));
    act(() => void result.current.toggleSort("b"));
    expect(result.current.sortKey).toBe("b");
    expect(result.current.sortDir).toBe("desc");
  });

  it("sets key and direction explicitly", () => {
    const { result } = renderHook(() => useSortState<Key>("a"));
    act(() => result.current.setSort("b", "asc"));
    expect(result.current.sortKey).toBe("b");
    expect(result.current.sortDir).toBe("asc");
  });
});
