import api from "@/lib/api";
import type { GpsPolicy } from "@/lib/attendanceGps";
import {
  haversineMeters,
  trackingIdentityMatches,
} from "@/lib/attendanceTrackingPure";
export { haversineMeters, trackingIdentityMatches } from "@/lib/attendanceTrackingPure";

export interface TrackingIdentity {
  accountId: string;
  organizationId: string;
  shiftId: string;
}

export interface TrackingObservation extends TrackingIdentity {
  pointUuid: string;
  latitude: number;
  longitude: number;
  accuracyMeters: number;
  acquiredAt: string;
  observationType: "movement" | "heartbeat";
  speedMetersPerSecond?: number;
  permanentRejected?: boolean;
  rejectionReason?: string;
  expired?: boolean;
  retryCount?: number;
  lastAttemptAt?: number;
}

export interface TrackingStatus {
  active: boolean;
  gpsAvailable: boolean;
  reducedAccuracy: boolean;
  offline: boolean;
  synchronizing: boolean;
  synchronizationFailed: boolean;
  lastSuccessfulSyncAt: number | null;
  pendingObservationCount: number;
  pendingPermanentRejections: number;
  message?: string;
}

export interface TrackingAcknowledgement {
  index: number;
  clientPointId: string;
  status: "accepted" | "duplicate" | "rejected";
  reason?: string;
}

const DB_NAME = "fieldsense-attendance-tracking";
const STORE_NAME = "observations";
let dbPromise: Promise<IDBDatabase> | null = null;

function openTrackingDb(): Promise<IDBDatabase> {
  if (!("indexedDB" in window)) return Promise.reject(new Error("IndexedDB is unavailable."));
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        const store = db.createObjectStore(STORE_NAME, { keyPath: "pointUuid" });
        store.createIndex("shift", ["accountId", "organizationId", "shiftId"], { unique: false });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Could not open the tracking queue."));
  });
  return dbPromise;
}

export async function enqueueTrackingObservation(observation: TrackingObservation): Promise<void> {
  const db = await openTrackingDb();
  await new Promise<void>((resolve, reject) => {
    const transaction = db.transaction(STORE_NAME, "readwrite");
    transaction.objectStore(STORE_NAME).put({ ...observation, retryCount: observation.retryCount ?? 0 });
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error ?? new Error("Could not persist the GPS observation."));
  });
}

export async function listTrackingObservations(identity: TrackingIdentity): Promise<TrackingObservation[]> {
  const db = await openTrackingDb();
  return new Promise((resolve, reject) => {
    const request = db.transaction(STORE_NAME, "readonly").objectStore(STORE_NAME).getAll();
    request.onsuccess = () => {
      resolve((request.result as TrackingObservation[]).filter((item) =>
        trackingIdentityMatches(item, identity)
      ));
    };
    request.onerror = () => reject(request.error ?? new Error("Could not read the tracking queue."));
  });
}

export async function countPendingTrackingObservations(identity: TrackingIdentity): Promise<number> {
  return (await listTrackingObservations(identity)).filter((item) => !item.permanentRejected && !item.expired).length;
}

export async function removeAcknowledgedTrackingObservations(
  identity: TrackingIdentity,
  pointUuids: string[],
): Promise<void> {
  if (pointUuids.length === 0) return;
  const db = await openTrackingDb();
  await new Promise<void>((resolve, reject) => {
    const transaction = db.transaction(STORE_NAME, "readwrite");
    const store = transaction.objectStore(STORE_NAME);
    for (const pointUuid of pointUuids) {
      store.delete(pointUuid);
    }
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error ?? new Error("Could not update the tracking queue."));
  });
}

export async function markTrackingObservationsRejected(
  items: TrackingObservation[],
  reason: string,
  expired = false,
): Promise<void> {
  const db = await openTrackingDb();
  await new Promise<void>((resolve, reject) => {
    const transaction = db.transaction(STORE_NAME, "readwrite");
    const store = transaction.objectStore(STORE_NAME);
    for (const item of items) {
      store.put({
        ...item,
        permanentRejected: true,
        rejectionReason: reason,
        expired,
        retryCount: (item.retryCount ?? 0) + 1,
      });
    }
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error ?? new Error("Could not preserve rejection details."));
  });
}

