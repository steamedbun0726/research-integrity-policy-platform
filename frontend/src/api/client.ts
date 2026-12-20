const API_BASE = ''
const TOKEN_KEY = 'kycx_auth_token'

export function getAuthToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setAuthToken(token: string) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_KEY)
  }
}

export function withToken(url: string): string {
  const t = getAuthToken()
  if (!t) return url
  const sep = url.includes('?') ? '&' : '?'
  return `${url}${sep}token=${encodeURIComponent(t)}`
}

let onUnauthorizedCallback: (() => void) | null = null
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorizedCallback = fn
}

export async function apiRequest<T = any>(path: string, options?: RequestInit): Promise<T> {
  const isFormData = options?.body instanceof FormData
  const token = getAuthToken()
  const headers: Record<string, string> = isFormData
    ? {}
    : { 'Content-Type': 'application/json' }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: { ...headers, ...(options?.headers as Record<string, string> | undefined) },
  })
  if (res.status === 401 && !path.startsWith('/api/auth/login')) {
    setAuthToken('')
    if (onUnauthorizedCallback) onUnauthorizedCallback()
  }
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`
    try {
      const err = await res.json()
      msg = err.detail || err.message || msg
    } catch {
      const txt = await res.text()
      if (txt) msg = txt.slice(0, 200)
    }
    throw new Error(msg)
  }
  return res.json()
}

export const api = {
  get: <T = any>(path: string) => apiRequest<T>(path),
  post: <T = any>(path: string, body?: any) =>
    apiRequest<T>(path, {
      method: 'POST',
      body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
    }),
  put: <T = any>(path: string, body?: any) =>
    apiRequest<T>(path, {
      method: 'PUT',
      body: JSON.stringify(body ?? {}),
    }),
  patch: <T = any>(path: string, body?: any) =>
    apiRequest<T>(path, {
      method: 'PATCH',
      body: JSON.stringify(body ?? {}),
    }),
  delete: <T = any>(path: string) => apiRequest<T>(path, { method: 'DELETE' }),
}
