import { QueryCache, MutationCache, QueryClient } from "@tanstack/react-query";
import { AxiosError } from "axios";
import { pushErrorToast } from "../components/ErrorToast";

export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error, query) => {
      if (query?.meta?.suppressErrorToast) return;
      const status = (error as AxiosError)?.response?.status;
      if (status === 401) return;
      pushErrorToast(error, "Request failed");
    },
  }),
  mutationCache: new MutationCache({
    onError: (error, _variables, _context, mutation) => {
      if (mutation?.meta?.suppressErrorToast) return;
      const status = (error as AxiosError)?.response?.status;
      if (status === 401) return;
      pushErrorToast(error, "Action failed");
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 10_000, // 10 seconds per Requirement 5.5
      retry: (failureCount, error) => {
        const status = (error as AxiosError)?.response?.status;
        if (status && [400, 401, 403, 404, 422].includes(status)) {
          return false;
        }
        return failureCount < 2;
      },
      refetchOnWindowFocus: true,
    },
    mutations: {
      retry: 0,
    },
  },
});
