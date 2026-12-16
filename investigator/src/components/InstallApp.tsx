import { useState } from 'react';
import { Download, RefreshCw } from 'lucide-react';
import { promptInstall, usePwa } from '../pwa/pwa';
import { Button, Sheet } from './ui';

/**
 * "Install ARGUS App": uses the browser's native install prompt when one is available (Chromium), and only after the
 * user clicks; otherwise shows platform-specific steps (e.g. iOS Add to Home Screen). Hidden when already installed.
 */
export function InstallApp({ variant = 'header' }: { variant?: 'header' | 'link' }) {
  const pwa = usePwa();
  const [help, setHelp] = useState(false);
  if (pwa.standalone || pwa.installed) return null;

  const onClick = async () => {
    const r = await promptInstall();
    if (r === 'unavailable') setHelp(true);
  };

  return (
    <>
      {variant === 'header' ? (
        <button onClick={onClick} aria-label="Install ARGUS App"
          className="inline-flex min-h-9 items-center gap-1 rounded px-2 py-1 text-white/85 hover:bg-white/10">
          <Download className="size-4" /><span className="hidden sm:inline">Install app</span>
        </button>
      ) : (
        <button onClick={onClick} className="inline-flex items-center gap-1 text-xs font-medium text-white/80 underline-offset-2 hover:underline">
          <Download className="size-3.5" />Install ARGUS App
        </button>
      )}
      {help && <InstallHelp platform={pwa.platform} onClose={() => setHelp(false)} />}
    </>
  );
}

function InstallHelp({ platform, onClose }: { platform: 'ios' | 'android' | 'desktop'; onClose: () => void }) {
  const secure = window.isSecureContext;
  return (
    <Sheet title="Install ARGUS" onClose={onClose}>
      <div className="space-y-3 text-[13px] text-text">
        <p>Install ARGUS for quick access from your home screen or desktop. The installed app and this website are
          the same workspace with the same data; installing is optional.</p>
        {!secure && (
          <p className="rounded bg-med-50 px-3 py-2 text-xs text-med">Installation needs a secure (HTTPS) connection. Open ARGUS
            through its https:// address to install it.</p>
        )}
        {platform === 'ios' && (
          <ol className="list-decimal space-y-1 pl-5">
            <li>Open this page in <b>Safari</b>.</li>
            <li>Tap the <b>Share</b> button (square with an arrow).</li>
            <li>Choose <b>Add to Home Screen</b>, then <b>Add</b>.</li>
          </ol>
        )}
        {platform === 'android' && (
          <ol className="list-decimal space-y-1 pl-5">
            <li>Open this page in <b>Chrome</b> (or Edge / Samsung Internet).</li>
            <li>Open the browser menu <b>&#8942;</b>.</li>
            <li>Choose <b>Install app</b> or <b>Add to Home screen</b>.</li>
          </ol>
        )}
        {platform === 'desktop' && (
          <ul className="list-disc space-y-1 pl-5">
            <li><b>Chrome / Edge:</b> click the install icon in the address bar, or open the menu and choose
              <b> Install ARGUS</b> (Edge: <b>Apps &gt; Install this site as an app</b>).</li>
            <li><b>Safari (macOS):</b> choose <b>File &gt; Add to Dock</b>.</li>
            <li><b>Firefox:</b> installing web apps is not supported; keep using ARGUS in the browser.</li>
          </ul>
        )}
        <p className="text-xs text-muted">If no install option appears, your browser does not support installing this app. ARGUS works fully in the browser.</p>
        <Button className="w-full" onClick={onClose}>Close</Button>
      </div>
    </Sheet>
  );
}

/** Shown when a new ARGUS version has taken over in the background. */
export function UpdateBanner() {
  const { updateReady } = usePwa();
  if (!updateReady) return null;
  return (
    <div className="flex items-center justify-center gap-2 bg-steel px-4 py-1.5 text-xs text-white" role="status">
      <RefreshCw className="size-3.5" />A new version of ARGUS is ready.
      <button className="font-semibold underline underline-offset-2" onClick={() => window.location.reload()}>Reload</button>
    </div>
  );
}
