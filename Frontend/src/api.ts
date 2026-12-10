import type { Session } from './types'

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'
let refreshInFlight: Promise<string | null> | null = null

function latestAccessToken(fallback?: string): string | undefined {
  try {
    const stored = JSON.parse(sessionStorage.getItem('gp-session') || 'null') as Session | null
    return stored?.access_token || fallback
  } catch {
    return fallback
  }
}

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const response = await fetch(`${API}/auth/refresh`, {
          method: 'POST',
          credentials: 'include',
        })
        if (!response.ok) return null

        const refreshed = await response.json() as { access_token: string }
        const stored = JSON.parse(sessionStorage.getItem('gp-session') || 'null') as Session | null
        if (stored) {
          sessionStorage.setItem('gp-session', JSON.stringify({
            ...stored,
            access_token: refreshed.access_token,
          }))
        }
        return refreshed.access_token
      } catch {
        return null
      } finally {
        refreshInFlight = null
      }
    })()
  }
  return refreshInFlight
}

function requestWithToken(path: string, token: string | undefined, options: RequestInit) {
  const accessToken = latestAccessToken(token)
  return fetch(`${API}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...options.headers,
    },
  })
}

export async function request<T>(path: string, token?: string, options: RequestInit = {}): Promise<T> {
  let response = await requestWithToken(path, token, options)

  if (response.status === 401 && token) {
    const freshToken = await refreshAccessToken()
    if (freshToken) {
      response = await requestWithToken(path, freshToken, options)
    } else {
      window.dispatchEvent(new Event('gp:session-expired'))
      throw new Error('Your session expired. Please sign in again.')
    }
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed (${response.status})`)
  }
  return response.json()
}

export async function logoutSession(): Promise<void> {
  try {
    await fetch(`${API}/auth/logout`, {
      method: 'POST',
      credentials: 'include',
    })
  } catch {
    // Clear the local session even when the API is unreachable.
  }
}

export async function login(email: string, password: string, totp_code?: string) {
  return request<Session>('/auth/login', undefined, {
    method: 'POST',
    body: JSON.stringify({ email, password, totp_code }),
  })
}
