import { afterEach, describe, expect, it, vi } from 'vitest';
import { isStandalone, platform } from './pwa';

const ua = (userAgent: string, maxTouchPoints = 0) => vi.stubGlobal('navigator', { userAgent, maxTouchPoints });

describe('install helpers', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('detects the platform for install instructions', () => {
    ua('Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 Version/17.4 Mobile Safari/604.1');
    expect(platform()).toBe('ios');
    ua('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.4 Safari/605.1.15', 5); // iPadOS
    expect(platform()).toBe('ios');
    ua('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/124.0 Mobile Safari/537.36');
    expect(platform()).toBe('android');
    ua('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36');
    expect(platform()).toBe('desktop');
  });

  it('recognises an installed (standalone) app', () => {
    vi.stubGlobal('navigator', { userAgent: '', maxTouchPoints: 0 });
    vi.stubGlobal('window', { matchMedia: (q: string) => ({ matches: q === '(display-mode: standalone)' }) });
    expect(isStandalone()).toBe(true);
    vi.stubGlobal('window', { matchMedia: () => ({ matches: false }) });
    expect(isStandalone()).toBe(false);
    vi.stubGlobal('navigator', { userAgent: '', maxTouchPoints: 0, standalone: true });   // iOS home-screen app
    expect(isStandalone()).toBe(true);
  });
});
