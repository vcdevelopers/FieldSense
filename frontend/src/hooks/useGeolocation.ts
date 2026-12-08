import { useCallback, useEffect, useRef, useState } from "react";
import {
  GeolocationAcquirer,
  GpsFailure,
  GpsFailureCode,
  GpsLocation,
  GpsPolicy,
  gpsFailureMessage,
} from "@/lib/attendanceGps";

export type GeolocationStatus =
  | "idle"
  | "requesting"
  | "ready"
  | "permission-denied"
  | "unavailable"
  | "timeout"
  | "insufficient-accuracy"
  | "stale-location"
  | "unsupported"
  | "insecure-context"
  | "invalid-coordinates"
  | "invalid-timestamp"
  | "future-timestamp"
  | "unexpected";

const isLocalSecureOrigin = (hostname: string) =>
  hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]";

function getLocationError(error: unknown): { code: GpsFailureCode; message: string } {
  if (error instanceof GpsFailure) {
    return { code: error.code, message: error.message };
  }
  return { code: "unexpected", message: gpsFailureMessage("unexpected") };
}

export function useGeolocation() {
  const acquirerRef = useRef(new GeolocationAcquirer());
  const mountedRef = useRef(true);
  const requestIdRef = useRef(0);
  const [status, setStatus] = useState<GeolocationStatus>("idle");
  const [location, setLocation] = useState<GpsLocation | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const cancel = useCallback(() => {
    requestIdRef.current += 1;
    acquirerRef.current.cancel();
    if (mountedRef.current) {
      setStatus("idle");
      setLocation(null);
      setErrorMessage(null);
    }
  }, []);

  const acquire = useCallback(async (policy: GpsPolicy): Promise<GpsLocation> => {
    const requestId = ++requestIdRef.current;
    const fail = (code: GpsFailureCode, message: string): never => {
      if (mountedRef.current && requestId === requestIdRef.current) {
        setStatus(code === "cancelled" ? "idle" : code);
        setErrorMessage(code === "cancelled" ? null : message);
      }
      throw new GpsFailure(code, message);
    };

    if (typeof navigator === "undefined" || !navigator.geolocation) {
      return fail("unsupported", gpsFailureMessage("unsupported"));
    }
    if (
      typeof window !== "undefined" &&
      !window.isSecureContext &&
      !isLocalSecureOrigin(window.location.hostname)
    ) {
      return fail("insecure-context", gpsFailureMessage("insecure-context"));
    }

    if (mountedRef.current) {
      setStatus("requesting");
      setLocation(null);
      setErrorMessage(null);
    }
    try {
      const currentLocation = await acquirerRef.current.acquire(navigator.geolocation, policy);
      if (mountedRef.current && requestId === requestIdRef.current) {
        setLocation(currentLocation);
        setStatus("ready");
        setErrorMessage(null);
      }
      return currentLocation;
    } catch (error) {
      const mapped = getLocationError(error);
      if (mountedRef.current && requestId === requestIdRef.current) {
        setStatus(mapped.code === "cancelled" ? "idle" : mapped.code);
        setErrorMessage(mapped.code === "cancelled" ? null : mapped.message);
      }
      throw error;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
      acquirerRef.current.cancel();
    };
  }, []);

  return { status, location, errorMessage, acquire, cancel };
}
