import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  apiRequest,
  getAccessToken,
  registerUnauthorizedHandler,
  setAccessToken,
  tryRefreshSession,
} from '../lib/api';
import { AuthResponse, UserSummary } from '../types';

interface AuthContextValue {
  user: UserSummary | null;
  loading: boolean;
  setSession: (auth: AuthResponse) => void;
  refreshMe: () => Promise<UserSummary | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const queryClient = useQueryClient();

  const refreshMe = useCallback(async (): Promise<UserSummary | null> => {
    const token = getAccessToken();
    if (token) {
      try {
        const me = await apiRequest<UserSummary>('/auth/me');
        setAccessToken(getAccessToken(), me.role !== 'SUPER_ADMIN');
        setUser(me);
        return me;
      } catch {
        setAccessToken(null);
        setUser(null);
        return null;
      } finally {
        setLoading(false);
      }
    }

    // No client access token yet — silently restore persistent session from HTTP-only refresh cookie
    try {
      const refreshed = await tryRefreshSession();
      if (refreshed?.user) {
        setUser(refreshed.user);
        return refreshed.user;
      }
      setUser(null);
      return null;
    } catch {
      setAccessToken(null);
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      setUser(null);
    });
    void refreshMe();
  }, [refreshMe]);

  const setSession = useCallback((auth: AuthResponse) => {
    setAccessToken(auth.access_token, auth.user.role !== 'SUPER_ADMIN');
    setUser(auth.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiRequest('/auth/logout', { method: 'POST', skipAuth: true });
    } catch {
      // Ignore network errors on logout
    }
    setAccessToken(null);
    setUser(null);
    queryClient.clear();
  }, [queryClient]);

  return (
    <AuthContext.Provider value={{ user, loading, setSession, refreshMe, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
