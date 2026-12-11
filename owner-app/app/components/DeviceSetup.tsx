"use client";

// This phone: installing the app on it, and getting the day's reminders on it.
//
// Installing needs no app store. Android offers a real install prompt; an
// iPhone has none, so it is shown the two taps instead. Reminders are the daily
// notes the app already raises (money due, renewals, a service coming up) sent
// to the phone — they only work on an iPhone once the app is on its home screen.

import { useCallback, useEffect, useState } from "react";
import { extractFrappeError } from "@/lib/frappe";

type InstallEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
};

// The browser fires this once, often before any component has mounted; keep it.
let pendingInstall: InstallEvent | null = null;
const listeners = new Set<() => void>();
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    pendingInstall = event as InstallEvent;
    listeners.forEach((fn) => fn());
  });
  window.addEventListener("appinstalled", () => {
    pendingInstall = null;
    listeners.forEach((fn) => fn());
  });
}

const DISMISSED_ON = "netgainz.deviceCard.dismissedOn";
const SNOOZE_DAYS = 14;

function recentlyDismissed(): boolean {
  try {
    const raw = window.localStorage.getItem(DISMISSED_ON);
    return !!raw && Date.now() - Number(raw) < SNOOZE_DAYS * 86400000;
  } catch {
    return false;
  }
}

/** The server's public key, as the bytes the browser's subscribe call wants. */
function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4))
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  const raw = window.atob(padded);
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

function deviceLabel(): string {
  const ua = navigator.userAgent;
  const where = /iphone/i.test(ua)
    ? "iPhone"
    : /ipad/i.test(ua)
    ? "iPad"
    : /android/i.test(ua)
    ? "Android"
    : /windows/i.test(ua)
    ? "Windows"
    : /mac os/i.test(ua)
    ? "Mac"
    : "This device";
  const browser = /edg\//i.test(ua)
    ? "Edge"
    : /chrome|crios/i.test(ua)
    ? "Chrome"
    : /firefox|fxios/i.test(ua)
    ? "Firefox"
    : /safari/i.test(ua)
    ? "Safari"
    : "";
  return browser ? `${browser} on ${where}` : where;
}

type Device = {
  /** The app is running from the home screen, in its own window. */
  installed: boolean;
  ios: boolean;
  /** This browser can receive reminders at all. */
  canPush: boolean;
  permission: NotificationPermission;
  subscribed: boolean;
};

async function readDevice(): Promise<Device> {
  const ios =
    /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const installed =
    window.matchMedia("(display-mode: standalone)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true;
  const canPush =
    "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  let subscribed = false;
  if (canPush) {
    const reg = await navigator.serviceWorker.getRegistration();
    subscribed = !!(reg && (await reg.pushManager.getSubscription()));
  }
  return {
    installed,
    ios,
    canPush,
    permission: canPush ? Notification.permission : "default",
    subscribed,
  };
}

/** Starts the service worker on every signed-in page. Renders nothing. */
export function RegisterServiceWorker() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
      // No service worker means no reminders and no offline page; the app itself still works.
    });
  }, []);
  return null;
}

