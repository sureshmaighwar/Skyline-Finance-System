import type { AxiosResponse } from "axios";

/** Standard API JSON body from Django views using `core.utils.ok` / `fail`. */
export type ApiEnvelope<T> = {
  success: boolean;
  data?: T;
  error?: string | null;
  message?: string;
};

function envelopeErrorMessage(body: ApiEnvelope<unknown> | undefined, res: AxiosResponse): string {
  if (typeof body?.error === "string" && body.error) return body.error;
  if (typeof body?.message === "string" && body.message) return body.message;
  if (res.status >= 400) return `Request failed (${res.status})`;
  return "Unexpected API response";
}

/** Unwrap successful `{ success: true, data }` or throw using `error` / `message`. */
export function apiData<T>(res: AxiosResponse<ApiEnvelope<T>>): T {
  const body = res.data;
  if (body && body.success === true && "data" in body) {
    return body.data as T;
  }
  throw new Error(envelopeErrorMessage(body, res));
}

/** Same as `apiData` but also returns `message` for toasts. */
export function apiDataWithMessage<T>(res: AxiosResponse<ApiEnvelope<T>>): { data: T; message: string } {
  const body = res.data;
  if (body && body.success === true && body.data !== undefined) {
    return { data: body.data as T, message: body.message || "OK" };
  }
  throw new Error(envelopeErrorMessage(body, res));
}