function batchFits(items: TrackingObservation[]): boolean {
  const payload = JSON.stringify({
    points: items.map((item) => ({
      clientPointId: item.pointUuid,
      latitude: item.latitude,
      longitude: item.longitude,
      accuracyMeters: item.accuracyMeters,
      acquiredAt: item.acquiredAt,
      observationType: item.observationType,
      ...(item.speedMetersPerSecond !== undefined
        ? { speedMetersPerSecond: item.speedMetersPerSecond }
        : {}),
    })),
  });
  return new TextEncoder().encode(payload).length <= 256 * 1024;
}

export async function synchronizeTrackingQueue(
  identity: TrackingIdentity,
): Promise<{ synchronized: boolean; permanentRejection: boolean }> {
  if (!navigator.onLine) return { synchronized: false, permanentRejection: false };
  let items = (await listTrackingObservations(identity)).filter((item) => !item.permanentRejected && !item.expired);
  if (items.length === 0) return { synchronized: true, permanentRejection: false };
  const batch: TrackingObservation[] = [];
  for (const item of items) {
    if (batch.length >= 100) break;
    if (!batchFits([...batch, item])) break;
    batch.push(item);
  }
  const payload = {
    points: batch.map((item) => ({
      clientPointId: item.pointUuid,
      latitude: item.latitude,
      longitude: item.longitude,
      accuracyMeters: item.accuracyMeters,
      acquiredAt: item.acquiredAt,
      observationType: item.observationType,
      ...(item.speedMetersPerSecond !== undefined
        ? { speedMetersPerSecond: item.speedMetersPerSecond }
        : {}),
    })),
  };
  const response = await api.post<{ acknowledgements: TrackingAcknowledgement[] }>(
    `/api/ops/tracking-entries/${encodeURIComponent(identity.shiftId)}/points/`,
    payload,
  );
  const acknowledgements = Array.isArray(response.data?.acknowledgements)
    ? response.data.acknowledgements
    : [];
  const acknowledged = new Set<string>();
  const rejected: TrackingObservation[] = [];
  let permanentRejection = false;
  for (const ack of acknowledgements) {
    const item = batch.find((candidate) => candidate.pointUuid === ack.clientPointId);
    if (!item) continue;
    if (ack.status === "accepted" || ack.status === "duplicate") {
      acknowledged.add(item.pointUuid);
    } else if (ack.status === "rejected") {
      rejected.push(item);
      if (ack.reason === "observation_too_old") {
        await markTrackingObservationsRejected([item], ack.reason, true);
      } else {
        await markTrackingObservationsRejected([item], ack.reason ?? "rejected");
      }
      permanentRejection = true;
    }
  }
  await removeAcknowledgedTrackingObservations(identity, [...acknowledged]);
  return { synchronized: acknowledged.size > 0 || acknowledged.size === batch.length, permanentRejection };
}

export class AttendanceTrackingProvider {
  private identity: TrackingIdentity | null = null;
  private policy: GpsPolicy | null = null;
  private watchId: number | null = null;
  private heartbeatTimer: number | null = null;
  private syncTimer: number | null = null;
  private retryTimer: number | null = null;
  private leaseTimer: number | null = null;
  private lockRelease: (() => void) | null = null;
  private lockAcquired = false;
  private paused = false;
  private synchronizing = false;
  private heartbeatInFlight = false;
  private retryDelayMs = 30_000;
  private lastMovementObservation: TrackingObservation | null = null;
  private lastPosition: { latitude: number; longitude: number; accuracy: number; timestamp: number; speed?: number } | null = null;
  private lastHeartbeatAt = 0;
  private lastSuccessfulSyncAt: number | null = null;
  private statusListener: ((status: TrackingStatus) => void) | null = null;

  constructor(statusListener?: (status: TrackingStatus) => void) {
    this.statusListener = statusListener ?? null;
  }

  setStatusListener(listener: (status: TrackingStatus) => void): void {
    this.statusListener = listener;
  }

  private async emitStatus(extra: Partial<TrackingStatus> = {}): Promise<void> {
    if (!this.identity) return;
    let pendingObservationCount = 0;
    let pendingPermanentRejections = 0;
    try {
      const items = await listTrackingObservations(this.identity);
      pendingObservationCount = items.filter((item) => !item.permanentRejected && !item.expired).length;
      pendingPermanentRejections = items.filter((item) => item.permanentRejected || item.expired).length;
    } catch (error) {
      extra.message = error instanceof Error ? error.message : "Tracking storage is unavailable.";
    }
    this.statusListener?.({
      active: !!this.identity && !this.paused,
      gpsAvailable: true,
      reducedAccuracy: false,
      offline: !navigator.onLine,
      synchronizing: this.synchronizing,
      synchronizationFailed: false,
      lastSuccessfulSyncAt: this.lastSuccessfulSyncAt,
      pendingObservationCount,
      pendingPermanentRejections,
      ...extra,
    });
  }