export default function DeviceSetup({ variant }: { variant: "card" | "settings" }) {
  const [device, setDevice] = useState<Device | null>(null);
  const [canInstall, setCanInstall] = useState(false);
  const [hidden, setHidden] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; bad?: boolean } | null>(null);

  const refresh = useCallback(async () => {
    setDevice(await readDevice());
    setCanInstall(!!pendingInstall);
  }, []);

  useEffect(() => {
    (async () => {
      setHidden(recentlyDismissed());
      await refresh();
    })();
    const onChange = () => setCanInstall(!!pendingInstall);
    listeners.add(onChange);
    return () => {
      listeners.delete(onChange);
    };
  }, [refresh]);

  async function install() {
    if (!pendingInstall) return;
    const event = pendingInstall;
    await event.prompt();
    const choice = await event.userChoice;
    if (choice.outcome === "accepted") pendingInstall = null;
    await refresh();
  }

  async function turnOn() {
    setBusy(true);
    setMessage(null);
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setMessage({
          text: "Notifications are blocked for NetGainZ on this device. Allow them in the device's settings, then try again.",
          bad: true,
        });
        return;
      }
      const reg = await navigator.serviceWorker.ready;
      const keyRes = await fetch("/api/push?what=key");
      const keyBody = (await keyRes.json().catch(() => null)) as { public_key?: string } | null;
      if (!keyRes.ok || !keyBody?.public_key) {
        setMessage({
          text: extractFrappeError(keyBody ?? {}) ?? "Reminders could not be switched on. Please try again.",
          bad: true,
        });
        return;
      }
      const options = { userVisibleOnly: true, applicationServerKey: keyBytes(keyBody.public_key) };
      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        sub = await reg.pushManager.subscribe(options);
      }
      const keys = sub.toJSON().keys ?? {};
      const res = await fetch("/api/push", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "subscribe",
          endpoint: sub.endpoint,
          p256dh: keys.p256dh ?? null,
          auth: keys.auth ?? null,
          device: deviceLabel(),
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        // Leave nothing half-on: a device the server does not know gets no pushes.
        await sub.unsubscribe().catch(() => {});
        setMessage({
          text: extractFrappeError(body ?? {}) ?? "Reminders could not be switched on. Please try again.",
          bad: true,
        });
        return;
      }
      setMessage({ text: "Reminders are on for this device." });
    } catch {
      setMessage({ text: "Reminders could not be switched on. Please try again.", bad: true });
    } finally {
      setBusy(false);
      await refresh();
    }
  }

  async function turnOff() {
    setBusy(true);
    setMessage(null);
    try {
      const reg = await navigator.serviceWorker.getRegistration();
      const sub = reg ? await reg.pushManager.getSubscription() : null;
      if (sub) {
        await fetch("/api/push", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "unsubscribe", endpoint: sub.endpoint }),
        });
        await sub.unsubscribe();
      }
      setMessage({ text: "Reminders are off for this device." });
    } finally {
      setBusy(false);
      await refresh();
    }
  }

  async function sendTest() {
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/push", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "test" }),
      });
      const body = (await res.json().catch(() => null)) as { sent?: number } | null;
      if (!res.ok) {
        setMessage({ text: extractFrappeError(body ?? {}) ?? "The test could not be sent.", bad: true });
      } else if ((body?.sent ?? 0) > 0) {
        setMessage({ text: "Sent. It should arrive on this device in a few seconds." });
      } else {
        setMessage({
          text: "The test was not delivered. Turn reminders off and on again, then retry.",
          bad: true,
        });
      }
    } finally {
      setBusy(false);
    }
  }

  function dismiss() {
    try {
      window.localStorage.setItem(DISMISSED_ON, String(Date.now()));
    } catch {
      /* not remembered — it will simply show again next visit */
    }
    setHidden(true);
  }

  if (!device) return null;

  const iosSteps = (
    <ol className="flex flex-col gap-1.5 text-[13px] text-[#8A9791] list-decimal pl-5">
      <li>
        Tap the <span className="text-[#E6EDEA]">Share</span> button at the bottom of Safari.
      </li>
      <li>
        Choose <span className="text-[#E6EDEA]">Add to Home Screen</span>, then{" "}
        <span className="text-[#E6EDEA]">Add</span>.
      </li>
    </ol>
  );

  // ── Home: one small card, only when there is something to do ─────────────
  if (variant === "card") {
    if (hidden) return null;
    const offerInstall = !device.installed && (canInstall || device.ios);
    const offerReminders =
      !offerInstall && device.canPush && device.permission === "default" && !device.subscribed;
    if (!offerInstall && !offerReminders) return null;

    return (
      <section className="ng-card flex flex-col gap-3 p-4 sm:p-5">
        <div className="flex items-start gap-3">
          <span className="ng-chip ng-chip-on" aria-hidden="true">
            {offerInstall ? "↓" : "•"}
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[15px] text-[#E6EDEA]">
              {offerInstall ? "Put NetGainZ on your home screen" : "Get the day's reminders on this device"}
            </div>
            <div className="text-xs text-[#8A9791] mt-0.5">
              {offerInstall
                ? "It opens full screen like any other app. Nothing to download from a store."
                : "Money due, renewals and what needs attention, sent once a day."}
            </div>
          </div>
          <button
            type="button"
            aria-label="Not now"
            onClick={dismiss}
            className="-mr-1 -mt-1 w-9 h-9 grid place-items-center rounded-lg text-[#8A9791] hover:text-[#E6EDEA]"
          >
            ×
          </button>
        </div>
        {offerInstall && device.ios && !canInstall ? (
          iosSteps
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={offerInstall ? install : turnOn}
            className="ng-btn ng-btn-primary self-start"
          >
            {offerInstall ? "Install" : busy ? "Turning on…" : "Turn on reminders"}
          </button>
        )}
        {message && (
          <p role="status" className={`text-[13px] ${message.bad ? "text-[#F87171]" : "text-[#D1FAE5]"}`}>
            {message.text}
          </p>
        )}
      </section>
    );
  }

  // ── Settings: the full picture for this device ───────────────────────────
  return (
    <section className="ng-card p-5 sm:p-6 flex flex-col gap-5">
      <div>
        <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399]">This device</h2>
        <p className="text-xs text-[#8A9791] mt-1">
          These two settings belong to the phone or computer you are holding, not to the business.
        </p>
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-sm text-[#E6EDEA]">App on the home screen</div>
            <div className="text-xs text-[#8A9791]">
              {device.installed
                ? "Installed. You are using it now."
                : "Opens full screen with its own icon. No app store needed."}
            </div>
          </div>
          {device.installed ? (
            <span className="ng-tag ng-tag-on">Installed</span>
          ) : canInstall ? (
            <button type="button" className="ng-btn ng-btn-primary" onClick={install}>
              Install
            </button>
          ) : (
            <span className="ng-tag">Not installed</span>
          )}
        </div>
        {!device.installed && !canInstall && device.ios && iosSteps}
        {!device.installed && !canInstall && !device.ios && (
          <p className="text-xs text-[#8A9791]">
            Open your browser&apos;s menu and choose &ldquo;Install app&rdquo; or &ldquo;Add to Home
            screen&rdquo;.
          </p>
        )}
      </div>

      <div className="flex flex-col gap-2 pt-4 border-t border-[#232D28]">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-sm text-[#E6EDEA]">Daily reminders</div>
            <div className="text-xs text-[#8A9791]">
              {!device.canPush
                ? device.ios
                  ? "On an iPhone, add the app to the home screen first, then open it from there."
                  : "This browser cannot receive reminders."
                : device.permission === "denied"
                ? "Notifications are blocked for NetGainZ. Allow them in this device's settings."
                : device.subscribed
                ? "On. Money due, renewals and what needs attention arrive here."
                : "Off. Money due, renewals and what needs attention can be sent here."}
            </div>
          </div>
          {device.canPush && device.permission !== "denied" && (
            <button
              type="button"
              disabled={busy}
              className={`ng-btn ${device.subscribed ? "ng-btn-secondary" : "ng-btn-primary"}`}
              onClick={device.subscribed ? turnOff : turnOn}
            >
              {device.subscribed ? "Turn off" : busy ? "Turning on…" : "Turn on"}
            </button>
          )}
        </div>
        {device.subscribed && (
          <button
            type="button"
            disabled={busy}
            className="ng-btn ng-btn-ghost self-start"
            onClick={sendTest}
          >
            Send a test to this device
          </button>
        )}
        {message && (
          <p role="status" className={`text-[13px] ${message.bad ? "text-[#F87171]" : "text-[#D1FAE5]"}`}>
            {message.text}
          </p>
        )}
      </div>
    </section>
  );
}
