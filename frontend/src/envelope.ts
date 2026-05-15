import type { AxiosResponse } from "axios";

/** Standard API JSON body from Django views using `core.utils.ok` / `fail`. */
export type ApiEnvelope<T> = {
  success: boolean;
  data?: T;
  error?: string | null;
  message?: string;
};

/** Unwrap successful `{ success: true, data }` or throw using `error` / `message`. */
export function apiData<T>(res: AxiosResponse<ApiEnvelope<T>>): T {
  const body = res.data;
  if (body && body.success === true && "data" in body) {
    return body.data as T;
  }
  const err =
    (typeof body?.error === "string" && body.error) ||
    (typeof body?.message === "string" && body.message) ||
    "Unexpected API response";
  throw new Error(err);
}

/** Same as `apiData` but also returns `message` for toasts. */
export function apiDataWithMessage<T>(res: AxiosResponse<ApiEnvelope<T>>): { data: T; message: string } {
  const body = res.data;
  if (body && body.success === true && body.data !== undefined) {
    return { data: body.data as T, message: body.message || "OK" };
  }
  const err =
    (typeof body?.error === "string" && body.error) ||
    (typeof body?.message === "string" && body.message) ||
    "Request failed";
  throw new Error(err);
}