  async start(
    identity: TrackingIdentity,
    policy: GpsPolicy,
    lastLocationAcquiredAt?: string | null,
  ): Promise<void> {
    if (this.identity?.accountId === identity.accountId &&
        this.identity?.organizationId === identity.organizationId &&
        this.identity?.shiftId === identity.shiftId &&
        this.watchId !== null) {
      await this.emitStatus();
      return;
    }
    await this.stop();
    this.identity = identity;
    this.policy = policy;
    this.paused = false;
    const lastLocationTimestamp = lastLocationAcquiredAt
      ? Date.parse(lastLocationAcquiredAt)
      : Number.NaN;
    this.lastHeartbeatAt = Number.isFinite(lastLocationTimestamp) ? lastLocationTimestamp : 0;
    await this.acquireTabOwnership();
    if (!this.lockAcquired) {
      await this.emitStatus({ gpsAvailable: false, message: "Another tab is responsible for tracking." });
      return;
    }
    if (!navigator.geolocation) {
      await this.emitStatus({ gpsAvailable: false, message: "GPS tracking is unavailable in this browser." });
      return;
    }
    const onPosition = (position: GeolocationPosition) => {
      void this.handlePosition(position);
    };
    const onError = (error: GeolocationPositionError) => {
      void this.emitStatus({
        gpsAvailable: false,
        message: error.code === 1
          ? "Location permission is required for attendance tracking."
          : "GPS location is currently unavailable.",
      });
    };
    this.watchId = navigator.geolocation.watchPosition(onPosition, onError, {
      enableHighAccuracy: policy.high_accuracy,
      timeout: policy.timeout_ms,
      maximumAge: 0,
    });
    this.heartbeatTimer = window.setInterval(() => {
      void this.emitHeartbeatIfDue();
    }, Math.min(15_000, Math.max(1_000, (policy.heartbeat_target_seconds ?? 300) * 1000)));
    this.syncTimer = window.setInterval(() => {
      void this.synchronize();
    }, 30_000);
    window.addEventListener("online", this.onOnline);
    window.addEventListener("offline", this.onOffline);
    document.addEventListener("visibilitychange", this.onVisibilityChange);
    void this.synchronize();
    void this.emitHeartbeatIfDue();
    await this.emitStatus();
  }

  private onOnline = (): void => {
    void this.synchronize();
  };
  private onOffline = (): void => {
    void this.emitStatus({ offline: true });
  };
  private onVisibilityChange = (): void => {
    if (document.visibilityState !== "visible") return;
    void this.emitHeartbeatIfDue();
    void this.synchronize();
  };

  private async acquireTabOwnership(): Promise<void> {
    if (!this.identity) return;
    const lockName = `fieldsense:tracking:${this.identity.accountId}:${this.identity.organizationId}:${this.identity.shiftId}`;
    if (navigator.locks?.request) {
      await new Promise<void>((resolve) => {
        void navigator.locks.request(lockName, { ifAvailable: true }, async (lock) => {
          if (!lock) {
            resolve();
            return;
          }
          this.lockAcquired = true;
          resolve();
          await new Promise<void>((release) => { this.lockRelease = release; });
        });
      });
      if (this.lockAcquired) return;
    }
    const leaseKey = `${lockName}:lease`;
    const now = Date.now();
    const existing = Number(localStorage.getItem(leaseKey) ?? "0");
    if (existing > now) return;
    localStorage.setItem(leaseKey, String(now + 45_000));
    this.lockAcquired = true;
    this.leaseTimer = window.setInterval(() => {
      localStorage.setItem(leaseKey, String(Date.now() + 45_000));
    }, 30_000);
  }

  pause(): void {
    this.paused = true;
    if (this.watchId !== null && navigator.geolocation) navigator.geolocation.clearWatch(this.watchId);
    this.watchId = null;
  }

  resume(): void {
    if (!this.identity || !this.policy || this.watchId !== null) return;
    this.paused = false;
    void this.start(this.identity, this.policy);
  }

