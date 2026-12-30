import { redirect } from "next/navigation";
import type { AccountingMethod, Capabilities, GymSettings, Role, StaffRole } from "./types";

const FRAPPE_URL = process.env.FRAPPE_URL!;

type FrappeResponse<T = unknown> = {
  data?: T;
  error?: string;
  status: number;
};

export function toIntlPhone(raw: string): string {
  const digits = raw.replace(/\D/g, "");
  if (digits.length === 10) return `+91 ${digits}`;
  return raw.trim();
}

// This Next.js build can hand back dynamic route params still URL-encoded (a
// space stays as "%20"). Normalise once to the real docname before using it or
// re-encoding it for an API call, so names with spaces aren't double-encoded
// into a docname Frappe can't find. Idempotent for ordinary docnames.
export function decodeId(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

/**
 * What an owner sees when something fails.
 *
 * The backend speaks two languages. A rule it enforces on purpose ("That time is
 * already taken") is written for the person at the desk and is shown as it is.
 * Everything else — a missing module, a database error, a Python traceback — is
 * a fault on our side, means nothing to an owner, and must never reach the
 * screen. Those become one of the three sentences below; the detail goes to the
 * browser console for whoever is fixing it.
 */
export const NOT_READY =
  "This feature is not available on your account yet.";
// Worded to be true whether a screen failed to load or an action failed to save.
export const SERVER_FAULT =
  "A server error occurred. No changes were saved. Try again in a minute.";
export const NOT_ALLOWED = "You do not have permission to do this. Contact the business owner.";

// The server does not have this feature (the app was updated before the server).
const MISSING_FEATURE =
  /Failed to get method|No module named|is not whitelisted|ModuleNotFoundError|ImportError|has no attribute/i;
const PERMISSION = /PermissionError|not permitted|Insufficient Permission|No permission/i;
// Anything that reads like the inside of the machine.
const TECHNICAL =
  /^\(\d{3,4},|Unknown column|doesn't exist|OperationalError|ProgrammingError|InternalError|IntegrityError|pymysql|Traceback|TypeError|KeyError|AttributeError|NameError:|NoneType|unexpected keyword|positional argument|\bline \d+\b|<class |tab[A-Z]\w+`|site-packages/i;
// Deliberate, owner-facing refusals. Anything else that arrives as a bare
// exception is treated as a fault.
const OWNER_FACING = /ValidationError|Invalid\w*|MandatoryError|DuplicateEntryError|UniqueValidationError|LinkValidationError|LinkExistsError|DoesNotExistError|TimestampMismatchError|InvalidGSTIN|Throw/i;

function plainMessage(raw: string, excType = ""): string {
  const text = raw.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  const probe = `${excType} ${text}`;
  let shown = text;
  if (MISSING_FEATURE.test(probe)) shown = NOT_READY;
  else if (/country code/i.test(text)) {
    shown = "Enter the phone number with country code, for example +91 98765 43210.";
  }
  else if (/Duplicate entry|DuplicateEntryError/i.test(probe)) {
    shown = "This name already exists. Enter a different name.";
  } else if (PERMISSION.test(probe)) {
    // Keep a refusal the backend worded itself ("Only the owner can refund");
    // replace only the framework's bare "Not permitted".
    const bare = /^(Not permitted|Insufficient Permission|No permission)/i.test(text);
    shown = bare || TECHNICAL.test(text) ? NOT_ALLOWED : text;
  } else if (TECHNICAL.test(probe) || (excType && !OWNER_FACING.test(excType))) {
    shown = SERVER_FAULT;
  }
  if (shown !== text && typeof window !== "undefined") {
    console.error("[NetGainZ] server error:", excType, text);
  }
  return shown;
}

export function extractFrappeError(body: unknown): string | undefined {
  if (!body || typeof body !== "object") return undefined;
  const b = body as Record<string, unknown>;
  const excType = typeof b.exc_type === "string" ? b.exc_type : "";

  // A message the app's own server routes wrote.
  if (typeof b.error === "string" && b.error) return plainMessage(b.error);
  if (typeof b.message === "string" && b.message) return plainMessage(b.message, excType);

  // What the backend chose to tell the user: a JSON list whose items are
  // themselves JSON strings ({"message": "..."}).
  if (typeof b._server_messages === "string") {
    try {
      const msgs = JSON.parse(b._server_messages) as unknown[];
      const first = msgs[0];
      const parsed =
        typeof first === "string" ? (JSON.parse(first) as { message?: string }) : (first as { message?: string });
      if (parsed?.message) return plainMessage(parsed.message, excType);
    } catch {
      // fall through to the exception
    }
  }

  // Otherwise the tail of the exception line: "package.SomeError: the text".
  if (typeof b.exception === "string") {
    const [head, ...rest] = b.exception.split(": ");
    const text = rest.length ? rest.join(": ") : head;
    return plainMessage(text, excType || head);
  }

  return undefined;
}

export async function frappeRequest<T = unknown>(
  path: string,
  options: RequestInit & { sessionCookie?: string } = {}
): Promise<FrappeResponse<T>> {
  const { sessionCookie, ...fetchOptions } = options;

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "application/json",
    ...(fetchOptions.headers as Record<string, string>),
  };

  if (sessionCookie) {
    headers["Cookie"] = sessionCookie;
  }

  const res = await fetch(`${FRAPPE_URL}/${path}`, {
    ...fetchOptions,
    headers,
  });

  const text = await res.text();
  let data: T | undefined;

  try {
    data = JSON.parse(text);
  } catch {
    // non-JSON response
  }

  return { data, status: res.status };
}

export async function getGymSettings(
  sessionCookie: string
): Promise<GymSettings> {
  const { data } = await frappeRequest<{ data: GymSettings; session_expired?: 1 }>(
    "api/resource/Business Settings/Business Settings",
    { sessionCookie }
  );
  // Without this an ended login falls through to the defaults below, and every
  // business is shown an empty gym.
  if (data?.session_expired) redirect("/login?reason=session-expired");
  const settings = data?.data;
  return {
    accounting_method: (settings?.accounting_method ?? "Cash") as AccountingMethod,
    member_id_prefix: settings?.member_id_prefix ?? "MEM-",
    // The backend renamed these fields to session_term_* in v0.7; the app kept
    // reading class_term_*, so a business's own word never showed.
    class_term_singular: settings?.session_term_singular || "Class",
    class_term_plural: settings?.session_term_plural || "Classes",
    member_term_singular: settings?.member_term_singular || "Member",
    member_term_plural: settings?.member_term_plural || "Members",
    vertical: settings?.vertical || "Gym",
    facility_bookings_enabled: settings?.facility_bookings_enabled ? 1 : 0,
    facility_term_singular: settings?.facility_term_singular || "Turf",
    facility_term_plural: settings?.facility_term_plural || "Turfs",
    shop_enabled: settings?.shop_enabled ? 1 : 0,
    memberships_enabled: settings?.memberships_enabled ? 1 : 0,
  };
}

/** The signed-in person's role, and the roles they may give others. A server without
 * staff roles has only owners to serve, and knows only the front desk besides. */
export async function getAccess(sessionCookie: string): Promise<{ role: Role; loginsOffered: StaffRole[] }> {
  const { data } = await frappeRequest<{ message?: Capabilities }>(
    "api/method/netgainz.net_gainz.permissions.get_my_capabilities",
    { sessionCookie }
  );
  return {
    role: data?.message?.role ?? "owner",
    loginsOffered: data?.message?.logins_offered ?? ["Gym Staff", "Gym Owner"],
  };
}

export async function getRole(sessionCookie: string): Promise<Role> {
  return (await getAccess(sessionCookie)).role;
}

export async function frappeLogin(
  usr: string,
  pwd: string
): Promise<{ ok: boolean; cookies: string; fullName: string }> {
  const res = await fetch(`${FRAPPE_URL}/api/method/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usr, pwd }),
  });

  if (!res.ok) {
    return { ok: false, cookies: "", fullName: "" };
  }

  // Only store name=value pairs — strip Set-Cookie attributes (Path, HttpOnly, etc.)
  const cookies = res.headers
    .getSetCookie()
    .map((c) => c.split(";")[0])
    .join("; ");
  const body = await res.json().catch(() => ({}));
  const fullName: string = body?.full_name ?? usr;

  return { ok: true, cookies, fullName };
}
