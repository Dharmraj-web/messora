import { reportNetworkFailure, reportNetworkSuccess } from '../hooks/useNetworkStatus';
import { AuthResponse } from '../types';
import { compressImageToWebP, sha256File } from '../utils/imageCompress';

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') ||
  (import.meta.env.DEV ? 'http://localhost:8000/api/v1' : '/api/v1');

export const ASSET_BASE_URL = API_BASE_URL.replace(/\/api\/v1$/, '');

export function resolveAssetUrl(url?: string | null): string | undefined {
  if (!url) return undefined;
  if (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('data:')) {
    return url;
  }
  return `${ASSET_BASE_URL}${url.startsWith('/') ? '' : '/'}${url}`;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let inMemoryToken: string | null = null;
let onUnauthorizedCallback: (() => void) | null = null;

export function setAccessToken(token: string | null, persist = true) {
  inMemoryToken = token;
  if (token) {
    if (persist) {
      localStorage.setItem('messora_access_token', token);
      sessionStorage.removeItem('messora_access_token');
    } else {
      sessionStorage.setItem('messora_access_token', token);
      localStorage.removeItem('messora_access_token');
    }
  } else {
    localStorage.removeItem('messora_access_token');
    sessionStorage.removeItem('messora_access_token');
  }
}

export function getAccessToken(): string | null {
  if (inMemoryToken) return inMemoryToken;
  const saved = localStorage.getItem('messora_access_token') || sessionStorage.getItem('messora_access_token');
  if (saved) inMemoryToken = saved;
  return saved;
}

export function registerUnauthorizedHandler(cb: () => void) {
  onUnauthorizedCallback = cb;
}

export async function tryRefreshSession(): Promise<AuthResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
    });
    if (!res.ok) return null;
    const data = (await res.json()) as AuthResponse;
    if (data?.access_token && data?.user) {
      setAccessToken(data.access_token, data.user.role !== 'SUPER_ADMIN');
      return data;
    }
    return null;
  } catch {
    return null;
  }
}

async function tryRefreshToken(): Promise<string | null> {
  const data = await tryRefreshSession();
  return data?.access_token || null;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean; _retried?: boolean } = {}
): Promise<T> {
  const { skipAuth, _retried, headers, body, ...rest } = options;
  const token = skipAuth ? null : getAccessToken();
  const isFormData = body instanceof FormData;

  const finalHeaders: Record<string, string> = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(headers as Record<string, string> | undefined),
  };
  if (token) {
    finalHeaders['Authorization'] = `Bearer ${token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      body,
      headers: finalHeaders,
      credentials: 'include',
    });
    reportNetworkSuccess();
  } catch {
    reportNetworkFailure();
    throw new ApiError(0, 'NETWORK_OFFLINE', 'Network connection unavailable. Please reconnect and try again.');
  }

  if (res.status === 401 && !skipAuth && !_retried && !path.startsWith('/auth/login') && !path.startsWith('/auth/refresh')) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      return apiRequest<T>(path, { ...options, _retried: true });
    }
    setAccessToken(null);
    onUnauthorizedCallback?.();
  }

  const text = await res.text();
  let parsed: Record<string, unknown> | null = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!res.ok) {
    const errObj = parsed?.error as { code?: string; message?: string; details?: unknown } | undefined;
    const code = errObj?.code || (typeof parsed?.code === 'string' ? parsed.code : `HTTP_${res.status}`);
    const message =
      errObj?.message ||
      (typeof parsed?.message === 'string' ? parsed.message : null) ||
      (typeof parsed?.detail === 'string' ? parsed.detail : 'Request failed');
    const details = errObj?.details ?? (parsed?.feature ? { feature: parsed.feature } : undefined);
    if (res.status === 403 && code === 'UPGRADE_REQUIRED' && typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('messora-upgrade-required', {
          detail: {
            feature: (details as { feature?: string } | undefined)?.feature || 'pro',
            message,
          },
        })
      );
    }
    throw new ApiError(res.status, code, message, details);
  }

  return parsed as T;
}

export async function uploadAsset(file: File, kind: 'photo' | 'document'): Promise<{ file_name: string; file_url: string }> {
  let uploadBody: File | Blob = file;
  let fileName = file.name;
  if (kind === 'photo' && file.type.startsWith('image/')) {
    try {
      const compressed = await compressImageToWebP(file);
      uploadBody = compressed.blob;
      fileName = compressed.fileName;
    } catch {
      // Fallback to original file if Canvas compression unavailable
    }
  }
  const fd = new FormData();
  fd.append('file', uploadBody, fileName);
  return apiRequest<{ file_name: string; file_url: string }>(`/messes/upload?kind=${kind}`, {
    method: 'POST',
    body: fd,
    skipAuth: true,
  });
}

export async function uploadPresignedMedia(
  file: File,
  scope: 'PUBLIC' | 'PRIVATE' = 'PUBLIC'
): Promise<{ object_key: string; public_url: string | null }> {
  let payloadBlob: Blob = file;
  let mimeType = file.type || 'image/jpeg';
  let sha256Hex = '';

  if (scope === 'PUBLIC' && file.type.startsWith('image/')) {
    const compressed = await compressImageToWebP(file);
    payloadBlob = compressed.blob;
    mimeType = compressed.mimeType;
    sha256Hex = compressed.sha256Hex;
  } else {
    sha256Hex = await sha256File(file);
  }

  const presign = await apiRequest<{
    deduplicated: boolean;
    object_key: string;
    public_url: string | null;
    upload_url: string | null;
  }>('/media/presign-upload', {
    method: 'POST',
    body: JSON.stringify({
      scope,
      mime_type: mimeType,
      size_bytes: payloadBlob.size,
      sha256_hex: sha256Hex,
    }),
  });

  if (!presign.deduplicated && presign.upload_url) {
    const targetUrl = presign.upload_url.startsWith('http')
      ? presign.upload_url
      : `${ASSET_BASE_URL}${presign.upload_url}`;
    const token = getAccessToken();
    const putHeaders: Record<string, string> = { 'Content-Type': mimeType };
    if (!presign.upload_url.startsWith('http') && token) {
      putHeaders['Authorization'] = `Bearer ${token}`;
    }
    const res = await fetch(targetUrl, {
      method: 'PUT',
      headers: putHeaders,
      body: payloadBlob,
    });
    if (!res.ok) {
      throw new ApiError(res.status, 'MEDIA_UPLOAD_FAILED', 'Failed to upload media file');
    }
  }

  return { object_key: presign.object_key, public_url: presign.public_url };
}

export async function downloadAuthenticatedFile(path: string, filename: string): Promise<void> {
  const token = getAccessToken();
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: 'GET',
    headers,
    credentials: 'include',
  });
  if (!res.ok) {
    throw new ApiError(res.status, 'EXPORT_FAILED', 'Could not download export file');
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
