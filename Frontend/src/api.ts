import type { Session } from './types'

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'

export async function request<T>(path: string, token?: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API}${path}`, { ...options, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options.headers } })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed (${response.status})`)
  }
  return response.json()
}

export async function login(email: string, password: string, totp_code?: string) {
  return request<Session>('/auth/login', undefined, { method: 'POST', body: JSON.stringify({ email, password, totp_code }) })
}
