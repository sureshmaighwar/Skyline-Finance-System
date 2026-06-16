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

const FILE_UPLOAD_STALE_MESSAGE = "File changed or expired. Re-select the file and try again.";

function isStaleUploadError(error: import("axios").AxiosError): boolean {
  const code = error.code ?? "";
  const message = error.message ?? "";
  return (
    code === "ERR_UPLOAD_FILE_CHANGED" ||
    message.includes("ERR_UPLOAD_FILE_CHANGED") ||
    (code === "ERR_NETWORK" && !error.response)
  );
}

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    if (isStaleUploadError(error)) {
      return FILE_UPLOAD_STALE_MESSAGE;
    }
    if (error.response?.status === 504) {
      return (
        "Import timed out at the gateway. It may still be running on the server — check the register or server logs before retrying."
      );
    }
    if (error.code === "ECONNABORTED") {
      return "Import is taking longer than expected. Wait a moment, then check whether records were created before retrying.";
    }
    return messageFromBody(error.response?.data as ErrorBody | undefined, fallback);
  }
  if (error instanceof Error) {
    if (error.message.includes("ERR_UPLOAD_FILE_CHANGED")) {
      return FILE_UPLOAD_STALE_MESSAGE;
    }
    return error.message;
  }
  return fallback;
}
