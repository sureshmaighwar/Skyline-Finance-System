import { useCallback, useState } from "react";

import { useDebouncedValue } from "./useDebouncedValue";

type UseListSearchFiltersOptions = {
  debounceMs?: number;
  initialSearch?: string;
};

type UseListSearchFiltersResult = {
  search: string;
  debouncedSearch: string;
  setSearch: (value: string) => void;
  page: number;
  setPage: (value: number | ((prev: number) => number)) => void;
  onSearchChange: (value: string) => void;
};

/** Debounced list search with automatic page reset when the query changes. */
export function useListSearchFilters(
  options: UseListSearchFiltersOptions = {},
): UseListSearchFiltersResult {
  const { debounceMs = 350, initialSearch = "" } = options;
  const [search, setSearchState] = useState(initialSearch);
  const [page, setPage] = useState(1);
  const debouncedSearch = useDebouncedValue(search, debounceMs);

  const onSearchChange = useCallback((value: string) => {
    setSearchState(value);
    setPage(1);
  }, []);

  return {
    search,
    debouncedSearch,
    setSearch: onSearchChange,
    page,
    setPage,
    onSearchChange,
  };
}
