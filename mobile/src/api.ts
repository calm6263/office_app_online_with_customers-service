import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

import { language } from './i18n';

// Server address: EXPO_PUBLIC_OFFICE_URL. HTTPS is required, except in development and for this same
// device (localhost preview), where traffic never leaves the machine. A wrong value never crashes the app:
// CONFIG_ERROR is shown on screen instead.
function apiOrigin(): string | null {
  try {
    const url = new URL(process.env.EXPO_PUBLIC_OFFICE_URL ?? (__DEV__ ? 'http://localhost:8070' : ''));
    const loopback = url.hostname === 'localhost' || url.hostname === '127.0.0.1';
    if (url.protocol === 'https:' || (url.protocol === 'http:' && (__DEV__ || loopback))) return url.origin;
  } catch {
    // fall through
  }
  return null;
}

export const ORIGIN = apiOrigin() ?? '';
export const CONFIG_ERROR = ORIGIN === '';
const BASE = `${ORIGIN}/api/v1`;
const KEY = 'glagol.tokens';

export type Tokens = { access_token: string; refresh_token: string };
export type SecondStep = { mfa_required: true; method: 'totp' | 'email'; ticket: string };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

// Tokens live in the phone's encrypted keystore. The web build (screens preview) keeps them only in memory.
let memory: Tokens | null = null;

async function loadTokens(): Promise<Tokens | null> {
  if (memory) return memory;
  if (Platform.OS === 'web') return null;
  const raw = await SecureStore.getItemAsync(KEY);
  memory = raw ? (JSON.parse(raw) as Tokens) : null;
  return memory;
}

export async function saveTokens(tokens: Tokens | null): Promise<void> {
  memory = tokens;
  if (Platform.OS === 'web') return;
  if (tokens) await SecureStore.setItemAsync(KEY, JSON.stringify(tokens));
  else await SecureStore.deleteItemAsync(KEY);
}

export async function hasSession(): Promise<boolean> {
  return (await loadTokens()) !== null;
}

let refreshing: Promise<boolean> | null = null;

// One refresh at a time: the server rotates refresh tokens and treats a reused one as theft.
async function refresh(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      const tokens = await loadTokens();
      if (!tokens) return false;
      const response = await fetch(`${BASE}/auth/refresh`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept-Language': language() },
        body: JSON.stringify({ refresh_token: tokens.refresh_token }),
      });
      if (!response.ok) {
        await saveTokens(null);
        return false;
      }
      await saveTokens(await response.json());
      return true;
    })().finally(() => { refreshing = null; });
  }
  return refreshing;
}

export async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const tokens = await loadTokens();
  const headers: Record<string, string> = { 'Accept-Language': language(), Accept: 'application/json' };
  if (tokens) headers.Authorization = `Bearer ${tokens.access_token}`;
  if (init.body && !(init.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...init, headers: { ...headers, ...(init.headers as object) } });
  } catch {
    throw new ApiError(0, 'offline', '');
  }
  if (response.status === 401 && retry && tokens && (await refresh())) {
    return request<T>(path, init, false);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(response.status, data?.error?.code ?? 'error', data?.error?.message ?? '');
  }
  return data as T;
}

export const api = {
  login: (phone: string, password: string) =>
    request<Tokens | SecondStep>('/auth/login', { method: 'POST', body: JSON.stringify({ phone, password }) }),
  secondStep: (ticket: string, code: string) =>
    request<Tokens>('/auth/2fa', { method: 'POST', body: JSON.stringify({ ticket, code }) }),
  resend: (ticket: string) => request('/auth/2fa/resend', { method: 'POST', body: JSON.stringify({ ticket }) }),
  logout: async () => {
    try { await request('/auth/logout', { method: 'POST' }, false); } finally { await saveTokens(null); }
  },
  me: () => request<Profile>('/me'),
  catalog: () => request<Catalog>('/catalog'),
  orders: () => request<{ orders: Order[] }>('/orders'),
  order: (id: number) => request<OrderDetail>(`/orders/${id}`),
  createOrder: (form: FormData) => request<OrderDetail | { duplicate: true }>('/orders', { method: 'POST', body: form }),
  accept: (id: number, total: number | null) =>
    request<OrderDetail>(`/orders/${id}/quote/accept`, { method: 'POST', body: JSON.stringify({ total }) }),
  reject: (id: number) => request<OrderDetail>(`/orders/${id}/quote/reject`, { method: 'POST' }),
  change: (id: number, comment: string) =>
    request<OrderDetail>(`/orders/${id}/quote/change`, { method: 'POST', body: JSON.stringify({ comment }) }),
  pay: (id: number) => request<{ confirmation_url?: string; state?: string }>(`/orders/${id}/payment`, { method: 'POST' }),
  paymentRefresh: (id: number) =>
    request<{ state: string | null; order: OrderDetail }>(`/orders/${id}/payment/refresh`, { method: 'POST' }),
  resultUrl: (id: number) => `${BASE}/orders/${id}/result`,
  authHeader: async (): Promise<Record<string, string>> => {
    const tokens = await loadTokens();
    return tokens ? { Authorization: `Bearer ${tokens.access_token}` } : {};
  },
};

export type Profile = { name: string; phone: string; email: string; two_factor: { enabled: boolean; method: string | null } };
export type Option = { code: string; name: string };
export type Service = { slug: string; name: string; translation: boolean; price_from: number | null; unit: string };
export type Catalog = { groups: { key: string; name: string; services: Service[] }[]; languages: Option[];
  cities: Option[]; delivery: Option[]; payment: Option[] };
export type Order = { id: number; service: string; status: string; status_label: string; created_at: string | null;
  progress: number | null; progress_steps: number; total: number | null; remaining: number | null };
export type OrderDetail = Order & { description: string; delivery: string | null; tracking_number: string;
  files: { id: number; type: string }[]; can_answer_quote: boolean; can_pay: boolean; has_result: boolean;
  timeline: { status: string; label: string; at: string }[] };
