/**
 * Typed API client for ProofClause backend.
 *
 * Base URL: VITE_API_BASE_URL env var, defaulting to http://localhost:8000.
 * All functions capture client-side round-trip ms for the latency badge.
 */

import type {
  AnalyzeRequest,
  PresetSummary,
  SimulateRequest,
  Verdict,
} from '../types';

const BASE_URL: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  (typeof window !== 'undefined' &&
  (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
    ? 'http://localhost:8000'
    : '');

// ---- Helpers ------------------------------------------------------------

async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<{ data: T; ms: number }> {
  const t0 = performance.now();
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json', ...init?.headers },
    ...init,
  });
  const ms = Math.round(performance.now() - t0);
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    // Surface session_expired as a typed sentinel
    if (res.status === 404 && body?.detail === 'session_expired') {
      throw new SessionExpiredError();
    }
    const msg =
      typeof body?.detail === 'string'
        ? body.detail
        : JSON.stringify(body?.detail ?? body);
    throw new ApiError(res.status, msg);
  }
  const data: T = await res.json();
  return { data, ms };
}

// ---- Error types --------------------------------------------------------

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = 'ApiError';
  }
}

export class SessionExpiredError extends Error {
  constructor() {
    super('session_expired');
    this.name = 'SessionExpiredError';
  }
}

// ---- Endpoint wrappers --------------------------------------------------

/** GET /api/presets — returns all preset summaries */
export async function getPresets(): Promise<{
  data: PresetSummary[];
  ms: number;
}> {
  return apiFetch<PresetSummary[]>('/api/presets');
}

/** POST /api/analyze — full contract analysis */
export async function postAnalyze(
  req: AnalyzeRequest,
): Promise<{ data: Verdict; ms: number }> {
  return apiFetch<Verdict>('/api/analyze', {
    method: 'POST',
    body: JSON.stringify(req),
  });
}

/** POST /api/simulate — slider re-evaluation (<50 ms server-side) */
export async function postSimulate(
  req: SimulateRequest,
): Promise<{ data: Verdict; ms: number }> {
  return apiFetch<Verdict>('/api/simulate', {
    method: 'POST',
    body: JSON.stringify(req),
  });
}

/** POST /api/extract-pdf — extract text from PDF/TXT file */
export async function extractPdf(file: File): Promise<{
  filename: string;
  pages: number;
  text: string;
}> {
  const formData = new FormData();
  formData.append('file', file);

  const t0 = performance.now();
  const res = await fetch(`${BASE_URL}/api/extract-pdf`, {
    method: 'POST',
    body: formData,
  });
  Math.round(performance.now() - t0); // round-trip time (unused for extract-pdf)
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    const msg =
      typeof body?.detail === 'string'
        ? body.detail
        : JSON.stringify(body?.detail ?? body);
    throw new ApiError(res.status, msg);
  }
  const data: { filename: string; pages: number; text: string } = await res.json();
  return data;
}
