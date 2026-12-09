export interface TrackingIdentity {
  accountId: string;
  organizationId: string;
  shiftId: string;
}

export function trackingIdentityMatches(
  item: TrackingIdentity,
  identity: TrackingIdentity,
): boolean {
  return item.accountId === identity.accountId &&
    item.organizationId === identity.organizationId &&
    item.shiftId === identity.shiftId;
}

export function haversineMeters(
  a: { latitude: number; longitude: number },
  b: { latitude: number; longitude: number },
): number {
  const radius = 6_371_000;
  const lat1 = a.latitude * Math.PI / 180;
  const lat2 = b.latitude * Math.PI / 180;
  const deltaLat = (b.latitude - a.latitude) * Math.PI / 180;
  const deltaLng = (b.longitude - a.longitude) * Math.PI / 180;
  const value =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLng / 2) ** 2;
  return radius * 2 * Math.atan2(Math.sqrt(value), Math.sqrt(Math.max(0, 1 - value)));
}
