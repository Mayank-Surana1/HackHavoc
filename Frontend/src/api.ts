import type { Session } from './types'

// In development Vite proxies /api to FastAPI, avoiding browser CORS and
// localhost IPv4/IPv6 mismatches. Production can override this with VITE_API_URL.
const API = import.meta.env.VITE_API_URL || '/api'
let refreshInFlight: Promise<string | null> | null = null

async function readJson<T>(response: Response): Promise<T> {
  const contentType = response.headers.get('content-type') || ''
  if (!contentType.includes('application/json')) {
    const preview = (await response.text()).slice(0, 120).replace(/\s+/g, ' ')
    throw new Error(
      `Expected JSON from ${response.url}, but received ${contentType || 'an unknown content type'}. Check VITE_API_URL. Response starts: ${preview}`,
    )
  }
  return response.json() as Promise<T>
}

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

        const refreshed = await readJson<{ access_token: string }>(response)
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
  }).catch(cause => {
    if (cause instanceof TypeError) {
      throw new Error(
        `Cannot reach the API at ${API}. Browser address: ${window.location.origin}. Check that FastAPI is running and ALLOWED_ORIGINS includes this exact address.`,
      )
    }
    throw cause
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
    const body = await readJson<{ detail?: string }>(response).catch((): { detail?: string } => ({}))
    throw new Error(body.detail || `Request failed (${response.status})`)
  }
  return readJson<T>(response)
}

export async function requestBlob(path: string, token?: string): Promise<Blob> {
  let response = await requestWithToken(path, token, { method: 'GET' })

  if (response.status === 401 && token) {
    const freshToken = await refreshAccessToken()
    if (freshToken) {
      response = await requestWithToken(path, freshToken, { method: 'GET' })
    } else {
      window.dispatchEvent(new Event('gp:session-expired'))
      throw new Error('Your session expired. Please sign in again.')
    }
  }

  if (!response.ok) {
    const body = await readJson<{ detail?: string }>(response).catch((): { detail?: string } => ({}))
    throw new Error(body.detail || `Request failed (${response.status})`)
  }

  return response.blob()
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
