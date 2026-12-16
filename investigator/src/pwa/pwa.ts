import { useEffect, useState } from 'react';

/**
 * Investigator-only PWA support: install prompt capture, standalone detection, service-worker registration,
 * update notification and recovery from a stale cached app shell. The admin app has none of this.
 */

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

type Listener = () => void;
const listeners = new Set<Listener>();
const state = { deferred: null as BeforeInstallPromptEvent | null, installed: false, updateReady: false };
const emit = () => listeners.forEach((l) => l());

export const isStandalone = () =>
  window.matchMedia?.('(display-mode: standalone)').matches
  || (navigator as Navigator & { standalone?: boolean }).standalone === true;

export const platform = (): 'ios' | 'android' | 'desktop' => {
  const ua = navigator.userAgent;
  if (/iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return 'ios';
  return /Android/i.test(ua) ? 'android' : 'desktop';
};

/** Call once at start-up (before React renders) so an early `beforeinstallprompt` is not missed. */
export function initPwa() {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();                 // keep it for an explicit user click; never prompt automatically
    state.deferred = e as BeforeInstallPromptEvent;
    emit();
  });
  window.addEventListener('appinstalled', () => {
    state.deferred = null;
    state.installed = true;
    emit();
  });

  // Stale-shell recovery: an old cached page asking for a chunk that a newer release removed.
  window.addEventListener('vite:preloadError', () => {
    try {
      if (sessionStorage.getItem('argus.reloaded') === '1') return;
      sessionStorage.setItem('argus.reloaded', '1');
    } catch { /* storage unavailable: still reload once */ }
    window.location.reload();
  });

  // Service worker: production builds only (the dev server's module graph must not be cached).
  if ('serviceWorker' in navigator && import.meta.env.PROD) {
    // Listen immediately: the browser may install and activate a newer worker before the page's `load` event.
    const hadController = !!navigator.serviceWorker.controller;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (hadController) { state.updateReady = true; emit(); }   // a newer version took over
    });
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).then((reg) => {
        // Look for a new release whenever the app returns to the foreground.
        document.addEventListener('visibilitychange', () => {
          if (document.visibilityState === 'visible') reg.update().catch(() => {});
        });
      }).catch(() => { /* the website still works without the service worker */ });
    });
  }
}

export async function promptInstall(): Promise<'accepted' | 'dismissed' | 'unavailable'> {
  const e = state.deferred;
  if (!e) return 'unavailable';
  await e.prompt();
  const { outcome } = await e.userChoice;
  state.deferred = null;                // a prompt event can only be used once
  emit();
  return outcome;
}

/** React view of the PWA state. */
export function usePwa() {
  const [, force] = useState(0);
  useEffect(() => {
    const l = () => force((n) => n + 1);
    listeners.add(l);
    const mq = window.matchMedia?.('(display-mode: standalone)');
    mq?.addEventListener?.('change', l);
    return () => { listeners.delete(l); mq?.removeEventListener?.('change', l); };
  }, []);
  return {
    standalone: isStandalone(),
    canPrompt: !!state.deferred,
    installed: state.installed,
    updateReady: state.updateReady,
    platform: platform(),
  };
}
