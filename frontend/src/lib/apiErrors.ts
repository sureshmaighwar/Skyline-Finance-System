import axios, { type AxiosResponse } from "axios";

type ErrorBody = { error?: string; message?: string };

function messageFromBody(body: ErrorBody | undefined, fallback: string): string {
  if (typeof body?.error === "string" && body.error) return body.error;
  if (typeof body?.message === "string" && body.message) return body.message;
  return fallback;
}

export function getApiErrorFromResponse(res: AxiosResponse, fallback: string): string {
  return messageFromBody(res.data as ErrorBody | undefined, fallback);
}

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    return messageFromBody(error.response?.data as ErrorBody | undefined, fallback);
  }
  return error instanceof Error ? error.message : fallback;
}