  private async handlePosition(position: GeolocationPosition): Promise<void> {
    if (!this.identity || !this.policy || this.paused) return;
    const timestamp = position.timestamp;
    if (!Number.isFinite(timestamp) || timestamp <= 0) {
      await this.emitStatus({ gpsAvailable: false, message: "The browser returned an invalid GPS timestamp." });
      return;
    }
    const ageHours = (Date.now() - timestamp) / 3_600_000;
    const futureToleranceSeconds = this.policy.future_clock_skew_tolerance_ms / 1000;
    if (timestamp > Date.now() + futureToleranceSeconds * 1000 ||
        ageHours > (this.policy.maximum_observation_delay_hours ?? 24)) {
      await this.emitStatus({ gpsAvailable: false, message: "The GPS observation is stale or from the future." });
      return;
    }
    const latitude = position.coords.latitude;
    const longitude = position.coords.longitude;
    const accuracy = position.coords.accuracy;
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude) ||
        latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180 ||
        !Number.isFinite(accuracy) || accuracy <= 0) return;
    const observation: TrackingObservation = {
      ...this.identity,
      pointUuid: crypto.randomUUID(),
      latitude,
      longitude,
      accuracyMeters: accuracy,
      acquiredAt: new Date(timestamp).toISOString(),
      observationType: "movement",
      ...(typeof position.coords.speed === "number" &&
          Number.isFinite(position.coords.speed) && position.coords.speed >= 0
        ? { speedMetersPerSecond: position.coords.speed }
        : {}),
    };
    this.lastPosition = {
      latitude,
      longitude,
      accuracy,
      timestamp,
      ...(typeof position.coords.speed === "number" &&
          Number.isFinite(position.coords.speed) && position.coords.speed >= 0
        ? { speed: position.coords.speed }
        : {}),
    };
    const last = this.lastMovementObservation;
    let shouldQueue = !last;
    if (last) {
      const distance = haversineMeters(last, observation);
      const intervalSeconds = (timestamp - new Date(last.acquiredAt).getTime()) / 1000;
      const threshold = this.policy.movement_threshold_meters ?? 25;
      const minimumInterval = this.policy.minimum_movement_interval_seconds ?? 10;
      shouldQueue = distance >= threshold && intervalSeconds >= minimumInterval;
    }
    if (!shouldQueue) {
      await this.emitStatus({
        gpsAvailable: true,
        reducedAccuracy: accuracy > (this.policy.reliable_route_accuracy_max_meters ?? 100),
      });
      return;
    }
    try {
      await enqueueTrackingObservation(observation);
    } catch (error) {
      await this.emitStatus({
        gpsAvailable: true,
        reducedAccuracy: accuracy > (this.policy.reliable_route_accuracy_max_meters ?? 100),
        synchronizationFailed: true,
        message: error instanceof Error ? error.message : "Could not persist the GPS observation.",
      });
      return;
    }
    this.lastMovementObservation = observation;
    await this.emitStatus({
      gpsAvailable: true,
      reducedAccuracy: accuracy > (this.policy.reliable_route_accuracy_max_meters ?? 100),
    });
  }

  private async emitHeartbeatIfDue(): Promise<void> {
    if (!this.identity || !this.policy || this.paused) return;
    const now = Date.now();
    const target = (this.policy.heartbeat_target_seconds ?? 60) * 1000;
    if (this.heartbeatInFlight || (this.lastHeartbeatAt && now - this.lastHeartbeatAt < target)) return;
    if (!navigator.geolocation) {
      await this.emitStatus({ gpsAvailable: false, message: "GPS is unavailable for a fresh heartbeat." });
      return;
    }

    this.heartbeatInFlight = true;
    const identity = this.identity;
    const policy = this.policy;
    try {
      const position = await new Promise<GeolocationPosition>((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(
          resolve,
          reject,
          {
            enableHighAccuracy: policy.high_accuracy,
            timeout: policy.timeout_ms,
            maximumAge: 0,
          },
        );
      });
      if (
        this.paused ||
        !this.identity ||
        this.identity.accountId !== identity.accountId ||
        this.identity.organizationId !== identity.organizationId ||
        this.identity.shiftId !== identity.shiftId
      ) return;
      const acquiredAt = position.timestamp;
      const ageMs = Date.now() - acquiredAt;
      if (
        !Number.isFinite(acquiredAt) ||
        acquiredAt <= 0 ||
        ageMs > (policy.stale_after_seconds ?? 120) * 1000 ||
        ageMs < -(policy.future_clock_skew_tolerance_ms)
      ) {
        await this.emitStatus({
          gpsAvailable: false,
          message: "GPS returned an old or invalid fix; waiting for a fresh location.",
        });
        return;
      }
      const { latitude, longitude, accuracy, speed } = position.coords;
      if (
        !Number.isFinite(latitude) ||
        latitude < -90 ||
        latitude > 90 ||
        !Number.isFinite(longitude) ||
        longitude < -180 ||
        longitude > 180 ||
        !Number.isFinite(accuracy) ||
        accuracy <= 0
      ) {
        await this.emitStatus({ gpsAvailable: false, message: "GPS returned invalid coordinates." });
        return;
      }
    const heartbeat: TrackingObservation = {
      ...identity,
      pointUuid: crypto.randomUUID(),
      latitude,
      longitude,
      accuracyMeters: accuracy,
      acquiredAt: new Date(acquiredAt).toISOString(),
      observationType: "heartbeat",
      ...(typeof speed === "number" && Number.isFinite(speed) && speed >= 0
        ? { speedMetersPerSecond: speed }
        : {}),
    };
      try {
        await enqueueTrackingObservation(heartbeat);
      } catch (error) {
        await this.emitStatus({
          gpsAvailable: true,
          reducedAccuracy: accuracy > (policy.reliable_route_accuracy_max_meters ?? 100),
          synchronizationFailed: true,
          message: error instanceof Error ? error.message : "Could not persist the GPS heartbeat.",
        });
        return;
      }
      this.lastPosition = {
        latitude,
        longitude,
        accuracy,
        timestamp: acquiredAt,
        ...(typeof speed === "number" && Number.isFinite(speed) && speed >= 0 ? { speed } : {}),
      };
      this.lastHeartbeatAt = acquiredAt;
      await this.emitStatus({
        gpsAvailable: true,
        reducedAccuracy: accuracy > (policy.reliable_route_accuracy_max_meters ?? 100),
      });
    } catch (error) {
      await this.emitStatus({
        gpsAvailable: false,
        message: error instanceof GeolocationPositionError
          ? error.code === 1
            ? "Location permission is required for attendance tracking."
            : "Could not acquire a fresh GPS heartbeat."
          : error instanceof Error
            ? error.message
            : "Could not acquire a fresh GPS heartbeat.",
      });
    } finally {
      this.heartbeatInFlight = false;
    }
  }

  async synchronize(): Promise<boolean> {
    if (!this.identity || this.synchronizing) return false;
    if (!navigator.onLine) {
      await this.emitStatus({ offline: true, synchronizationFailed: true });
      return false;
    }
    this.synchronizing = true;
    await this.emitStatus({ synchronizing: true });
    try {
      const result = await synchronizeTrackingQueue(this.identity);
      if (result.synchronized) {
        this.lastSuccessfulSyncAt = Date.now();
        this.retryDelayMs = 30_000;
      }
      await this.emitStatus({
        synchronizing: false,
        synchronizationFailed: result.permanentRejection,
      });
      return result.synchronized;
    } catch (error) {
      this.retryDelayMs = Math.min(this.retryDelayMs * 2, 300_000);
      if (this.retryTimer) window.clearTimeout(this.retryTimer);
      this.retryTimer = window.setTimeout(() => void this.synchronize(), this.retryDelayMs);
      await this.emitStatus({
        synchronizing: false,
        synchronizationFailed: true,
        message: error instanceof Error ? error.message : "Tracking synchronization failed.",
      });
      return false;
    } finally {
      this.synchronizing = false;
    }
  }

  async stop(): Promise<void> {
    if (this.watchId !== null && navigator.geolocation) navigator.geolocation.clearWatch(this.watchId);
    this.watchId = null;
    if (this.heartbeatTimer) window.clearInterval(this.heartbeatTimer);
    if (this.syncTimer) window.clearInterval(this.syncTimer);
    if (this.retryTimer) window.clearTimeout(this.retryTimer);
    if (this.leaseTimer) window.clearInterval(this.leaseTimer);
    this.heartbeatTimer = null;
    this.syncTimer = null;
    this.retryTimer = null;
    this.leaseTimer = null;
    window.removeEventListener("online", this.onOnline);
    window.removeEventListener("offline", this.onOffline);
    document.removeEventListener("visibilitychange", this.onVisibilityChange);
    this.lockRelease?.();
    this.lockRelease = null;
    this.lockAcquired = false;
    this.identity = null;
    this.policy = null;
    this.paused = false;
    this.lastMovementObservation = null;
  }
}
