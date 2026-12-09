/**
 * The market a shopper searches from. Mirrors scout_service/markets.py.
 *
 * Competitors are per market, so the scout searches Google as a shopper in this
 * country. The form pre-fills it from the browser and remembers a change.
 */

export const MARKETS: { code: string; label: string }[] = [
  { code: "us", label: "United States" },
  { code: "gb", label: "United Kingdom" },
  { code: "ca", label: "Canada" },
  { code: "au", label: "Australia" },
  { code: "nz", label: "New Zealand" },
  { code: "ie", label: "Ireland" },
  { code: "in", label: "India" },
  { code: "lk", label: "Sri Lanka" },
  { code: "pk", label: "Pakistan" },
  { code: "bd", label: "Bangladesh" },
  { code: "sg", label: "Singapore" },
  { code: "my", label: "Malaysia" },
  { code: "ph", label: "Philippines" },
  { code: "ae", label: "United Arab Emirates" },
  { code: "sa", label: "Saudi Arabia" },
  { code: "za", label: "South Africa" },
  { code: "de", label: "Germany" },
  { code: "fr", label: "France" },
  { code: "es", label: "Spain" },
  { code: "it", label: "Italy" },
  { code: "nl", label: "Netherlands" },
  { code: "mx", label: "Mexico" },
  { code: "br", label: "Brazil" },
  { code: "jp", label: "Japan" },
];

const KNOWN = new Set(MARKETS.map((m) => m.code));
const STORAGE_KEY = "liq_market";

// Timezones say where the person is; a browser language often does not
// ("en-US" is the default almost everywhere).
const TIMEZONES: Record<string, string> = {
  "Asia/Colombo": "lk", "Asia/Kolkata": "in", "Asia/Calcutta": "in", "Asia/Karachi": "pk",
  "Asia/Dhaka": "bd", "Asia/Singapore": "sg", "Asia/Kuala_Lumpur": "my", "Asia/Manila": "ph",
  "Asia/Dubai": "ae", "Asia/Riyadh": "sa", "Africa/Johannesburg": "za", "Europe/London": "gb",
  "Europe/Dublin": "ie", "Europe/Berlin": "de", "Europe/Paris": "fr", "Europe/Madrid": "es",
  "Europe/Rome": "it", "Europe/Amsterdam": "nl", "Asia/Tokyo": "jp", "America/Mexico_City": "mx",
  "America/Sao_Paulo": "br", "Pacific/Auckland": "nz", "America/Toronto": "ca",
  "America/Vancouver": "ca", "America/Edmonton": "ca", "America/Winnipeg": "ca", "America/Halifax": "ca",
};

export function marketLabel(code: string): string {
  return MARKETS.find((m) => m.code === code)?.label ?? code.toUpperCase();
}

function fromBrowser(): string {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone ?? "";
    if (TIMEZONES[tz]) return TIMEZONES[tz];
    if (tz.startsWith("Australia/")) return "au";
    if (tz.startsWith("America/")) return "us";
  } catch {
    // No Intl timezone; fall through to the language.
  }
  for (const lang of navigator.languages ?? [navigator.language]) {
    const region = lang.split("-")[1]?.toLowerCase();
    const code = region === "uk" ? "gb" : region;
    if (code && KNOWN.has(code)) return code;
  }
  return "us";
}

/** The remembered choice if there is one, else a guess from the browser. */
export function detectMarket(): string {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && KNOWN.has(saved)) return saved;
  } catch {
    // Storage blocked; detect instead.
  }
  return fromBrowser();
}

export function rememberMarket(code: string): void {
  try {
    localStorage.setItem(STORAGE_KEY, code);
  } catch {
    // Storage blocked; the choice just won't persist.
  }
}
