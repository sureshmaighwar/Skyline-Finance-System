/** Live hosts: resolve 4xx without axios reject (clean console). Local dev: default axios behavior. */
export function shouldSilenceApiErrors(): boolean {
  if (typeof window === "undefined") {
    return import.meta.env.PROD;
  }
  const host = window.location.hostname;
  return host !== "localhost" && host !== "127.0.0.1";
}

export function apiValidateStatus(status: number): boolean {
  return shouldSilenceApiErrors() ? status < 500 : status >= 200 && status < 300;
}

/** Auth bootstrap (me / refresh): accept expected 401 on live without console noise. */
export function authBootstrapValidateStatus(status: number): boolean {
  if (shouldSilenceApiErrors()) {
    return status === 200 || status === 401;
  }
  return status >= 200 && status < 300;
}

/** Login POST: accept 401/429 on live for inline error handling. */
export function loginValidateStatus(status: number): boolean {
  if (shouldSilenceApiErrors()) {
    return status < 500;
  }
  return status >= 200 && status < 300;
}

/** CSRF cookie fetch — never treat as failed XHR on live. */
export function csrfValidateStatus(status: number): boolean {
  return shouldSilenceApiErrors() ? true : status >= 200 && status < 300;
}
