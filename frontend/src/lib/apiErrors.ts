import axios, { type AxiosResponse } from "axios";

type ErrorBody = {
  error?: string;
  message?: string;
  data?: { code?: string; details?: Record<string, string[] | string> };
};

function formatValidationDetails(details: Record<string, string[] | string> | undefined): string {
  if (!details) return "";
  const parts: string[] = [];
  for (const [field, messages] of Object.entries(details)) {
    const text = Array.isArray(messages) ? messages.join(" ") : String(messages);
    if (text) parts.push(`${field}: ${text}`);
  }
  return parts.join(" · ");
}

function messageFromBody(body: ErrorBody | undefined, fallback: string): string {
  const detailText = formatValidationDetails(body?.data?.details);
  if (typeof body?.error === "string" && body.error) {
    return detailText ? `${body.error} (${detailText})` : body.error;
  }
  if (typeof body?.message === "string" && body.message) {
    return detailText ? `${body.message} (${detailText})` : body.message;
  }
  return detailText || fallback;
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
