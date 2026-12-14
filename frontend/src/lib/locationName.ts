const NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse";
const CACHE_PREFIX = "fieldsense:reverse-geocode:";
const MIN_REQUEST_INTERVAL_MS = 1_100;

interface NominatimResponse {
  display_name?: string;
  address?: {
    neighbourhood?: string;
    suburb?: string;
    city_district?: string;
    city?: string;
    town?: string;
    village?: string;
    county?: string;
    state?: string;
    country?: string;
  };
}

let requestQueue = Promise.resolve();
let lastRequestAt = 0;
const pendingRequests = new Map<string, Promise<string>>();

function cacheKey(latitude: number, longitude: number): string {
  return `${CACHE_PREFIX}${latitude.toFixed(4)}:${longitude.toFixed(4)}`;
}

function readCachedName(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function cacheName(key: string, name: string): void {
  try {
    sessionStorage.setItem(key, name);
  } catch {
    // The address remains available for this view even if browser storage is unavailable.
  }
}

function formatPlaceName(data: NominatimResponse): string | null {
  const address = data.address;
  if (!address) return data.display_name || null;

  const locality =
    address.neighbourhood ||
    address.suburb ||
    address.city_district ||
    address.village ||
    address.town ||
    address.city ||
    address.county;
  const region = address.city || address.town || address.village || address.state;
  const parts = [...new Set([locality, region, address.state, address.country].filter(Boolean))];
  return parts.join(", ") || data.display_name || null;
}

export function resolveLocationName(latitude: number, longitude: number): Promise<string> {
  const key = cacheKey(latitude, longitude);
  const cachedName = readCachedName(key);
  if (cachedName) return Promise.resolve(cachedName);

  const pending = pendingRequests.get(key);
  if (pending) return pending;

  const request = requestQueue.then(async () => {
    const waitMs = Math.max(0, MIN_REQUEST_INTERVAL_MS - (Date.now() - lastRequestAt));
    if (waitMs > 0) {
      await new Promise((resolve) => window.setTimeout(resolve, waitMs));
    }
    lastRequestAt = Date.now();

    const params = new URLSearchParams({
      format: "jsonv2",
      lat: String(latitude),
      lon: String(longitude),
      zoom: "18",
      addressdetails: "1",
    });
    const response = await fetch(`${NOMINATIM_URL}?${params}`, {
      headers: { "Accept-Language": "en-US,en;q=0.9" },
      credentials: "omit",
    });
    if (!response.ok) {
      throw new Error(`Location name lookup failed (${response.status}).`);
    }

    const name = formatPlaceName(await response.json() as NominatimResponse);
    if (!name) throw new Error("No place name was returned for these coordinates.");
    cacheName(key, name);
    return name;
  });
  requestQueue = request.then(() => undefined, () => undefined);
  pendingRequests.set(key, request);
  void request.then(
    () => pendingRequests.delete(key),
    () => pendingRequests.delete(key),
  );
  return request;
}
